"""CPU TLS preprocessing for CROSS-D1 (no reconstruction, no GPU).

Frozen before any predicted surface exists:
* reference trajectory = official GT-tum positions inside the source window
  [bag_start, bag_start + 140 s] (training-side reference, never prediction)
* common ROI = points within 25 m of the nearest reference position
* voxel = 0.02 m on both TLS and reconstructed clouds
* TLS = official `merged-cloud-1cm.pcd`, streamed in 2M-point chunks; only the
  cropped float32 xyz is retained (the 64.6M-point raw cloud + a full KD tree
  never coexist).

Outputs geometry/tls_roi_voxel002.npy and geometry/tls_prepare.json with the
pre/post counts and density.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "cross_dataset" / "oxford_spires"
TLS = OUT / "assets" / "downloads" / "merged-cloud-1cm.pcd"
GT = OUT / "assets" / "downloads" / "gt-tum.txt"
BAG_START = 1710256665.0026193
WINDOW_SEC = 140.0
ROI_RADIUS_M = 25.0
VOXEL_M = 0.02

sys.path.insert(0, str(ROOT))
from cross_dataset.oxford_spires import geometry_eval  # noqa: E402


def main():
    t0 = time.time()
    hdr = geometry_eval.read_pcd_header(TLS)
    est_bytes = hdr["points"] * hdr["stride"]
    gt = np.loadtxt(GT)
    m = (gt[:, 0] >= BAG_START) & (gt[:, 0] <= BAG_START + WINDOW_SEC)
    ref = gt[m, 1:4].astype(np.float64)
    lo = ref.min(0) - ROI_RADIUS_M
    hi = ref.max(0) + ROI_RADIUS_M
    payload = {
        "schema": "cross-d1-tls-prepare-v1", "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "frozen": {"roi_radius_m": ROI_RADIUS_M, "voxel_m": VOXEL_M,
                   "reference": "official gt-tum positions in [bag_start, bag_start+140s]",
                   "reference_rows": int(m.sum()),
                   "reference_bbox_min": ref.min(0).tolist(), "reference_bbox_max": ref.max(0).tolist()},
        "pcd": {"path": str(TLS), "points": hdr["points"], "stride": hdr["stride"],
                "fields": hdr["fields"], "data": hdr["data"], "bytes": TLS.stat().st_size,
                "estimated_xyz_bytes_if_dense": est_bytes},
        "bbox_with_margin": [lo.tolist(), hi.tolist()],
    }
    p = geometry_eval.load_pcd_xyz_roi(TLS, bbox=((lo[0], hi[0]), (lo[1], hi[1]), (lo[2], hi[2])))
    payload["bbox_crop"] = {"read_points": p["read_points"], "kept_points": p["kept_points"],
                            "xyz_bytes": int(p["xyz"].nbytes)}
    roi = geometry_eval.crop_roi(p["xyz"], ref, ROI_RADIUS_M)
    payload["roi_crop"] = {"before": roi["before"], "after": roi["after"], "radius_m": ROI_RADIUS_M}
    vox = geometry_eval.voxel_downsample(roi["points"], VOXEL_M)
    payload["voxel"] = {"before": vox["before"], "after": vox["after"], "voxel_m": VOXEL_M}
    if vox["after"]:
        pts = vox["points"]
        payload["roi_extent_m"] = (pts.max(0) - pts.min(0)).tolist()
        payload["roi_density_points_per_m2"] = float(vox["after"] / max(
            (pts[:, 0].max() - pts[:, 0].min()) * (pts[:, 1].max() - pts[:, 1].min()), 1e-9))
    out = OUT / "geometry"
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "tls_roi_voxel002.npy", vox["points"].astype(np.float32))
    np.save(out / "reference_trajectory_140s.npy", ref.astype(np.float64))
    payload["outputs"] = {"tls_points": str(out / "tls_roi_voxel002.npy"),
                          "reference_trajectory": str(out / "reference_trajectory_140s.npy")}
    payload["wall_sec"] = round(time.time() - t0, 2)
    (out / "tls_prepare.json").write_text(json.dumps(payload, indent=2))
    print(json.dumps(payload, indent=1))


if __name__ == "__main__":
    main()
