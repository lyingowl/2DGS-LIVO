"""Targeted PSNR-dimension erratum for the camera cross-check (CPU, no images re-scored).

The original offline_fixtures.json used a peak-1 PSNR on 0..255 images.  This
script (a) preserves that JSON unchanged, (b) derives the corrected dB from the
stored values with the exact +20*log10(255) offset, and (c) runs three isolated
fixed-point cases for the repaired function.  It does NOT rerun the 128 panels,
the 14-test suite, or the TLS pass.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from .offline_fixtures import psnr

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "cross_dataset" / "oxford_spires"
PEAK = 255.0
OFFSET = 20.0 * math.log10(PEAK)


def main():
    original = json.loads((OUT / "offline_fixtures.json").read_text())
    cc = original["camera_crosscheck"]
    corrected = {}
    for key in ("sensor_yaml", "official_fastlivo"):
        old = cc[key]["psnr_vs_official_virtual"]
        corrected[key] = {
            "original_psnr_peak1_db": old,
            "corrected_psnr_peak255_db": old + OFFSET,
            "mean_abs_0_255": cc[key]["mean_abs_diff"],
            "median_abs_0_255": cc[key]["median_abs_diff"],
        }
    old_roll = cc["one_pixel_shift_psnr_reference"]
    corrected["one_pixel_shift_psnr_reference"] = {
        "original_psnr_peak1_db": old_roll,
        "corrected_psnr_peak255_db": old_roll + OFFSET,
        "note": "np.roll wraps one column; it is a rough shift-sensitivity reference, not a clean alignment bound",
    }
    zeros = np.zeros((8, 8), dtype=np.uint8)
    ones = np.ones((8, 8), dtype=np.uint8)
    cases = {
        "black_vs_white_constant": {"value_db": psnr(zeros, 255 * ones), "expect_db": 0.0},
        "one_gray_level_constant": {"value_db": psnr(100 * ones, 101 * ones),
                                    "expect_db": -10.0 * math.log10(1.0 / (PEAK * PEAK))},
        "identity": {"value_db": ("+inf" if math.isinf(psnr(ones, ones)) else psnr(ones, ones)),
                     "expect": "+inf"},
    }
    cases["black_vs_white_constant"]["ok"] = abs(cases["black_vs_white_constant"]["value_db"]) < 1e-12
    cases["one_gray_level_constant"]["ok"] = abs(
        cases["one_gray_level_constant"]["value_db"] - 48.1308036086791) < 1e-9
    cases["identity"]["ok"] = cases["identity"]["value_db"] == "+inf"
    payload = {
        "schema": "cross-d1-offline-fixtures-psnr-erratum-v1",
        "utc_note": "created during the one-shot CPU repair round",
        "supersedes": "offline_fixtures.json camera_crosscheck PSNR fields (kept unchanged as the historical record)",
        "error": "original psnr() assumed peak=1 on 0..255 images; corrected offset = +20*log10(255) dB",
        "corrected_offset_db": OFFSET,
        "corrected": corrected,
        "fixed_point_cases": cases,
        "scope_note": ("photometric and geometric agreement of the source-fisheye and official "
                       "de-warped virtual views remains UNVERIFIED; no claim of a proven ray-domain "
                       "mismatch, no 1-2 px claim, and no attribution to white balance/exposure processing"),
    }
    (OUT / "offline_fixtures_errata.json").write_text(json.dumps(payload, indent=2, allow_nan=False))
    print(json.dumps(payload["corrected"], indent=1))
    print(json.dumps(cases, indent=1))


if __name__ == "__main__":
    main()
