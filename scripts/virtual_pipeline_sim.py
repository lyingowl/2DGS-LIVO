#!/usr/bin/env python3
"""Queue-based virtual SLAM pipeline simulator.

This is a more realistic companion to diagnose_virtual_data.py.
It simulates:
- keyframe_queue: camera poses + RGB frames
- pointcloud_queue: per-frame point clouds
- CameraProvider behavior: windowing + pose outlier filtering
- PointCloudProvider behavior: bootstrap + online extend + optional freeze
- Training/render behavior: visibility count, black-frame detection, map pollution

The goal is to reproduce the observed live symptoms without ROS:
1) initial frame looks correct but small/centered -> scale/FoV mismatch
2) a later frame suddenly goes black with a few bright dots -> pose outlier / out-of-view
3) colors are present but random -> point cloud color corruption or pose/point mismatch
4) freezing online extension makes initialization stable but hurts later coverage

Outputs:
- summary.txt
- timeline.csv
- summary.png
- keyframe_*.png and render_*.png snapshots

Usage:
    python scripts/virtual_pipeline_sim.py --out output/virtual_pipeline
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

# Support both ``python -m scripts.virtual_pipeline_sim`` and the documented
# direct invocation from the repository root.
try:
    from scripts.diagnose_virtual_data import (
        color_entropy,
        look_at,
        make_scene,
        project_points,
        stats_for_frame,
    )
except ModuleNotFoundError:
    from diagnose_virtual_data import (
        color_entropy,
        look_at,
        make_scene,
        project_points,
        stats_for_frame,
    )


@dataclass
class VirtualKeyframe:
    frame_idx: int
    ts: float
    w2c: np.ndarray
    image_hint: Optional[np.ndarray] = None


@dataclass
class VirtualPointCloud:
    frame_idx: int
    ts: float
    xyz: np.ndarray
    rgb: np.ndarray


@dataclass
class IterationStat:
    iter_idx: int
    frame_idx: int
    accepted_frame: int
    point_count: int
    visible_count: int
    visible_ratio: float
    center_ratio: float
    bbox_area_ratio: float
    color_entropy: float
    black_frame: int
    loss_proxy: float


class CameraWindow:
    def __init__(self, window_size: int = 12, max_pose_step_m: float = 2.0, max_pose_rot_deg: float = 45.0):
        self.window_size = window_size
        self.max_pose_step_m = max_pose_step_m
        self.max_pose_rot_deg = max_pose_rot_deg
        self._cams: Deque[VirtualKeyframe] = deque(maxlen=window_size if window_size > 0 else None)
        self._prev_center: Optional[np.ndarray] = None
        self._prev_R: Optional[np.ndarray] = None

    @staticmethod
    def _rot_deg(R_prev: np.ndarray, R_curr: np.ndarray) -> float:
        dR = R_curr @ R_prev.T
        cos_theta = max(-1.0, min(1.0, (float(np.trace(dR)) - 1.0) * 0.5))
        return float(np.degrees(np.arccos(cos_theta)))

    def push(self, cam: VirtualKeyframe) -> bool:
        center = np.linalg.inv(cam.w2c)[:3, 3]
        R = cam.w2c[:3, :3]
        if self._prev_center is not None and self._prev_R is not None:
            step = float(np.linalg.norm(center - self._prev_center))
            rot = self._rot_deg(self._prev_R, R)
            if (self.max_pose_step_m > 0 and step > self.max_pose_step_m) or (
                self.max_pose_rot_deg > 0 and rot > self.max_pose_rot_deg
            ):
                return False
        self._cams.append(cam)
        self._prev_center = center
        self._prev_R = R
        return True

    def get(self) -> List[VirtualKeyframe]:
        return list(self._cams)


class PointCloudBank:
    def __init__(self, dedup_radius: float = 0.05, freeze_after_bootstrap: bool = False):
        self.dedup_radius = dedup_radius
        self.freeze_after_bootstrap = freeze_after_bootstrap
        self.initialized = False
        self.xyz = np.zeros((0, 3), dtype=np.float64)
        self.rgb = np.zeros((0, 3), dtype=np.float64)

    def _deduplicate(self, incoming_xyz: np.ndarray, incoming_rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        if len(self.xyz) == 0:
            return incoming_xyz, incoming_rgb
        voxel = self.dedup_radius
        existing_keys = set(map(tuple, np.floor(self.xyz / voxel).astype(np.int32)))
        keep = []
        for i, pt in enumerate(incoming_xyz):
            key = tuple(np.floor(pt / voxel).astype(np.int32))
            novel = True
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        if (key[0] + dx, key[1] + dy, key[2] + dz) in existing_keys:
                            novel = False
                            break
                    if not novel:
                        break
                if not novel:
                    break
            if novel:
                keep.append(i)
        if not keep:
            return np.zeros((0, 3), dtype=np.float64), np.zeros((0, 3), dtype=np.float64)
        idx = np.asarray(keep, dtype=np.int64)
        return incoming_xyz[idx], incoming_rgb[idx]

    def bootstrap(self, cloud: VirtualPointCloud) -> None:
        self.xyz = cloud.xyz.copy()
        self.rgb = cloud.rgb.copy()
        self.initialized = True

    def extend(self, cloud: VirtualPointCloud, corruption_transform: Optional[np.ndarray] = None,
               color_shuffle_ratio: float = 0.0, noise_points: int = 0) -> None:
        if self.freeze_after_bootstrap:
            return
        xyz = cloud.xyz
        rgb = cloud.rgb
        if corruption_transform is not None and len(xyz) > 0:
            pts_h = np.concatenate([xyz, np.ones((len(xyz), 1), dtype=np.float64)], axis=1)
            xyz = (corruption_transform @ pts_h.T).T[:, :3]
        if color_shuffle_ratio > 0 and len(rgb) > 0:
            rng = np.random.default_rng(2026)
            n = max(1, int(len(rgb) * color_shuffle_ratio))
            pick = rng.choice(len(rgb), size=min(n, len(rgb)), replace=False)
            shuffled = pick.copy()
            rng.shuffle(shuffled)
            rgb = rgb.copy()
            rgb[pick] = rgb[shuffled]
        if noise_points > 0:
            rng = np.random.default_rng(4242)
            xyz_noise = rng.uniform([-2.5, -2.0, 2.2], [2.5, 2.0, 7.6], size=(noise_points, 3))
            rgb_noise = rng.uniform(0.0, 1.0, size=(noise_points, 3))
            xyz = np.concatenate([xyz, xyz_noise], axis=0)
            rgb = np.concatenate([rgb, rgb_noise], axis=0)
        xyz, rgb = self._deduplicate(xyz, rgb)
        if len(xyz) == 0:
            return
        self.xyz = np.concatenate([self.xyz, xyz], axis=0)
        self.rgb = np.concatenate([self.rgb, rgb], axis=0)


def make_orbit_pose(frame_idx: int, n_frames: int, radius: float, height: float, target_z: float = 4.4) -> np.ndarray:
    t = frame_idx / max(1, n_frames - 1)
    angle = 2.0 * math.pi * (0.12 + 0.55 * t)
    eye = np.array([radius * math.cos(angle), radius * math.sin(angle), height + 0.15 * math.sin(2.0 * math.pi * t)])
    return np.linalg.inv(look_at(eye, np.array([0.0, 0.0, target_z])))


def make_glitch_transform(translate_m: float, rotate_deg: float) -> np.ndarray:
    rad = math.radians(rotate_deg)
    c, s = math.cos(rad), math.sin(rad)
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    T[:3, 3] = np.array([translate_m, translate_m * 0.25, 0.0])
    return T


def render_to_image(points_w: np.ndarray, colors: np.ndarray, w2c: np.ndarray,
                    fx: float, fy: float, cx: float, cy: float,
                    width: int, height: int) -> Tuple[np.ndarray, Dict[str, float]]:
    uv, cols, z = project_points(points_w, colors, w2c, fx, fy, cx, cy, width, height)
    img = np.zeros((height, width, 3), dtype=np.float32)
    depth = np.full((height, width), np.inf, dtype=np.float64)
    if len(uv) > 0:
        order = np.argsort(z)
        uv = uv[order]
        cols = cols[order]
        z = z[order]
        for p, c, d in zip(uv, cols, z):
            x = int(round(p[0]))
            y = int(round(p[1]))
            if 0 <= x < width and 0 <= y < height and d < depth[y, x]:
                depth[y, x] = d
                img[y, x] = c
    stats = stats_for_frame(uv, cols, z, width, height)
    metrics = {
        'visible_ratio': stats.visible_ratio,
        'center_ratio': stats.center_ratio,
        'bbox_area_ratio': stats.bbox_area_ratio,
        'color_entropy': stats.color_entropy,
        'visible_count': stats.visible_count,
    }
    return img, metrics


def save_image(path: Path, image: np.ndarray, title: str) -> None:
    fig, ax = plt.subplots(figsize=(6.0, 4.0), dpi=160)
    ax.set_title(title)
    ax.imshow(np.clip(image, 0.0, 1.0))
    ax.axis('off')
    fig.tight_layout(pad=0.1)
    fig.savefig(path)
    plt.close(fig)


def plot_summary(out_dir: Path, rows: List[IterationStat]) -> None:
    xs = [r.iter_idx for r in rows]
    fig, axes = plt.subplots(2, 2, figsize=(11, 7), dpi=150)
    axes = axes.ravel()
    axes[0].plot(xs, [r.visible_count for r in rows], label='visible_count')
    axes[0].set_title('Visible count')
    axes[1].plot(xs, [r.bbox_area_ratio for r in rows], label='bbox_area_ratio', color='tab:orange')
    axes[1].set_title('BBox area ratio')
    axes[2].plot(xs, [r.color_entropy for r in rows], label='color_entropy', color='tab:green')
    axes[2].set_title('Color entropy')
    axes[3].plot(xs, [r.loss_proxy for r in rows], label='loss_proxy', color='tab:red')
    axes[3].set_title('Loss proxy')
    for ax in axes:
        ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_dir / 'summary.png')
    plt.close(fig)


def run_simulation(args: argparse.Namespace) -> Tuple[List[IterationStat], List[str]]:
    points_w, colors = make_scene(seed=args.seed)
    width, height = args.width, args.height
    fx, fy, cx, cy = args.fx, args.fy, args.cx, args.cy

    camera_window = CameraWindow(
        window_size=args.window_size,
        max_pose_step_m=args.max_pose_step_m,
        max_pose_rot_deg=args.max_pose_rot_deg,
    )
    map_bank = PointCloudBank(
        dedup_radius=args.dedup_radius,
        freeze_after_bootstrap=args.freeze_map_after_bootstrap,
    )

    rows: List[IterationStat] = []
    lines: List[str] = []
    keyframe_dir = args.out / 'keyframes'
    render_dir = args.out / 'renders'
    keyframe_dir.mkdir(parents=True, exist_ok=True)
    render_dir.mkdir(parents=True, exist_ok=True)

    # Simulate a stream of keyframes/pointclouds.
    for frame_idx in range(args.frames):
        # Ground-truth motion.
        pose_scale = 1.0
        radius = args.radius
        height0 = args.height0
        w2c = np.linalg.inv(make_orbit_pose(frame_idx, args.frames, radius=radius, height=height0))

        # Optional drift and a single severe glitch.
        if frame_idx >= args.drift_start:
            drift = np.eye(4, dtype=np.float64)
            drift[:3, 3] = np.array([args.drift_per_frame * (frame_idx - args.drift_start), 0.0, 0.0])
            w2c = drift @ w2c
        if frame_idx == args.glitch_frame:
            w2c = make_glitch_transform(args.glitch_translate_m, args.glitch_rotate_deg) @ w2c

        cam = VirtualKeyframe(frame_idx=frame_idx, ts=float(frame_idx) * 0.05, w2c=w2c)
        accepted = camera_window.push(cam)

        # Point cloud comes from points visible in this frame.
        uv, cols, z = project_points(points_w, colors, w2c, fx, fy, cx, cy, width, height)
        cloud = VirtualPointCloud(frame_idx=frame_idx, ts=cam.ts, xyz=points_w.copy(), rgb=colors.copy())

        if not map_bank.initialized:
            map_bank.bootstrap(cloud)
        else:
            corruption = None
            shuffle_ratio = 0.0
            noise_points = 0
            if frame_idx >= args.color_corruption_start:
                shuffle_ratio = args.color_shuffle_ratio
            if frame_idx >= args.map_noise_start:
                noise_points = args.noise_points_per_frame
            if frame_idx >= args.glitch_frame and args.glitch_frame >= 0:
                corruption = make_glitch_transform(args.map_corruption_translate_m, args.map_corruption_rotate_deg)
            map_bank.extend(cloud, corruption_transform=corruption, color_shuffle_ratio=shuffle_ratio, noise_points=noise_points)

        # Training step uses the latest accepted view if possible, otherwise current.
        if accepted and camera_window.get():
            train_cam = camera_window.get()[-1]
        else:
            train_cam = cam

        # Render using the accumulated map.
        render_img, render_metrics = render_to_image(
            map_bank.xyz,
            map_bank.rgb,
            train_cam.w2c,
            fx, fy, cx, cy,
            width, height,
        )

        visible_count = int(render_metrics['visible_count'])
        black_frame = int(visible_count < args.black_threshold)
        loss_proxy = (
            (1.0 - render_metrics['visible_ratio']) * 1.8
            + render_metrics['center_ratio'] * 0.6
            + max(0.0, 1.0 - render_metrics['bbox_area_ratio']) * 0.8
            + render_metrics['color_entropy'] * 0.03
        )
        if black_frame:
            loss_proxy += 1.2

        rows.append(
            IterationStat(
                iter_idx=frame_idx,
                frame_idx=frame_idx,
                accepted_frame=int(accepted),
                point_count=int(len(map_bank.xyz)),
                visible_count=visible_count,
                visible_ratio=float(render_metrics['visible_ratio']),
                center_ratio=float(render_metrics['center_ratio']),
                bbox_area_ratio=float(render_metrics['bbox_area_ratio']),
                color_entropy=float(render_metrics['color_entropy']),
                black_frame=black_frame,
                loss_proxy=float(loss_proxy),
            )
        )

        if frame_idx in {0, args.frames // 3, args.frames // 2, args.frames - 1, args.glitch_frame}:
            save_image(render_dir / f'render_{frame_idx:03d}.png', render_img, f'render frame {frame_idx}')
            # Save a point-cloud-like keyframe overlay for the same view.
            key_img, _ = render_to_image(points_w, colors, w2c, fx, fy, cx, cy, width, height)
            save_image(keyframe_dir / f'keyframe_{frame_idx:03d}.png', key_img, f'keyframe frame {frame_idx}')

    return rows, lines


def build_summary(rows: List[IterationStat], args: argparse.Namespace) -> str:
    def mean(xs):
        return float(np.mean(xs)) if xs else 0.0

    black_frames = [r.iter_idx for r in rows if r.black_frame]
    early = rows[: max(1, len(rows) // 3)]
    mid = rows[len(rows) // 3: max(len(rows) // 3 + 1, 2 * len(rows) // 3)]
    late = rows[max(2 * len(rows) // 3, 0):]

    text = []
    text.append('Virtual pipeline simulation result:')
    text.append(f'- frames: {len(rows)}')
    text.append(f'- freeze_map_after_bootstrap: {args.freeze_map_after_bootstrap}')
    text.append(f'- black frames: {black_frames if black_frames else "none"}')
    text.append(f'- early visible_count mean: {mean([r.visible_count for r in early]):.1f}')
    text.append(f'- mid visible_count mean: {mean([r.visible_count for r in mid]):.1f}')
    text.append(f'- late visible_count mean: {mean([r.visible_count for r in late]):.1f}')
    text.append(f'- early bbox_area mean: {mean([r.bbox_area_ratio for r in early]):.3f}')
    text.append(f'- mid bbox_area mean: {mean([r.bbox_area_ratio for r in mid]):.3f}')
    text.append(f'- late bbox_area mean: {mean([r.bbox_area_ratio for r in late]):.3f}')
    text.append(f'- early color_entropy mean: {mean([r.color_entropy for r in early]):.3f}')
    text.append(f'- mid color_entropy mean: {mean([r.color_entropy for r in mid]):.3f}')
    text.append(f'- late color_entropy mean: {mean([r.color_entropy for r in late]):.3f}')
    text.append('')
    text.append('Cause analysis:')
    if black_frames:
        text.append('1) At least one frame became almost invisible. This is consistent with pose outliers or the camera moving out of the valid scene volume.')
    if mean([r.bbox_area_ratio for r in early]) < 0.55 and mean([r.center_ratio for r in early]) > 0.65:
        text.append('2) The scene concentrates in the center with a small bbox. This points to scale/FoV mismatch, especially fx/fy or resized image mismatch.')
    if mean([r.color_entropy for r in late]) > mean([r.color_entropy for r in early]) + 0.8:
        text.append('3) Color entropy increases over time. This suggests point-cloud color corruption, frame-to-point association drift, or RGB field parsing issues.')
    if args.freeze_map_after_bootstrap:
        text.append('4) Freezing the map preserves early geometry but reduces later coverage, so the model can stay stable yet become incomplete.')
    else:
        text.append('4) Online map extension can improve coverage, but if a single bad frame is inserted it can pollute the whole map and make later renders chaotic or black.')
    text.append('')
    text.append('Practical conclusion:')
    text.append('The most likely root causes are (a) calibration scale mismatch, (b) occasional pose outliers / timestamp misalignment, and (c) online map pollution from corrupted point clouds.')
    return '\n'.join(text)


def main() -> int:
    parser = argparse.ArgumentParser(description='Queue-based virtual SLAM pipeline simulator.')
    parser.add_argument('--out', type=Path, default=Path('output/virtual_pipeline'))
    parser.add_argument('--frames', type=int, default=36)
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--width', type=int, default=752)
    parser.add_argument('--height', type=int, default=480)
    parser.add_argument('--fx', type=float, default=607.8)
    parser.add_argument('--fy', type=float, default=607.8)
    parser.add_argument('--cx', type=float, default=328.8)
    parser.add_argument('--cy', type=float, default=245.5)
    parser.add_argument('--window_size', type=int, default=12)
    parser.add_argument('--max_pose_step_m', type=float, default=1.5)
    parser.add_argument('--max_pose_rot_deg', type=float, default=35.0)
    parser.add_argument('--radius', type=float, default=4.6)
    parser.add_argument('--height0', type=float, default=1.15)
    parser.add_argument('--glitch_frame', type=int, default=18)
    parser.add_argument('--glitch_translate_m', type=float, default=7.5)
    parser.add_argument('--glitch_rotate_deg', type=float, default=90.0)
    parser.add_argument('--map_corruption_translate_m', type=float, default=1.2)
    parser.add_argument('--map_corruption_rotate_deg', type=float, default=30.0)
    parser.add_argument('--freeze_map_after_bootstrap', action='store_true')
    parser.add_argument('--dedup_radius', type=float, default=0.05)
    parser.add_argument('--drift_start', type=int, default=22)
    parser.add_argument('--drift_per_frame', type=float, default=0.08)
    parser.add_argument('--color_corruption_start', type=int, default=20)
    parser.add_argument('--color_shuffle_ratio', type=float, default=0.5)
    parser.add_argument('--map_noise_start', type=int, default=24)
    parser.add_argument('--noise_points_per_frame', type=int, default=150)
    parser.add_argument('--black_threshold', type=int, default=20)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    rows, _ = run_simulation(args)
    summary = build_summary(rows, args)

    with (args.out / 'timeline.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow([
            'iter', 'frame_idx', 'accepted_frame', 'point_count', 'visible_count',
            'visible_ratio', 'center_ratio', 'bbox_area_ratio', 'color_entropy',
            'black_frame', 'loss_proxy',
        ])
        for r in rows:
            writer.writerow([
                r.iter_idx, r.frame_idx, r.accepted_frame, r.point_count, r.visible_count,
                r.visible_ratio, r.center_ratio, r.bbox_area_ratio, r.color_entropy,
                r.black_frame, r.loss_proxy,
            ])

    (args.out / 'summary.txt').write_text(summary, encoding='utf-8')
    plot_summary(args.out, rows)

    print(summary)
    print(f'\nSaved diagnostics to: {args.out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
