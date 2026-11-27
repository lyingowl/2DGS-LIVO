#!/usr/bin/env python3
"""Verification script for Laptop RTX 3060 6 GB GPU emulation (SCHED-B2).

Verifies:
(a) Strict 6144 MiB VRAM cap: allocation <= 3000 MiB succeeds and > 6144 MiB fails OOM.
(b) 1 Hz nvidia-smi telemetry sampler writes valid JSONL + summary JSON with all required fields.
(c) Hardware clock/power lock status detection & clean restoration verified.
(d) Opt-in calibrated step pacer hits target Laptop RTX 3060 6 GB cadence (~21-24 iter/s).
(e) AST check confirming all functions in utils/gpu_laptop_emu.py are <= 150 lines.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from utils.gpu_laptop_emu import (  # noqa: E402
    DEFAULT_PACING_ITER_PER_SEC,
    LAPTOP_TARGET_VRAM_MIB,
    LaptopGpuEmulator,
    query_clock_lock_state,
    verify_vram_ceiling,
)

REQUIRED_SUMMARY_KEYS = (
    "peak_vram_mib",
    "median_graphics_clock_mhz",
    "max_graphics_clock_mhz",
    "median_power_w",
    "max_power_w",
    "gpu_util_pct",
    "active_throttle_mode",
)


def check_ast_function_lengths(module_path: Path, max_lines: int = 150) -> Dict[str, Any]:
    """Verify every function/method in module_path is <= max_lines."""
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    lengths: List[Dict[str, Any]] = []
    violations: List[Dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end_lineno = getattr(node, "end_lineno", node.lineno)
            span = int(end_lineno - node.lineno + 1)
            entry = {"name": node.name, "lines": span, "start": node.lineno}
            lengths.append(entry)
            if span > max_lines:
                violations.append(entry)
    max_fn = max(lengths, key=lambda x: x["lines"]) if lengths else {"name": "", "lines": 0}
    return {
        "passed": len(violations) == 0,
        "max_allowed_lines": max_lines,
        "function_count": len(lengths),
        "longest_function": max_fn,
        "violations": violations,
    }


def run_profile_checks(out_dir: Path, device: int = 0) -> Dict[str, Any]:
    """Execute end-to-end GPU emulation verification checks."""
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required to run sched_b2_gpu_profile_check.py")

    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / "gpu_telemetry.jsonl"
    summary_path = out_dir / "gpu_telemetry_summary.json"
    baseline_hw = query_clock_lock_state(device=device)

    emu = LaptopGpuEmulator(
        device=device,
        vram_limit_mib=LAPTOP_TARGET_VRAM_MIB,
        apply_vram_cap=True,
        attempt_hw_lock=True,
        enable_pacing=True,
        pacing_iter_per_sec=DEFAULT_PACING_ITER_PER_SEC,
        telemetry_jsonl=jsonl_path,
        summary_json=summary_path,
        telemetry_interval_sec=1.0,
        print_sudo_hint=True,
    )

    with emu:
        # (a) Verify VRAM cap: <= 3000 MiB succeeds, > 6144 MiB fails with OOM
        vram_check = verify_vram_ceiling(
            vram_limit_mib=LAPTOP_TARGET_VRAM_MIB,
            safe_alloc_mib=3000.0,
            over_alloc_mib=6200.0,
            device=device,
            apply_cap_first=False,
        )

        # (b) & (d) Short CUDA workload under telemetry + calibrated pacer (12 steps ~ 0.55s + 2s poll)
        a = torch.randn((1024, 1024), device=f"cuda:{device}")
        b = torch.randn((1024, 1024), device=f"cuda:{device}")
        for _ in range(12):
            emu.pacer.begin_step()
            c = torch.matmul(a, b)
            _ = float(c[0, 0].item())
            emu.pacer.end_step()
        del a, b, c
        torch.cuda.empty_cache()

        # Ensure at least 2.2 seconds elapsed so 1 Hz sampler captures >= 2 samples
        time.sleep(2.1)
        pacer_stats = emu.pacer.summary()
        hw_status = emu.hw_lock.status.to_dict()
        vram_cap_meta = emu.vram_result.to_dict() if emu.vram_result else None

    after_hw = query_clock_lock_state(device=device)

    # Validate telemetry files
    jsonl_lines = [
        line for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    parsed_jsonl = [json.loads(line) for line in jsonl_lines]
    summary_data = json.loads(summary_path.read_text(encoding="utf-8"))
    missing_keys = [k for k in REQUIRED_SUMMARY_KEYS if k not in summary_data]
    telemetry_ok = (
        len(parsed_jsonl) >= 2
        and len(missing_keys) == 0
        and summary_data.get("peak_vram_mib") is not None
        and summary_data.get("active_throttle_mode") == emu.active_throttle_mode
    )

    # Validate clock/power restoration (after matches baseline within 1 W)
    baseline_pl = baseline_hw.get("power_limit_w")
    after_pl = after_hw.get("power_limit_w")
    restoration_ok = (
        baseline_pl is not None
        and after_pl is not None
        and abs(after_pl - baseline_pl) <= 1.0
    )

    # Validate pacer cadence when pacer was active
    pacer_ok = True
    if pacer_stats["enabled"]:
        eff_ips = float(pacer_stats["effective_median_iter_s"])
        pacer_ok = 19.0 <= eff_ips <= 24.5

    ast_check = check_ast_function_lengths(REPO_ROOT / "utils" / "gpu_laptop_emu.py", max_lines=150)

    overall_passed = bool(
        vram_check["passed"] and telemetry_ok and restoration_ok and pacer_ok and ast_check["passed"]
    )
    report = {
        "overall_passed": overall_passed,
        "python_executable": sys.executable,
        "torch_version": torch.__version__,
        "cuda_device_name": torch.cuda.get_device_name(device),
        "active_throttle_mode": emu.active_throttle_mode,
        "vram_cap": vram_cap_meta,
        "checks": {
            "vram_ceiling": vram_check,
            "telemetry": {
                "passed": telemetry_ok,
                "jsonl_path": str(jsonl_path),
                "summary_path": str(summary_path),
                "jsonl_sample_count": len(parsed_jsonl),
                "missing_summary_keys": missing_keys,
                "summary": summary_data,
            },
            "hw_lock_and_restore": {
                "passed": restoration_ok,
                "baseline_hw": baseline_hw,
                "after_hw": after_hw,
                "hw_lock_status": hw_status,
            },
            "calibrated_pacer": {
                "passed": pacer_ok,
                "stats": pacer_stats,
            },
            "ast_function_lengths": ast_check,
        },
    }
    report_path = out_dir / "gpu_profile_check_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify Laptop RTX 3060 6 GB GPU emulation profile (SCHED-B2)."
    )
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument(
        "--out-dir",
        type=str,
        default=None,
        help="Directory for verification JSONL/summary outputs (default: temp dir).",
    )
    args = parser.parse_args()
    out_dir = Path(args.out_dir) if args.out_dir else Path(tempfile.mkdtemp(prefix="sched_b2_gpu_check_"))
    report = run_profile_checks(out_dir=out_dir, device=args.device)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["overall_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
