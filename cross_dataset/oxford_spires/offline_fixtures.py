"""Offline fixtures: camera-model cross-check and raw PointCloud2 filter replay.

1. Resample the source fisheye frame and the official de-warped frame to the
   same frozen virtual rays and *compare their photometric difference*.  This
   does not validate or refute that the two camera models share the same optical
   axis; the geometric chain requires independent evidence (feature correspondence,
   edge reprojection residuals, or a documented de-warp/calibration source).
2. Apply exactly the C++ xt32_handler filtering rules to one raw scan offline
   (no ROS replay) to count how many points the frontend should have produced.
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "cross_dataset" / "oxford_spires"
sys.path.insert(0, str(ROOT))

from cross_dataset.oxford_spires import projection  # noqa: E402
from cross_dataset.oxford_spires.projection import Fisheye  # noqa: E402

SENSOR = dict(fx=698.1692094914263, fy=698.5147584873237, cx=712.7646767255006,
              cy=560.5751284820508, k1=-0.04114225009462773, k2=-0.002421765984053725,
              k3=0.003400355152679783, k4=-0.0018518822347983275, w=1440, h=1080)
OFFICIAL_FL = dict(fx=699.3743, fy=698.0469, cx=712.8730, cy=559.5695,
                   k1=-0.04128087844961968, k2=0.0006219036160906912,
                   k3=-0.0009998671538287006, k4=-8.250639409450494e-05, w=1440, h=1080)


def fish(d):
    return Fisheye(d["fx"], d["fy"], d["cx"], d["cy"], d["k1"], d["k2"], d["k3"], d["k4"], d["w"], d["h"])


def psnr(a, b, peak=255.0):
    """PSNR for images in [0, peak].  peak is explicit (no hidden [0,1] assumption).

    The first version of this fixture omitted the peak and therefore printed
    PSNR values that were 20*log10(255) = 48.13080361 dB too low.  The historical
    offline_fixtures.json is kept as-is; see offline_fixtures_errata.json.
    """
    mse = np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2)
    if mse == 0.0:
        return float("inf")
    return float(10.0 * np.log10((peak * peak) / mse))


def camera_check():
    frame = "1710256664.928855"
    src = np.asarray(Image.open(OUT / "frames_probe" / f"cam0_{frame}.jpg").convert("RGB"))
    off = np.asarray(Image.open(OUT / "assets" / "nvs" / "nvs_keble_04" / "images_train_eval" /
                               "alphasense_driver_ros_cam0_debayered_image_compressed" /
                               "train_1710256664.928854835.jpg").convert("RGB"))
    K = {"fl_x": 268.02164569777403, "fl_y": 267.82853180414884, "cx": 496.018117564217,
         "cy": 275.8936746214594, "w": 1000, "h": 534}
    v_off, m_off = projection.resample_to_virtual(off, "pinhole", K=K)
    res = {"source_shape": list(src.shape), "official_shape": list(off.shape),
           "virtual_valid_official": int(m_off.sum())}
    for name, params in (("sensor_yaml", SENSOR), ("official_fastlivo", OFFICIAL_FL)):
        v_src, m_src = projection.resample_to_virtual(src, "fisheye", fisheye=fish(params))
        d = np.abs(v_src - v_off)
        res[name] = {"virtual_valid_source": int(m_src.sum()), "mean_abs_diff": float(d.mean()),
                     "psnr_vs_official_virtual": psnr(v_src, v_off),
                     "median_abs_diff": float(np.median(d))}
    # a pure 1-pixel shift sensitivity reference (how much PSNR a small misalignment costs)
    sh = np.roll(v_off, 1, axis=1)
    res["one_pixel_shift_psnr_reference"] = psnr(sh, v_off)
    return res


def lidar_check():
    meta = json.loads((OUT / "frames_probe" / "lidar_meta.json").read_text()) if (OUT / "frames_probe" / "lidar_meta.json").exists() else None
    raw = np.fromfile(OUT / "frames_probe" / "lidar_first.bin", dtype=np.uint8)
    # fields/stride from the probe file
    probe = json.loads((OUT / "bag_probe.json").read_text())
    fields = probe["samples"]["/hesai/pandar"][0]["fields"]
    step = probe["samples"]["/hesai/pandar"][0]["point_step"]
    n = len(raw) // step
    buf = raw[: n * step].reshape(n, step)
    xyz = np.stack([buf[:, 0:4].copy().view("<f4").ravel(),
                    buf[:, 4:8].copy().view("<f4").ravel(),
                    buf[:, 8:12].copy().view("<f4").ravel()], 1)
    ts = buf[:, 24:32].copy().view("<f8").ravel()
    ring = buf[:, 32:34].copy().view("<u2").ravel()
    blind = 1.0
    r2 = (xyz ** 2).sum(1)
    keep_blind = r2 > blind * blind
    keep_ring = ring < 64
    keep = keep_blind & keep_ring
    head = ts[0]
    curv = (ts - head) * 1000.0
    return {
        "points": int(n), "stride": step, "fields": [f["name"] for f in fields],
        "ring_min": int(ring.min()), "ring_max": int(ring.max()), "ring_unique": int(len(np.unique(ring))),
        "ts_head": float(head), "ts_min": float(ts.min()), "ts_max": float(ts.max()),
        "ts_last_minus_head_sec": float(ts[-1] - head),
        "given_offset_time_would_be": bool(ts[-1] > 0),
        "curvature_ms_min": float(curv.min()), "curvature_ms_max": float(curv.max()),
        "drop_blind": int((~keep_blind).sum()), "drop_ring_ge_64": int((~keep_ring).sum()),
        "expected_pl_surf_points": int(keep.sum()),
    }


def main():
    out = {"schema": "cross-d1-offline-fixtures-v1",
           "camera_crosscheck": camera_check(), "lidar_filter_replay": lidar_check()}
    p = OUT / "offline_fixtures.json"
    p.write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
