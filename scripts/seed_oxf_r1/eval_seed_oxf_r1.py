#!/usr/bin/env python3
"""Strict, fail-closed Oxford Spires evaluator for SEED-OXF-R1."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1.eval_oxf_pose_r1 import (  # noqa: E402
    EVAL_GEO_PY, EVAL_RUN_PY, GT_TUM, META_360, OFFICIAL_128, PREPARE_PY, RAW_VIRTUAL_DIR,
    REPLAY_DIR, ROI_360, SPLIT_PATH, TLS_CLOUD, _jload, eval_oxford_localization,
    eval_raw_virtual_domain, index_replay_keyframes, read_watchdog_status,
)

RESERVED_HARD_CAP_MIB = 6144.0
RESERVED_DIAG_MIB = 4608.0
PID_VRAM_CAP_MIB = 6144.0
CRED_P95_CAP_MS = 20.0
CLOUD_ERR_RE = re.compile(r"^[0-9a-fA-F]+:cloud:[0-9]+:.*(?:shutdown|drain|pending|unclosed|post_deadline)", re.I)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _run_cmd(cmd: List[str], *, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(ROOT), text=True, check=check)


def resolve_terminal_checkpoint(run_dir: Path) -> Tuple[Path, int, str]:
    """Select one unambiguous terminal checkpoint and return (path, iteration, sha256)."""
    ckpt_dir = run_dir / "terminal_checkpoint"
    mf_path = ckpt_dir / "manifest.json"
    if mf_path.is_file():
        mf = json.loads(mf_path.read_text(encoding="utf-8"))
        raw = mf.get("checkpoint") or mf.get("path")
        if not raw:
            raise RuntimeError(f"terminal_checkpoint/manifest.json missing checkpoint path: {mf_path}")
        cp = Path(raw) if Path(raw).is_absolute() else (ckpt_dir / str(raw))
    else:
        pths = sorted(ckpt_dir.glob("terminal_*.pth"))
        if len(pths) != 1:
            raise RuntimeError(f"expected 1 terminal_*.pth in {ckpt_dir}, got {len(pths)}")
        cp = pths[0]
    if not cp.is_file():
        raise RuntimeError(f"missing checkpoint file: {cp}")
    m = re.search(r"(?:terminal_|chkpnt)(\d+)\.pth$", cp.name)
    if not m:
        raise RuntimeError(f"cannot parse iteration from checkpoint filename: {cp.name}")
    return cp.resolve(), int(m.group(1)), _sha256_file(cp)


def audit_oxford_run_gates(run_dir: Path, replay_dir: Path = REPLAY_DIR) -> Dict[str, Any]:
    """Verify guard, ready_runtime, terminal manifest, and probe timing before scoring."""
    errs: List[str] = []
    guard = _jload(run_dir / "governance/guard_status.json") or {}
    ready = _jload(run_dir / "governance/ready_runtime.json") or {}
    term_mf = _jload(run_dir / "model/tmr_r3/terminal/manifest.json") or {}

    wm = guard.get("watermark") or {}
    guard_ok = (guard.get("state") == "child_exit" and guard.get("post_hard_overrun_sec") == 0.0
                and wm.get("status") == "ok" and float(wm.get("value") or 0.0) >= 359.0)
    if not guard_ok:
        errs.append(f"guard_invalid(state={guard.get('state')},wm={wm})")

    rdir_rec = ready.get("replay_dir")
    ready_ns = ready.get("ready_monotonic_ns")
    ready_ok = (bool(rdir_rec) and Path(str(rdir_rec)).resolve() == replay_dir.resolve()
                and float(ready.get("release_speed") or 0.0) == 1.0
                and float(ready.get("source_span_sec") or 0.0) >= 360.0 and ready_ns is not None)
    if not ready_ok:
        errs.append(f"ready_runtime_invalid(speed={ready.get('release_speed')},span={ready.get('source_span_sec')})")

    cd_ns = term_mf.get("common_deadline_monotonic_ns")
    dd_ns = term_mf.get("deadline_detected_monotonic_ns")
    timing_ok = (ready_ns is not None and cd_ns is not None and dd_ns is not None
                 and int(dd_ns) >= int(cd_ns) > int(ready_ns))
    term_ok = (term_mf.get("deadline_reached") is True and timing_ok
               and float(term_mf.get("consumed_progress_max") or 0.0) >= 359.0
               and float(term_mf.get("bag_progress_sec") or 0.0) >= 360.0)
    if not term_ok:
        errs.append(f"terminal_manifest_invalid(deadline={term_mf.get('deadline_reached')},timing={timing_ok})")

    probe_path = run_dir / "frame_identity_probe.jsonl"
    recv_times: List[float] = []
    frame_cnt, untimed = 0, 0
    if not probe_path.is_file():
        errs.append("missing_frame_identity_probe")
    else:
        for ln in probe_path.open(encoding="utf-8"):
            if not ln.strip():
                continue
            ev = json.loads(ln)
            ev_type = ev.get("event")
            if ev_type == "frame":
                frame_cnt += 1
            rts = ev.get("recv_ts")
            try:
                rf = float(rts) if rts is not None else math.nan
            except (TypeError, ValueError):
                rf = math.nan
            if rts is not None and math.isfinite(rf):
                recv_times.append(rf)
            elif ev_type in ("frame", "drop"):
                untimed += 1
    recv_mono = len(recv_times) >= 2 and all(b >= a for a, b in zip(recv_times, recv_times[1:]))
    recv_span = (recv_times[-1] - recv_times[0]) if len(recv_times) >= 2 else None
    if frame_cnt <= 0 or not recv_mono or untimed > 0 or recv_span is None or recv_span <= 350.0:
        errs.append(f"probe_gate_failed(frames={frame_cnt},mono={recv_mono},untimed={untimed},span={recv_span})")

    return {
        "schema": "seed-oxf-boundary-audit-v2", "status": "clean" if not errs else "failed",
        "guard_ok": guard_ok, "ready_ok": ready_ok, "terminal_manifest_ok": term_ok,
        "probe_frames": frame_cnt, "recv_monotonic": recv_mono,
        "recv_span_sec": recv_span, "untimed_probe_events": untimed, "errors": errs,
    }


def _verify_allowlisted_cloud_errs(raw_errs: List[Any], r4_path: Path, deadline_ns: Optional[int]) -> bool:
    if deadline_ns is None or int(deadline_ns) <= 0 or not raw_errs:
        return False
    if not all(CLOUD_ERR_RE.match(str(e)) for e in raw_errs):
        return False
    bad_occs = {":".join(str(e).split(":", 3)[:3]) for e in raw_errs}
    if not r4_path.is_file():
        return False
    seen_bad = set()
    for ln in r4_path.open(encoding="utf-8"):
        if not ln.strip():
            continue
        ev = json.loads(ln)
        occ = str(ev.get("occurrence_id") or "")
        parts = [str(p) for p in (ev.get("participant_occurrence_ids") or [])]
        if ev.get("stage") == "optimizer_completed" and (occ in bad_occs or any(p in bad_occs for p in parts)):
            return False
        if occ in bad_occs:
            seen_bad.add(occ)
            if int(ev.get("monotonic_ns") or 0) < int(deadline_ns) and ev.get("stage") not in ("cloud_replayed", "enqueued"):
                return False
    return seen_bad == bad_occs


def resolve_oxford_roster_strict(
    py: str, run_dir: Path, out_dir: Path, ckpt_path: Path, deadline_ns: Optional[int] = None,
) -> Tuple[Optional[Path], Dict[str, Any]]:
    """Run b1-grad-roster; only accept exact shutdown-drain :cloud: errors without overwriting raw status."""
    roster_path = out_dir / "gradient_roster.json"
    cmd = [
        py, str(PREPARE_PY), "b1-grad-roster",
        "--r4-events", str(run_dir / "r4/events.jsonl"),
        "--replay-dir", str(REPLAY_DIR), "--out", str(roster_path),
        "--split", str(SPLIT_PATH), "--checkpoint", str(ckpt_path),
    ]
    r3_term = run_dir / "model/tmr_r3/terminal/manifest.json"
    if r3_term.is_file():
        cmd.extend(["--r3-terminal", str(r3_term)])
    proc = _run_cmd(cmd, check=False)
    raw = _jload(roster_path) or {}
    integ = _jload(run_dir / "r4/integrity_service.json") or {}
    raw_status = (integ.get("integrity") or {}).get("status")
    raw_errs = list((integ.get("integrity") or {}).get("errors") or [])
    raw_closed = bool(raw.get("ledger_closed")) and bool(raw.get("gradient_attribution_closed"))

    rgb_ok = (
        raw.get("total_optimizer_completed_events", 0) > 0
        and raw.get("total_optimizer_completed_events") == raw.get("effective_optimizer_completed_events")
        and raw.get("resolved_participants") == raw.get("effective_optimizer_completed_events")
        and raw.get("missing_or_empty_participants") == 0
        and raw.get("unresolved_occurrences") == 0
        and raw.get("identity_conflicts") == 0
        and raw.get("verification_or_chain_errors") == 0
        and raw.get("post_checkpoint_events") == 0
        and raw.get("stale_epoch_or_replay_mismatches") == 0
    )
    if proc.returncode == 0 and raw_closed and rgb_ok:
        return roster_path, {
            "status": "ok", "raw_rc": 0, "raw_ledger_closed": True,
            "raw_integrity_status": raw_status, "raw_integrity_errors": raw_errs,
            "cloud_shutdown_erratum": None,
        }
    if roster_path.is_file() and rgb_ok and _verify_allowlisted_cloud_errs(raw_errs, run_dir / "r4/events.jsonl", deadline_ns):
        erratum = {"note": "RGB gradient attribution clean; allowlisted :cloud: shutdown-drain error only.",
                   "allowlisted_cloud_errors": raw_errs}
        derived = dict(raw, gradient_attribution_closed=True, ledger_closed=True, status="ready",
                       seed_oxf_raw_ledger_closed=raw_closed, seed_oxf_cloud_erratum=erratum)
        fit_path = out_dir / "gradient_roster_rgb_verified.json"
        fit_path.write_text(json.dumps(derived, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return fit_path, {
            "status": "ok_with_cloud_erratum", "raw_rc": proc.returncode, "raw_ledger_closed": raw_closed,
            "raw_integrity_status": raw_status, "raw_integrity_errors": raw_errs,
            "cloud_shutdown_erratum": erratum,
        }
    return None, {
        "status": "failed", "raw_rc": proc.returncode, "raw_ledger_closed": raw_closed,
        "raw_integrity_status": raw_status, "raw_integrity_errors": raw_errs or [f"rc={proc.returncode}"],
        "rgb_ok": rgb_ok, "cloud_shutdown_erratum": None,
    }


def verify_official_nvs_complete(per_image_csv: Path, split_path: Path = SPLIT_PATH) -> Dict[str, Any]:
    """Assert per_image.csv contains exact 128 unique official cam0 UIDs with finite metrics."""
    sp = json.loads(split_path.read_text(encoding="utf-8"))
    exp_in = set(str(x) for x in sp.get("in", []))
    exp_out = set(str(x) for x in sp.get("out", []))
    if len(exp_in) != 23 or len(exp_out) != 105 or (exp_in & exp_out):
        raise RuntimeError(f"unexpected official split sizes: in={len(exp_in)} out={len(exp_out)}")
    if not per_image_csv.is_file():
        return {"ok": False, "reason": "missing_per_image_csv", "count": 0}
    seen_in, seen_out, nonfinite = set(), set(), 0
    rows = list(csv.DictReader(per_image_csv.open(encoding="utf-8")))
    for r in rows:
        uid, split = str(r.get("uid") or ""), str(r.get("split") or "")
        if split == "in":
            seen_in.add(uid)
        elif split == "out":
            seen_out.add(uid)
        for col in ("psnr_db", "strict_ssim_full_window", "lpips_vgg"):
            v = float(r.get(col) if r.get(col) not in (None, "") else "nan")
            if not math.isfinite(v):
                nonfinite += 1
    exact = (len(rows) == 128 and seen_in == exp_in and seen_out == exp_out and nonfinite == 0)
    return {"ok": exact, "rows": len(rows), "in_count": len(seen_in), "out_count": len(seen_out), "nonfinite": nonfinite}


def eval_oxford_forgetting_and_replay(
    run_dir: Path, workcopy: Path, ckpt_path: Path, replay_dir: Path, white_bg: bool, out_dir: Path,
) -> Dict[str, Any]:
    """Score white-bg Delta_forget and exact post-window zero_replay_rate from history_replay_log.csv."""
    snap_path = run_dir / "model/sched_b2_leave_snapshots.jsonl"
    hlog_path = run_dir / "history_replay_log.csv"
    if not snap_path.is_file() or not hlog_path.is_file():
        return {"status": "not_measured", "zero_replay_status": "not_measured", "reason": "missing_snapshots_or_hlog"}
    snap_rows = [json.loads(ln) for ln in snap_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    h_rows = list(csv.DictReader(hlog_path.open(encoding="utf-8")))
    if not snap_rows or not h_rows:
        return {"status": "not_measured", "zero_replay_status": "not_measured", "reason": "empty_snapshots_or_hlog"}

    leave_it_by_uid = {int(r["uid"]): int(r["leave_iteration"]) for r in snap_rows}
    post_replays: Dict[int, int] = {uid: 0 for uid in leave_it_by_uid}
    for hr in h_rows:
        if str(hr.get("replay", "")).lower() not in ("true", "1"):
            continue
        uid, it = int(hr["uid"]), int(hr["iteration"])
        if uid in leave_it_by_uid and it > leave_it_by_uid[uid]:
            post_replays[uid] += 1

    kf_index = index_replay_keyframes(replay_dir)
    if str(workcopy) not in sys.path:
        sys.path.insert(0, str(workcopy))
    import torch
    from gaussian_renderer import render
    from scene.cameras import Camera
    from scene.gaussian_model import GaussianModel
    from utils.gpu_laptop_emu import apply_vram_ceiling

    apply_vram_ceiling(PID_VRAM_CAP_MIB, device=0)
    ckpt = torch.load(str(ckpt_path), map_location="cuda", weights_only=False)
    gaussians = GaussianModel(sh_degree=3)
    opt_def = argparse.Namespace(
        iterations=30000, position_lr_init=1.6e-4, position_lr_final=1.6e-6, position_lr_delay_mult=0.01,
        position_lr_max_steps=30000, feature_lr=2.5e-3, opacity_lr=0.05, scaling_lr=5e-3, rotation_lr=1e-3,
        percent_dense=0.01, lambda_dssim=0.2, lambda_dist=0.0, lambda_normal=0.05, opacity_cull=0.05,
        densification_interval=100, opacity_reset_interval=3000, densify_from_iter=500, densify_until_iter=15000,
        densify_grad_threshold=2e-4, merge_pre_densify_stats=False, screen_prune_pre_densify_radii=False,
    )
    gaussians.restore(ckpt[0], opt_def)
    pipe = argparse.Namespace(convert_SHs_python=False, compute_cov3D_python=False, depth_ratio=0.0, debug=False)
    bg = torch.tensor([1.0, 1.0, 1.0] if white_bg else [0.0, 0.0, 0.0], dtype=torch.float32, device="cuda")

    deltas, leaves, finals, per_rows = [], [], [], []
    with torch.no_grad():
        for rec in snap_rows:
            p = kf_index.get(str(rec.get("oxford_source_uid", "")))
            if p is None or not p.is_file():
                continue
            with np.load(str(p), allow_pickle=True) as d:
                img_u8 = np.asarray(d["image"], dtype=np.uint8)
            gt = torch.from_numpy(img_u8).permute(2, 0, 1).float().div_(255.0).to("cuda")
            cam = Camera(
                colmap_id=0, R=np.asarray(rec["R"], dtype=np.float64), T=np.asarray(rec["T"], dtype=np.float64),
                FoVx=float(rec["FoVx"]), FoVy=float(rec["FoVy"]), image=gt.cpu(), gt_alpha_mask=None,
                image_name=str(rec.get("image_name", "")), uid=int(rec["uid"]), data_device="cuda",
            )
            pred = render(cam, gaussians, pipe, bg)["render"].clamp(0.0, 1.0)
            mse = float(torch.mean((pred - gt) ** 2).item())
            psnr_f, psnr_l = 10.0 * math.log10(1.0 / max(mse, 1e-12)), float(rec["psnr_leave"])
            uid, reps = int(rec["uid"]), int(post_replays.get(int(rec["uid"]), 0))
            leaves.append(psnr_l)
            finals.append(psnr_f)
            deltas.append(psnr_l - psnr_f)
            per_rows.append({"uid": uid, "leave_iteration": int(rec["leave_iteration"]),
                             "replays_after_leave": reps, "psnr_leave": psnr_l,
                             "psnr_final": psnr_f, "delta_forget_db": psnr_l - psnr_f})
    if per_rows:
        with (out_dir / "forgetting_per_frame.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(per_rows[0].keys()))
            w.writeheader()
            w.writerows(per_rows)
    zero_cnt = sum(1 for r in per_rows if r["replays_after_leave"] == 0)
    exact_match = len(per_rows) == len(snap_rows) and len(per_rows) > 0
    arr = np.asarray(deltas, dtype=np.float64)
    return {
        "status": "ok" if exact_match else "not_measured",
        "zero_replay_status": "ok" if exact_match else "not_measured",
        "white_background": bool(white_bg),
        "n_snapshots_logged": len(snap_rows), "n_snapshots_evaluated": len(per_rows),
        "zero_replay_count": zero_cnt,
        "zero_replay_rate": (float(zero_cnt) / float(len(per_rows))) if per_rows else None,
        "replays_after_leave_mean": float(np.mean([r["replays_after_leave"] for r in per_rows])) if per_rows else None,
        "psnr_leave_mean": float(np.mean(leaves)) if leaves else None,
        "psnr_final_mean": float(np.mean(finals)) if finals else None,
        "delta_forget_db": {"count": int(arr.size), "mean": float(np.mean(arr)),
                            "median": float(np.median(arr)), "p90": float(np.percentile(arr, 90))} if arr.size else None,
        "terminal_N": int(gaussians.get_xyz.shape[0]), "terminal_iteration": int(ckpt[1]),
    }


def parse_oxford_throughput(run_dir: Path) -> Dict[str, Any]:
    """Parse fps_log.csv and compute completed updates/s over exact [ready, ready+360s) and [ready, deadline)."""
    fps_path = run_dir / "model/fps_log.csv"
    vals, pts = [], []
    if fps_path.is_file():
        for r in csv.DictReader(fps_path.open(encoding="utf-8")):
            raw_v = r.get("iter_per_sec") if r.get("iter_per_sec") not in (None, "") else r.get("fps")
            raw_p = r.get("num_gaussians") if r.get("num_gaussians") not in (None, "") else r.get("points")
            try:
                v = float(raw_v if raw_v not in (None, "") else "nan")
                if math.isfinite(v) and v > 0:
                    vals.append(v)
                if raw_p not in (None, ""):
                    pts.append(int(float(raw_p)))
            except (TypeError, ValueError):
                pass
    ready = _jload(run_dir / "governance/ready_runtime.json") or {}
    term = _jload(run_dir / "model/tmr_r3/terminal/manifest.json") or {}
    r4_path = run_dir / "r4/events.jsonl"
    ready_ns, end_ns = ready.get("ready_monotonic_ns"), term.get("common_deadline_monotonic_ns")
    done_360, done_win, win_sec = None, None, None
    if ready_ns and end_ns and r4_path.is_file() and int(end_ns) >= int(ready_ns) + 360_000_000_000:
        r0 = int(ready_ns)
        e360 = r0 + 360_000_000_000
        e_dl = int(end_ns)
        win_sec = float(e_dl - r0) * 1e-9
        done_360, done_win = 0, 0
        for ln in r4_path.open(encoding="utf-8"):
            if '"optimizer_completed"' in ln:
                t = int(json.loads(ln)["monotonic_ns"])
                if r0 <= t < e360:
                    done_360 += 1
                if r0 <= t < e_dl:
                    done_win += 1
    a = np.asarray(vals, dtype=np.float64)
    return {
        "status": "ok" if (vals and done_360 is not None and done_win is not None and win_sec) else "not_measured",
        "fps_samples": int(a.size),
        "median_iter_s": float(np.median(a)) if a.size else None,
        "p10_iter_s": float(np.percentile(a, 10)) if a.size else None,
        "mean_iter_s": float(np.mean(a)) if a.size else None,
        "last_N_from_fps": pts[-1] if pts else None,
        "peak_N_from_fps": max(pts) if pts else None,
        "completed_updates_360s": done_360,
        "updates_per_sec_360s": (float(done_360) / 360.0) if done_360 is not None else None,
        "completed_updates_in_window": done_win,
        "window_sec": win_sec,
        "updates_per_sec": (float(done_win) / float(win_sec)) if (done_win is not None and win_sec) else None,
    }


def _summarize_cred_csv(cred_csv: Path) -> Optional[Dict[str, Any]]:
    if not cred_csv.is_file():
        return None
    qs, dyns = [], []
    for r in csv.DictReader(cred_csv.open(encoding="utf-8")):
        if r.get("frame_uid") in ("0", "", None):
            continue
        qs.append(float(r["q_mean"]))
        dyns.append(float(r["dyn_ratio"]))
    if not qs:
        return None
    return {"non_boot_rows": len(qs), "q_mean": float(np.mean(qs)), "dyn_ratio": float(np.mean(dyns))}


def check_zero_writeback(run_dir: Path) -> bool:
    """Assert trajectory_raw_odom.tum == trajectory_refined.tum when pose refinement is off."""
    raw_p = run_dir / "model/trajectory_raw_odom.tum"
    ref_p = run_dir / "model/trajectory_refined.tum"
    if not raw_p.is_file() or not ref_p.is_file():
        return False
    a = np.loadtxt(raw_p)
    b = np.loadtxt(ref_p)
    return a.shape == b.shape and a.size > 0 and bool(np.allclose(a, b, rtol=0.0, atol=1e-9))


def _check_tls_valid(tls_sum: Optional[Dict[str, Any]]) -> bool:
    if not tls_sum or tls_sum.get("status") == "not_measured" or tls_sum.get("all_cameras_verified") is not True:
        return False
    m = tls_sum.get("metrics") or {}
    if m.get("empty") is not False:
        return False
    keys = ("accuracy_m", "completeness_m", "chamfer_mean_m", "precision@0.05", "recall@0.05",
            "f1@0.05", "precision@0.10", "recall@0.10", "f1@0.10")
    return all(isinstance(m.get(k), (int, float)) and math.isfinite(float(m[k])) for k in keys)


def _check_eval_vram_files(run_dir: Path) -> Tuple[Dict[str, Any], Dict[str, Any], List[str], Any, Any]:
    eval_gpu = _jload(run_dir / "eval_gpu_telemetry_summary.json") or {}
    eval_pid = _jload(run_dir / "eval_pid_gpu_telemetry.json") or {}
    gpu_samples = int(eval_gpu.get("sample_count") or 0)
    eval_res = (eval_gpu.get("torch_cuda_peaks_mib") or {}).get("max_reserved_mib")
    eval_pid_peak = eval_pid.get("per_pid_peak_vram_mib")
    sample_count = int(eval_pid.get("sample_count") or 0)
    stops: List[str] = []
    res_ok = (gpu_samples > 0 and isinstance(eval_res, (int, float))
              and not isinstance(eval_res, bool) and math.isfinite(float(eval_res)))
    if not res_ok or float(eval_res) > RESERVED_HARD_CAP_MIB:
        stops.append(f"eval_torch_reserved={eval_res}")
    pid_ok = (sample_count > 0 and isinstance(eval_pid_peak, (int, float))
              and not isinstance(eval_pid_peak, bool) and math.isfinite(float(eval_pid_peak)))
    if not pid_ok or float(eval_pid_peak) > PID_VRAM_CAP_MIB:
        stops.append(f"eval_pid_vram={eval_pid_peak}")
    return eval_gpu, eval_pid, stops, eval_res, eval_pid_peak


def _ckpt_after_ready(ready_mf: Dict[str, Any], ckpt_path: Path) -> bool:
    raw_rw = ready_mf.get("ready_wall_sec")
    if not isinstance(raw_rw, (int, float)) or isinstance(raw_rw, bool):
        return False
    rw = float(raw_rw)
    if not math.isfinite(rw) or rw <= 0.0:
        return False
    return ckpt_path.stat().st_mtime >= rw


def _collect_hard_stops(
    kind: str, max_g: int, term_n: int, boundary: Dict[str, Any], wd: Dict[str, Any],
    roster_audit: Dict[str, Any], nvs_chk: Dict[str, Any], forgetting: Dict[str, Any],
    tls_ok: bool, thr: Dict[str, Any], zero_wb: bool, cred_sum: Optional[Dict[str, Any]],
    cred_csv: Optional[Dict[str, Any]], reserved: Any, pid_peak: Any, eval_stops: List[str],
) -> List[str]:
    stops: List[str] = []
    if boundary["status"] != "clean":
        stops.extend(boundary["errors"])
    if wd.get("status") != "clean" or int(wd.get("leaks_detected", -1)) != 0:
        stops.append(f"watchdog={wd.get('status')}_leaks={wd.get('leaks_detected')}")
    if not str(roster_audit.get("status", "")).startswith("ok"):
        stops.append(f"roster={roster_audit.get('status')}")
    if not nvs_chk.get("ok"):
        stops.append(f"official_nvs_incomplete={nvs_chk}")
    if forgetting.get("status") != "ok" or forgetting.get("zero_replay_status") != "ok":
        stops.append(f"forgetting={forgetting.get('status')}_zrep={forgetting.get('zero_replay_status')}")
    if not tls_ok:
        stops.append("tls_360s_failed_or_missing")
    if thr.get("status") != "ok":
        stops.append("throughput_not_measured")
    if not zero_wb:
        stops.append("pose_writeback_or_missing_tum")
    if kind == "bdg" and (cred_sum is None or cred_csv is None):
        stops.append("missing_bdg_cred_telemetry")
    if reserved is None or float(reserved) > RESERVED_HARD_CAP_MIB:
        stops.append(f"torch_reserved={reserved}")
    if pid_peak is None or float(pid_peak) > PID_VRAM_CAP_MIB:
        stops.append(f"train_pid_vram={pid_peak}")
    stops.extend(eval_stops)
    if kind == "bdg" and max_g > 0 and term_n > max_g:
        stops.append(f"terminal_N={term_n}>{max_g}")
    return stops


def _finalize_eval_vram_summary(run_dir: Path, out_dir: Path) -> int:
    summary_path = out_dir / "seed_oxf_r1_arm_summary.json"
    summary = _jload(summary_path)
    if not summary:
        print(json.dumps({"status": "missing_summary", "path": str(summary_path)}))
        return 3
    eval_gpu, eval_pid, eval_stops, eval_res, _ = _check_eval_vram_files(run_dir)
    ready_mf = _jload(run_dir / "governance/ready_runtime.json") or {}
    ckpt_path = Path(summary.get("checkpoint", ""))
    stops = [s for s in (summary.get("hard_stops") or [])
             if not str(s).startswith(("eval_torch_reserved=", "eval_pid_vram=", "ckpt_ready_wall_missing"))]
    if not ckpt_path.is_file() or not _ckpt_after_ready(ready_mf, ckpt_path):
        stops.append("ckpt_ready_wall_missing_or_before_ready")
    stops.extend(eval_stops)
    summary["eval_gpu_telemetry"] = eval_gpu
    summary["eval_pid_gpu_telemetry"] = eval_pid
    summary["eval_exceeds_4608_diag"] = (float(eval_res) > RESERVED_DIAG_MIB) if eval_res is not None else None
    summary["eval_vram_deferred"] = False
    summary["hard_stops"] = stops
    summary["hard_stop_triggered"] = bool(stops)
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"kind": summary.get("kind"), "seed": summary.get("seed"),
                      "hard_stops": stops, "eval_torch_reserved_mib": eval_res}))
    return 3 if stops else 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="SEED-OXF-R1 strict Oxford endpoint evaluator")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--kind", required=True, choices=("b0", "bdg"))
    ap.add_argument("--seed", required=True, type=int)
    ap.add_argument("--workcopy", required=True)
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--max-gaussians", type=int, default=0)
    ap.add_argument("--baseline-iter-s", type=float, default=0.0)
    ap.add_argument("--allow-live-eval-vram-defer", action="store_true")
    ap.add_argument("--finalize-eval-vram", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.time()
    run_dir, wc = Path(args.run_dir).resolve(), Path(args.workcopy).resolve()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (run_dir / "eval_seed_oxf_r1")
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.finalize_eval_vram:
        return _finalize_eval_vram_summary(run_dir, out_dir)
    py = sys.executable

    boundary = audit_oxford_run_gates(run_dir)
    wd = read_watchdog_status(run_dir)
    ckpt_path, ckpt_iter, ckpt_sha = resolve_terminal_checkpoint(run_dir)
    term_mf = _jload(run_dir / "model/tmr_r3/terminal/manifest.json") or {}
    ready_mf = _jload(run_dir / "governance/ready_runtime.json") or {}
    ckpt_after_ready = _ckpt_after_ready(ready_mf, ckpt_path)
    if term_mf.get("iteration") != ckpt_iter or not ckpt_after_ready:
        boundary["status"] = "failed"
        boundary["errors"].append(f"ckpt_manifest_mismatch(term={term_mf.get('iteration')},ckpt={ckpt_iter},mtime={ckpt_after_ready})")
    fit_roster, roster_audit = resolve_oxford_roster_strict(
        py, run_dir, out_dir, ckpt_path, term_mf.get("common_deadline_monotonic_ns"),
    )
    pre_stops: List[str] = []
    if boundary["status"] != "clean":
        pre_stops.extend(boundary["errors"])
    if wd.get("status") != "clean" or int(wd.get("leaks_detected", -1)) != 0:
        pre_stops.append(f"watchdog={wd.get('status')}_leaks={wd.get('leaks_detected')}")
    if not str(roster_audit.get("status", "")).startswith("ok") or fit_roster is None:
        pre_stops.append(f"roster={roster_audit.get('status')}")
    if pre_stops:
        blocked = {
            "schema": "seed-oxf-r1-arm-summary-v2", "status": "blocked_by_pre_audit",
            "kind": args.kind, "seed": args.seed, "run_dir": str(run_dir),
            "checkpoint": str(ckpt_path), "ckpt_iteration": ckpt_iter, "ckpt_sha256": ckpt_sha,
            "hard_stops": pre_stops, "hard_stop_triggered": True,
            "boundary_audit": boundary, "watchdog": wd, "roster_audit": roster_audit,
            "eval_wall_sec": round(time.time() - t0, 3),
        }
        (out_dir / "seed_oxf_r1_arm_summary.json").write_text(json.dumps(blocked, indent=2, sort_keys=True) + "\n")
        print(json.dumps({"kind": args.kind, "seed": args.seed, "status": "blocked_by_pre_audit", "hard_stops": pre_stops}))
        return 3

    nvs_dir, tls_dir = out_dir / "nvs_and_depth", out_dir / "tls_360s"
    ref_360 = out_dir / "references_360s.json"
    _run_cmd([py, str(PREPARE_PY), "b1-fit", "--admitted", str(fit_roster), "--out", str(ref_360),
              "--roi-kind", "360s_full_window", "--roi-ref", str(ROI_360), "--roi-meta", str(META_360)])
    _run_cmd([py, str(EVAL_RUN_PY), "--repo", str(wc), "--checkpoint", str(ckpt_path),
              "--manifest", str(OFFICIAL_128), "--references", str(ref_360),
              "--admitted-manifest", str(fit_roster), "--out", str(nvs_dir), "--budget-sec", "360.0",
              "--allow-over-128", "--expected-admitted-schema", "oxford-b1-gradient-roster-v1",
              "--expected-roi-kind", "360s_full_window", "--white-background"])
    _run_cmd([py, str(EVAL_GEO_PY), "--depth-dir", str(nvs_dir / "admitted_depth"),
              "--admitted-manifest", str(fit_roster), "--references", str(ref_360),
              "--tls", str(TLS_CLOUD), "--roi-ref", str(ROI_360), "--out", str(tls_dir),
              "--allow-over-128", "--expected-admitted-schema", "oxford-b1-gradient-roster-v1",
              "--expected-roi-kind", "360s_full_window"])
    tls_sum = _jload(tls_dir / "geometry_metrics.json")

    nvs_chk = verify_official_nvs_complete(nvs_dir / "per_image.csv")
    rv_sum = eval_raw_virtual_domain(nvs_dir / "renders", nvs_dir / "per_image.csv", RAW_VIRTUAL_DIR, out_dir / "panels")
    forgetting = eval_oxford_forgetting_and_replay(run_dir, wc, ckpt_path, REPLAY_DIR, True, out_dir)
    loc_sum = eval_oxford_localization(run_dir, GT_TUM)
    zero_wb = check_zero_writeback(run_dir)
    thr = parse_oxford_throughput(run_dir)
    cred_sum = _jload(run_dir / "model/cred_d2_summary.json")
    cred_csv = _summarize_cred_csv(run_dir / "cred_d2_log.csv")
    gpu_sum = _jload(run_dir / "gpu_telemetry_summary.json") or {}
    pid_gpu = _jload(run_dir / "pid_gpu_telemetry.json") or {}
    tcp = gpu_sum.get("torch_cuda_peaks_mib") or {}
    reserved, pid_peak = tcp.get("max_reserved_mib"), pid_gpu.get("per_pid_peak_vram_mib")
    eval_gpu, eval_pid, eval_stops, eval_res, _ = _check_eval_vram_files(run_dir)
    if args.allow_live_eval_vram_defer:
        eval_stops = []
    term_n = int(forgetting.get("terminal_N") or 0)
    tls_ok = _check_tls_valid(tls_sum)
    nvs_sum = _jload(nvs_dir / "summary.json") or {}
    stops = _collect_hard_stops(
        args.kind, args.max_gaussians, term_n, boundary, wd, roster_audit, nvs_chk, forgetting,
        tls_ok, thr, zero_wb, cred_sum, cred_csv, reserved, pid_peak, eval_stops,
    )
    med_fps = thr.get("median_iter_s")
    drop_frac = ((args.baseline_iter_s - float(med_fps)) / args.baseline_iter_s) if (args.baseline_iter_s > 0 and med_fps) else None

    summary = {
        "schema": "seed-oxf-r1-arm-summary-v1", "kind": args.kind, "seed": args.seed,
        "run_dir": str(run_dir), "checkpoint": str(ckpt_path), "ckpt_iteration": ckpt_iter,
        "ckpt_sha256": ckpt_sha, "terminal_N": term_n, "max_gaussians": args.max_gaussians or None,
        "hard_stops": stops, "hard_stop_triggered": bool(stops),
        "boundary_audit": boundary, "watchdog": wd, "roster_audit": roster_audit,
        "official_nvs_complete": nvs_chk,
        "official_nvs_128": {"in": nvs_sum.get("in"), "out": nvs_sum.get("out"), "all": nvs_sum.get("all")},
        "raw_virtual_rgb": rv_sum, "forgetting": forgetting, "tls_360s": tls_sum,
        "localization": {**loc_sum, "zero_writeback_raw_eq_refined": zero_wb},
        "throughput": thr, "iter_s_drop_frac": drop_frac,
        "cred_d2_summary": cred_sum, "cred_d2_csv": cred_csv,
        "gpu_telemetry": gpu_sum, "pid_gpu_telemetry": pid_gpu,
        "eval_gpu_telemetry": eval_gpu, "eval_pid_gpu_telemetry": eval_pid,
        "eval_vram_deferred": bool(args.allow_live_eval_vram_defer),
        "exceeds_4608_diag": (float(reserved) > RESERVED_DIAG_MIB) if reserved is not None else None,
        "eval_exceeds_4608_diag": (float(eval_res) > RESERVED_DIAG_MIB) if eval_res is not None else None,
        "eval_wall_sec": round(time.time() - t0, 3),
    }
    (out_dir / "seed_oxf_r1_arm_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"kind": args.kind, "seed": args.seed, "hard_stops": stops, "terminal_N": term_n,
                      "all128_psnr": (nvs_sum.get("all") or {}).get("psnr_db_mean")}))
    return 3 if stops else 0


if __name__ == "__main__":
    raise SystemExit(main())
