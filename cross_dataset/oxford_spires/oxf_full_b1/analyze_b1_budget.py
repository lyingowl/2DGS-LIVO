#!/usr/bin/env python3
"""Measure actual Python/torch/rospy import & CausalReplayBridge._load timings on host,
align with compensation1 historical RTX 3060 bootstrap/checkpoint/close timings,
compute exact B1-R1 candidate budget margins (450s vs 480s), and write draft
140/160/170-free B1-R1 candidate config files (unapproved; GPU NOT executed).
"""
import json
import os
import queue
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault('CUDA_VISIBLE_DEVICES', '')

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
FIX_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
SPLIT_PATH = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
REPO = OX / 'integration' / 'source' / 'repo'
COMP_DIR = OX / 'runs' / '20261113T_oxford_user_entry_global8' / 'attempts' / '20261117T_oxf_entry_compensation1'
B1_CPU_JSON = OX / 'diagnostics' / 'oxf_full_b1' / 'b1_cpu_gate_summary.json'
OUT_DIR = OX / 'diagnostics' / 'oxf_b1_cpu_fix'
CAND_DIR = OUT_DIR / 'candidate_configs'
GS_PY = '/home/zcyf/anaconda3/envs/gs_env/bin/python'


def measure_subprocess_import():
    code = (
        "import os, sys, time; t0=time.monotonic(); "
        "os.environ['CUDA_VISIBLE_DEVICES']=''; "
        "sys.path.insert(0, '/opt/ros/noetic/lib/python3/dist-packages'); "
        "sys.path.insert(0, '" + str(REPO) + "'); "
        "import torch, rospy, yaml; "
        "from scene import CameraProvider, PointCloudProvider; "
        "from utils.causal_replay import CausalReplayBridge; "
        "from utils.oxford_source import Cam0SplitIndex; "
        "print(round(time.monotonic() - t0, 4))"
    )
    vals = []
    for _ in range(3):
        t0 = time.monotonic()
        p = subprocess.run([GS_PY, '-c', code], capture_output=True, text=True, check=True)
        wall = time.monotonic() - t0
        vals.append({'subprocess_total_sec': round(wall, 4), 'inside_import_sec': float(p.stdout.strip().splitlines()[-1])})
    return vals


def measure_replay_load(replay_dir):
    sys.path.insert(0, str(REPO))
    from utils.causal_replay import CausalReplayBridge
    from utils.oxford_source import Cam0SplitIndex
    split = Cam0SplitIndex.load(str(SPLIT_PATH))
    vals = []
    for _ in range(3):
        t0 = time.monotonic()
        br = CausalReplayBridge(str(replay_dir), split, queue.Queue(maxsize=32), queue.Queue(),
                                speed=1.0, bootstrap_pause=True)
        dt = time.monotonic() - t0
        vals.append((round(dt, 4), len(br._events), br))
    return vals


def historical_comp_timings():
    gs = json.loads((COMP_DIR / 'governance' / 'guard_status.json').read_text())
    rr = json.loads((COMP_DIR / 'governance' / 'ready_runtime.json').read_text())
    r4_first = json.loads((COMP_DIR / 'r4' / 'events.jsonl').open().readline())
    import re
    console = (COMP_DIR / 'train_console.log').read_text()
    drain_m = re.search(r'\[INFO\] \[([0-9.]+)\]: \[KF-STOP\] DRAINING wait to D completed: ([0-9.]+) ms', console)
    closed_m = re.search(r'\[INFO\] \[([0-9.]+)\]: \[KF-STOP\] gate CLOSED', console)
    ckpt_m = re.search(r'\[INFO\] \[([0-9.]+)\]: \[GS-Q1\] terminal checkpoint saved', console)
    lc_m = re.search(r'\[INFO\] \[([0-9.]+)\]: \[T-M1\] frame lifecycle written', console)
    started_w = gs['started_wall_sec']
    ready_w = gs['ready_wall_sec']
    work_w = gs['work_deadline_wall_sec']
    term_w = gs['termination_wall_sec']
    return {
        'replay_events_global8': rr['events_total'],
        'launch_to_ready_sec': round(gs['ready_monotonic_sec'] - gs['started_monotonic_sec'], 6),
        'bootstrap_and_r3_to_ready_sec': round((r4_first['monotonic_ns'] / 1e9) - gs['started_monotonic_sec'], 6),
        'work_deadline_wall_sec': work_w,
        'drain_done_after_work_sec': round(float(drain_m.group(1)) - work_w, 4) if drain_m else None,
        'gate_closed_after_work_sec': round(float(closed_m.group(1)) - work_w, 4) if closed_m else None,
        'ckpt_saved_after_work_sec': round(float(ckpt_m.group(1)) - work_w, 4) if ckpt_m else None,
        'ckpt_write_duration_sec': round(float(ckpt_m.group(1)) - float(closed_m.group(1)), 4) if (ckpt_m and closed_m) else None,
        'ckpt_bytes': (COMP_DIR / 'terminal_checkpoint' / 'terminal_004450.pth').stat().st_size,
        'lifecycle_written_after_work_sec': round(float(lc_m.group(1)) - work_w, 4) if lc_m else None,
        'hit_hard_170s_while_in_r4_close_after_work_sec': round(term_w - work_w, 4),
    }


def write_candidate_configs(br_fix, cand_work_sec=419.0, cand_hard_sec=450.0, cand_hard_safe_sec=480.0):
    CAND_DIR.mkdir(parents=True, exist_ok=True)
    # Candidate release_plan.json (419.0 work / 450.0 vs 480.0 noted; NEVER active without Planner/user approval)
    rel_plan = {
        'schema': 'oxford-causal-replay-release-plan-v1',
        'status': 'DRAFT_CANDIDATE_UNAPPROVED_DO_NOT_EXECUTE_GPU',
        'run_id': 'oxford_full_b1_r1_candidate',
        'replay_dir': str(FIX_REPLAY),
        'source_first': br_fix.source_first,
        'source_last': br_fix.source_last,
        'source_span_sec': br_fix.source_span_sec,
        'recorded_wall_span_sec': br_fix.span_sec,
        'events_total': len(br_fix._events),
        'keyframes_total': sum(1 for e in br_fix._events if e['kind'] == 'keyframe'),
        'clouds_total': sum(1 for e in br_fix._events if e['kind'] == 'cloud'),
        'target_progress_sec': 360.0,
        'rate': 1.0,
        'ready_budget_sec': cand_work_sec,
        'hard_limit_sec': cand_hard_sec,
        'recommended_safe_hard_limit_sec': cand_hard_safe_sec,
        'stop_margin_sec': 0.5,
        'source_filter': False,
        'dynamic_roi': False,
        'deadline_offset_sec': cand_work_sec,
        'deadline_definition': f'real READY + {cand_work_sec} s (C = READY + {cand_work_sec - 0.5} s after replay end READY + 418.039 s); launch hard limit requires explicit user approval ({cand_hard_sec} s tight warm-only vs {cand_hard_safe_sec} s buffered)',
        'ready_definition': 'runtime marker written only after both real providers consumed the bootstrap prefix; no prepared READY',
        'release_semantics': 'recorded processing-wall recv_ts order at 1x; no compression, no extra delay, no replay of the bootstrap prefix',
        'first_remaining_progress_sec': None,
    }
    r3_manifest = {
        'schema': 'tmr-r3b-manifest-v2',
        'status': 'DRAFT_CANDIDATE_UNAPPROVED_DO_NOT_EXECUTE_GPU',
        'run_id': 'oxford_full_b1_r1_candidate',
        'evidence_kind': 'recorded source-timeline boundary; release wall is separate and not a bag-record publication',
        'target_progress_sec': 360.0,
        'targets_sec': [360.0],
        'checkpoint_targets_sec': [360.0],
        'wall_budget_sec': cand_work_sec,
        'deadline_offset_sec': cand_work_sec,
        'terminal_snapshot': True,
        'terminal_watermark': 'actual consumed source progress at capture; never target 360',
        'frozen_train_md5s': [],
        'expected_train40': 0,
        'train40_source': 'disabled: Oxford uses the independent official 128-image evaluation, not an in-process fixed-40 probe',
        'train40_selected_count': 0,
        'cal21_md5s': [],
        'hist60_md5s': [],
        'frozen_holdout_md5s': [],
        'fixed40_manifest': '',
        'hist60_split_applicability': {'train': None, 'test': None},
        'identity_split_manifest': str(SPLIT_PATH),
        'identity_split_semantics': 'official cam0 in23/out105 are both held-out test; a valid observed UID absent from both is train',
        'mapping': {
            'bag_run_id': '20261119T_oxf_ram_fix',
            'bag_sha256': None,
            'publication_origin_sec': br_fix.source_first,
            'scope': 'bag_record',
            'topic_offsets_sec': {'rgb': 0.0, 'odom': 0.0, 'cloud': 0.0},
            'progress_semantics': 'source progress = recorded image header_ts (or cloud oxford_reference_ns/1e9) minus source_first',
            'release_semantics': 'event release follows recorded processing-wall recv_ts offsets after real READY at 1x',
            'event_record': 'Oxford FIX native replay manifest.jsonl keyframes/pointclouds',
        },
        'probe_protocol': 'disabled; no first/exit fixed-40 probe list for Oxford',
        'reference_camera_package': 'independent official cam0 128-image evaluation',
        'terminal_post_eval': {
            'denominator': 'no in-process fixed-40; terminal checkpoint is exported for independent 128-image evaluation',
            'identities': 'official cam0 in23/out105 from official_cam0_split.json',
            'timing': 'independent evaluation is a separate <=180 s process, excluded from training budget',
        },
        'runtime_ready_required': True,
        'runtime_ready_source': 'causal replay ready_runtime.json written after both real providers consumed the bootstrap prefix',
    }
    (CAND_DIR / 'release_plan_candidate.json').write_text(json.dumps(rel_plan, indent=2))
    (CAND_DIR / 'r3_manifest_candidate.json').write_text(json.dumps(r3_manifest, indent=2))

    # Validate r3_manifest matches expected_r3_wall_budget_sec
    sys.path.insert(0, str(REPO))
    from utils.tmr_boundary import expected_r3_wall_budget_sec
    assert expected_r3_wall_budget_sec(r3_manifest) == cand_work_sec

    # Ensure zero stale 140/160/170 budget literals appear anywhere in candidate configs
    text_all = (CAND_DIR / 'release_plan_candidate.json').read_text() + (CAND_DIR / 'r3_manifest_candidate.json').read_text()
    stale_tokens = [tok for tok in ('140', '160', '170') if tok in text_all]
    return stale_tokens


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    imp_runs = measure_subprocess_import()
    fix_loads = measure_replay_load(FIX_REPLAY)
    g8_loads = measure_replay_load(OX / 'runs' / '20261113T_oxford_user_entry_global8' / 'replay')
    comp = historical_comp_timings()
    b1_gate = json.loads(B1_CPU_JSON.read_text()) if B1_CPU_JSON.is_file() else {}
    stale_tokens = write_candidate_configs(fix_loads[0][2])

    imp_med = sorted(r['subprocess_total_sec'] for r in imp_runs)[1]
    fix_load_warm_med = sorted(v[0] for v in fix_loads)[1]
    # Include cold/uncached reference 10.592s from B1 verify_b1_cpu
    fix_load_cold_ref = b1_gate.get('real_fix_replay', {}).get('load_wall_sec', 10.592)

    # Historical bootstrap reference in compensation1: launch->READY (6.355s) minus (~3.1s import + ~2.4s load4043) ~ 1-2s
    est_bootstrap_cuda_sec = 2.0  # conservative 1.5-3.0s CUDA alloc + first create_from_pcd
    ready_360_milestone = 416.807294
    ready_end_milestone = 418.038573
    work_sec = 419.0  # D = READY + 419.0s -> cutoff C = READY + 418.5s (after last event 418.039s)
    # Teardown post-D: ~0.35s drain + 2.0..5.0s checkpoint save (scaled for 360s map) + 2.0..4.0s FlowLedger.close (3x comp1)
    teardown_low = 4.5
    teardown_high = 9.5

    warm_launch_to_ready = round(imp_med + fix_load_warm_med + est_bootstrap_cuda_sec, 3)
    cold_launch_to_ready = round(imp_med + fix_load_cold_ref + est_bootstrap_cuda_sec, 3)

    total_warm_low = round(warm_launch_to_ready + work_sec + teardown_low, 3)
    total_warm_high = round(cold_launch_to_ready + work_sec + teardown_high, 3)

    summary = {
        'schema': 'oxf-b1-cpu-fix-budget-v1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'measured_import_subprocesses': imp_runs,
        'measured_import_median_sec': imp_med,
        'measured_fix_load_10468_warm_sec': [v[0] for v in fix_loads],
        'measured_fix_load_warm_median_sec': fix_load_warm_med,
        'b1_verify_fix_load_colder_ref_sec': fix_load_cold_ref,
        'measured_global8_load_4043_sec': [v[0] for v in g8_loads],
        'historical_compensation1_rtx3060': comp,
        'replay_1x_milestones_from_ready_sec': {
            'target_last_out_first_ge': 410.552246,
            'target_360s_first_ge_discrete': ready_360_milestone,
            'target_360s_after_boot_recv': 416.797055,
            'replay_end_361_196s': ready_end_milestone,
        },
        'recommended_internal_work_sec': work_sec,
        'recommended_stop_margin_sec': 0.5,
        'projected_total_launch_to_exit_sec': {
            'warm_optimistic': total_warm_low,
            'colder_cache_and_larger_ckpt': total_warm_high,
            'startup_cold_import_caveat': 'train_slam.py:4490 notes cold torch/CUDA import can fluctuate 4-50 s on completely uncached disk',
        },
        'budget_comparison': {
            'original_420s': {
                'hard_sec': 420.0,
                'feasible': False,
                'margin_sec_warm': round(420.0 - total_warm_low, 3),
                'shortfall_note': 'Impossible even with zero teardown; READY+416.807s leaves only 3.193s for launch+init+load+bootstrap+save+exit.',
            },
            'candidate_450s': {
                'hard_sec': 450.0,
                'eval_sec': 180.0,
                'total_cuda_cap_sec': 630.0,
                'margin_sec_warm_optimistic': round(450.0 - total_warm_low, 3),
                'margin_sec_colder_estimate': round(450.0 - total_warm_high, 3),
                'assessment': 'TIGHT / CONDITIONAL: fits on warm cache with ~4-16 s margin, but risky if checkpoint size (>600 MB) + FlowLedger.close (~130k rows) or cold import exceeds 18 s before READY.',
            },
            'recommended_buffered_480s': {
                'hard_sec': 480.0,
                'eval_sec': 180.0,
                'total_cuda_cap_sec': 660.0,
                'margin_sec_warm_optimistic': round(480.0 - total_warm_low, 3),
                'margin_sec_colder_estimate': round(480.0 - total_warm_high, 3),
                'assessment': 'SAFE MARGIN: provides ~34-46 s engineering buffer without altering 1x speed, 360 s source window, or work_sec=419.0 s.',
            },
        },
        'candidate_configs_stale_140_160_170_tokens': stale_tokens,
    }
    (OUT_DIR / 'b1_budget_breakdown.json').write_text(json.dumps(summary, indent=2))
    print(json.dumps({
        'import_median_sec': imp_med,
        'fix_load_warm_median_sec': fix_load_warm_med,
        'total_warm_low_sec': total_warm_low,
        'total_warm_high_sec': total_warm_high,
        'margin_under_450s': [summary['budget_comparison']['candidate_450s']['margin_sec_colder_estimate'], summary['budget_comparison']['candidate_450s']['margin_sec_warm_optimistic']],
        'margin_under_480s': [summary['budget_comparison']['recommended_buffered_480s']['margin_sec_colder_estimate'], summary['budget_comparison']['recommended_buffered_480s']['margin_sec_warm_optimistic']],
        'stale_tokens': stale_tokens,
    }, indent=2))
    return 0 if not stale_tokens else 1


if __name__ == '__main__':
    raise SystemExit(main())
