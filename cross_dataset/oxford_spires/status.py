"""Durable status ledger for CROSS-D1 (Oxford Spires).

Writes output/cross_dataset/oxford_spires/status.json with a real UTC stamp taken
at write time (never hand-typed).  Every phase start/end updates this file so the
Planner can coordinate without reading the chat transcript.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "cross_dataset" / "oxford_spires"
STATUS = OUT / "status.json"

OWNER = "Coder"
SESSION = os.environ.get("CROSS_D1_SESSION", "opencode-go-cross-d1")
MODEL = "opencode-go/deepseek-v4.1-flash"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load() -> dict:
    if STATUS.exists():
        try:
            return json.loads(STATUS.read_text())
        except Exception:
            pass
    return {
        "schema": "cross-d1-status-v1",
        "owner": OWNER,
        "session": SESSION,
        "model": MODEL,
        "phase": "init",
        "attempts": [],
        "blockers": [],
        "files": [],
        "budget": {
            "new_download_limit_gib": 14,
            "free_floor_gib": 4,
            "downloads_bytes": {},
            "peak_note": "updated by assets.py after each probe/download",
        },
    }


def update(**fields) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    d = _load()
    d["updated_utc"] = utc_now()
    d["pid"] = os.getpid()
    for k, v in fields.items():
        if k == "attempt" and isinstance(v, dict):
            v = dict(v)
            v.setdefault("utc", utc_now())
            d.setdefault("attempts", []).append(v)
        else:
            d[k] = v
    fd, tmp = tempfile.mkstemp(dir=str(OUT), prefix=".status.", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATUS)
    return d


def disk() -> dict:
    st = os.statvfs(str(ROOT))
    free = st.f_bavail * st.f_frsize
    return {"free_gib": round(free / 2**30, 3), "total_gib": round(st.f_blocks * st.f_frsize / 2**30, 3)}


def children() -> list:
    out = []
    try:
        txt = subprocess.check_output(["pgrep", "-af", "cross_dataset|fastlivo|train_slam|rosbag"], text=True)
        for line in txt.splitlines():
            if str(os.getpid()) in line.split()[0]:
                continue
            out.append(line.strip())
    except Exception:
        pass
    return out
