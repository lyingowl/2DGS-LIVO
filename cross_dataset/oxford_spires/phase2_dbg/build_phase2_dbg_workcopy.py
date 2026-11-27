#!/usr/bin/env python3
"""Build the Phase 2 D+B+G isolated runnable working copy layered on SCHED-B2 / OXF-FULL-B1-R3.

Layers strictly on top of ``sched_b2/build_sched_b2_workcopy.py`` without touching
``cross_dataset/oxford_spires/sched_b2/``, frozen ``output/stage_sota/gs_a6/source/repo``,
or frozen ``output/cross_dataset/oxford_spires/integration/source/repo``.

Preserves all R3/SCHED-B2 guarantees (``source_bag_run_id`` isolation,
``oxford_guard.py``, ``b1_leak_watchdog.py``, ``oxf_gate_pose_continuity.py``,
``sched_slam_adapter``) and layers the exact CRED-D2 (Module D) and DENS-G2 (Module G)
hooks onto the workcopy's ``ros_bridge.py``, ``utils/causal_replay.py``,
``scene/__init__.py``, ``scene/gaussian_model.py``, and ``train_slam.py``.
"""
from __future__ import annotations

import argparse
import difflib
import importlib.util
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
B2_BUILDER = os.path.join(
    ROOT, "cross_dataset", "oxford_spires", "sched_b2", "build_sched_b2_workcopy.py"
)
SRC_REPO = os.path.join(
    ROOT, "output", "cross_dataset", "oxford_spires", "integration", "source", "repo"
)
WORKCOPY = os.path.join(HERE, "workcopy")
PATCH = os.path.join(HERE, "phase2_dbg_workcopy.patch")

BUNDLED_UTILS = (
    "utils/cred_dynamic.py",
    "utils/cred_slam_adapter.py",
    "utils/dens_adaptive.py",
    "utils/dens_slam_adapter.py",
)


def _load_b2_builder():
    spec = importlib.util.spec_from_file_location("sched_b2_build_workcopy", B2_BUILDER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _replace(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"replacement {label}: expected 1 occurrence, found {count}")
    return text.replace(old, new)


def _load_file(out: dict, rel: str) -> str:
    if rel in out:
        return out[rel]
    with open(os.path.join(SRC_REPO, rel), encoding="utf-8") as fh:
        return fh.read()


# ── 1. ros_bridge.py patches (mirroring root ros_bridge.py CRED-D2 hooks) ────
RB_INIT_OLD = """                 oxford_profile=None, oxford_split_index=None,
                 oxford_recorder=None):
        self._flow = flow"""
RB_INIT_NEW = """                 oxford_profile=None, oxford_split_index=None,
                 oxford_recorder=None, cred_adapter=None):
        self._flow = flow
        self._cred_adapter = cred_adapter"""

RB_SYNC_OLD = """        img_ts = img_msg.header.stamp.to_sec()
        odom_ts = odom_msg.header.stamp.to_sec()
        recv_ts = rospy.Time.now().to_sec()"""
RB_SYNC_NEW = """        img_ts = img_msg.header.stamp.to_sec()
        odom_ts = odom_msg.header.stamp.to_sec()
        _cred = getattr(self, '_cred_adapter', None)
        if _cred is not None and _cred.enabled and not _cred.accept_odom_stamp(int(odom_msg.header.stamp.to_nsec())):
            return
        recv_ts = rospy.Time.now().to_sec()"""

RB_DEPTH_SIG_OLD = """    def get_lidar_depth_with_metadata(self, query_ts, pose, K, H, W, max_dt=0.3,
                                      return_evidence=False, return_binding=False):"""
RB_DEPTH_SIG_NEW = """    def get_lidar_depth_with_metadata(self, query_ts, pose, K, H, W, max_dt=0.3,
                                      return_evidence=False, return_binding=False, return_cpu_points=False):"""

RB_DEPTH_EMPTY_OLD = """                if return_binding:
                    values.append(None)
                return tuple(values)"""
RB_DEPTH_EMPTY_NEW = """                if return_binding:
                    values.append(None)
                if return_cpu_points: values.append(None)
                return tuple(values)"""

RB_DEPTH_RET_OLD = """        def _as_return(depth):
            values = [depth, abs(best['ts'] - query_ts), best['ts']]
            if return_evidence:
                values.append(best_evidence)
            if return_binding:
                values.append(binding)
            return tuple(values)"""
RB_DEPTH_RET_NEW = """        def _as_return(depth, pts_cpu=None):
            values = [depth, abs(best['ts'] - query_ts), best['ts']]
            if return_evidence:
                values.append(best_evidence)
            if return_binding:
                values.append(binding)
            if return_cpu_points: values.append(pts_cpu)
            return tuple(values)"""

RB_DEPTH_END_OLD = """        binding['depth_cuda_pending'] = bool(depth is not None and depth.is_cuda)
        return _as_return(depth)"""
RB_DEPTH_END_NEW = """        binding['depth_cuda_pending'] = bool(depth is not None and depth.is_cuda)
        return _as_return(depth, points_np)"""


# ── 2. utils/causal_replay.py patches (causal CPU LiDAR cache for CRED-D2) ───
CR_IMP_OLD = """import json"""
CR_IMP_NEW = """from collections import deque
import json"""

CR_INIT_OLD = """        self._ready_lock = threading.Lock()
        self._load()"""
CR_INIT_NEW = """        self._ready_lock = threading.Lock()
        self._cred_pc_cache = deque(maxlen=64)
        self._cred_pc_lock = threading.Lock()
        self._load()"""

CR_REL_OLD = """        self.pointcloud_queue.put(data)
        self._max_arrived_source_ts = max(
            self._max_arrived_source_ts or data['ts'], data['ts'])"""
CR_REL_NEW = """        with self._cred_pc_lock:
            self._cred_pc_cache.append({'ts': float(data['ts']), 'xyz': data['xyz']})
        self.pointcloud_queue.put(data)
        self._max_arrived_source_ts = max(
            self._max_arrived_source_ts or data['ts'], data['ts'])"""

CR_GET_OLD = """    def stats(self):
        return dict(self._stats, span_sec=self.span_sec,"""
CR_GET_NEW = """    def get_cred_lidar_points(self, query_ts, max_dt=0.3):
        \"\"\"Return nearest causally-released train cloud xyz within max_dt for CRED-D2.\"\"\"
        with self._cred_pc_lock:
            if not self._cred_pc_cache:
                return None
            best = min(self._cred_pc_cache, key=lambda x: abs(x['ts'] - float(query_ts)))
        if abs(best['ts'] - float(query_ts)) > float(max_dt):
            return None
        return best['xyz']

    def stats(self):
        return dict(self._stats, span_sec=self.span_sec,"""


# ── 3. scene/__init__.py patches (mirroring root scene/__init__.py CRED-D2) ──
SC_INIT_OLD = """        a3_detections=None,
        a3_exclude_md5=(),
    ):
        self._flow = flow"""
SC_INIT_NEW = """        a3_detections=None,
        a3_exclude_md5=(),
        cred_adapter=None,
    ):
        self._flow = flow
        self._cred_adapter = cred_adapter"""

SC_LIDAR_OLD = """            # 绑定当前时刻最近的点云深度图，供训练时直接用
            if self._bridge is not None:"""
SC_LIDAR_NEW = """            # 绑定当前时刻最近的点云深度图，供训练时直接用
            _cred_pts_cpu, _cred_on = None, bool(self._cred_adapter is not None and self._cred_adapter.enabled)
            if self._bridge is not None:"""

SC_BIND1_OLD = """                        (lidar_depth, lidar_dt, cloud_ts, lidar_evidence,
                         lidar_binding) = self._bridge.get_lidar_depth_with_metadata(
                            query_ts=lidar_query_ts,
                            pose=kf['pose'],
                            K=K_np,
                            H=cam.image_height_input,
                            W=cam.image_width_input,
                            max_dt=self._lidar_depth_max_dt,
                            return_evidence=True,
                            return_binding=True,
                        )"""
SC_BIND1_NEW = """                        _ret = self._bridge.get_lidar_depth_with_metadata(
                            query_ts=lidar_query_ts, pose=kf['pose'], K=K_np,
                            H=cam.image_height_input, W=cam.image_width_input,
                            max_dt=self._lidar_depth_max_dt,
                            return_evidence=True, return_binding=True,
                            **({'return_cpu_points': True} if _cred_on else {}),
                        )
                        lidar_depth, lidar_dt, cloud_ts, lidar_evidence, lidar_binding = _ret[:5]
                        _cred_pts_cpu = _ret[5] if _cred_on else None"""

SC_BIND2_OLD = """                        lidar_depth, lidar_dt, cloud_ts, lidar_evidence = self._bridge.get_lidar_depth_with_metadata(
                            query_ts=lidar_query_ts,
                            pose=kf['pose'],          # w2c，与 get_lidar_depth_at 约定一致
                            K=K_np,
                            H=cam.image_height_input,
                            W=cam.image_width_input,
                            max_dt=self._lidar_depth_max_dt,
                            return_evidence=True,
                        )"""
SC_BIND2_NEW = """                        _ret = self._bridge.get_lidar_depth_with_metadata(
                            query_ts=lidar_query_ts, pose=kf['pose'], K=K_np,
                            H=cam.image_height_input, W=cam.image_width_input,
                            max_dt=self._lidar_depth_max_dt, return_evidence=True,
                            **({'return_cpu_points': True} if _cred_on else {}),
                        )
                        lidar_depth, lidar_dt, cloud_ts, lidar_evidence = _ret[:4]
                        _cred_pts_cpu = _ret[4] if _cred_on else None"""

SC_POST_OLD = """            if dynamic_order_cam is not None:
                self._notify_dynamic_order(dynamic_order_cam,
                                           split=dynamic_order_split,
                                           is_test_frame=is_test_frame,
                                           iteration=self._lf_iteration())

            if self._recorder is not None:"""
SC_POST_NEW = """            if dynamic_order_cam is not None:
                self._notify_dynamic_order(dynamic_order_cam,
                                           split=dynamic_order_split,
                                           is_test_frame=is_test_frame,
                                           iteration=self._lf_iteration())
            if _cred_on and not is_test_frame:
                try:
                    if (_cred_pts_cpu is None and self._bridge is not None
                            and hasattr(self._bridge, 'get_cred_lidar_points')):
                        _cred_pts_cpu = self._bridge.get_cred_lidar_points(
                            _lidar_query_ts(kf), max_dt=self._lidar_depth_max_dt)
                    _k_cred = np.array([[cam.fx, 0.0, cam.cx], [0.0, cam.fy, cam.cy], [0.0, 0.0, 1.0]], dtype=np.float64)
                    _c_ns = int(round(float(cam.header_ts) * 1e9)) if np.isfinite(cam.header_ts) else None
                    _cred_res = self._cred_adapter.process_keyframe(
                        int(getattr(cam, 'frame_uid', cam.uid)), kf['image'], kf['pose'], _k_cred,
                        lidar_points_world=_cred_pts_cpu, curr_ns=_c_ns)
                    self._cred_adapter.attach_to_camera(cam, _cred_res)
                except Exception as _cred_exc:
                    rospy.logwarn_throttle(5.0, '[CameraProvider] CRED-D2 failed open: %s', _cred_exc)

            if self._recorder is not None:"""


# ── 4. scene/gaussian_model.py patches (mirroring root DENS-G2 hooks) ────────
GM_INIT_OLD = """        self._xyz_epoch = 0
        self.setup_functions()"""
GM_INIT_NEW = """        self._xyz_epoch = 0
        # [DENS-G2, experimental] default-OFF Module G adapter & aligned buffers
        self._dens_g2_adapter = None
        self._surfel_ids = None
        self._visible_views = None
        self._surfel_kappa = None
        self.setup_functions()"""

GM_HELPERS_OLD = """    def _rotation_to_normals(self, rotation):
        # 2DGS convention: the surfel normal is the 3rd column of the rotation matrix.
        return build_rotation(rotation)[:, :, 2]

    @_map_writer
    def create_from_pcd("""

GM_HELPERS_NEW = """    def _rotation_to_normals(self, rotation):
        # 2DGS convention: the surfel normal is the 3rd column of the rotation matrix.
        return build_rotation(rotation)[:, :, 2]

    def _dens_g2_active(self):
        return (self._dens_g2_adapter is not None
                and bool(getattr(self._dens_g2_adapter, 'enabled', False)))

    def set_dens_g2_adapter(self, adapter):
        \"\"\"Attach or detach a DENS-G2 DensificationSlamAdapter (None or mode='off' -> passthrough).\"\"\"
        self._dens_g2_adapter = adapter
        if not self._dens_g2_active():
            self._surfel_ids = None
            self._visible_views = None
            self._surfel_kappa = None
            return
        n = int(self._xyz.shape[0]) if isinstance(self._xyz, torch.Tensor) and self._xyz.ndim >= 1 else 0
        self._sync_dens_g2_buffers(n)

    def _sync_dens_g2_buffers(self, n, kappa=None):
        if not self._dens_g2_active():
            self._surfel_ids = None
            self._visible_views = None
            self._surfel_kappa = None
            return
        dev = self._xyz.device if isinstance(self._xyz, torch.Tensor) else torch.device('cpu')
        ids_np = self._dens_g2_adapter.id_tracker.reset(int(n))
        self._surfel_ids = torch.as_tensor(ids_np, dtype=torch.int64, device=dev)
        self._visible_views = torch.zeros((int(n),), dtype=torch.int32, device=dev)
        if kappa is not None:
            self._surfel_kappa = torch.as_tensor(kappa, dtype=torch.float32, device=dev).reshape(int(n))
        elif int(n) > 0 and getattr(self._dens_g2_adapter.cfg, 'mode', 'off') in ('curv_init', 'full'):
            out = self._dens_g2_adapter.adapt_extend_init_scales(self._xyz)
            kg = out.get('kappa_geom')
            self._surfel_kappa = (
                torch.as_tensor(kg, dtype=torch.float32, device=dev).reshape(int(n))
                if kg is not None else torch.zeros((int(n),), dtype=torch.float32, device=dev)
            )
        else:
            self._surfel_kappa = torch.zeros((int(n),), dtype=torch.float32, device=dev)

    def _dens_g2_init_scales(self, points_np, default_log_scales):
        if not self._dens_g2_active():
            return default_log_scales, None
        n = int(default_log_scales.shape[0])
        if n == 0:
            return default_log_scales, torch.zeros((0,), dtype=torch.float32, device=default_log_scales.device)
        knn_scales = torch.exp(default_log_scales[:, 0].detach()).cpu().numpy()
        out = self._dens_g2_adapter.adapt_extend_init_scales(points_np, knn_scales=knn_scales)
        kg = out.get('kappa_geom')
        kappa_t = (
            torch.as_tensor(kg, dtype=torch.float32, device=default_log_scales.device).reshape(n)
            if kg is not None else torch.zeros((n,), dtype=torch.float32, device=default_log_scales.device)
        )
        if not out.get('passthrough', True) and out.get('log_scales_2d') is not None:
            log_s = torch.as_tensor(
                out['log_scales_2d'], dtype=default_log_scales.dtype, device=default_log_scales.device
            )
            return log_s, kappa_t
        return default_log_scales, kappa_t

    def _dens_g2_on_append(self, n_new, inherited_kappa=None, device=None):
        if not self._dens_g2_active():
            return
        dev = self._xyz.device if device is None else device
        n_new = int(n_new)
        if self._surfel_ids is None:
            self._sync_dens_g2_buffers(int(self.get_xyz.shape[0]))
            return
        if n_new <= 0:
            return
        new_ids = torch.as_tensor(self._dens_g2_adapter.id_tracker.on_extend(n_new), dtype=torch.int64, device=dev)
        new_vis = torch.zeros((n_new,), dtype=torch.int32, device=dev)
        if inherited_kappa is None:
            new_kap = torch.zeros((n_new,), dtype=torch.float32, device=dev)
        else:
            new_kap = torch.as_tensor(inherited_kappa, dtype=torch.float32, device=dev).reshape(n_new)
        self._surfel_ids = torch.cat((self._surfel_ids, new_ids), dim=0)
        self._visible_views = torch.cat((self._visible_views, new_vis), dim=0)
        self._surfel_kappa = torch.cat((self._surfel_kappa, new_kap), dim=0)

    def _dens_g2_on_prune(self, mask):
        if not self._dens_g2_active() or self._surfel_ids is None:
            return
        valid = ~mask
        self._surfel_ids = self._surfel_ids[valid]
        self._visible_views = self._visible_views[valid]
        self._surfel_kappa = self._surfel_kappa[valid]
        tracked = self._dens_g2_adapter.id_tracker.current_ids()
        if tracked.shape[0] == int(mask.shape[0]):
            self._dens_g2_adapter.id_tracker.on_prune(mask)
        else:
            self._dens_g2_adapter.id_tracker.reset(int(self._surfel_ids.shape[0]))

    def _sample_surfel_credibility(self, static_cred, current_camera):
        \"\"\"Resolve per-surfel (N,) credibility from direct 1D input or 2D camera q_hat.\"\"\"
        q_map = None
        if static_cred is not None:
            raw = static_cred
            if isinstance(raw, dict):
                raw = raw.get('q_hat', raw.get('static_cred'))
            elif hasattr(raw, 'q_hat') and getattr(raw, 'q_hat') is not None:
                raw = getattr(raw, 'q_hat')
            if isinstance(raw, (np.ndarray, torch.Tensor)) and raw.ndim == 2:
                q_map = raw
            else:
                return static_cred
        if q_map is None and current_camera is not None:
            q_map = getattr(current_camera, 'cred_q_hat', getattr(current_camera, 'q_hat', None))
        if q_map is None or current_camera is None:
            return static_cred
        xyz = self.get_xyz.detach()
        n = int(xyz.shape[0])
        if n == 0:
            return np.zeros((0,), dtype=np.float32)
        dev = xyz.device
        q_t = torch.as_tensor(q_map, dtype=torch.float32, device=dev)
        h, w = int(q_t.shape[0]), int(q_t.shape[1])
        w2v = current_camera.world_view_transform.to(device=dev, dtype=xyz.dtype)
        pts_cam = xyz @ w2v[:3, :3] + w2v[3, :3]
        z = pts_cam[:, 2]
        intr = getattr(current_camera, 'intrinsics', None)
        if intr is not None:
            fx, fy, cx, cy = float(intr['fx']), float(intr['fy']), float(intr['cx']), float(intr['cy'])
        elif hasattr(current_camera, 'fx'):
            fx, fy = float(current_camera.fx), float(current_camera.fy)
            cx, cy = float(current_camera.cx), float(current_camera.cy)
        else:
            fx = 0.5 * w / max(float(np.tan(0.5 * float(current_camera.FoVx))), 1e-6)
            fy = 0.5 * h / max(float(np.tan(0.5 * float(current_camera.FoVy))), 1e-6)
            cx, cy = 0.5 * w, 0.5 * h
        valid_z = z > 1e-3
        u = torch.floor(fx * (pts_cam[:, 0] / torch.clamp_min(z, 1e-3)) + cx).to(torch.int64)
        v = torch.floor(fy * (pts_cam[:, 1] / torch.clamp_min(z, 1e-3)) + cy).to(torch.int64)
        in_img = valid_z & (u >= 0) & (u < w) & (v >= 0) & (v < h)
        cred = torch.ones((n,), dtype=torch.float32, device=dev)
        if bool(in_img.any()):
            cred[in_img] = q_t[v[in_img], u[in_img]]
        return cred

    def _apply_merge_normal_filter(self, candidate_idx, inverse, counts, n_groups,
                                   keep_group, reject_normal, scaling, rotation,
                                   normal_consistency_threshold):
        if normal_consistency_threshold > 0:
            order = torch.argsort(inverse)
            sorted_positions = order
            group_sizes = counts.to(torch.int64)
            group_offsets = torch.zeros(n_groups + 1, dtype=torch.int64, device=inverse.device)
            group_offsets[1:] = torch.cumsum(group_sizes, dim=0)
            for g in torch.nonzero(keep_group, as_tuple=False).squeeze(-1).tolist():
                start, end = int(group_offsets[g].item()), int(group_offsets[g + 1].item())
                member_positions = sorted_positions[start:end]
                group_global_idx = candidate_idx[member_positions]
                normals_group = self._rotation_to_normals(rotation[group_global_idx])
                if not self._merge_group_normal_consistent(normals_group, normal_consistency_threshold):
                    keep_group[g] = False
                    reject_normal[g] = True
        if (self._dens_g2_active()
                and getattr(self._dens_g2_adapter.cfg, 'mode', 'off') in ('gated_densify', 'full')
                and bool(keep_group.any())):
            local_keep = keep_group[inverse]
            if bool(local_keep.any()):
                cand_keep = candidate_idx[local_keep]
                gids_keep = inverse[local_keep]
                kappa_keep = (
                    self._surfel_kappa[cand_keep]
                    if self._surfel_kappa is not None
                    else torch.zeros((cand_keep.shape[0],), dtype=torch.float32, device=cand_keep.device)
                )
                out = self._dens_g2_adapter.adapt_merge_candidates(
                    scaling[cand_keep], kappa_keep, rotation[cand_keep], gids_keep
                )
                if not out.get('passthrough', True):
                    acc = torch.zeros(n_groups, dtype=torch.bool, device=keep_group.device)
                    if out['accepted_groups']:
                        acc_idx = torch.as_tensor(out['accepted_groups'], dtype=torch.int64, device=keep_group.device)
                        acc[acc_idx] = True
                    rejected_g2 = keep_group & (~acc)
                    keep_group = keep_group & acc
                    reject_normal = reject_normal | rejected_g2
        return keep_group, reject_normal

    @_map_writer
    def create_from_pcd("""

GM_CREATE_SCALE_OLD = """        scales = torch.log(torch.sqrt(dist2) * scale_multiplier)[...,None].repeat(1, 2)
        scales = self._a2_apply_birth_clamp(scales.detach(), 'bootstrap')"""
GM_CREATE_SCALE_NEW = """        scales = torch.log(torch.sqrt(dist2) * scale_multiplier)[...,None].repeat(1, 2)
        scales, _g2_kappa = self._dens_g2_init_scales(pcd.points, scales)
        scales = self._a2_apply_birth_clamp(scales.detach(), 'bootstrap')"""

GM_CREATE_END_OLD = """        self._opacity = nn.Parameter(opacities.requires_grad_(True))
        self.max_radii2D = torch.zeros((self.get_xyz.shape[0]), device="cuda")
        self.map_epoch += 1   # E-S6-R2 O2b: structural change"""
GM_CREATE_END_NEW = """        self._opacity = nn.Parameter(opacities.requires_grad_(True))
        self.max_radii2D = torch.zeros((self.get_xyz.shape[0]), device="cuda")
        if self._dens_g2_active():
            self._sync_dens_g2_buffers(self.get_xyz.shape[0], kappa=_g2_kappa)
        self.map_epoch += 1   # E-S6-R2 O2b: structural change"""

GM_EXTEND_TOP_OLD = """    @_map_writer
    def extend_xyz(self, pcd : BasicPointCloud, spatial_lr_scale : float, training_args):
        new_xyz = torch.tensor(np.asarray(pcd.points)).float().cuda()
        if new_xyz.shape[0] == 0:
            return

        new_color = RGB2SH(torch.tensor(np.asarray(pcd.colors)).float().cuda())"""
GM_EXTEND_TOP_NEW = """    @_map_writer
    def extend_xyz(self, pcd : BasicPointCloud, spatial_lr_scale : float, training_args):
        pts_np = np.asarray(pcd.points)
        colors_np = np.asarray(pcd.colors)
        pcd_normals = getattr(pcd, "normals", None)
        if pts_np.shape[0] == 0:
            return
        if self._dens_g2_active():
            cap = int(getattr(self._dens_g2_adapter.cfg, 'max_gaussians', 0))
            if cap > 0:
                headroom = max(0, cap - int(self.get_xyz.shape[0]))
                if headroom == 0:
                    return
                if pts_np.shape[0] > headroom:
                    pts_np = pts_np[:headroom]
                    colors_np = colors_np[:headroom]
                    if pcd_normals is not None:
                        pcd_normals = np.asarray(pcd_normals)[:headroom]

        new_xyz = torch.tensor(pts_np).float().cuda()
        new_color = RGB2SH(torch.tensor(colors_np).float().cuda())"""

GM_EXTEND_SCALE_OLD = """        else:
            dist2 = torch.clamp_min(distCUDA2(torch.from_numpy(np.asarray(pcd.points)).float().cuda()), 0.0000001)
            new_scales = torch.log(torch.sqrt(dist2))[..., None].repeat(1, 2)

        new_scales = self._a2_apply_birth_clamp(new_scales.detach(), 'extend')
        if self._a3_birth_max_scale is not None:
            new_scales = self._a3_apply_birth_clamp(new_scales, 'extend')

        pcd_normals = getattr(pcd, "normals", None)"""
GM_EXTEND_SCALE_NEW = """        else:
            dist2 = torch.clamp_min(distCUDA2(torch.from_numpy(pts_np).float().cuda()), 0.0000001)
            new_scales = torch.log(torch.sqrt(dist2))[..., None].repeat(1, 2)
        new_scales, _g2_kappa = self._dens_g2_init_scales(pts_np, new_scales)

        new_scales = self._a2_apply_birth_clamp(new_scales.detach(), 'extend')
        if self._a3_birth_max_scale is not None:
            new_scales = self._a3_apply_birth_clamp(new_scales, 'extend')"""

GM_EXTEND_END_OLD = """            if self.prune_radii is not None:
                self.prune_radii = torch.cat(
                    (self.prune_radii, torch.zeros(n_new, device="cuda")), dim=0)
        else:
            # No optimizer yet (shouldn't happen in the normal SLAM flow where
            # bootstrap always calls training_setup first): fall back to a plain
            # concat and leave optimizer creation to the caller, mirroring the
            # old behaviour for this defensive branch.
            self._xyz = nn.Parameter(torch.cat((self._xyz, new_xyz), dim=0).requires_grad_(True))
            self._features_dc = nn.Parameter(torch.cat((self._features_dc, new_features_dc), dim=0).requires_grad_(True))
            self._features_rest = nn.Parameter(torch.cat((self._features_rest, new_features_rest), dim=0).requires_grad_(True))
            self._scaling = nn.Parameter(torch.cat((self._scaling, new_scales), dim=0).requires_grad_(True))
            self._rotation = nn.Parameter(torch.cat((self._rotation, new_rots), dim=0).requires_grad_(True))
            self._opacity = nn.Parameter(torch.cat((self._opacity, new_opacities), dim=0).requires_grad_(True))
            self.max_radii2D = torch.zeros((self.get_xyz.shape[0]), device="cuda")"""
GM_EXTEND_END_NEW = """            if self.prune_radii is not None:
                self.prune_radii = torch.cat(
                    (self.prune_radii, torch.zeros(n_new, device="cuda")), dim=0)
            self._dens_g2_on_append(n_new, inherited_kappa=_g2_kappa, device=new_xyz.device)
        else:
            # No optimizer yet (shouldn't happen in the normal SLAM flow where
            # bootstrap always calls training_setup first): fall back to a plain
            # concat and leave optimizer creation to the caller, mirroring the
            # old behaviour for this defensive branch.
            self._xyz = nn.Parameter(torch.cat((self._xyz, new_xyz), dim=0).requires_grad_(True))
            self._features_dc = nn.Parameter(torch.cat((self._features_dc, new_features_dc), dim=0).requires_grad_(True))
            self._features_rest = nn.Parameter(torch.cat((self._features_rest, new_features_rest), dim=0).requires_grad_(True))
            self._scaling = nn.Parameter(torch.cat((self._scaling, new_scales), dim=0).requires_grad_(True))
            self._rotation = nn.Parameter(torch.cat((self._rotation, new_rots), dim=0).requires_grad_(True))
            self._opacity = nn.Parameter(torch.cat((self._opacity, new_opacities), dim=0).requires_grad_(True))
            self.max_radii2D = torch.zeros((self.get_xyz.shape[0]), device="cuda")
            self._dens_g2_on_append(n_new, inherited_kappa=_g2_kappa, device=new_xyz.device)"""

GM_SETUP_OLD = """        self.xyz_gradient_accum = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        self.denom = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        # [T-M2] gates live on OptimizationParams"""
GM_SETUP_NEW = """        self.xyz_gradient_accum = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        self.denom = torch.zeros((self.get_xyz.shape[0], 1), device="cuda")
        if self._dens_g2_active() and (
            self._surfel_ids is None or self._surfel_ids.shape[0] != self.get_xyz.shape[0]
        ):
            self._sync_dens_g2_buffers(self.get_xyz.shape[0])
        # [T-M2] gates live on OptimizationParams"""

GM_PRUNE_OLD = """        if self.prune_radii is not None:
            self.prune_radii = self.prune_radii[valid_points_mask]
        self.map_epoch += 1   # E-S6-R2 O2b: structural change"""
GM_PRUNE_NEW = """        if self.prune_radii is not None:
            self.prune_radii = self.prune_radii[valid_points_mask]
        self._dens_g2_on_prune(mask)
        self.map_epoch += 1   # E-S6-R2 O2b: structural change"""

GM_POSTFIX_SIG_OLD = """    def densification_postfix(self, new_xyz, new_features_dc, new_features_rest, new_opacities,
                              new_scaling, new_rotation, inherited_merge_stats=None,
                              reset_merge_stats=False):"""
GM_POSTFIX_SIG_NEW = """    def densification_postfix(self, new_xyz, new_features_dc, new_features_rest, new_opacities,
                              new_scaling, new_rotation, inherited_merge_stats=None,
                              reset_merge_stats=False, dens_g2_kappa=None):"""

GM_POSTFIX_END_OLD = """        if self.prune_radii is not None:
            self.prune_radii = torch.cat(
                (self.prune_radii, torch.zeros(n_new, device="cuda")), dim=0)

    def _inherit_merge_stats("""
GM_POSTFIX_END_NEW = """        if self.prune_radii is not None:
            self.prune_radii = torch.cat(
                (self.prune_radii, torch.zeros(n_new, device="cuda")), dim=0)
        self._dens_g2_on_append(n_new, inherited_kappa=dens_g2_kappa, device=new_xyz.device)

    def _inherit_merge_stats("""

GM_SPLIT_OLD = """    @_map_writer
    def densify_and_split(self, grads, grad_threshold, scene_extent, N=2):
        n_init_points = self.get_xyz.shape[0]
        # Extract points that satisfy the gradient condition
        padded_grad = torch.zeros((n_init_points), device="cuda")
        padded_grad[:grads.shape[0]] = grads.squeeze()
        selected_pts_mask = torch.where(padded_grad >= grad_threshold, True, False)
        selected_pts_mask = torch.logical_and(selected_pts_mask,
                                              torch.max(self.get_scaling, dim=1).values > self.percent_dense*scene_extent)"""
GM_SPLIT_NEW = """    @_map_writer
    def densify_and_split(self, grads, grad_threshold, scene_extent, N=2, selected_mask=None):
        n_init_points = self.get_xyz.shape[0]
        if selected_mask is not None:
            selected_pts_mask = selected_mask.to(device=self._xyz.device, dtype=torch.bool)
        else:
            # Extract points that satisfy the gradient condition
            padded_grad = torch.zeros((n_init_points), device="cuda")
            padded_grad[:grads.shape[0]] = grads.squeeze()
            selected_pts_mask = torch.where(padded_grad >= grad_threshold, True, False)
            selected_pts_mask = torch.logical_and(selected_pts_mask,
                                                  torch.max(self.get_scaling, dim=1).values > self.percent_dense*scene_extent)"""

GM_SPLIT_POST_OLD = """        new_opacity = self._opacity[selected_pts_mask].repeat(N,1)

        self.densification_postfix(new_xyz, new_features_dc, new_features_rest, new_opacity, new_scaling, new_rotation,
                                   inherited_merge_stats=self._inherit_merge_stats(selected_pts_mask, N))"""
GM_SPLIT_POST_NEW = """        new_opacity = self._opacity[selected_pts_mask].repeat(N,1)
        inh_kappa = (self._surfel_kappa[selected_pts_mask].repeat(N)
                     if self._surfel_kappa is not None else None)

        self.densification_postfix(new_xyz, new_features_dc, new_features_rest, new_opacity, new_scaling, new_rotation,
                                   inherited_merge_stats=self._inherit_merge_stats(selected_pts_mask, N),
                                   dens_g2_kappa=inh_kappa)"""

GM_CLONE_OLD = """    @_map_writer
    def densify_and_clone(self, grads, grad_threshold, scene_extent):
        # Extract points that satisfy the gradient condition
        selected_pts_mask = torch.where(torch.norm(grads, dim=-1) >= grad_threshold, True, False)
        selected_pts_mask = torch.logical_and(selected_pts_mask,
                                              torch.max(self.get_scaling, dim=1).values <= self.percent_dense*scene_extent)"""
GM_CLONE_NEW = """    @_map_writer
    def densify_and_clone(self, grads, grad_threshold, scene_extent, selected_mask=None):
        if selected_mask is not None:
            selected_pts_mask = selected_mask.to(device=self._xyz.device, dtype=torch.bool)
        else:
            # Extract points that satisfy the gradient condition
            selected_pts_mask = torch.where(torch.norm(grads, dim=-1) >= grad_threshold, True, False)
            selected_pts_mask = torch.logical_and(selected_pts_mask,
                                                  torch.max(self.get_scaling, dim=1).values <= self.percent_dense*scene_extent)"""

GM_CLONE_POST_OLD = """        new_rotation = self._rotation[selected_pts_mask]

        self.densification_postfix(new_xyz, new_features_dc, new_features_rest, new_opacities, new_scaling, new_rotation,
                                   inherited_merge_stats=self._inherit_merge_stats(selected_pts_mask))"""
GM_CLONE_POST_NEW = """        new_rotation = self._rotation[selected_pts_mask]
        inh_kappa = self._surfel_kappa[selected_pts_mask] if self._surfel_kappa is not None else None

        self.densification_postfix(new_xyz, new_features_dc, new_features_rest, new_opacities, new_scaling, new_rotation,
                                   inherited_merge_stats=self._inherit_merge_stats(selected_pts_mask),
                                   dens_g2_kappa=inh_kappa)"""

GM_DP_SIG_OLD = """    @_map_writer
    def densify_and_prune(self, max_grad, min_opacity, extent, max_screen_size):"""
GM_DP_SIG_NEW = """    @_map_writer
    def densify_and_prune(self, max_grad, min_opacity, extent, max_screen_size,
                          static_cred=None, visible_views=None, current_camera=None):"""

GM_DP_BODY_OLD = """        n_clone = self.densify_and_clone(grads, max_grad, extent)
        n_split_parents, n_split = self.densify_and_split(grads, max_grad, extent)"""
GM_DP_BODY_NEW = """        if (self._dens_g2_active()
                and getattr(self._dens_g2_adapter.cfg, 'mode', 'off') in ('gated_densify', 'full')):
            cred_in = self._sample_surfel_credibility(static_cred, current_camera)
            vis_in = self._visible_views if visible_views is None else visible_views
            g2_res = self._dens_g2_adapter.adapt_densify_masks(
                grads, self.get_scaling, kappa_geom=self._surfel_kappa,
                static_cred=cred_in, visible_views=vis_in, scene_extent=extent,
                percent_dense=self.percent_dense, grad_threshold=max_grad,
                current_n=n_before, surfel_ids=self._surfel_ids,
            )
            clone_mask_t = torch.as_tensor(g2_res['clone_mask'], dtype=torch.bool, device=self._xyz.device)
            split_mask_pre = torch.as_tensor(g2_res['split_mask'], dtype=torch.bool, device=self._xyz.device)
            n_clone = self.densify_and_clone(grads, max_grad, extent, selected_mask=clone_mask_t)
            split_mask_t = torch.cat(
                (split_mask_pre, torch.zeros(n_clone, dtype=torch.bool, device=self._xyz.device)), dim=0
            )
            n_split_parents, n_split = self.densify_and_split(grads, max_grad, extent, selected_mask=split_mask_t)
        else:
            n_clone = self.densify_and_clone(grads, max_grad, extent)
            n_split_parents, n_split = self.densify_and_split(grads, max_grad, extent)"""

GM_STATS_OLD = """        if self.merge_grad_accum is not None:
            self.merge_grad_accum[update_filter] += grad_norm
            self.merge_grad_denom[update_filter] += 1"""
GM_STATS_NEW = """        if self.merge_grad_accum is not None:
            self.merge_grad_accum[update_filter] += grad_norm
            self.merge_grad_denom[update_filter] += 1
        if self._visible_views is not None:
            self._visible_views[update_filter] += 1"""

GM_APPEND_OLD = """    @_map_writer
    def append_merged_points(self, xyz, scaling, rotation, opacity, features_dc, features_rest, reset_momentum=False):"""
GM_APPEND_NEW = """    @_map_writer
    def append_merged_points(self, xyz, scaling, rotation, opacity, features_dc, features_rest,
                             reset_momentum=False, dens_g2_kappa=None):"""

GM_APPEND_POST_OLD = """        self.densification_postfix(xyz, features_dc, features_rest, opacity_param, scaling_param, rotation,
                                   reset_merge_stats=True)"""
GM_APPEND_POST_NEW = """        self.densification_postfix(xyz, features_dc, features_rest, opacity_param, scaling_param, rotation,
                                   reset_merge_stats=True, dens_g2_kappa=dens_g2_kappa)"""

GM_MERGE_NORM_OLD = """        reject_normal = torch.zeros_like(keep_group)
        if normal_consistency_threshold > 0:
            # Exact pairwise-min semantics, but limit the per-group loop to
            # groups that already survived the cheap filters, and avoid a
            # torch.nonzero() call per group by presorting once.
            order = torch.argsort(inverse)
            sorted_groups = inverse[order]
            sorted_positions = order
            group_sizes = counts.to(torch.int64)
            group_offsets = torch.zeros(n_groups + 1, dtype=torch.int64, device=device)
            group_offsets[1:] = torch.cumsum(group_sizes, dim=0)
            for g in torch.nonzero(keep_group, as_tuple=False).squeeze(-1).tolist():
                start, end = int(group_offsets[g].item()), int(group_offsets[g + 1].item())
                member_positions = sorted_positions[start:end]
                group_global_idx = candidate_idx[member_positions]
                normals_group = self._rotation_to_normals(rotation[group_global_idx])
                if not self._merge_group_normal_consistent(normals_group, normal_consistency_threshold):
                    keep_group[g] = False
                    reject_normal[g] = True"""
GM_MERGE_NORM_NEW = """        reject_normal = torch.zeros_like(keep_group)
        keep_group, reject_normal = self._apply_merge_normal_filter(
            candidate_idx, inverse, counts, n_groups, keep_group, reject_normal,
            scaling, rotation, normal_consistency_threshold)"""

GM_MERGE_APP_OLD = """        self.append_merged_points(new_xyz, new_scaling, new_rotation, new_opacity, new_fdc, new_frest,
                                   reset_momentum=reset_momentum)"""
GM_MERGE_APP_NEW = """        merged_kappa = None
        if self._surfel_kappa is not None:
            merged_kappa = group_reduce(self._surfel_kappa[candidate_idx].unsqueeze(-1), 'amax',
                                        include_self=True, fill=float('-inf')).squeeze(-1)[keep_idx]
        self.append_merged_points(new_xyz, new_scaling, new_rotation, new_opacity, new_fdc, new_frest,
                                   reset_momentum=reset_momentum, dens_g2_kappa=merged_kappa)"""


# ── 5. train_slam.py patches (mirroring root train_slam.py CRED-D2 + DENS-G2) ─
TS_MERGE_SIG_OLD = """def _run_scheduled_gaussian_merge(gaussians, slam_args, visibility_filter,
                                  iteration, log_path, densification_interval):
    \"\"\"One densification tick; normal scheduled calls commit a stats boundary.

    Scheduling state belongs to GaussianModel so capture/restore preserves the
    remainder. Exceptions propagate: continuing after a failed structural
    mutation would make the next cycle and checkpoint uninterpretable.
    \"\"\"
    gaussians.merge_densify_since_call += 1"""
TS_MERGE_SIG_NEW = """def _run_scheduled_gaussian_merge(gaussians, slam_args, visibility_filter,
                                  iteration, log_path, densification_interval,
                                  dens_adapter=None):
    \"\"\"One densification tick; normal scheduled calls commit a stats boundary.

    Scheduling state belongs to GaussianModel so capture/restore preserves the
    remainder. Exceptions propagate: continuing after a failed structural
    mutation would make the next cycle and checkpoint uninterpretable.
    \"\"\"
    if dens_adapter is not None and hasattr(gaussians, 'set_dens_g2_adapter'):
        if getattr(gaussians, '_dens_g2_adapter', None) is not dens_adapter:
            gaussians.set_dens_g2_adapter(dens_adapter)
    gaussians.merge_densify_since_call += 1"""

TS_HELPERS_OLD = """def _write_loss_plot(rows, path: str):"""
TS_HELPERS_NEW = """def _build_cred_d2_adapter(slam_args):
    \"\"\"Instantiate CRED-D2 pure-CPU adapter; returns None when --cred_d2_mode off.\"\"\"
    mode = str(getattr(slam_args, 'cred_d2_mode', 'off') or 'off')
    if mode == 'off':
        return None
    from utils.cred_slam_adapter import build_credibility_adapter
    return build_credibility_adapter(slam_args)


def _build_dens_g2_adapter(slam_args):
    \"\"\"Instantiate DENS-G2 adaptive densification adapter; None when --dens_g2_mode off.\"\"\"
    mode = str(getattr(slam_args, 'dens_g2_mode', 'off') or 'off')
    if mode == 'off':
        return None
    from utils.dens_adaptive import DensificationConfig
    from utils.dens_slam_adapter import DensSlamConfig, DensificationSlamAdapter
    dcfg = DensificationConfig(
        e_tol_m=float(getattr(slam_args, 'dens_g2_e_tol_m', 0.02)),
        tau_static_densify=float(getattr(slam_args, 'dens_g2_tau_static_densify', 0.65)),
        quarantine_confirm_hits=int(getattr(slam_args, 'dens_g2_quarantine_hits', 2)),
    )
    scfg = DensSlamConfig(
        mode=mode,
        credibility_source=str(getattr(slam_args, 'dens_g2_credibility_source', 'auto') or 'auto'),
        max_gaussians=int(getattr(slam_args, 'dens_g2_max_gaussians', 0) or 0),
        dens_cfg=dcfg,
    )
    return DensificationSlamAdapter(scfg)


def _compute_weighted_rgb_loss(image, gt_image, residual_map, static_pixel_mask,
                               loss_exclusion, slam_args, iteration, opt,
                               l1_loss_fn, ssim_fn, cred_adapter=None, viewpoint_cam=None):
    \"\"\"Extracted RGB loss block supporting legacy/A2/A3 masks and CRED-D2 soft q_hat weights.\"\"\"
    robust_mask_ratio = torch.tensor(1.0, device=image.device)
    rgb_loss_prod = None
    cred_w = None
    if (cred_adapter is not None and cred_adapter.enabled
            and bool(getattr(slam_args, 'cred_d2_loss_weight', False))):
        q_hat = getattr(viewpoint_cam, 'cred_q_hat', None)
        if q_hat is None and viewpoint_cam is not None:
            uid = int(getattr(viewpoint_cam, 'frame_uid', getattr(viewpoint_cam, 'uid', -1)))
            q_hat = cred_adapter.get_q_hat(uid)
        w_np = cred_adapter.compute_soft_l1_weight_map(q_hat)
        if w_np is not None and w_np.shape == tuple(residual_map.shape):
            cred_w = torch.from_numpy(w_np).to(device=image.device, dtype=image.dtype).unsqueeze(0)
    if (bool(getattr(slam_args, 'robust_rgb_loss', False)) and
            iteration >= int(getattr(slam_args, 'robust_rgb_loss_from_iter', 0))):
        robust_mode = str(getattr(slam_args, 'robust_rgb_loss_mode', 'quantile')).lower()
        if robust_mode == 'robustnerf':
            robust_w = _build_robustnerf_weight(
                residual_map,
                float(getattr(slam_args, 'robustnerf_inlier_quantile', 0.5)),
                int(getattr(slam_args, 'robustnerf_box_size', 3)),
                int(getattr(slam_args, 'robustnerf_neighborhood', 16)),
                float(getattr(slam_args, 'robustnerf_neighborhood_tr', 0.5)),
            )
            robust_mask = (robust_w.bool() & static_pixel_mask).float().unsqueeze(0)
        else:
            robust_quantile = min(max(float(getattr(slam_args, 'robust_loss_quantile', 0.8)), 0.01), 1.0)
            threshold = torch.quantile(residual_map.detach().flatten(), robust_quantile)
            robust_mask = ((residual_map <= threshold) & static_pixel_mask).float().unsqueeze(0)
        if cred_w is not None:
            robust_mask = robust_mask * cred_w
        robust_mask_ratio = robust_mask.mean()
        Ll1 = (torch.abs(image - gt_image) * robust_mask).sum() / robust_mask.sum().clamp_min(1.0) / image.shape[0]
    elif loss_exclusion is not None:
        static_mask = static_pixel_mask.float().unsqueeze(0)
        if cred_w is not None:
            static_mask = static_mask * cred_w
        robust_mask_ratio = static_mask.mean()
        Ll1 = (torch.abs(image - gt_image) * static_mask).sum() / static_mask.sum().clamp_min(1.0) / image.shape[0]
    elif cred_w is not None:
        robust_mask_ratio = cred_w.mean()
        Ll1 = (torch.abs(image - gt_image) * cred_w).sum() / cred_w.sum().clamp_min(1.0) / image.shape[0]
    else:
        Ll1, rgb_loss_prod = _compute_rgb_loss(image, gt_image, l1_loss_fn, ssim_fn, opt.lambda_dssim)
    return robust_mask_ratio, Ll1, rgb_loss_prod


def _run_densify_and_merge_step(gaussians, opt, slam_args, camera_provider,
                                visibility_filter, iteration, prune_log_path,
                                model_path, size_threshold, dens_adapter=None,
                                cred_adapter=None, viewpoint_cam=None):
    \"\"\"Extracted densify_and_prune + prune log + scheduled merge step.\"\"\"
    dp_kwargs = {}
    if dens_adapter is not None and dens_adapter.enabled:
        if (cred_adapter is not None and cred_adapter.enabled
                and dens_adapter.cfg.credibility_source != 'uniform'):
            q_hat = getattr(viewpoint_cam, 'cred_q_hat', None)
            if q_hat is None and viewpoint_cam is not None:
                uid = int(getattr(viewpoint_cam, 'frame_uid', getattr(viewpoint_cam, 'uid', -1)))
                q_hat = cred_adapter.get_q_hat(uid)
            if q_hat is not None:
                dp_kwargs['static_cred'] = q_hat
                dp_kwargs['current_camera'] = viewpoint_cam
        elif viewpoint_cam is not None:
            dp_kwargs['current_camera'] = viewpoint_cam
    _prune_stats = gaussians.densify_and_prune(
        opt.densify_grad_threshold,
        opt.opacity_cull,
        camera_provider.cameras_extent,
        size_threshold,
        **dp_kwargs,
    )
    _write_prune_log_row(
        prune_log_path,
        dict(_prune_stats,
             iteration=iteration, kind='densify_and_prune',
             opacity_cull=float(opt.opacity_cull),
             size_threshold=size_threshold))
    _run_scheduled_gaussian_merge(
        gaussians, slam_args, visibility_filter, iteration,
        os.path.join(model_path, 'merge_log.csv'),
        opt.densification_interval, dens_adapter=dens_adapter)
    return _prune_stats


def _flush_cred_d2_outputs(cred_adapter, slam_args, model_path):
    \"\"\"Write CRED-D2 summary JSON and optional CSV telemetry on shutdown.\"\"\"
    if cred_adapter is None or not cred_adapter.enabled:
        return
    st = cred_adapter.stats()
    rospy.loginfo('[CRED-D2] stats %s', json.dumps(st, sort_keys=True))
    with open(os.path.join(model_path, 'cred_d2_summary.json'), 'w') as fh:
        json.dump(st, fh, indent=2, sort_keys=True)
        fh.write('\\n')
    csv_path = str(getattr(slam_args, 'cred_d2_log_csv', '') or '')
    if csv_path:
        if not os.path.isabs(csv_path):
            csv_path = os.path.join(model_path, csv_path)
        os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)
        lat = st.get('latency') or {}
        cnt = st.get('counters') or {}
        row = {
            'mode': st.get('mode'),
            'frames_processed': cnt.get('frames_processed', 0),
            'bootstrap_frames': cnt.get('bootstrap_frames', 0),
            'empty_depth_fallbacks': cnt.get('empty_depth_fallbacks', 0),
            'odom_accepted': cnt.get('odom_accepted', 0),
            'odom_rejected': cnt.get('odom_rejected', 0),
            'lat_n': lat.get('n', 0),
            'lat_mean_ms': lat.get('mean_ms'),
            'lat_p50_ms': lat.get('p50_ms'),
            'lat_p95_ms': lat.get('p95_ms'),
            'lat_max_ms': lat.get('max_ms'),
        }
        new_file = not os.path.exists(csv_path)
        with open(csv_path, 'a', newline='') as fh:
            w = csv.DictWriter(fh, fieldnames=list(row.keys()))
            if new_file:
                w.writeheader()
            w.writerow(row)


def _write_loss_plot(rows, path: str):"""

TS_POOL_OLD = """    _replay_pool = _sched_b2.build_replay_pool(slam_args, offline_replay_dir, log=rospy.loginfo)"""
TS_POOL_NEW = """    _replay_pool = _sched_b2.build_replay_pool(slam_args, offline_replay_dir, log=rospy.loginfo)
    _cred_adapter = _build_cred_d2_adapter(slam_args)
    _dens_adapter = _build_dens_g2_adapter(slam_args)
    if _dens_adapter is not None and hasattr(gaussians, 'set_dens_g2_adapter'):
        gaussians.set_dens_g2_adapter(_dens_adapter)"""

TS_BRIDGE_OLD = """                                    oxford_split_index=_oxford_split,
                                    oxford_recorder=_oxford_recorder)"""
TS_BRIDGE_NEW = """                                    oxford_split_index=_oxford_split,
                                    oxford_recorder=_oxford_recorder,
                                    cred_adapter=_cred_adapter)"""

TS_CAMPROV_OLD = """            a3_detections=_a3_detections,
            a3_exclude_md5=_a3_exclude_md5,
        )"""
TS_CAMPROV_NEW = """            a3_detections=_a3_detections,
            a3_exclude_md5=_a3_exclude_md5,
            cred_adapter=_cred_adapter,
        )"""

TS_BIND_SCHED_OLD = """    budget_allocator = BudgetAllocator(slam_args, replay_pool=_replay_pool)"""
TS_BIND_SCHED_NEW = """    budget_allocator = BudgetAllocator(slam_args, replay_pool=_replay_pool)
    if (_cred_adapter is not None and bool(getattr(slam_args, 'cred_d2_feed_sched_b', False))
            and budget_allocator._sched_adapter is not None):
        budget_allocator._sched_adapter.bind_cred_adapter(_cred_adapter)"""

TS_RGB_LOSS_OLD = """            if (bool(getattr(slam_args, 'robust_rgb_loss', False)) and
                    iteration >= int(getattr(slam_args, 'robust_rgb_loss_from_iter', 0))):
                robust_mode = str(getattr(slam_args, 'robust_rgb_loss_mode', 'quantile')).lower()
                if robust_mode == 'robustnerf':
                    robust_w = _build_robustnerf_weight(
                        residual_map,
                        float(getattr(slam_args, 'robustnerf_inlier_quantile', 0.5)),
                        int(getattr(slam_args, 'robustnerf_box_size', 3)),
                        int(getattr(slam_args, 'robustnerf_neighborhood', 16)),
                        float(getattr(slam_args, 'robustnerf_neighborhood_tr', 0.5)),
                    )
                    robust_mask = (robust_w.bool() & static_pixel_mask).float().unsqueeze(0)
                else:
                    robust_quantile = float(getattr(slam_args, 'robust_loss_quantile', 0.8))
                    robust_quantile = min(max(robust_quantile, 0.01), 1.0)
                    threshold = torch.quantile(residual_map.detach().flatten(), robust_quantile)
                    robust_mask = ((residual_map <= threshold) & static_pixel_mask).float().unsqueeze(0)
                robust_mask_ratio = robust_mask.mean()
                Ll1 = (torch.abs(image - gt_image) * robust_mask).sum() / robust_mask.sum().clamp_min(1.0) / image.shape[0]
            elif _loss_exclusion is not None:
                static_mask = static_pixel_mask.float().unsqueeze(0)
                robust_mask_ratio = static_mask.mean()
                Ll1 = (torch.abs(image - gt_image) * static_mask).sum() / static_mask.sum().clamp_min(1.0) / image.shape[0]
            else:
                Ll1, _rgb_loss_from_production = _compute_rgb_loss(
                    image, gt_image, l1_loss, ssim, opt.lambda_dssim)"""
TS_RGB_LOSS_NEW = """            robust_mask_ratio, Ll1, _rgb_loss_from_production = _compute_weighted_rgb_loss(
                image, gt_image, residual_map, static_pixel_mask, _loss_exclusion,
                slam_args, iteration, opt, l1_loss, ssim,
                cred_adapter=_cred_adapter, viewpoint_cam=viewpoint_cam)"""

TS_DENSIFY_OLD = """                                _prune_stats = gaussians.densify_and_prune(
                                    opt.densify_grad_threshold,
                                    opt.opacity_cull,
                                    camera_provider.cameras_extent,
                                    size_threshold,
                                )
                                _write_prune_log_row(
                                    prune_log_path,
                                    dict(_prune_stats,
                                         iteration=iteration, kind='densify_and_prune',
                                         opacity_cull=float(opt.opacity_cull),
                                         size_threshold=size_threshold))

                                _run_scheduled_gaussian_merge(
                                    gaussians, slam_args, visibility_filter, iteration,
                                    os.path.join(dataset.model_path, 'merge_log.csv'),
                                    opt.densification_interval)"""
TS_DENSIFY_NEW = """                                _prune_stats = _run_densify_and_merge_step(
                                    gaussians, opt, slam_args, camera_provider,
                                    visibility_filter, iteration, prune_log_path,
                                    dataset.model_path, size_threshold,
                                    dens_adapter=_dens_adapter,
                                    cred_adapter=_cred_adapter,
                                    viewpoint_cam=viewpoint_cam)"""

TS_FLUSH_OLD = """        budget_allocator.close_history_replay_log()

    if submit_ledger.enabled:"""
TS_FLUSH_NEW = """        budget_allocator.close_history_replay_log()
    _flush_cred_d2_outputs(_cred_adapter, slam_args, dataset.model_path)

    if submit_ledger.enabled:"""

TS_CLI_OLD = """    parser.add_argument('--sched_b2_anchor_slots', type=int, default=0,
                        help='[SCHED-B2-R2, experimental] Protected spatial anchor slots inside replay capacity (0=off).')"""
def _root_cli_block() -> str:
    """Return the exact 12-flag CRED-D2 / DENS-G2 parser block from root train_slam.py (verbatim parity)."""
    with open(os.path.join(ROOT, "train_slam.py"), encoding="utf-8") as fh:
        lines = fh.read().splitlines(True)
    start = next(i for i, ln in enumerate(lines) if ln.startswith("    parser.add_argument('--cred_d2_mode'"))
    last = next(i for i, ln in enumerate(lines) if ln.startswith("    parser.add_argument('--dens_g2_quarantine_hits'"))
    end = last + 1
    while end < len(lines) and not lines[end].lstrip().startswith(("parser.", "#")) and lines[end].strip():
        end += 1
    block = "".join(lines[start:end])
    for flag in ("--cred_d2_mode", "--cred_d2_odom_desawtooth", "--cred_d2_loss_weight", "--cred_d2_soft_floor",
                 "--cred_d2_feed_sched_b", "--cred_d2_log_csv", "--dens_g2_mode", "--dens_g2_credibility_source",
                 "--dens_g2_e_tol_m", "--dens_g2_tau_static_densify", "--dens_g2_max_gaussians",
                 "--dens_g2_quarantine_hits"):
        if block.count(f"'{flag}'") != 1:
            raise SystemExit(f"root CLI block parity: flag {flag} not found exactly once")
    return block.rstrip("\n")


def build():
    b2_builder = _load_b2_builder()
    out = b2_builder.build()

    # 1. ros_bridge.py
    rb = _load_file(out, "ros_bridge.py")
    for label, old, new in (
        ("rb_init", RB_INIT_OLD, RB_INIT_NEW),
        ("rb_sync", RB_SYNC_OLD, RB_SYNC_NEW),
        ("rb_depth_sig", RB_DEPTH_SIG_OLD, RB_DEPTH_SIG_NEW),
        ("rb_depth_empty", RB_DEPTH_EMPTY_OLD, RB_DEPTH_EMPTY_NEW),
        ("rb_depth_ret", RB_DEPTH_RET_OLD, RB_DEPTH_RET_NEW),
        ("rb_depth_end", RB_DEPTH_END_OLD, RB_DEPTH_END_NEW),
    ):
        rb = _replace(rb, old, new, label)
    out["ros_bridge.py"] = rb

    # 2. utils/causal_replay.py
    cr = _load_file(out, "utils/causal_replay.py")
    for label, old, new in (
        ("cr_imp", CR_IMP_OLD, CR_IMP_NEW),
        ("cr_init", CR_INIT_OLD, CR_INIT_NEW),
        ("cr_rel", CR_REL_OLD, CR_REL_NEW),
        ("cr_get", CR_GET_OLD, CR_GET_NEW),
    ):
        cr = _replace(cr, old, new, label)
    out["utils/causal_replay.py"] = cr

    # 3. scene/__init__.py
    sc = _load_file(out, "scene/__init__.py")
    for label, old, new in (
        ("sc_init", SC_INIT_OLD, SC_INIT_NEW),
        ("sc_lidar", SC_LIDAR_OLD, SC_LIDAR_NEW),
        ("sc_bind1", SC_BIND1_OLD, SC_BIND1_NEW),
        ("sc_bind2", SC_BIND2_OLD, SC_BIND2_NEW),
        ("sc_post", SC_POST_OLD, SC_POST_NEW),
    ):
        sc = _replace(sc, old, new, label)
    out["scene/__init__.py"] = sc

    # 4. scene/gaussian_model.py
    gm = _load_file(out, "scene/gaussian_model.py")
    for label, old, new in (
        ("gm_init", GM_INIT_OLD, GM_INIT_NEW),
        ("gm_helpers", GM_HELPERS_OLD, GM_HELPERS_NEW),
        ("gm_create_scale", GM_CREATE_SCALE_OLD, GM_CREATE_SCALE_NEW),
        ("gm_create_end", GM_CREATE_END_OLD, GM_CREATE_END_NEW),
        ("gm_extend_top", GM_EXTEND_TOP_OLD, GM_EXTEND_TOP_NEW),
        ("gm_extend_scale", GM_EXTEND_SCALE_OLD, GM_EXTEND_SCALE_NEW),
        ("gm_extend_end", GM_EXTEND_END_OLD, GM_EXTEND_END_NEW),
        ("gm_setup", GM_SETUP_OLD, GM_SETUP_NEW),
        ("gm_prune", GM_PRUNE_OLD, GM_PRUNE_NEW),
        ("gm_postfix_sig", GM_POSTFIX_SIG_OLD, GM_POSTFIX_SIG_NEW),
        ("gm_postfix_end", GM_POSTFIX_END_OLD, GM_POSTFIX_END_NEW),
        ("gm_split", GM_SPLIT_OLD, GM_SPLIT_NEW),
        ("gm_split_post", GM_SPLIT_POST_OLD, GM_SPLIT_POST_NEW),
        ("gm_clone", GM_CLONE_OLD, GM_CLONE_NEW),
        ("gm_clone_post", GM_CLONE_POST_OLD, GM_CLONE_POST_NEW),
        ("gm_dp_sig", GM_DP_SIG_OLD, GM_DP_SIG_NEW),
        ("gm_dp_body", GM_DP_BODY_OLD, GM_DP_BODY_NEW),
        ("gm_stats", GM_STATS_OLD, GM_STATS_NEW),
        ("gm_append", GM_APPEND_OLD, GM_APPEND_NEW),
        ("gm_append_post", GM_APPEND_POST_OLD, GM_APPEND_POST_NEW),
        ("gm_merge_norm", GM_MERGE_NORM_OLD, GM_MERGE_NORM_NEW),
        ("gm_merge_app", GM_MERGE_APP_OLD, GM_MERGE_APP_NEW),
    ):
        gm = _replace(gm, old, new, label)
    out["scene/gaussian_model.py"] = gm

    # 5. train_slam.py
    ts = _load_file(out, "train_slam.py")
    for label, old, new in (
        ("ts_merge_sig", TS_MERGE_SIG_OLD, TS_MERGE_SIG_NEW),
        ("ts_helpers", TS_HELPERS_OLD, TS_HELPERS_NEW),
        ("ts_pool", TS_POOL_OLD, TS_POOL_NEW),
        ("ts_bridge", TS_BRIDGE_OLD, TS_BRIDGE_NEW),
        ("ts_camprov", TS_CAMPROV_OLD, TS_CAMPROV_NEW),
        ("ts_bind_sched", TS_BIND_SCHED_OLD, TS_BIND_SCHED_NEW),
        ("ts_rgb_loss", TS_RGB_LOSS_OLD, TS_RGB_LOSS_NEW),
        ("ts_densify", TS_DENSIFY_OLD, TS_DENSIFY_NEW),
        ("ts_flush", TS_FLUSH_OLD, TS_FLUSH_NEW),
        ("ts_cli", TS_CLI_OLD, TS_CLI_OLD + "\n" + _root_cli_block()),
    ):
        ts = _replace(ts, old, new, label)
    out["train_slam.py"] = ts

    for rel in BUNDLED_UTILS:
        src_p = os.path.join(ROOT, rel)
        with open(src_p, encoding="utf-8") as fh:
            out[rel] = fh.read()
    return out


def diff(built):
    chunks = []
    for rel in sorted(built):
        src_path = os.path.join(SRC_REPO, rel)
        src = ""
        if os.path.exists(src_path):
            with open(src_path, encoding="utf-8") as fh:
                src = fh.read()
        chunks.extend(
            difflib.unified_diff(
                src.splitlines(True),
                built[rel].splitlines(True),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
                n=3,
            )
        )
    return "".join(chunks)


def assemble(dst: str) -> str:
    target = os.path.abspath(dst)
    src_real = os.path.realpath(SRC_REPO)
    if os.path.lexists(target):
        raise SystemExit(f"refusing to assemble into existing path: {target}")
    target_real = os.path.realpath(target)
    if (
        target_real == src_real
        or target_real.startswith(src_real + os.sep)
        or src_real.startswith(target_real + os.sep)
    ):
        raise SystemExit(f"refusing target inside read-only source: {target}")
    if not os.path.isdir(os.path.dirname(target_real)):
        raise SystemExit(f"target parent does not exist: {os.path.dirname(target_real)}")

    built = build()
    os.makedirs(target, exist_ok=False)
    for root, dirs, files in os.walk(SRC_REPO):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git")]
        rel_root = os.path.relpath(root, SRC_REPO)
        target_root = target if rel_root == "." else os.path.join(target, rel_root)
        os.makedirs(target_root, exist_ok=True)
        for name in files:
            if name.endswith((".pyc", ".pyo")):
                continue
            rel = os.path.normpath(os.path.join(rel_root, name)).replace(os.sep, "/")
            if rel in built:
                continue
            shutil.copy2(os.path.join(root, name), os.path.join(target_root, name))
    for rel, text in built.items():
        path = os.path.join(target, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--assemble", metavar="DIR")
    args = ap.parse_args(argv)

    if args.assemble:
        assemble(args.assemble)
        print("assembled phase2_dbg runnable copy:", args.assemble)
        return 0

    built = build()
    patch = diff(built)
    if args.write:
        for rel, text in built.items():
            dst = os.path.join(WORKCOPY, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "w", encoding="utf-8") as fh:
                fh.write(text)
        with open(PATCH, "w", encoding="utf-8") as fh:
            fh.write(patch)
        print(f"phase2_dbg workcopy written: {len(built)} files, patch {len(patch)} bytes")
        return 0

    ok = True
    for rel, text in built.items():
        dst = os.path.join(WORKCOPY, rel)
        if not os.path.exists(dst) or open(dst, encoding="utf-8").read() != text:
            print("MISSING or STALE workcopy file:", dst)
            ok = False
    if not os.path.exists(PATCH) or open(PATCH, encoding="utf-8").read() != patch:
        print("MISSING or STALE patch:", PATCH)
        ok = False
    print("phase2_dbg workcopy/patch consistent" if ok else "phase2_dbg workcopy/patch NOT consistent")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
