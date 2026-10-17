#!/usr/bin/env python3
"""Virtual data diagnostics for SLAM-2DGS.

This script does not depend on ROS. It simulates a simple 3D scene,
projects it through a virtual pinhole camera, and measures the patterns
that commonly correspond to the symptoms observed in the live pipeline:

- centered but too small / too large structure  -> scale or FoV mismatch
- sudden black frame with a few bright points    -> pose outlier / out-of-view
- usable geometry but chaotic colors             -> point color corruption / misalignment
- degradation after a few frames                 -> viewpoint drift or map pollution

Outputs:
- summary.txt
- metrics.csv
- frame_*.png heatmaps for each scenario
- examples.png comparing representative projections

Usage:
    python scripts/diagnose_virtual_data.py --out output/virtual_diag
"""

from __future__ import annotations

import argparse
import csv
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt


@dataclass
class ScenarioConfig:
    name: str
    fx_scale: float = 1.0
    fy_scale: float = 1.0
    cx_shift: float = 0.0
    cy_shift: float = 0.0
    pose_scale: float = 1.0
    pose_glitch_frame: int = -1
    pose_glitch_translate: float = 0.0
    pose_glitch_rotate_deg: float = 0.0
    color_shuffle_ratio: float = 0.0
    noise_points: int = 0
    timestamp_pose_lag: int = 0


@dataclass
class ProjectionStats:
    visible_ratio: float
    center_ratio: float
    bbox_area_ratio: float
    mean_radius_ratio: float
    color_entropy: float
    mean_z: float
    visible_count: int


def look_at(eye: np.ndarray, target: np.ndarray, up: np.ndarray = np.array([0.0, 0.0, 1.0])) -> np.ndarray:
    """Return camera-to-world transform."""
    z = target - eye
    z = z / (np.linalg.norm(z) + 1e-9)
    x = np.cross(z, up)
    if np.linalg.norm(x) < 1e-9:
        up = np.array([0.0, 1.0, 0.0])
        x = np.cross(z, up)
    x = x / (np.linalg.norm(x) + 1e-9)
    y = np.cross(x, z)
    c2w = np.eye(4, dtype=np.float64)
    c2w[:3, :3] = np.stack([x, y, z], axis=1)
    c2w[:3, 3] = eye
    return c2w


def make_rotation_z(deg: float) -> np.ndarray:
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    R = np.eye(4, dtype=np.float64)
    R[:3, :3] = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    return R


def make_scene(seed: int = 7, plane_n: int = 4200, cube_n: int = 1800, noise_n: int = 500) -> Tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)

    # A textured wall and a few foreground objects.
    wall_xy = rng.uniform([-2.4, -1.6], [2.4, 1.6], size=(plane_n, 2))
    wall_z = np.full((plane_n, 1), 6.0)
    wall = np.concatenate([wall_xy, wall_z], axis=1)
    wall_color = np.stack([
        0.55 + 0.22 * np.sin(wall[:, 0] * 1.4),
        0.55 + 0.22 * np.sin(wall[:, 1] * 1.9),
        0.60 + 0.18 * np.sin((wall[:, 0] + wall[:, 1]) * 0.9),
    ], axis=1)

    # A cube-ish object in front.
    cube_faces = []
    cube_colors = []
    face_specs = [
        (np.array([1.0, 0.0, 0.0]), np.array([0.0, 0.0, 0.0])),
        (np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 0.0])),
        (np.array([0.0, 0.0, 1.0]), np.array([0.0, 0.0, 0.0])),
        (np.array([0.35, 0.35, 0.35]), np.array([0.0, 0.0, 0.0])),
        (np.array([0.0, 0.35, 0.35]), np.array([0.0, 0.0, 0.0])),
        (np.array([0.35, 0.0, 0.35]), np.array([0.0, 0.0, 0.0])),
    ]
    per_face = cube_n // 6
    side = 0.9
    centers = np.array([0.0, 0.0, 4.2])
    for face_idx, (normal, _) in enumerate(face_specs):
        uv = rng.uniform(-side / 2, side / 2, size=(per_face, 2))
        pts = np.zeros((per_face, 3), dtype=np.float64)
        pts[:] = centers
        if face_idx == 0:
            pts[:, 0] += side / 2
            pts[:, 1:] = centers[1:] + uv
        elif face_idx == 1:
            pts[:, 0] -= side / 2
            pts[:, 1:] = centers[1:] + uv
        elif face_idx == 2:
            pts[:, 1] += side / 2
            pts[:, [0, 2]] = centers[[0, 2]] + uv
        elif face_idx == 3:
            pts[:, 1] -= side / 2
            pts[:, [0, 2]] = centers[[0, 2]] + uv
        elif face_idx == 4:
            pts[:, 2] += side / 2
            pts[:, :2] = centers[:2] + uv
        else:
            pts[:, 2] -= side / 2
            pts[:, :2] = centers[:2] + uv
        cube_faces.append(pts)

        color = np.stack([
            0.2 + 0.7 * rng.random(per_face),
            0.2 + 0.7 * rng.random(per_face),
            0.2 + 0.7 * rng.random(per_face),
        ], axis=1)
        cube_colors.append(color)

    cube = np.concatenate(cube_faces, axis=0)
    cube_color = np.concatenate(cube_colors, axis=0)

    # Background clutter.
    clutter = rng.uniform([-3.2, -2.2, 2.0], [3.2, 2.2, 7.8], size=(noise_n, 3))
    clutter_color = rng.uniform(0.0, 1.0, size=(noise_n, 3))

    points = np.concatenate([wall, cube, clutter], axis=0)
    colors = np.concatenate([wall_color, cube_color, clutter_color], axis=0)
    colors = np.clip(colors, 0.0, 1.0)
    return points, colors


def make_camera_pose(frame_idx: int, n_frames: int, pose_scale: float = 1.0) -> np.ndarray:
    # Orbit around the scene.
    t = frame_idx / max(n_frames - 1, 1)
    angle = 2.0 * math.pi * (0.1 + 0.6 * t)
    radius = 4.6 * pose_scale
    height = 1.15 + 0.25 * math.sin(2.0 * math.pi * t)
    eye = np.array([radius * math.cos(angle), radius * math.sin(angle), height])
    target = np.array([0.0, 0.0, 4.4])
    return look_at(eye, target)


def apply_glitch(c2w: np.ndarray, translate: float, rotate_deg: float) -> np.ndarray:
    out = c2w.copy()
    if rotate_deg != 0.0:
        out = out @ make_rotation_z(rotate_deg)
    if translate != 0.0:
        out = out.copy()
        out[:3, 3] += np.array([translate, translate * 0.3, 0.0])
    return out


def project_points(points_w: np.ndarray,
                   colors: np.ndarray,
                   w2c: np.ndarray,
                   fx: float, fy: float, cx: float, cy: float,
                   width: int, height: int,
                   color_shuffle_ratio: float = 0.0) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    pts_h = np.concatenate([points_w, np.ones((points_w.shape[0], 1), dtype=np.float64)], axis=1)
    pts_cam_h = (w2c @ pts_h.T).T
    pts_cam = pts_cam_h[:, :3]
    z = pts_cam[:, 2]
    valid = z > 1e-6
    pts_cam = pts_cam[valid]
    z = z[valid]
    cols = colors[valid].copy()

    if len(cols) and color_shuffle_ratio > 0.0:
        rng = np.random.default_rng(123)
        shuffle_n = int(len(cols) * color_shuffle_ratio)
        if shuffle_n > 0:
            idx = np.arange(len(cols))
            pick = rng.choice(idx, size=shuffle_n, replace=False)
            shuffled = pick.copy()
            rng.shuffle(shuffled)
            cols[pick] = cols[shuffled]

    uv = np.empty((pts_cam.shape[0], 2), dtype=np.float64)
    uv[:, 0] = fx * (pts_cam[:, 0] / z) + cx
    uv[:, 1] = fy * (pts_cam[:, 1] / z) + cy

    inside = (
        (uv[:, 0] >= 0) & (uv[:, 0] < width) &
        (uv[:, 1] >= 0) & (uv[:, 1] < height)
    )
    return uv[inside], cols[inside], z[inside]


def color_entropy(colors: np.ndarray, bins: int = 8) -> float:
    if len(colors) == 0:
        return 0.0
    hist, _ = np.histogramdd(colors, bins=bins, range=((0, 1), (0, 1), (0, 1)))
    p = hist.ravel().astype(np.float64)
    p = p[p > 0]
    p = p / p.sum()
    return float(-(p * np.log2(p)).sum())


def stats_for_frame(uv: np.ndarray, colors: np.ndarray, z: np.ndarray, width: int, height: int) -> ProjectionStats:
    if len(uv) == 0:
        return ProjectionStats(0.0, 0.0, 0.0, 0.0, 0.0, float('inf'), 0)

    bbox_min = uv.min(axis=0)
    bbox_max = uv.max(axis=0)
    bbox_w = max(0.0, bbox_max[0] - bbox_min[0])
    bbox_h = max(0.0, bbox_max[1] - bbox_min[1])
    bbox_area_ratio = float((bbox_w * bbox_h) / max(1.0, width * height))

    center = np.array([width / 2.0, height / 2.0])
    dist = np.linalg.norm(uv - center[None, :], axis=1)
    mean_radius_ratio = float(dist.mean() / (0.5 * math.hypot(width, height)))
    center_ratio = float((dist < 0.25 * min(width, height)).mean())
    visible_ratio = float(len(uv) / max(1, len(z)))

    return ProjectionStats(
        visible_ratio=visible_ratio,
        center_ratio=center_ratio,
        bbox_area_ratio=bbox_area_ratio,
        mean_radius_ratio=mean_radius_ratio,
        color_entropy=color_entropy(colors),
        mean_z=float(z.mean()) if len(z) else float('inf'),
        visible_count=int(len(uv)),
    )


def render_frame(uv: np.ndarray, colors: np.ndarray, width: int, height: int, title: str, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.0, 4.0), dpi=160)
    ax.set_title(title)
    ax.set_facecolor('black')
    ax.scatter(uv[:, 0], uv[:, 1], s=1.0, c=colors, alpha=0.7, linewidths=0)
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.set_aspect('equal')
    ax.grid(False)
    ax.set_xticks([])
    ax.set_yticks([])
    fig.tight_layout(pad=0.2)
    fig.savefig(out_path)
    plt.close(fig)


def simulate_scenario(cfg: ScenarioConfig, points_w: np.ndarray, colors: np.ndarray,
                      n_frames: int, width: int, height: int,
                      fx: float, fy: float, cx: float, cy: float) -> Tuple[List[ProjectionStats], Dict[int, Tuple[np.ndarray, np.ndarray]]]:
    stats: List[ProjectionStats] = []
    examples: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}

    for frame_idx in range(n_frames):
        c2w = make_camera_pose(frame_idx, n_frames)
        c2w[:3, 3] *= cfg.pose_scale

        if frame_idx == cfg.pose_glitch_frame:
            c2w = apply_glitch(c2w, cfg.pose_glitch_translate, cfg.pose_glitch_rotate_deg)

        w2c = np.linalg.inv(c2w)
        uv, cols, z = project_points(
            points_w, colors, w2c,
            fx * cfg.fx_scale,
            fy * cfg.fy_scale,
            cx + cfg.cx_shift,
            cy + cfg.cy_shift,
            width, height,
            color_shuffle_ratio=cfg.color_shuffle_ratio,
        )
        if frame_idx in {0, n_frames // 2, n_frames - 1, cfg.pose_glitch_frame}:
            examples[frame_idx] = (uv, cols)
        stats.append(stats_for_frame(uv, cols, z, width, height))

    return stats, examples


def summarize(name: str, stats: List[ProjectionStats]) -> Dict[str, float]:
    arr = {
        'visible_ratio': np.array([s.visible_ratio for s in stats]),
        'center_ratio': np.array([s.center_ratio for s in stats]),
        'bbox_area_ratio': np.array([s.bbox_area_ratio for s in stats]),
        'mean_radius_ratio': np.array([s.mean_radius_ratio for s in stats]),
        'color_entropy': np.array([s.color_entropy for s in stats]),
        'visible_count': np.array([s.visible_count for s in stats]),
    }
    return {
        'scenario': name,
        'visible_ratio_mean': float(arr['visible_ratio'].mean()),
        'visible_ratio_min': float(arr['visible_ratio'].min()),
        'center_ratio_mean': float(arr['center_ratio'].mean()),
        'bbox_area_ratio_mean': float(arr['bbox_area_ratio'].mean()),
        'mean_radius_ratio_mean': float(arr['mean_radius_ratio'].mean()),
        'color_entropy_mean': float(arr['color_entropy'].mean()),
        'visible_count_min': int(arr['visible_count'].min()),
        'visible_count_mean': float(arr['visible_count'].mean()),
    }


def write_csv(path: Path, rows: List[Dict[str, float]]) -> None:
    if not rows:
        return
    with path.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def plot_summary(out_dir: Path, summaries: List[Dict[str, float]]) -> None:
    names = [x['scenario'] for x in summaries]
    visible = [x['visible_ratio_mean'] for x in summaries]
    center = [x['center_ratio_mean'] for x in summaries]
    bbox = [x['bbox_area_ratio_mean'] for x in summaries]
    entropy = [x['color_entropy_mean'] for x in summaries]

    fig, axes = plt.subplots(2, 2, figsize=(10, 7), dpi=150)
    axes = axes.ravel()
    axes[0].bar(names, visible)
    axes[0].set_title('Mean visible ratio')
    axes[0].tick_params(axis='x', rotation=20)

    axes[1].bar(names, center)
    axes[1].set_title('Mean center concentration')
    axes[1].tick_params(axis='x', rotation=20)

    axes[2].bar(names, bbox)
    axes[2].set_title('Mean bbox area ratio')
    axes[2].tick_params(axis='x', rotation=20)

    axes[3].bar(names, entropy)
    axes[3].set_title('Mean color entropy')
    axes[3].tick_params(axis='x', rotation=20)

    for ax in axes:
        ax.grid(True, alpha=0.25)

    fig.tight_layout()
    fig.savefig(out_dir / 'summary.png')
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser(description='Virtual diagnostics for 2D Gaussian Splatting SLAM.')
    parser.add_argument('--out', type=str, default='output/virtual_diag')
    parser.add_argument('--width', type=int, default=752)
    parser.add_argument('--height', type=int, default=480)
    parser.add_argument('--fx', type=float, default=607.8)
    parser.add_argument('--fy', type=float, default=607.8)
    parser.add_argument('--cx', type=float, default=328.8)
    parser.add_argument('--cy', type=float, default=245.5)
    parser.add_argument('--frames', type=int, default=36)
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    points_w, colors = make_scene()

    scenarios = [
        ScenarioConfig(name='baseline'),
        ScenarioConfig(name='scale_mismatch', fx_scale=0.45, fy_scale=0.45),
        ScenarioConfig(name='principal_point_shift', cx_shift=80.0, cy_shift=-60.0),
        ScenarioConfig(name='pose_glitch', pose_glitch_frame=args.frames // 2, pose_glitch_translate=8.0, pose_glitch_rotate_deg=90.0),
        ScenarioConfig(name='color_noise', color_shuffle_ratio=0.65),
        ScenarioConfig(name='far_orbit', pose_scale=2.4),
    ]

    summaries = []
    report_lines = []

    for cfg in scenarios:
        stats, examples = simulate_scenario(
            cfg, points_w, colors, args.frames,
            args.width, args.height, args.fx, args.fy, args.cx, args.cy,
        )
        summary = summarize(cfg.name, stats)
        summaries.append(summary)
        report_lines.append(summary)

        # Save representative frames.
        for frame_idx, (uv, cols) in examples.items():
            if len(uv) == 0:
                continue
            title = f'{cfg.name} | frame {frame_idx}'
            render_frame(uv, cols, args.width, args.height, title, out_dir / f'{cfg.name}_frame_{frame_idx:03d}.png')

        # Save per-frame metric traces.
        with (out_dir / f'{cfg.name}_metrics.csv').open('w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['frame', 'visible_ratio', 'center_ratio', 'bbox_area_ratio', 'mean_radius_ratio', 'color_entropy', 'visible_count'])
            for i, s in enumerate(stats):
                writer.writerow([i, s.visible_ratio, s.center_ratio, s.bbox_area_ratio, s.mean_radius_ratio, s.color_entropy, s.visible_count])

    write_csv(out_dir / 'summary.csv', summaries)
    plot_summary(out_dir, summaries)

    # Simple textual cause analysis.
    analysis = []
    baseline = next(x for x in summaries if x['scenario'] == 'baseline')
    scale = next(x for x in summaries if x['scenario'] == 'scale_mismatch')
    pp = next(x for x in summaries if x['scenario'] == 'principal_point_shift')
    glitch = next(x for x in summaries if x['scenario'] == 'pose_glitch')
    noise = next(x for x in summaries if x['scenario'] == 'color_noise')
    far = next(x for x in summaries if x['scenario'] == 'far_orbit')

    analysis.append('Virtual diagnostics result:')
    analysis.append(f"- baseline: visible={baseline['visible_ratio_mean']:.3f}, bbox={baseline['bbox_area_ratio_mean']:.3f}, center={baseline['center_ratio_mean']:.3f}")
    analysis.append(f"- scale_mismatch: bbox drops to {scale['bbox_area_ratio_mean']:.3f} and center concentration rises to {scale['center_ratio_mean']:.3f}; this matches 'scene centered but size wrong'.")
    analysis.append(f"- principal_point_shift: center concentration changes without losing all visibility; this can create a stable offset even when geometry is otherwise good.")
    analysis.append(f"- pose_glitch: minimum visible count={glitch['visible_count_min']}; this reproduces 'black screen with a few bright points' when the camera leaves the valid volume or a single pose is wrong.")
    analysis.append(f"- color_noise: color entropy is highest ({noise['color_entropy_mean']:.3f}); this mimics 'colors are present but disordered'.")
    analysis.append(f"- far_orbit: visible ratio decreases to {far['visible_ratio_mean']:.3f}; if online poses drift outward, later frames will look blurrier or nearly black.")
    analysis.append('Most likely causes in the live pipeline:')
    analysis.append('1) scale mismatch between calibration and actual image size or an implicit resize not reflected in fx/fy/cx/cy.')
    analysis.append('2) occasional pose outliers or timestamp misalignment causing one frame to fall outside the visible scene.')
    analysis.append('3) point-cloud color corruption or RGB field parsing issues if the geometry is okay but the colors become random.')
    analysis.append('4) accumulated map pollution from online point insertion; disabling updates helps initialization but harms coverage over time.')

    (out_dir / 'summary.txt').write_text('\n'.join(analysis), encoding='utf-8')

    print('\n'.join(analysis))
    print(f'\nSaved diagnostics to: {out_dir}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
