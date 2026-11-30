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
from torch import nn
import numpy as np
from utils.graphics_utils import getWorld2View2, getProjectionMatrix

class Camera(nn.Module):
    def __init__(self, colmap_id, R, T, FoVx, FoVy, image, gt_alpha_mask,
                 image_name, uid,
                 trans=np.array([0.0, 0.0, 0.0]), scale=1.0, data_device = "cuda",
                 intrinsics=None
                 ):
        super(Camera, self).__init__()

        self.uid = uid
        self.colmap_id = colmap_id
        self.R = R
        self.T = T
        self.FoVx = FoVx
        self.FoVy = FoVy
        self.image_name = image_name

        try:
            self.data_device = torch.device(data_device)
        except Exception as e:
            print(e)
            print(f"[Warning] Custom device {data_device} failed, fallback to default cuda device" )
            self.data_device = torch.device("cuda")

        self.original_image = image.clamp(0.0, 1.0) # move to device at dataloader to reduce VRAM requirement
        self.image_width = self.original_image.shape[2]
        self.image_height = self.original_image.shape[1]

        if gt_alpha_mask is not None:
            # self.original_image *= gt_alpha_mask.to(self.data_device)
            self.gt_alpha_mask = gt_alpha_mask.to(self.data_device)
        else:
            # self.original_image *= torch.ones((1, self.image_height, self.image_width), device=self.data_device) # do we need this?
            self.gt_alpha_mask = None
        
        self.zfar = 100.0
        self.znear = 0.01

        self.trans = trans
        self.scale = scale

        # Optional effective pinhole calibration in *output image* pixels.
        # It must already be scaled to this Camera's image size: the projection
        # is built from it here, so cx/cy are never a post-hoc display field.
        self.intrinsics = None
        if intrinsics is not None:
            if hasattr(intrinsics, 'keys'):
                eff = {key: float(intrinsics[key]) for key in
                       ('fx', 'fy', 'cx', 'cy', 'width', 'height')}
            else:
                fx, fy, cx, cy, width, height = [float(v) for v in intrinsics]
                eff = {'fx': fx, 'fy': fy, 'cx': cx, 'cy': cy,
                       'width': width, 'height': height}
            if (int(eff['width']), int(eff['height'])) != (self.image_width, self.image_height):
                raise ValueError(
                    'camera intrinsics size %dx%d does not match image size %dx%d; '
                    'scale the calibration exactly once before constructing Camera'
                    % (int(eff['width']), int(eff['height']),
                       self.image_width, self.image_height))
            self.intrinsics = eff
            self.fx = eff['fx']
            self.fy = eff['fy']
            self.cx = eff['cx']
            self.cy = eff['cy']

        self.world_view_transform = torch.tensor(getWorld2View2(R, T, trans, scale)).transpose(0, 1).cuda()
        self.projection_matrix = getProjectionMatrix(
            znear=self.znear, zfar=self.zfar, fovX=self.FoVx, fovY=self.FoVy,
            intrinsics=self.intrinsics).transpose(0,1).cuda()
        self.full_proj_transform = (self.world_view_transform.unsqueeze(0).bmm(self.projection_matrix.unsqueeze(0))).squeeze(0)
        self.camera_center = self.world_view_transform.inverse()[3, :3]

    def update_pose(self, R, T):
        """Update camera extrinsics (R, T) in-place and recompute view/proj transforms."""
        self.R = np.asarray(R, dtype=np.float64)
        self.T = np.asarray(T, dtype=np.float64).reshape(3)
        dev = self.world_view_transform.device
        self.world_view_transform = torch.tensor(
            getWorld2View2(self.R, self.T, self.trans, self.scale), device=dev
        ).transpose(0, 1)
        self.full_proj_transform = (
            self.world_view_transform.unsqueeze(0).bmm(self.projection_matrix.unsqueeze(0))
        ).squeeze(0)
        self.camera_center = self.world_view_transform.inverse()[3, :3]

class MiniCam:
    def __init__(self, width, height, fovy, fovx, znear, zfar, world_view_transform, full_proj_transform):
        self.image_width = width
        self.image_height = height    
        self.FoVy = fovy
        self.FoVx = fovx
        self.znear = znear
        self.zfar = zfar
        self.world_view_transform = world_view_transform
        self.full_proj_transform = full_proj_transform
        view_inv = torch.inverse(self.world_view_transform)
        self.camera_center = view_inv[3][:3]

