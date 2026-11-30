"""Run the approved four arms within one systemd user service (2700 s total)."""
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

from run_arm import ARMS, DEST, ROOT, WORK
from scripts.stage2_m3dgr.eval_stage2_m3dgr import check_identity_leaks
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import SEQUENCES


def save_event(event, **fields):
    row = dict(utc=datetime.now(timezone.utc).isoformat(), event=event, **fields)
    with (DEST / "batch.jsonl").open("a") as f:
        print(json.dumps(row), file=f, flush=True)
    print(row, flush=True)


def check_training(arm, folder):
    gpu = json.loads((folder / "gpu_telemetry_summary.json").read_text())
    reserved = float(gpu["torch_cuda_peaks_mib"]["max_reserved_mib"])
    cred = json.loads((folder / "model/cred_d2_summary.json").read_text())["latency"]
    p95 = float(cred["p95_ms"])
    if arm.startswith("d02"):
        audit = check_identity_leaks(folder, SEQUENCES["d02"]["input_dir"] / "identity_split.json")
        if not all(audit["checked"].values()) or not audit["test_identities_count"]:
            raise ValueError("incomplete identity audit")
    else:
        audit = json.loads((folder / "governance/leak_watchdog_status.json").read_text())
    save_event("train_checks", arm=arm, reserved_mib=reserved, p95_ms=p95,
               clock_max_mhz=gpu["max_graphics_clock_mhz"], audit=audit["status"],
               leaks=audit["leaks_detected"])
    if not (math.isfinite(reserved) and 0 < reserved <= 4608 and cred["n"] > 0
            and math.isfinite(p95) and 0 < p95 <= 20 and audit["status"] == "clean"
            and audit["leaks_detected"] == 0 and gpu["active_throttle_mode"] == "external_hw_lock"
            and gpu["max_graphics_clock_mhz"] == 1455):
        raise RuntimeError(f"{arm} training gate failed")


def check_clock(path, offset):
    if not path.is_file():
        return offset
    with path.open("rb") as f:
        f.seek(offset)
        for line in f:
            if not line.endswith(b"\n"):
                break
            sample = json.loads(line)
            if sample["graphics_clock_mhz"] > 1455 or abs(sample["power_limit_w"] - 100) > 1:
                raise RuntimeError(f"hardware limit mismatch: {sample}")
            offset += len(line)
    return offset


def main():
    if not os.environ.get("INVOCATION_ID"):
        raise SystemExit("Run inside the budgeted systemd unit for child process cleanup.")
    DEST.mkdir(exist_ok=True, parents=True)
    with (DEST / "batch.jsonl").open("x"):
        pass
    deadline = time.monotonic() + 2690
    save_event("batch_start", allowed_seconds=2700)
    try:
        for arm in ARMS:
            folder = DEST / arm
            for stage in ("train", "eval"):
                save_event("stage_start", arm=arm, stage=stage)
                offset = 0
                with (DEST / f"{arm}_{stage}.log").open("x") as log:
                    proc = subprocess.Popen(
                        [sys.executable, str(ROOT / "scripts/slam_pose_r2/run_arm.py"), arm, stage],
                        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                    )
                    while proc.poll() is None:
                        if time.monotonic() >= deadline:
                            raise TimeoutError("batch deadline reached")
                        if stage == "train":
                            offset = check_clock(WORK / arm / "gpu_telemetry.jsonl", offset)
                        time.sleep(1)
                save_event("stage_end", arm=arm, stage=stage, returncode=proc.returncode)
                if proc.returncode:
                    raise RuntimeError(f"{arm} {stage} returned {proc.returncode}")
                if stage == "train":
                    check_training(arm, folder)
        save_event("batch_complete")
    except BaseException as exc:
        save_event("batch_stop", reason=str(exc))
        raise


if __name__ == "__main__":
    main()
