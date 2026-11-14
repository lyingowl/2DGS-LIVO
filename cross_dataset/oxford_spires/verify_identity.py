"""Verify official Splatfacto panels against the released GT images, and write
the frozen virtual-ray coverage report + 9-image contact sheet.

No GPU, no network.  Reads only already-downloaded assets.
"""
from __future__ import annotations

import glob
import json
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import identity, projection

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "cross_dataset" / "oxford_spires"
NVS = OUT / "assets" / "nvs" / "nvs_keble_04"
RENDERS = OUT / "assets" / "official_baseline" / "renders"


def check_panel(panel_path: Path, gt_rel: str):
    a = np.asarray(Image.open(panel_path).convert("RGB"))
    h, w = a.shape[:2]
    left, right = a[:, : w // 2], a[:, w // 2:]
    gt = np.asarray(Image.open(NVS / gt_rel).convert("RGB"))
    if gt.shape != left.shape:
        return {"ok": False, "reason": f"shape {gt.shape} != {left.shape}"}
    diff = np.abs(gt.astype(np.int16) - left.astype(np.int16))
    return {
        "panel": panel_path.name,
        "panel_shape": [h, w],
        "gt_identity": gt_rel,
        "mean_abs": float(diff.mean()),
        "p99": float(np.percentile(diff, 99)),
        "max": int(diff.max()),
        "ok": bool(diff.mean() < 3.0 and np.percentile(diff, 99) <= 8),
        "prediction_half_mean": float(right.mean()),
    }


def main():
    m = identity.write_manifest(OUT / "identity_manifest.json")
    report = {"schema": "cross-d1-panel-verification-v1", "sets": {}}
    for split, sub in (("in", "splatfacto_in"), ("out", "splatfacto_out")):
        files = glob.glob(str(RENDERS / sub / "**" / "eval_img_*.png"), recursive=True)
        by_idx = {int(os.path.basename(f)[9:13]): f for f in files}
        cam0 = [e for e in m["sets"][split] if e["camera"] == "cam0"]
        rows = []
        for e in cam0:
            f = by_idx.get(e["panel_index"])
            if not f:
                rows.append({"panel": e["panel_index"], "ok": False, "reason": "panel missing"})
                continue
            rows.append(check_panel(Path(f), e["file_path"]))
        report["sets"][split] = {
            "cam0_panels": len(cam0),
            "panels_found": sum(1 for r in rows if "panel_shape" in r),
            "panels_ok": sum(1 for r in rows if r.get("ok")),
            "rows": rows,
        }
    (OUT / "identity_panel_verification.json").write_text(json.dumps(report, indent=2))

    # virtual-ray coverage against the official cam0 pinhole for in/out/train frames
    cov = {"schema": "cross-d1-projection-coverage-v1", "virtual": {
        "w": projection.VIRT_W, "h": projection.VIRT_H, "fx": projection.VIRT_FX, "fy": projection.VIRT_FY,
        "cx": projection.VIRT_CX, "cy": projection.VIRT_CY}}
    fish = projection.fisheye_from_sensor()
    uv_f, valid_f = projection.virtual_to_fisheye(fish)
    cov["source_fisheye"] = {
        "K": {"fx": fish.fx, "fy": fish.fy, "cx": fish.cx, "cy": fish.cy, "w": fish.width, "h": fish.height,
              "k": [fish.k1, fish.k2, fish.k3, fish.k4]},
        "valid_pixels": int(valid_f.sum()), "total": int(len(valid_f)),
        "mapped_u_range": [float(uv_f[:, 0].min()), float(uv_f[:, 0].max())],
        "mapped_v_range": [float(uv_f[:, 1].min()), float(uv_f[:, 1].max())],
    }
    tr = identity.official_split_indices()["train_frames"]
    Ks = {}
    for e in m["sets"]["in"] + m["sets"]["out"]:
        Ks[e["camera"]] = e["K"]
    Ks["train_cam0"] = next(f for f in tr if "_cam0_" in f["file_path"])
    out = {}
    for name, K in Ks.items():
        if name == "train_cam0":
            Kd = {k: K[k] for k in ("fl_x", "fl_y", "cx", "cy", "w", "h")}
        else:
            Kd = K
        uv, valid = projection.virtual_to_pinhole(Kd)
        out[name] = {"valid_pixels": int(valid.sum()), "total": int(len(valid)),
                     "u_range": [float(uv[:, 0].min()), float(uv[:, 0].max())],
                     "v_range": [float(uv[:, 1].min()), float(uv[:, 1].max())], "K": Kd}
    cov["official_pinhole"] = out
    all_valid = valid_f.all() and all(v["valid_pixels"] == v["total"] for v in out.values())
    cov["all_virtual_pixels_valid"] = bool(all_valid)
    cov["decision"] = ("no extra geometry mask layer needed; keep existing loss/scoring calls"
                       if all_valid else "emit per-frame geometry masks in projection/ and apply them")
    (OUT / "projection_coverage.json").write_text(json.dumps(cov, indent=2))

    # 9-image contact sheet: 3 in + 3 out + 3 train, official GT resampled to virtual rays
    picks = []
    for split in ("in", "out"):
        cam0 = [e for e in m["sets"][split] if e["camera"] == "cam0"]
        picks += [(f"{split}_panel{e['panel_index']}", e) for e in cam0[:: max(1, len(cam0) // 3)][:3]]
    tr_cam0 = [f for f in tr if "_cam0_" in f["file_path"]]
    for f in tr_cam0[:: max(1, len(tr_cam0) // 3)][:3]:
        picks.append(("train", {"file_path": f["file_path"], "K": {k: f[k] for k in ("fl_x", "fl_y", "cx", "cy", "w", "h")}}))
    sheet = Image.new("RGB", (320 * 3, 240 * 3 + 18 * 3), (0, 0, 0))
    dr = ImageDraw.Draw(sheet)
    for i, (label, e) in enumerate(picks[:9]):
        img = np.asarray(Image.open(NVS / e["file_path"]).convert("RGB"))
        v, mask = projection.resample_to_virtual(img, "pinhole", K=e["K"])
        tile = Image.fromarray(np.clip(v, 0, 255).astype(np.uint8))
        r, c = divmod(i, 3)
        sheet.paste(tile, (c * 320, r * (240 + 18) + 18))
        dr.text((c * 320 + 3, r * (240 + 18) + 4), f"{label} valid={int(mask.sum())}/{mask.size}", fill=(255, 255, 255))
    sheet_path = OUT / "projection" / "contactsheet_9_official.png"
    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_path)
    print(json.dumps({"panel_report": {k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in report["sets"].items()},
                      "coverage_all_valid": all_valid, "contactsheet": str(sheet_path)}, indent=1))


if __name__ == "__main__":
    main()
