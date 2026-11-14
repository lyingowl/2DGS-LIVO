#
# Copyright (C) 2023, Inria
# GRAPHDECO research group, https://team.inria.fr/graphdeco
# All rights reserved.
#
# This software is free for non-commercial, research and evaluation use 
# under the terms of the LICENSE.md file.
#
# For inquiries contact  george.drettakis@inria.fr
#

import torch
import math
import time
from diff_surfel_rasterization import GaussianRasterizationSettings, GaussianRasterizer
from scene.gaussian_model import GaussianModel
from utils.sh_utils import eval_sh
from utils.point_utils import depth_to_normal

# E-S6-R2 Task-O4c: gated screenspace_points buffer handling.
# Modes: 'off' (baseline, byte-identical), 'reuse' (V1: reuse zeros_like output,
# keep ``+ 0`` + retain_grad), 'reuse_no_add' (V2, conditional: reuse the buffer
# and drop ``+ 0``; changes the autograd structure -> requires its own M1).
_SCREENSPACE_MODE = 'off'
_SCREENSPACE_BUFFER = None          # {'key': (device, dtype, N), 'buf': tensor}
_SCREENSPACE_REALLOC_COUNT = 0


def configure_screenspace_buffer(mode='off', reset=False):
    global _SCREENSPACE_MODE, _SCREENSPACE_BUFFER, _SCREENSPACE_REALLOC_COUNT
    if isinstance(mode, bool):
        mode = 'reuse' if mode else 'off'
    _SCREENSPACE_MODE = str(mode)
    if reset:
        _SCREENSPACE_BUFFER = None
        _SCREENSPACE_REALLOC_COUNT = 0


def screenspace_buffer_stats():
    buf = _SCREENSPACE_BUFFER
    key = buf['key'] if buf is not None else None
    return {
        'mode': _SCREENSPACE_MODE,
        'reuse_enabled': _SCREENSPACE_MODE != 'off',
        'realloc_count': _SCREENSPACE_REALLOC_COUNT,
        'cached': buf is not None,
        'cached_n': None if key is None else int(key[2]),
        'cached_bytes': 0 if key is None else int(key[2]) * 3 * 4,
    }


def _reused_screenspace(pc):
    """V1: reuse the zeros_like output buffer; keep the ``+ 0`` and
    ``retain_grad`` graph structure identical to the baseline. The reused leaf
    buffer's ``.grad`` is cleared every iteration so it cannot accumulate."""
    buf = _get_or_realloc_buffer(pc)
    return buf + 0


def _reused_screenspace_no_add(pc):
    """V2 (conditional): reuse the buffer and drop the ``+ 0``. The tensor
    handed to the rasterizer becomes a leaf; its ``.grad`` is reset every
    iteration so the densification statistics do not accumulate. This changes
    the autograd structure and must pass its own M1 equivalence run."""
    buf = _get_or_realloc_buffer(pc)
    return buf


def _get_or_realloc_buffer(pc):
    global _SCREENSPACE_BUFFER, _SCREENSPACE_REALLOC_COUNT
    xyz = pc.get_xyz
    key = (xyz.device, xyz.dtype, int(xyz.shape[0]))
    buf = _SCREENSPACE_BUFFER
    if buf is None or buf['key'] != key:
        buf = {'key': key,
               'buf': torch.zeros_like(xyz, dtype=xyz.dtype, requires_grad=True,
                                       device="cuda")}
        _SCREENSPACE_BUFFER = buf
        _SCREENSPACE_REALLOC_COUNT += 1
    else:
        with torch.no_grad():
            buf['buf'].zero_()
    if buf['buf'].grad is not None:
        buf['buf'].grad = None
    return buf['buf']


def render(viewpoint_camera, pc : GaussianModel, pipe, bg_color : torch.Tensor, scaling_modifier = 1.0, override_color = None, timing_detail = None):
    """
    Render the scene. 
    
    Background tensor (bg_color) must be on GPU!

    E-S6-R2 Task-O3: when ``timing_detail`` is provided, CUDA events bracket the
    ``rasterizer()`` call so the caller can read pure GPU kernel time (no
    host-side sync included in the event interval itself).

    E-S6-R2 Task-O4 adds host-side prep/post reporting into ``timing_detail``:
    ``render_prep_wall_ms`` = entry -> raster event start, ``render_post_wall_ms``
    = raster event end -> return (host ``time.time()`` only, no extra sync).
    """
    _pd = timing_detail is not None and timing_detail.prep_call_detail
    # GS-B7: the B7-1 profiler asks for its monotonic host clock; the legacy
    # TimingDetail path keeps ``time.time`` exactly as before.
    _now = (time.monotonic
            if (timing_detail is not None
                and getattr(timing_detail, 'monotonic_clock', False))
            else time.time)
    _t_entry = _now() if timing_detail is not None else None
 
    # ① Create zero tensor. We will use it to make pytorch return gradients of the 2D (screen-space) means
    _t_pd = _now() if _pd else None
    if _SCREENSPACE_MODE == 'reuse':
        # E-S6-R2 Task-O4c V1: reuse buffer, keep ``+ 0`` / retain_grad as-is.
        screenspace_points = _reused_screenspace(pc)
    elif _SCREENSPACE_MODE == 'reuse_no_add':
        # E-S6-R2 Task-O4c V2 (conditional): reuse buffer, drop ``+ 0``.
        screenspace_points = _reused_screenspace_no_add(pc)
    else:
        screenspace_points = torch.zeros_like(pc.get_xyz, dtype=pc.get_xyz.dtype, requires_grad=True, device="cuda") + 0
    try:
        screenspace_points.retain_grad()
    except:
        pass
    if _pd:
        timing_detail.prep_zeros_alloc_ms = (_now() - _t_pd) * 1000.0

    # ② Set up rasterization configuration
    _t_pd = _now() if _pd else None
    tanfovx = math.tan(viewpoint_camera.FoVx * 0.5)
    tanfovy = math.tan(viewpoint_camera.FoVy * 0.5)

    raster_settings = GaussianRasterizationSettings(
        image_height=int(viewpoint_camera.image_height),
        image_width=int(viewpoint_camera.image_width),
        tanfovx=tanfovx,
        tanfovy=tanfovy,
        bg=bg_color,
        scale_modifier=scaling_modifier,
        viewmatrix=viewpoint_camera.world_view_transform,
        projmatrix=viewpoint_camera.full_proj_transform,
        sh_degree=pc.active_sh_degree,
        campos=viewpoint_camera.camera_center,
        prefiltered=False,
        debug=False,
        # pipe.debug
    )

    rasterizer = GaussianRasterizer(raster_settings=raster_settings)
    if _pd:
        timing_detail.prep_settings_ctor_ms = (_now() - _t_pd) * 1000.0

    # ③ basic attributes
    _t_pd = _now() if _pd else None
    means3D = pc.get_xyz
    means2D = screenspace_points
    opacity = pc.get_opacity
    if _pd:
        timing_detail.prep_attr_base_ms = (_now() - _t_pd) * 1000.0

    # ④ If precomputed 3d covariance is provided, use it. If not, then it will be computed from
    # scaling / rotation by the rasterizer.
    _t_pd = _now() if _pd else None
    scales = None
    rotations = None
    cov3D_precomp = None
    if pipe.compute_cov3D_python:
        # currently don't support normal consistency loss if use precomputed covariance
        splat2world = pc.get_covariance(scaling_modifier)
        W, H = viewpoint_camera.image_width, viewpoint_camera.image_height
        near, far = viewpoint_camera.znear, viewpoint_camera.zfar
        ndc2pix = torch.tensor([
            [W / 2, 0, 0, (W-1) / 2],
            [0, H / 2, 0, (H-1) / 2],
            [0, 0, far-near, near],
            [0, 0, 0, 1]]).float().cuda().T
        world2pix =  viewpoint_camera.full_proj_transform @ ndc2pix
        cov3D_precomp = (splat2world[:, [0,1,3]] @ world2pix[:,[0,1,3]]).permute(0,2,1).reshape(-1, 9) # column major
    else:
        scales = pc.get_scaling
        rotations = pc.get_rotation
    if _pd:
        timing_detail.prep_attr_geom_ms = (_now() - _t_pd) * 1000.0
    
    # ⑤ If precomputed colors are provided, use them. Otherwise, if it is desired to precompute colors
    # from SHs in Python, do it. If not, then SH -> RGB conversion will be done by rasterizer.
    _t_pd = _now() if _pd else None
    pipe.convert_SHs_python = False
    shs = None
    colors_precomp = None
    if override_color is None:
        if pipe.convert_SHs_python:
            shs_view = pc.get_features.transpose(1, 2).view(-1, 3, (pc.max_sh_degree+1)**2)
            dir_pp = (pc.get_xyz - viewpoint_camera.camera_center.repeat(pc.get_features.shape[0], 1))
            dir_pp_normalized = dir_pp/dir_pp.norm(dim=1, keepdim=True)
            sh2rgb = eval_sh(pc.active_sh_degree, shs_view, dir_pp_normalized)
            colors_precomp = torch.clamp_min(sh2rgb + 0.5, 0.0)
        else:
            shs = pc.get_features
    else:
        colors_precomp = override_color
    if _pd:
        timing_detail.prep_features_ms = (_now() - _t_pd) * 1000.0
    
    if timing_detail is not None:
        timing_detail.evt_raster_start.record()
        timing_detail.render_prep_wall_ms = (_now() - _t_entry) * 1000.0
        if _pd:
            # E-S6-R2 Task-O4b: unassigned gap by construction (five calls above
            # do not cover the whole prep segment; the remainder is reported as
            # its own term so it cannot be smeared into an adjacent call).
            timing_detail.prep_gap_ms = (
                timing_detail.render_prep_wall_ms
                - (timing_detail.prep_zeros_alloc_ms
                   + timing_detail.prep_settings_ctor_ms
                   + timing_detail.prep_attr_base_ms
                   + timing_detail.prep_attr_geom_ms
                   + timing_detail.prep_features_ms))
    rendered_image, radii, allmap = rasterizer(
        means3D = means3D,
        means2D = means2D,
        shs = shs,
        colors_precomp = colors_precomp,
        opacities = opacity,
        scales = scales,
        rotations = rotations,
        cov3D_precomp = cov3D_precomp
    )
    if timing_detail is not None:
        timing_detail.evt_raster_end.record()
        _t_raster_end = _now()
    
    # Those Gaussians that were frustum culled or had a radius of 0 were not visible.
    # They will be excluded from value updates used in the splitting criteria.
    rets =  {"render": rendered_image,
            "viewspace_points": means2D,
            "visibility_filter" : radii > 0,
            "radii": radii,
    }


    # additional regularizations
    render_alpha = allmap[1:2]

    # get normal map
    # transform normal from view space to world space
    render_normal = allmap[2:5]
    render_normal = (render_normal.permute(1,2,0) @ (viewpoint_camera.world_view_transform[:3,:3].T)).permute(2,0,1)
    
    # get median depth map
    render_depth_median = allmap[5:6]
    render_depth_median = torch.nan_to_num(render_depth_median, 0, 0)

    # get expected depth map
    render_depth_expected = allmap[0:1]
    render_depth_expected = (render_depth_expected / render_alpha)
    render_depth_expected = torch.nan_to_num(render_depth_expected, 0, 0)
    
    # get depth distortion map
    render_dist = allmap[6:7]

    # psedo surface attributes
    # surf depth is either median or expected by setting depth_ratio to 1 or 0
    # for bounded scene, use median depth, i.e., depth_ratio = 1; 
    # for unbounded scene, use expected depth, i.e., depth_ration = 0, to reduce disk anliasing.
    surf_depth = render_depth_expected * (1-pipe.depth_ratio) + (pipe.depth_ratio) * render_depth_median
    
    # assume the depth points form the 'surface' and generate psudo surface normal for regularizations.
    surf_normal = depth_to_normal(viewpoint_camera, surf_depth)
    surf_normal = surf_normal.permute(2,0,1)
    # remember to multiply with accum_alpha since render_normal is unnormalized.
    surf_normal = surf_normal * (render_alpha).detach()


    rets.update({
            'rend_alpha': render_alpha,
            'rend_normal': render_normal,
            'rend_dist': render_dist,
            'surf_depth': surf_depth,
            'surf_normal': surf_normal,
    })

    if timing_detail is not None:
        timing_detail.render_post_wall_ms = (_now() - _t_raster_end) * 1000.0

    return rets