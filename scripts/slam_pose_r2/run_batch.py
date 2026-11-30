"""Run the approved four arms within one systemd user service (2700 s total)."""
import json
import math
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timezone

if __package__:
    from .run_arm import ARMS, DEST, ROOT, WORK
else:
    from run_arm import ARMS, DEST, ROOT, WORK
from scripts.stage2_m3dgr.eval_stage2_m3dgr import check_identity_leaks
from scripts.stage2_m3dgr.run_stage2_m3dgr_arm import SEQUENCES

MAX_RESERVED_MIB = 4608
MIB = 1024 ** 2


class TelemetryGateError(RuntimeError):
    def __init__(self, reason, path, sample):
        super().__init__(reason)
        self.path = path
        self.sample = sample


def save_event(event, **fields):
    row = dict(utc=datetime.now(timezone.utc).isoformat(), event=event, **fields)
    with (DEST / "batch.jsonl").open("a") as f:
        print(json.dumps(row), file=f, flush=True)
    print(row, flush=True)


def check_training(arm, folder, *, emit=save_event, enforce_cred_p95=True):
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
    emit("train_checks", arm=arm, reserved_mib=reserved, p95_ms=p95,
         clock_max_mhz=gpu["max_graphics_clock_mhz"], audit=audit["status"],
         leaks=audit["leaks_detected"])
    if not (math.isfinite(reserved) and 0 < reserved <= MAX_RESERVED_MIB and cred["n"] > 0
            and math.isfinite(p95) and 0 < p95 and (not enforce_cred_p95 or p95 <= 20)
            and audit["status"] == "clean"
            and audit["leaks_detected"] == 0 and gpu["active_throttle_mode"] == "external_hw_lock"
            and gpu["max_graphics_clock_mhz"] == 1455):
        raise RuntimeError(f"{arm} training gate failed")
    return audit


def check_clock(path, offset, *, max_vram_mib=None):
    try:
        f = path.open("rb")
    except FileNotFoundError:
        return offset
    with f:
        f.seek(offset)
        for line in f:
            if not line.endswith(b"\n"):
                break
            sample = json.loads(line)
            if sample["graphics_clock_mhz"] > 1455 or abs(sample["power_limit_w"] - 100) > 1:
                raise TelemetryGateError("hardware limit mismatch", path, sample)
            if max_vram_mib is not None and sample["vram_used_mib"] > max_vram_mib:
                raise TelemetryGateError("whole-card VRAM cap exceeded", path, sample)
            offset += len(line)
    return offset


def check_reserved_memory(path, after_event_id):
    if not path.is_file():
        return after_event_id
    try:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.1)) as db:
            latest_id = db.execute("SELECT MAX(event_id) FROM events").fetchone()[0]
            if latest_id is None or latest_id <= after_event_id:
                return after_event_id
            # Bound the scan to newly committed IDs, including IDs of other stages.
            for (payload,) in db.execute(
                "SELECT payload FROM events WHERE event_id > ? AND event_id <= ? "
                "AND stage = 'resources' ORDER BY event_id", (after_event_id, latest_id),
            ):
                sample = json.loads(payload)
                peak = sample.get("cuda_peak_reserved_bytes")
                if peak is not None and peak > MAX_RESERVED_MIB * MIB:
                    raise TelemetryGateError(
                        f"PyTorch peak reserved memory {peak / MIB} MiB exceeds {MAX_RESERVED_MIB} MiB",
                        path, sample,
                    )
            return latest_id
    except sqlite3.OperationalError as exc:
        # The writer can be creating the schema, or the arm can be moving its archive.
        if str(exc) in {"no such table: events", "database is locked"} or not path.is_file():
            return after_event_id
        raise


def main():
    if not os.environ.get("INVOCATION_ID"):
        raise SystemExit("Run inside the budgeted systemd unit for child process cleanup.")
    DEST.mkdir(exist_ok=True, parents=True)
    with (DEST / "batch.jsonl").open("x"):
        pass
    deadline = time.monotonic() + 2690
    save_event("batch_start", allowed_seconds=2700)
    active = {}
    try:
        for arm in ARMS:
            folder = DEST / arm
            for stage in ("train", "eval"):
                log_path = DEST / f"{arm}_{stage}.log"
                work_dir = WORK / arm
                active = dict(arm=arm, stage=stage, work_dir=str(work_dir),
                              artifact_dir=str(folder), log_path=str(log_path))
                save_event("stage_start", **active)
                clock_offset = event_id = 0
                with log_path.open("x") as log:
                    proc = subprocess.Popen(
                        [sys.executable, str(ROOT / "scripts/slam_pose_r2/run_arm.py"), arm, stage],
                        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                    )
                    while proc.poll() is None:
                        if stage == "train":
                            event_id = check_reserved_memory(work_dir / "r4/events.sqlite3", event_id)
                            clock_offset = check_clock(work_dir / "gpu_telemetry.jsonl", clock_offset)
                        if time.monotonic() >= deadline:
                            raise TimeoutError("batch deadline reached")
                        time.sleep(1)
                if stage == "train":
                    # A final sample can be committed between the last live poll and exit.
                    source = work_dir if work_dir.is_dir() else folder
                    check_reserved_memory(source / "r4/events.sqlite3", event_id)
                    check_clock(source / "gpu_telemetry.jsonl", clock_offset)
                save_event("stage_end", arm=arm, stage=stage, returncode=proc.returncode)
                if proc.returncode:
                    raise RuntimeError(f"{arm} {stage} returned {proc.returncode}")
                if stage == "train":
                    check_training(arm, folder)
        save_event("batch_complete")
    except BaseException as exc:
        if isinstance(exc, TelemetryGateError):
            active["telemetry_sample"] = exc.sample
            active["telemetry_source"] = str(exc.path)
        save_event("batch_stop", reason=str(exc), **active)
        raise


if __name__ == "__main__":
    main()
