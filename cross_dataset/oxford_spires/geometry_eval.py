"""TLS surface geometry evaluation (CPU) with the CROSS-D1 frozen settings.

Pre-registered (before any reconstruction is inspected):

* alpha >= 0.5, expected depth in [0.3, 60] m, pixel stride 2
* recon surface = back-projected depth maps (never Gaussian-centre PLY)
* both clouds voxel-downsampled at 0.02 m in the common ROI
* common ROI = points within 25 m of the nearest *training-reference* trajectory
  pose (GT or fixed training-side reference; never chosen from prediction quality)
* accuracy = mean recon->TLS nearest distance, completeness = TLS->recon mean
* precision/recall/F1 at 0.05 m and 0.10 m (official Oxford definition)
* chamfer_mean_m = (accuracy + completeness) / 2, metres (not squared)

The module is deliberately numpy/scipy-only for the TLS side so the 64.6M-point
1 cm cloud can be streamed and cropped without holding multiple float64 copies.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

PCD_FIELDS = ("x", "y", "z")


def read_pcd_header(path: Path) -> dict:
    hdr = {}
    with open(path, "rb") as f:
        while True:
            line = f.readline()
            if not line:
                raise RuntimeError("unexpected EOF in PCD header")
            txt = line.decode("ascii", "replace").strip()
            if not txt or txt.startswith("#"):
                continue
            key, _, val = txt.partition(" ")
            hdr[key.upper()] = val
            if key.upper() == "DATA":
                hdr["_data_offset"] = f.tell()
                break
    hdr["width"] = int(hdr["WIDTH"])
    hdr["height"] = int(hdr["HEIGHT"])
    hdr["points"] = int(hdr["POINTS"])
    hdr["fields"] = hdr["FIELDS"].split()
    hdr["sizes"] = [int(x) for x in hdr["SIZE"].split()]
    hdr["types"] = hdr["TYPE"].split()
    hdr["counts"] = [int(x) for x in hdr["COUNT"].split()]
    hdr["data"] = hdr["DATA"]
    hdr["stride"] = sum(s * c for s, c in zip(hdr["sizes"], hdr["counts"]))
    return hdr


def load_pcd_xyz_roi(path: Path, bbox=None, chunk_points: int = 2_000_000) -> dict:
    """Stream a binary PCD and return xyz (float32) inside *bbox*.

    Only one chunk (<= ~48 MB for the 24-byte/point TLS file) is materialised at
    a time, so the 64.6M-point TLS cloud never coexists with several full copies.
    """
    hdr = read_pcd_header(path)
    if hdr["data"] != "binary":
        raise NotImplementedError(f"only DATA binary supported, got {hdr['data']}")
    fields = hdr["fields"]
    sizes = hdr["sizes"]
    types = hdr["types"]
    counts = hdr["counts"]
    offsets = {}
    off = 0
    for f, s, t, c in zip(fields, sizes, types, counts):
        offsets[f] = (off, s, t, c)
        off += s * c
    stride = off
    for f in PCD_FIELDS:
        if f not in offsets or offsets[f][1] != 4 or offsets[f][2] != "F":
            raise ValueError(f"expected float32 field {f}, header={hdr['fields']}")
    xyz_off = [offsets[f][0] for f in PCD_FIELDS]
    n = hdr["points"]
    dt = np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4")])
    out = []
    kept = 0
    total = 0
    with open(path, "rb") as f:
        f.seek(hdr["_data_offset"])
        remaining = n
        while remaining:
            m = min(chunk_points, remaining)
            buf = f.read(m * stride)
            if len(buf) != m * stride:
                raise RuntimeError("short PCD read")
            raw = np.frombuffer(buf, dtype=np.uint8).reshape(m, stride)
            xyz = np.empty(m, dtype=dt)
            for k, o in enumerate(xyz_off):
                xyz[PCD_FIELDS[k]] = raw[:, o:o + 4].copy().view("<f4").ravel()
            p = np.stack([xyz["x"], xyz["y"], xyz["z"]], axis=1)
            good = np.isfinite(p).all(1)
            if bbox is not None:
                (x0, x1), (y0, y1), (z0, z1) = bbox
                good &= (p[:, 0] >= x0) & (p[:, 0] <= x1) & (p[:, 1] >= y0) & (p[:, 1] <= y1) & (p[:, 2] >= z0) & (p[:, 2] <= z1)
            out.append(p[good])
            kept += int(good.sum())
            total += m
            remaining -= m
    pts = np.concatenate(out, axis=0) if out else np.zeros((0, 3), np.float32)
    return {"xyz": pts, "header": {k: v for k, v in hdr.items() if not k.startswith("_")},
            "read_points": total, "kept_points": kept}


def voxel_downsample(points: np.ndarray, voxel: float) -> dict:
    """Deterministic voxel grid mean. Returns points and counts (before/after)."""
    p = np.asarray(points, dtype=np.float64)
    if len(p) == 0:
        return {"points": p.reshape(0, 3), "before": 0, "after": 0}
    keys = np.floor(p / voxel).astype(np.int64)
    # unique rows + inverse
    _, inv = np.unique(keys, axis=0, return_inverse=True)
    inv = inv.ravel()
    counts = np.bincount(inv)
    out = np.zeros((len(counts), 3), dtype=np.float64)
    for k in range(3):
        out[:, k] = np.bincount(inv, weights=p[:, k])
    out /= counts[:, None]
    return {"points": out, "before": len(p), "after": len(out), "voxel_m": voxel}


def crop_roi(points: np.ndarray, ref_poses_xyz: np.ndarray, radius: float) -> dict:
    """Keep points within *radius* of any reference trajectory position.

    The reference must be a training-side trajectory (never the reconstruction).
    """
    from scipy.spatial import cKDTree

    p = np.asarray(points, dtype=np.float64)
    ref = np.asarray(ref_poses_xyz, dtype=np.float64)
    if len(p) == 0 or len(ref) == 0:
        return {"points": p, "before": len(p), "after": 0, "radius_m": radius}
    tree = cKDTree(ref)
    d, _ = tree.query(p, k=1, workers=-1)
    keep = d <= radius
    return {"points": p[keep], "before": len(p), "after": int(keep.sum()), "radius_m": radius}


def point_metrics(recon: np.ndarray, tls: np.ndarray, thresholds=(0.05, 0.10)) -> dict:
    """Official Oxford-style surface metrics between two point sets (metres)."""
    from scipy.spatial import cKDTree

    r = np.asarray(recon, dtype=np.float64)
    t = np.asarray(tls, dtype=np.float64)
    out = {"recon_points": len(r), "tls_points": len(t)}
    if len(r) == 0 or len(t) == 0:
        out.update({
            "accuracy_m": None, "completeness_m": None, "chamfer_mean_m": None,
            "note": "empty cloud: F1=0 by the pre-registered empty-recon rule",
        })
        for th in thresholds:
            out[f"precision@{th:.2f}"] = 0.0
            out[f"recall@{th:.2f}"] = 0.0
            out[f"f1@{th:.2f}"] = 0.0
            out[f"matched@{th:.2f}"] = 0
        out["empty"] = True
        return out
    tr = cKDTree(t)
    rt = cKDTree(r)
    d_rec, _ = tr.query(r, k=1, workers=-1)
    d_tls, _ = rt.query(t, k=1, workers=-1)
    out.update({
        "accuracy_m": float(d_rec.mean()),
        "completeness_m": float(d_tls.mean()),
        "chamfer_mean_m": float((d_rec.mean() + d_tls.mean()) / 2.0),
        "accuracy_median_m": float(np.median(d_rec)),
        "completeness_median_m": float(np.median(d_tls)),
        "accuracy_p95_m": float(np.percentile(d_rec, 95)),
        "completeness_p95_m": float(np.percentile(d_tls, 95)),
    })
    for th in thresholds:
        p = float((d_rec <= th).mean())
        rc = float((d_tls <= th).mean())
        out[f"precision@{th:.2f}"] = p
        out[f"recall@{th:.2f}"] = rc
        out[f"f1@{th:.2f}"] = 0.0 if (p + rc) == 0 else 2 * p * rc / (p + rc)
        out[f"matched@{th:.2f}"] = int((d_rec <= th).sum())
    out["empty"] = False
    return out


def save_metrics(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))
