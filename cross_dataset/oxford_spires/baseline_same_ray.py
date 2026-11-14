"""CPU-only same-virtual-ray recomputation of the official Splatfacto panels.

The released `results_trained_models_keble.zip` renders are nerfstudio v1.1.4
`eval_img_*.png` panels: `torch.cat([gt, pred], dim=1)` at 1000x534, left=GT.
We verified every cam0 panel against the released GT image.  Here we

1. report the cam0-subset full-resolution PSNR/SSIM from the two halves as a
   cam0 subset versus published 3-camera aggregate comparison (it does NOT
   reproduce the published aggregate and does NOT prove panel decomposition;
   panel identity is supported independently by the left-half GT match), and
2. resample GT and prediction to the frozen virtual 320x240 rays (same K as the
   planned system evaluation) and recompute PSNR/SSIM there.

This is a *baseline* arm only; it uses no 2DGS model, no GPU, and does not claim
same-protocol SOTA (official training is full-resolution, 3 cameras, 5000 iters,
offline).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "cross_dataset" / "oxford_spires"
RENDERS = OUT / "assets" / "official_baseline" / "renders"
NVS = OUT / "assets" / "nvs" / "nvs_keble_04"
sys.path.insert(0, str(ROOT))

from cross_dataset.oxford_spires import identity, projection  # noqa: E402
from utils.loss_utils import ssim as torch_ssim  # noqa: E402


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    mse = float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2)) / (255.0 ** 2)
    return -10.0 * np.log10(max(mse, 1e-20))


def ssim_np(a: np.ndarray, b: np.ndarray) -> float:
    x = torch.from_numpy(a.astype(np.float32) / 255.0).permute(2, 0, 1)[None]
    y = torch.from_numpy(b.astype(np.float32) / 255.0).permute(2, 0, 1)[None]
    with torch.no_grad():
        return float(torch_ssim(x, y).item())


def main():
    m = identity.build_identity_manifest(("cam0",))
    report = {"schema": "cross-d1-official-baseline-same-ray-v2", "sets": {},
              "naming_erratum_v2": {
                  "note": "full_res_reproduction_error/proves/reproduce are deprecated over-strong names",
                  "renamed": {"full_res_reproduction_error": "cam0_subset_versus_published_aggregate",
                              "full_res": "cam0_subset_full_res_1000x534",
                              "virtual_320x240": "cam0_subset_virtual_320x240"},
                  "interpretation": {"psnr": "cam0 subset vs published 3-camera aggregate; subset/implementation/quantisation not decomposed, not evidence that cam0 is easier",
                                     "ssim": "report PSNR and SSIM separately; out PSNR > in PSNR while out SSIM < in SSIM",
                                     "lpips": "NOT MEASURED"},
                  "compatibility": "full_res_reproduction_error and full_res keys are kept for compatibility and marked deprecated"},
              "deprecated_fields": ["full_res_reproduction_error", "sets.*.full_res"],
              }
    for split, sub in (("in", "splatfacto_in"), ("out", "splatfacto_out")):
        cam0 = [e for e in m["sets"][split] if e["camera"] == "cam0"]
        rows = []
        for e in cam0:
            f = next((RENDERS / sub).rglob(f"eval_img_{e['panel_index']:04d}.png"))
            a = np.asarray(Image.open(f).convert("RGB"))
            h, w = a.shape[:2]
            gt_full, pred_full = a[:, : w // 2], a[:, w // 2:]
            gt_v, mask = projection.resample_to_virtual(gt_full, "pinhole", K=e["K"])
            pr_v, _ = projection.resample_to_virtual(pred_full, "pinhole", K=e["K"])
            gt_v = np.clip(gt_v, 0, 255)
            pr_v = np.clip(pr_v, 0, 255)
            rows.append({
                "panel_index": e["panel_index"],
                "timestamp": e["timestamp"],
                "identity": e["file_path"],
                "valid_pixels": int(mask.sum()),
                "full_psnr": psnr(gt_full, pred_full),
                "full_ssim": ssim_np(gt_full, pred_full),
                "virtual_psnr": psnr(gt_v, pr_v),
                "virtual_ssim": ssim_np(gt_v, pr_v),
            })
        def mean(k):
            return float(np.mean([r[k] for r in rows]))
        report["sets"][split] = {
            "n": len(rows),
            "full_res": {"psnr": mean("full_psnr"), "ssim": mean("full_ssim")},
            "virtual_320x240": {"psnr": mean("virtual_psnr"), "ssim": mean("virtual_ssim")},
            "rows": rows,
        }
    # compare with the released eval_results.json
    official = {}
    for split, sub in (("in", "splatfacto-in"), ("out", "splatfacto-out")):
        p = next((OUT / "assets" / "official_baseline").glob(f"trained_models__{sub}-*__eval_results.json"))
        official[split] = json.loads(p.read_text())["results"]
    report["published"] = official
    # deprecated compatibility key: same numbers, historical name kept
    report["full_res_reproduction_error"] = {
        k: {"psnr": report["sets"][k]["full_res"]["psnr"] - official[k]["psnr"],
            "ssim": report["sets"][k]["full_res"]["ssim"] - official[k]["ssim"]}
        for k in ("in", "out")
    }
    report["cam0_subset_versus_published_aggregate"] = report["full_res_reproduction_error"]
    for _s in ("in", "out"):
        report["sets"][_s]["cam0_subset_full_res_1000x534"] = report["sets"][_s]["full_res"]
        report["sets"][_s]["cam0_subset_virtual_320x240"] = report["sets"][_s]["virtual_320x240"]
    d_in = report["sets"]["in"]["cam0_subset_virtual_320x240"]["psnr"] - report["sets"]["out"]["cam0_subset_virtual_320x240"]["psnr"]
    d_pub = official["in"]["psnr"] - official["out"]["psnr"]
    report["delta_in_minus_out_db"] = {"same_ray_virtual": d_in, "published_full_res": d_pub}
    report["caveats"] = [
        "official training: 3 cameras, 1000x534 de-warped images, 5000 iters, offline; not our 140 s single-cam 320x240 causal run",
        "virtual values resample an already-rendered image; small resampling bias vs rendering at the virtual rays",
        "cam0-only subset of the official multi-camera metric",
    ]
    path = OUT / "eval" / "official_baseline_same_ray.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2))
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in report["sets"].items()}, indent=1))
    print("delta", report["delta_in_minus_out_db"])
    print("cam0 subset vs published aggregate (NOT a reproduction error)",
          report["cam0_subset_versus_published_aggregate"])


if __name__ == "__main__":
    main()
