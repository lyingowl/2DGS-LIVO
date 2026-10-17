#!/usr/bin/env python3
"""
C-PILOT-1: Extract 15 frames from D-01 (kf150-290, every 10th frame) for R-B-PILOT testing.

Extracts RGB images and sparse LiDAR depth maps from run_002 keyframes.
"""

import numpy as np
from PIL import Image
import json
from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.cm as cm


def extract_frame_data(keyframe_path):
    """Load RGB and sparse depth from a keyframe NPZ file."""
    data = np.load(keyframe_path)

    # Extract RGB image (key is 'image', not 'rgb')
    rgb = data['image']  # Shape: (H, W, 3), dtype uint8

    # Extract sparse LiDAR depth
    lidar_depth = data['lidar_depth']  # Shape: (H, W), dtype float32

    # Convert inf to 0 (standard sparse depth format: 0 = invalid)
    lidar_depth = np.where(np.isfinite(lidar_depth), lidar_depth, 0.0)

    return rgb, lidar_depth


def save_depth_visualization(depth_map, output_path, vmin=0, vmax=10):
    """Save depth map as colormap PNG for visual inspection."""
    # Create figure without axes
    fig, ax = plt.subplots(figsize=(10, 7.5), dpi=80)
    ax.axis('off')

    # Plot depth with colormap (turbo for better visibility)
    masked_depth = np.ma.masked_where(depth_map == 0, depth_map)
    im = ax.imshow(masked_depth, cmap='turbo', vmin=vmin, vmax=vmax)

    # Add colorbar
    cbar = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cbar.set_label('Depth (m)', rotation=270, labelpad=15)

    plt.tight_layout(pad=0)
    plt.savefig(output_path, bbox_inches='tight', pad_inches=0.1)
    plt.close()


def main():
    # Paths
    run_002_dir = Path('/home/zcyf/Project/2d-gaussian-splatting/output/record_run_v2/recordings/run_002')
    keyframes_dir = run_002_dir / 'keyframes'

    output_dir = Path('/home/zcyf/Project/2d-gaussian-splatting/output/rb_pilot/input_data')
    output_dir.mkdir(parents=True, exist_ok=True)

    # Frame IDs: kf150, 160, ..., 290 (every 10 frames)
    frame_ids = list(range(150, 300, 10))

    print(f"Extracting {len(frame_ids)} frames from D-01 (kf150-290, stride=10)")
    print(f"Output directory: {output_dir}")
    print()

    results = []
    depth_stats_all = []

    for frame_id in frame_ids:
        keyframe_path = keyframes_dir / f'{frame_id:06d}.npz'

        if not keyframe_path.exists():
            print(f"ERROR: kf{frame_id:03d} not found at {keyframe_path}")
            continue

        # Extract data
        rgb, lidar_depth = extract_frame_data(keyframe_path)

        # Save RGB as PNG
        rgb_output = output_dir / f'kf{frame_id:03d}_rgb.png'
        Image.fromarray(rgb).save(rgb_output)

        # Save sparse depth as NPY (raw data for model input)
        sparse_output_npy = output_dir / f'kf{frame_id:03d}_sparse.npy'
        np.save(sparse_output_npy, lidar_depth)

        # Save sparse depth visualization PNG
        sparse_output_png = output_dir / f'kf{frame_id:03d}_sparse.png'
        save_depth_visualization(lidar_depth, sparse_output_png)

        # Compute statistics
        valid_mask = lidar_depth > 0
        num_valid = valid_mask.sum()
        coverage = num_valid / lidar_depth.size

        if num_valid > 0:
            depth_mean = lidar_depth[valid_mask].mean()
            depth_min = lidar_depth[valid_mask].min()
            depth_max = lidar_depth[valid_mask].max()
        else:
            depth_mean = depth_min = depth_max = 0.0

        depth_stats_all.append(num_valid)

        results.append({
            'frame_id': int(frame_id),
            'source_path': str(keyframe_path),
            'rgb_shape': list(rgb.shape),
            'depth_shape': list(lidar_depth.shape),
            'num_valid_points': int(num_valid),
            'coverage': float(coverage),
            'depth_mean': float(depth_mean),
            'depth_min': float(depth_min),
            'depth_max': float(depth_max)
        })

        print(f"✓ kf{frame_id:03d}: {num_valid:5d} points ({coverage:.3%}), "
              f"depth={depth_mean:.2f}m (range: {depth_min:.2f}-{depth_max:.2f}m)")

    # Generate metadata JSON
    metadata = {
        'dataset': 'M3DGR Dynamic01',
        'run': 'run_002',
        'frame_range': 'kf150-290',
        'sample_stride': 10,
        'num_frames': len(results),
        'frame_ids': frame_ids,
        'resolution': [240, 320],
        'source_paths': {str(r['frame_id']): r['source_path'] for r in results},
        'per_frame_stats': results
    }

    metadata_path = output_dir / 'metadata.json'
    with open(metadata_path, 'w') as f:
        json.dump(metadata, f, indent=2)

    # Summary statistics
    print()
    print("=" * 60)
    print("EXTRACTION SUMMARY")
    print("=" * 60)
    print(f"Total frames extracted: {len(results)}")
    print(f"Resolution: 320×240")
    print(f"Valid LiDAR points per frame:")
    print(f"  Mean: {np.mean(depth_stats_all):.0f}")
    print(f"  Min:  {np.min(depth_stats_all):.0f}")
    print(f"  Max:  {np.max(depth_stats_all):.0f}")
    print(f"  Median: {np.median(depth_stats_all):.0f}")
    print()
    print(f"Output directory: {output_dir}")
    print(f"Metadata saved to: {metadata_path}")
    print()

    # Verification checklist
    print("VERIFICATION CHECKLIST:")
    rgb_files = list(output_dir.glob('kf*_rgb.png'))
    npy_files = list(output_dir.glob('kf*_sparse.npy'))
    png_viz_files = list(output_dir.glob('kf*_sparse.png'))

    print(f"  [{'✓' if len(rgb_files) == 15 else '✗'}] 15 RGB PNGs exist: {len(rgb_files)}/15")
    print(f"  [{'✓' if len(npy_files) == 15 else '✗'}] 15 sparse NPY files exist: {len(npy_files)}/15")
    print(f"  [{'✓' if len(png_viz_files) == 15 else '✗'}] 15 sparse PNG visualizations exist: {len(png_viz_files)}/15")
    print(f"  [{'✓' if all(r['num_valid_points'] > 0 for r in results) else '✗'}] All frames have non-zero LiDAR points")
    print(f"  [{'✓' if metadata_path.exists() else '✗'}] metadata.json exists")
    print()

    if len(results) == 15 and all(r['num_valid_points'] > 0 for r in results):
        print("✓ C-PILOT-1 DATA PREPARATION COMPLETE")
    else:
        print("✗ WARNING: Some frames missing or have no LiDAR points")


if __name__ == '__main__':
    main()
