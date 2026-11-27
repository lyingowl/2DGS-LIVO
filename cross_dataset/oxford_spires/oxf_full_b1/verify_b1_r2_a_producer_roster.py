#!/usr/bin/env python3
"""OXF-FULL-B1-R2 Deliverable A CPU verification suite.

Pure CPU verification (CUDA_VISIBLE_DEVICES=""). Never touches CUDA, ROS
playback, frozen baselines, FIX replay, or core root files.

Exercises:
  T1: Real producer chain (assembled B1 workcopy: CausalReplayBridge ->
      CameraProvider -> FlowLedger -> GaussianModel.optimizer_step ->
      FlowLedger.gpu_completed with explicitly mocked CUDA synchronization ->
      FlowLedger.close) -> oxford_eval_prepare.b1_gradient_roster on a real
      FIX replay small sample (both full-digest and light-audit modes, plus
      real gpu_completed skip/claim failure paths).
  T2: Multi-participant consumer contract fixture (valid multi-camera step +
      duplicate-within-step / length-mismatch / partial-missing rejections).
  T3: Duplicate same UID (valid multi-iteration updates vs duplicate
      rgb_replayed/accept_train overwrite conflicts & two-occurrences-one-UID).
  T4: Missing/empty participants, unresolved occurrences, missing
      accept_train, missing/mismatched selection, missing/mismatched
      optimizer_step_verified, nonfinite/zero-effective gradient, order
      violations, unclosed sqlite-only ledger, and selection-only ledger.
  T5: Held-out (in23/out105) and unknown UID / accept_test leak rejections.
  T6: Stale epoch & old global8 replay mixup rejections (direct global8 dir,
      global8 replay_recv_ts ledger vs FIX replay, post-checkpoint / post-R3
      iteration cutoff, duplicate/non-monotonic rgb_update_seq & step_token).
  T7: Existing R1 scripts inventory check (prepare_b1_r1.py, train_b1_r1.sh,
      b1_leak_watchdog.py, b1_tls_prepare.py) & legacy admitted_from_probe
      compatibility check.
"""
import contextlib
import importlib.util
import json
import os
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types as _types
from pathlib import Path

os.environ['CUDA_VISIBLE_DEVICES'] = ''

import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
FIX_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
GLOBAL8_REPLAY = OX / 'runs' / '20261113T_oxford_user_entry_global8' / 'replay'
SPLIT_PATH = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
B1_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1'
PREPARE_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_prepare.py'

RESULTS = []


def check(name, cond, detail=''):
    tag = 'PASS' if cond else 'FAIL'
    print('[%s] %s %s' % (tag, name, detail))
    RESULTS.append({'name': name, 'passed': bool(cond), 'detail': str(detail)})
    if not cond:
        raise AssertionError('check failed: %s (%s)' % (name, detail))


def expect_exit(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except SystemExit as exc:
        return str(exc)
    raise AssertionError('expected SystemExit from %s' % getattr(fn, '__name__', fn))


def _install_cpu_ros_and_knn_stubs():
    mod = _types.ModuleType('rospy')

    class _Time(object):
        @staticmethod
        def now():
            return _types.SimpleNamespace(to_sec=lambda: time.time())

    mod.Time = _Time
    mod.is_shutdown = lambda: False
    mod.get_param = lambda name, default=None: default
    mod.wait_for_service = lambda *a, **k: None
    mod.ROSInterruptException = RuntimeError
    for name in ('loginfo', 'logwarn', 'logerr', 'loginfo_throttle',
                 'logwarn_throttle', 'logerr_throttle', 'logdebug'):
        setattr(mod, name, lambda *a, **k: None)
    sys.modules['rospy'] = mod

    ply = _types.ModuleType('plyfile')
    ply.PlyData = object
    ply.PlyElement = object
    sys.modules.setdefault('plyfile', ply)

    sk = _types.ModuleType('simple_knn')
    sk.__path__ = []
    skc = _types.ModuleType('simple_knn._C')
    skc.distCUDA2 = lambda *a, **k: None
    sk._C = skc
    sys.modules.setdefault('simple_knn', sk)
    sys.modules.setdefault('simple_knn._C', skc)

    # Pure-CPU test shim for scene/cameras.py `.cuda()` calls; CUDA stays uninitialized.
    torch.Tensor.cuda = lambda self, *a, **k: self


@contextlib.contextmanager
def mocked_cuda_sync_stub():
    """Explicitly mocked CUDA event/stream synchronization for CPU tests only.

    Real FlowLedger.gpu_completed calls torch.cuda.Event().record(...) and
    event.synchronize(). With CUDA_VISIBLE_DEVICES='' no CUDA runtime exists;
    this stub lets the real FlowLedger.gpu_completed and claim_optimizer_receipt
    execute on CPU while recording that synchronization was mocked.
    """
    calls = {'record': 0, 'synchronize': 0, 'current_stream': 0}

    class _MockCudaEvent(object):
        def record(self, stream=None):
            calls['record'] += 1

        def synchronize(self):
            calls['synchronize'] += 1

    orig_event = torch.cuda.Event
    orig_stream = torch.cuda.current_stream
    torch.cuda.Event = _MockCudaEvent
    torch.cuda.current_stream = lambda device=None: (
        calls.__setitem__('current_stream', calls['current_stream'] + 1) or 'mocked_cpu_stream'
    )
    try:
        yield calls
    finally:
        torch.cuda.Event = orig_event
        torch.cuda.current_stream = orig_stream


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _assemble_workcopy(tmp_root: Path) -> Path:
    builder = _load_module('build_b1_workcopy', B1_DIR / 'build_b1_workcopy.py')
    wc = tmp_root / 'b1_workcopy'
    builder.assemble(str(wc))
    return wc


def _make_fix_subset(tmp_root: Path, n_kfs: int = 12, n_pcs: int = 4, name: str = 'fix_subset') -> Path:
    """Create a hardlinked small-sample FIX replay subset without copying/editing FIX."""
    rows = [json.loads(ln) for ln in (FIX_REPLAY / 'manifest.jsonl').read_text().splitlines() if ln.strip()]
    kfs = [r for r in rows if r.get('type') == 'keyframe'][:n_kfs]
    pcs = [r for r in rows if r.get('type') == 'pointcloud'][:n_pcs]
    sub = tmp_root / name
    sub.mkdir(parents=True, exist_ok=True)
    with (sub / 'manifest.jsonl').open('w') as fh:
        for r in pcs + kfs:
            src = FIX_REPLAY / r['path']
            dst = sub / r['path']
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                os.link(src, dst)
            fh.write(json.dumps(r) + '\n')
    return sub


def _make_cpu_gaussian_model(GaussianModelCls, light_audit: bool = False):
    model = GaussianModelCls(sh_degree=0)
    model._xyz = nn.Parameter(torch.randn(8, 3, dtype=torch.float32))
    model._features_dc = nn.Parameter(torch.randn(8, 1, 3, dtype=torch.float32))
    model._features_rest = nn.Parameter(torch.zeros(8, 0, 3, dtype=torch.float32))
    model._opacity = nn.Parameter(torch.randn(8, 1, dtype=torch.float32))
    model._scaling = nn.Parameter(torch.randn(8, 2, dtype=torch.float32))
    model._rotation = nn.Parameter(torch.randn(8, 4, dtype=torch.float32))
    model.optimizer = torch.optim.SGD(
        [model._xyz, model._features_dc, model._opacity, model._scaling, model._rotation],
        lr=0.1,
    )
    model._r3_map_lock = threading.RLock()
    model._r4_light_audit = bool(light_audit)
    return model


def _wait_for(pred, timeout=8.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.01)
    return False


def _run_real_producer_flow(wc_dir: Path, replay_sub: Path, tmp_root: Path,
                            prepare_mod, light_audit: bool = False, tag: str = 'full'):
    """Exercise real CausalReplayBridge -> CameraProvider -> FlowLedger -> GaussianModel."""
    if str(wc_dir) not in sys.path:
        sys.path.insert(0, str(wc_dir))
    from utils.oxford_source import Cam0SplitIndex
    from utils.causal_replay import CausalReplayBridge
    from utils.tmr_flow import FlowLedger, emit, flow_integrity
    from scene import CameraProvider
    from scene.gs_a5_pipeline import LatestCloudQueue
    from scene.gaussian_model import GaussianModel

    split = Cam0SplitIndex.load(str(SPLIT_PATH))
    r4_dir = tmp_root / ('r4_' + tag)
    flow = FlowLedger(r4_dir, run_id='b1_r2_a_' + tag)
    kf_q = queue.Queue(maxsize=64)
    pc_q = LatestCloudQueue(8)
    pc_q.set_flow(flow)

    bridge = CausalReplayBridge(
        str(replay_sub), split, kf_q, pc_q,
        speed=20.0, flow=flow,
    )
    cam_prov = CameraProvider(
        keyframe_queue=kf_q,
        model_path=str(tmp_root / ('model_' + tag)),
        fx=160.0, fy=160.0, cx=159.5, cy=119.5, width=320, height=240,
        window_size=32, test_every=8, train_accept_min_interval_sec=0.0,
        max_pose_step_m=100.0, max_pose_rot_deg=180.0,
        min_pose_step_m=0.0, min_pose_rot_deg=0.0,
        max_keyframe_age_sec=0.0,
        flow=flow,
        oxford_split_manifest=str(SPLIT_PATH),
        oxf_gate_source_continuity=True,
    )
    bridge.start()
    try:
        ok = _wait_for(lambda: len(cam_prov.get_train_cameras()) >= 5 and bridge._stats.get('closed', 0) == 1 and kf_q.empty())
        check('t1.%s.bridge_to_provider_ingested' % tag, ok,
              'train_cams=%d stats=%s' % (len(cam_prov.get_train_cameras()), bridge._stats))
        cams = cam_prov.get_train_cameras()
        check('t1.%s.no_test_cameras_admitted' % tag, len(cam_prov.get_test_cameras()) == 0,
              len(cam_prov.get_test_cameras()))
    finally:
        bridge.stop_accepting(timeout=2.0)
        cam_prov.shutdown()

    model = _make_cpu_gaussian_model(GaussianModel, light_audit=light_audit)
    expected_uids = []
    with mocked_cuda_sync_stub() as sync_calls:
        # Exercise real gpu_completed skip paths BEFORE valid updates.
        sel_skip = emit(flow, 'selected', cams[0], iteration=1, budget_tag='t1')
        # 1) Missing/stale receipt -> skip
        skip1 = flow.gpu_completed(cams[0], model, True, True, 1, sel_skip['event_id'], step_result=None)
        check('t1.%s.skip_missing_receipt' % tag,
              skip1.get('stage') == 'skip' and skip1.get('reason') == 'missing_stale_or_mismatched_optimizer_receipt',
              skip1)

        # 2) Real optimizer_step, then finite_loss=False -> skip (consumes receipt!)
        ctx2 = dict(participants=[cams[0].flow_occurrence_id], selection_event_ids=[sel_skip['event_id']], iteration=2)
        for p in model.optimizer.param_groups[0]['params']:
            p.grad = torch.ones_like(p.data) * 0.05
        model.optimizer_step(_r4_context=ctx2)
        skip2 = flow.gpu_completed(cams[0], model, False, True, 2, sel_skip['event_id'],
                                   step_result=model._r3_last_optimizer_result)
        check('t1.%s.skip_nonfinite_loss' % tag,
              skip2.get('stage') == 'skip' and skip2.get('reason') == 'nonfinite_or_no_effective_gradient',
              skip2)

        # 3) Reusing the already-consumed receipt -> skip
        skip3 = flow.gpu_completed(cams[0], model, True, True, 2, sel_skip['event_id'],
                                   step_result=model._r3_last_optimizer_result)
        check('t1.%s.skip_reused_receipt' % tag,
              skip3.get('stage') == 'skip' and skip3.get('reason') == 'missing_stale_or_mismatched_optimizer_receipt',
              skip3)

        # 4) Mismatched participant/iteration claim -> skip
        ctx4 = dict(participants=[cams[0].flow_occurrence_id], selection_event_ids=[sel_skip['event_id']], iteration=3)
        model.optimizer_step(_r4_context=ctx4)
        skip4 = flow.gpu_completed(cams[1], model, True, True, 3, sel_skip['event_id'],
                                   step_result=model._r3_last_optimizer_result)
        check('t1.%s.skip_mismatched_participant' % tag,
              skip4.get('stage') == 'skip' and skip4.get('reason') == 'missing_stale_or_mismatched_optimizer_receipt',
              skip4)

        # 4b) effective_gradient=False -> skip
        ctx4b = dict(participants=[cams[0].flow_occurrence_id], selection_event_ids=[sel_skip['event_id']], iteration=4)
        model.optimizer_step(_r4_context=ctx4b)
        skip4b = flow.gpu_completed(cams[0], model, True, False, 4, sel_skip['event_id'],
                                    step_result=model._r3_last_optimizer_result)
        check('t1.%s.skip_zero_effective_gradient' % tag,
              skip4b.get('stage') == 'skip' and skip4b.get('reason') == 'nonfinite_or_no_effective_gradient',
              skip4b)

        # 4c) Full-audit mode: zero-grad step (changed=False) -> skip('no_parameter_change')
        if not light_audit:
            model.optimizer.zero_grad(set_to_none=True)
            ctx4c = dict(participants=[cams[0].flow_occurrence_id], selection_event_ids=[sel_skip['event_id']], iteration=5)
            model.optimizer_step(_r4_context=ctx4c)
            skip4c = flow.gpu_completed(cams[0], model, True, True, 5, sel_skip['event_id'],
                                        step_result=model._r3_last_optimizer_result)
            check('t1.%s.skip_no_parameter_change' % tag,
                  skip4c.get('stage') == 'skip' and skip4c.get('reason') == 'no_parameter_change',
                  skip4c)

        # 5) Valid optimizer updates for cams[0..4] (including repeated update on cams[0]).
        selected_cams = [cams[0], cams[1], cams[2], cams[0], cams[3], cams[4]]
        for step_idx, cam in enumerate(selected_cams, start=10):
            sel_ev = emit(flow, 'selected', cam, iteration=step_idx, budget_tag='t1_valid')
            ctx = dict(
                participants=[cam.flow_occurrence_id],
                selection_event_ids=[sel_ev['event_id']],
                iteration=step_idx,
            )
            for p in model.optimizer.param_groups[0]['params']:
                p.grad = torch.ones_like(p.data) * 0.02
            model.optimizer_step(_r4_context=ctx)
            comp_ev = flow.gpu_completed(
                cam, model, True, True, step_idx, sel_ev['event_id'],
                step_result=model._r3_last_optimizer_result,
            )
            # Must be strictly JSON-serializable without NaN/Inf.
            serialized = json.dumps(comp_ev, allow_nan=False)
            check('t1.%s.gpu_completed_serializable_%d' % (tag, step_idx),
                  comp_ev.get('stage') == 'optimizer_completed' and bool(serialized),
                  comp_ev.get('stage'))
            check('t1.%s.gpu_completed_fields_%d' % (tag, step_idx),
                  comp_ev.get('completion_evidence') == 'cuda_event_synchronize'
                  and comp_ev.get('participant_occurrence_ids') == [cam.flow_occurrence_id]
                  and comp_ev.get('selection_event_ids') == [sel_ev['event_id']]
                  and isinstance(comp_ev.get('optimizer_verification_event_id'), int)
                  and isinstance(comp_ev.get('step_token'), str) and bool(comp_ev.get('step_token'))
                  and comp_ev.get('finite_loss') is True
                  and comp_ev.get('effective_gradient') is True,
                  comp_ev)
            model.optimizer.zero_grad(set_to_none=True)
            expected_uids.append(cam.oxford_source_uid)

        check('t1.%s.mocked_cuda_sync_invoked' % tag,
              sync_calls['synchronize'] >= len(selected_cams), sync_calls)

    # Write a matching terminal checkpoint filename so checkpoint cutoff is also exercised.
    ckpt_path = tmp_root / ('terminal_000015_%s.pth' % tag)
    ckpt_path.write_bytes(b'cpu_stub_ckpt_not_torch')
    # Actually test exact naming terminal_%06d.pth
    ckpt_dir = tmp_root / ('ckpt_' + tag)
    ckpt_dir.mkdir(exist_ok=True)
    (ckpt_dir / 'terminal_000015.pth').write_bytes(b'cpu_stub_ckpt')

    close_res = flow.close({'evidence_kind': 'cpu_producer_sync_stub_mocked_cuda_sync'})
    check('t1.%s.flow_integrity_no_errors' % tag,
          close_res['integrity']['errors'] == [], close_res['integrity']['errors'])

    out_json = tmp_root / ('roster_%s.json' % tag)
    r3_term = tmp_root / ('r3_terminal_%s.json' % tag)
    r3_term.write_text(json.dumps({
        'iteration': 15, 'rgb_update_seq': 6,
        'consumed_progress_max': 1.0, 'admitted_progress_max': 1.0, 'stop_gate_valid': True,
    }))
    cli_proc = subprocess.run(
        [
            sys.executable, str(PREPARE_PY), 'b1-grad-roster',
            '--r4-events', str(r4_dir / 'events.jsonl'),
            '--replay-dir', str(replay_sub),
            '--out', str(out_json),
            '--split', str(SPLIT_PATH),
            '--r3-terminal', str(r3_term),
            '--checkpoint', str(ckpt_dir),
        ],
        env=dict(os.environ, CUDA_VISIBLE_DEVICES=''),
        capture_output=True, text=True, check=False,
    )
    check('t1.%s.cli_b1_grad_roster_exit0' % tag, cli_proc.returncode == 0, cli_proc.stdout + cli_proc.stderr)
    roster = json.loads(out_json.read_text())
    check('t1.%s.roster_closed_ready' % tag,
          roster['gradient_attribution_closed'] is True and roster['status'] == 'ready',
          roster['status'])
    check('t1.%s.roster_counts' % tag,
          roster['total_optimizer_completed_events'] == 6
          and roster['effective_optimizer_completed_events'] == 6
          and roster['total_participant_slots'] == 6
          and roster['resolved_participants'] == 6
          and roster['unique_gradient_cameras'] == 5
          and roster['missing_or_empty_participants'] == 0
          and roster['unresolved_occurrences'] == 0
          and roster['identity_conflicts'] == 0
          and roster['verification_or_chain_errors'] == 0,
          {k: roster[k] for k in ('total_optimizer_completed_events', 'resolved_participants',
                                  'unique_gradient_cameras', 'identity_conflicts', 'verification_or_chain_errors')})

    # Verify exact small-sample FIX NPZ join fidelity (UID, header_ts, recv_ts, md5, w2c, K).
    by_uid = {e['source_uid']: e for e in roster['entries']}
    check('t1.%s.unique_uids_exact' % tag, set(by_uid) == set(expected_uids),
          (len(by_uid), len(set(expected_uids))))
    check('t1.%s.repeated_uid_updates_counted' % tag,
          by_uid[cams[0].oxford_source_uid]['gradient_updates'] == 2,
          by_uid[cams[0].oxford_source_uid]['gradient_updates'])
    for e in roster['entries']:
        with np.load(e['replay_path'], allow_pickle=False) as d:
            check('t1.%s.npz_join_%s' % (tag, e['source_uid']),
                  str(d['oxford_source_uid']) == e['source_uid']
                  and str(d['image_md5']) == e['image_md5']
                  and abs(float(d['header_ts']) - e['source_time']) <= 1e-9
                  and abs(float(d['recv_ts']) - e['replay_recv_ts']) <= 1e-9
                  and np.allclose(np.asarray(d['pose'], dtype=np.float64), np.asarray(e['w2c'], dtype=np.float64))
                  and abs(float(d['fx']) - e['fx']) <= 1e-9,
                  e['source_uid'])


def _base_ledger_rows(replay_sub: Path, n: int = 3):
    """Build a minimal valid closed R4 ledger list backed by real FIX NPZ metadata."""
    rows_manifest = [json.loads(ln) for ln in (replay_sub / 'manifest.jsonl').read_text().splitlines() if ln.strip()]
    kfs = [r for r in rows_manifest if r['type'] == 'keyframe'][:n]
    ev_rows = []
    t = 1_000_000_000
    occs = []
    for idx, kf in enumerate(kfs, start=1):
        with np.load(replay_sub / kf['path'], allow_pickle=False) as d:
            suid = str(d['oxford_source_uid'])
            ht = float(d['header_ts'])
            rt = float(d['recv_ts'])
        oid = 'fix_run:rgb:%d' % idx
        occs.append((oid, suid, ht, rt, idx))
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'rgb_replayed', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'domain': 'replay', 'topic': 'rgb',
            'source_uid': suid, 'source_time': ht, 'replay_recv_ts': rt,
        })
        t += 100
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'accept_train', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': idx, 'frame_uid': idx - 1,
        })
        t += 100
    return ev_rows, occs, t


def _finalize_jsonl(path: Path, ev_rows: list, add_run_end: bool = True):
    rows = list(ev_rows)
    if add_run_end:
        last_t = max((r.get('monotonic_ns', 0) for r in rows), default=1) + 100
        rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(rows) + 1,
            'stage': 'run_end', 'occurrence_id': None,
            'monotonic_ns': last_t, 'clock': 'host_monotonic_ns',
            'hook_elapsed_ns': 1,
        })
    for idx, r in enumerate(rows, start=1):
        r['event_id'] = idx
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
    return path


def _add_valid_step(ev_rows: list, occs_step: list, t: int, it: int, seq: int, tok: str):
    sel_ids = []
    part_ids = []
    for oid, *_ in occs_step:
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'selected', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': it,
        })
        sel_ids.append(len(ev_rows))
        part_ids.append(oid)
        t += 50
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'optimizer_step_verified', 'occurrence_id': None,
        'monotonic_ns': t, 'clock': 'host_monotonic_ns',
        'iteration': it, 'step_token': tok,
        'audit_mode': 'light', 'parameter_change_verified': False, 'changed': None,
        'participant_occurrence_ids': part_ids,
        'selection_event_ids': sel_ids,
        'completion_evidence': 'cuda_event_synchronize',
    })
    ver_id = len(ev_rows)
    t += 50
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'optimizer_completed', 'occurrence_id': part_ids[0],
        'monotonic_ns': t, 'clock': 'host_monotonic_ns',
        'iteration': it, 'rgb_update_seq': seq, 'step_token': tok,
        'optimizer_verification_event_id': ver_id,
        'audit_mode': 'light', 'parameter_change_verified': False,
        'participant_occurrence_ids': part_ids,
        'selection_event_ids': sel_ids,
        'completion_evidence': 'cuda_event_synchronize',
        'finite_loss': True, 'effective_gradient': True,
    })
    return t + 50


def run_consumer_fixtures(prepare_mod, replay_sub: Path, tmp_root: Path):
    fix_dir = tmp_root / 'fixtures'
    fix_dir.mkdir(parents=True, exist_ok=True)

    # ── T2: Multi-participant consumer contract ──────────────────────────────
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=3)
    t = _add_valid_step(ev_rows, occs, t, it=1, seq=1, tok='tok-multi-1')
    p_multi = _finalize_jsonl(fix_dir / 't2_multi_ok' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_multi), str(replay_sub), str(fix_dir / 't2_multi_ok' / 'out.json'),
                                         split_path=str(SPLIT_PATH))
    check('t2.multi_participant_valid',
          res['gradient_attribution_closed'] is True
          and res['total_participant_slots'] == 3
          and res['resolved_participants'] == 3
          and res['unique_gradient_cameras'] == 3,
          res)

    # T2b: Duplicate participant inside single optimizer_completed -> reject
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=2)
    t = _add_valid_step(ev_rows, [occs[0], occs[0]], t, it=1, seq=1, tok='tok-multi-dup')
    p_mdup = _finalize_jsonl(fix_dir / 't2_multi_dup' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_mdup), str(replay_sub), str(fix_dir / 't2_multi_dup' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t2.multi_participant_dup_rejected',
          res['gradient_attribution_closed'] is False and res['identity_conflicts'] >= 1, res)

    # T2c: selection_event_ids length mismatch -> reject
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=2)
    t = _add_valid_step(ev_rows, occs, t, it=1, seq=1, tok='tok-multi-len')
    ev_rows[-2]['selection_event_ids'] = ev_rows[-2]['selection_event_ids'][:1]
    ev_rows[-1]['selection_event_ids'] = ev_rows[-1]['selection_event_ids'][:1]
    p_mlen = _finalize_jsonl(fix_dir / 't2_multi_len' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_mlen), str(replay_sub), str(fix_dir / 't2_multi_len' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t2.multi_selection_len_mismatch_rejected',
          res['gradient_attribution_closed'] is False and res['missing_or_invalid_selection'] >= 1, res)

    # ── T3: Duplicate same UID & conflicting occurrences ──────────────────────
    # T3a: Duplicate rgb_replayed for same occurrence_id (must NOT overwrite dict!)
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=2)
    oid0, suid0, ht0, rt0, _ = occs[0]
    _, suid1, ht1, rt1, _ = occs[1]
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'rgb_replayed', 'occurrence_id': oid0,
        'monotonic_ns': t, 'clock': 'host_monotonic_ns',
        'domain': 'replay', 'topic': 'rgb',
        'source_uid': suid1, 'source_time': ht1, 'replay_recv_ts': rt1,
    })
    t += 50
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-dup-rep')
    p_dupr = _finalize_jsonl(fix_dir / 't3_dup_rgb_replayed' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_dupr), str(replay_sub), str(fix_dir / 't3_dup_rgb_replayed' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t3.dup_rgb_replayed_no_overwrite',
          res['gradient_attribution_closed'] is False and res['identity_conflicts'] >= 1, res)

    # T3b: Two distinct occurrences claiming same source_uid
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    oid_alt = 'fix_run:rgb:99'
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'rgb_replayed', 'occurrence_id': oid_alt,
        'monotonic_ns': t, 'clock': 'host_monotonic_ns',
        'domain': 'replay', 'topic': 'rgb',
        'source_uid': suid0, 'source_time': ht0, 'replay_recv_ts': rt0,
    })
    t += 50
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'accept_train', 'occurrence_id': oid_alt,
        'monotonic_ns': t, 'clock': 'host_monotonic_ns',
        'iteration': 2, 'frame_uid': 1,
    })
    t += 50
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-conf-1')
    t = _add_valid_step(ev_rows, [(oid_alt, suid0, ht0, rt0, 2)], t, it=2, seq=2, tok='tok-conf-2')
    p_conf = _finalize_jsonl(fix_dir / 't3_two_occ_same_uid' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_conf), str(replay_sub), str(fix_dir / 't3_two_occ_same_uid' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t3.two_occ_same_uid_conflict',
          res['gradient_attribution_closed'] is False and res['identity_conflicts'] >= 1, res)

    # ── T4: Missing / empty / chain gaps / order / unclosed SQLite ───────────
    # T4a: Empty / None participant
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-empty')
    ev_rows[-2]['participant_occurrence_ids'] = [None]
    ev_rows[-1]['participant_occurrence_ids'] = [None]
    p_emp = _finalize_jsonl(fix_dir / 't4_empty_part' / 'events.jsonl', ev_rows)
    expect_exit(prepare_mod.b1_gradient_roster, str(p_emp), str(replay_sub), str(fix_dir / 't4_empty_part' / 'out.json'),
                split_path=str(SPLIT_PATH))
    res = prepare_mod.b1_gradient_roster(str(p_emp), str(replay_sub), str(fix_dir / 't4_empty_part' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t4.empty_participant_rejected',
          res['gradient_attribution_closed'] is False and res['missing_or_empty_participants'] >= 1, res)

    # T4b: Missing accept_train (must NOT allow missing accept_train!)
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    ev_rows = [r for r in ev_rows if r['stage'] != 'accept_train']
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-no-acc')
    p_noacc = _finalize_jsonl(fix_dir / 't4_missing_accept' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_noacc), str(replay_sub), str(fix_dir / 't4_missing_accept' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t4.missing_accept_train_rejected',
          res['gradient_attribution_closed'] is False
          and res['missing_accept_train'] == 1
          and res['verification_or_chain_errors'] >= 1, res)

    # T4c: Missing optimizer_step_verified
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-no-ver')
    ev_rows[-1]['optimizer_verification_event_id'] = 999999
    p_nover = _finalize_jsonl(fix_dir / 't4_missing_verif' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_nover), str(replay_sub), str(fix_dir / 't4_missing_verif' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t4.missing_verification_rejected',
          res['gradient_attribution_closed'] is False and res['missing_verification_events'] == 1, res)

    # T4d: Missing / mismatched selection
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-no-sel')
    ev_rows[-2]['selection_event_ids'] = [999999]
    ev_rows[-1]['selection_event_ids'] = [999999]
    p_nosel = _finalize_jsonl(fix_dir / 't4_missing_sel' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_nosel), str(replay_sub), str(fix_dir / 't4_missing_sel' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t4.missing_selection_rejected',
          res['gradient_attribution_closed'] is False and res['missing_or_invalid_selection'] == 1, res)

    # T4e: Abnormal monotonic_ns order (selected before accept_train)
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-bad-order')
    ev_rows[2]['monotonic_ns'] = ev_rows[1]['monotonic_ns'] - 10  # selected earlier than accept_train
    p_ord = _finalize_jsonl(fix_dir / 't4_bad_order' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_ord), str(replay_sub), str(fix_dir / 't4_bad_order' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t4.order_violation_rejected',
          res['gradient_attribution_closed'] is False and res['order_violations'] >= 1, res)

    # T4f: Malformed non-effective optimizer_completed (finite_loss=False)
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-nonfin')
    ev_rows[-1]['finite_loss'] = False
    p_nf = _finalize_jsonl(fix_dir / 't4_nonfinite' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_nf), str(replay_sub), str(fix_dir / 't4_nonfinite' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t4.nonfinite_rejected',
          res['gradient_attribution_closed'] is False
          and res['total_optimizer_completed_events'] == 1
          and res['effective_optimizer_completed_events'] == 0
          and res['non_effective_optimizer_completed'] == 1
          and res['unique_gradient_cameras'] == 0, res)

    # T4g: Unclosed FlowLedger (SQLite only with selected events, NO close() / NO events.jsonl)
    if str(wc_dir_global) not in sys.path:
        sys.path.insert(0, str(wc_dir_global))
    from utils.tmr_flow import FlowLedger
    unclosed_dir = fix_dir / 't4_unclosed_sqlite'
    fl_unclosed = FlowLedger(unclosed_dir, run_id='unclosed')
    oid_u = fl_unclosed.new_occurrence('rgb')
    fl_unclosed.event('rgb_replayed', oid_u, domain='replay', topic='rgb',
                      source_uid=suid0, source_time=ht0, replay_recv_ts=rt0)
    fl_unclosed.event('accept_train', oid_u, iteration=1, frame_uid=0)
    fl_unclosed.event('selected', oid_u, iteration=1)
    # Deliberately do NOT call fl_unclosed.close()!
    expect_exit(prepare_mod.b1_gradient_roster, str(unclosed_dir / 'events.jsonl'),
                str(replay_sub), str(fix_dir / 't4_unclosed_sqlite_out.json'),
                split_path=str(SPLIT_PATH))
    res = prepare_mod.b1_gradient_roster(str(unclosed_dir / 'events.jsonl'),
                                         str(replay_sub), str(fix_dir / 't4_unclosed_sqlite_out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    fl_unclosed.db.close()
    check('t4.unclosed_sqlite_never_promoted',
          res['gradient_attribution_closed'] is False
          and res['ledger_closed'] is False
          and res['status'] == 'not_measured'
          and res['selection_events_count'] == 1
          and res['unique_gradient_cameras'] == 0, res)

    # T4h: Closed JSONL missing run_end (truncated/abnormal) + selection-only
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'selected', 'occurrence_id': occs[0][0],
        'monotonic_ns': t, 'clock': 'host_monotonic_ns', 'iteration': 1,
    })
    p_sel_only = _finalize_jsonl(fix_dir / 't4_sel_only' / 'events.jsonl', ev_rows, add_run_end=False)
    res = prepare_mod.b1_gradient_roster(str(p_sel_only), str(replay_sub), str(fix_dir / 't4_sel_only' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t4.selection_only_no_run_end_rejected',
          res['gradient_attribution_closed'] is False
          and res['ledger_closed'] is False
          and res['selection_events_count'] == 1
          and res['unique_gradient_cameras'] == 0, res)

    # ── T5: Held-out (in23 / out105) & unknown UID rejections ────────────────
    split_data = json.loads(SPLIT_PATH.read_text())
    held_in_uid = split_data['in'][0]
    held_out_uid = split_data['out'][0]

    for label, bad_uid in (('in23', held_in_uid), ('out105', held_out_uid), ('unknown', 'cam0:not_a_timestamp')):
        ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
        ev_rows[0]['source_uid'] = bad_uid
        t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=1, tok='tok-' + label)
        p_bad = _finalize_jsonl(fix_dir / ('t5_' + label) / 'events.jsonl', ev_rows)
        msg = expect_exit(prepare_mod.b1_gradient_roster, str(p_bad), str(replay_sub),
                          str(fix_dir / ('t5_' + label) / 'out.json'), split_path=str(SPLIT_PATH))
        check('t5.heldout_or_unknown_rejected_' + label, 'non-train identity' in msg, msg)

    # T5d: accept_test leak event rejected immediately
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'accept_test', 'occurrence_id': 'fix_run:rgb:test1',
        'monotonic_ns': t, 'clock': 'host_monotonic_ns', 'iteration': 1,
    })
    p_at = _finalize_jsonl(fix_dir / 't5_accept_test' / 'events.jsonl', ev_rows)
    msg = expect_exit(prepare_mod.b1_gradient_roster, str(p_at), str(replay_sub),
                      str(fix_dir / 't5_accept_test' / 'out.json'), split_path=str(SPLIT_PATH))
    check('t5.accept_test_leak_rejected', 'accept_test' in msg, msg)

    # ── T6: Stale epoch & old global8 replay mixup rejections ────────────────
    # T6a: Direct global8 replay directory refused
    msg = expect_exit(prepare_mod.b1_gradient_roster, str(p_multi), str(GLOBAL8_REPLAY),
                      str(fix_dir / 't6_global8_dir.json'), split_path=str(SPLIT_PATH))
    check('t6.global8_dir_refused', 'refusing global8' in msg, msg)

    # T6b: R4 ledger emitted from global8 NPZ (different replay_recv_ts) joined against FIX replay
    with np.load(GLOBAL8_REPLAY / 'keyframes' / '000000.npz', allow_pickle=False) as g0:
        g_uid = str(g0['oxford_source_uid'])
        g_ht = float(g0['header_ts'])
        g_rt = float(g0['recv_ts'])
    # Find matching FIX keyframe for overlapping g_uid (cam0:1710256665.328850535)
    ev_rows = [
        {'schema': 'tmr-r4-flow-v1', 'event_id': 1, 'stage': 'rgb_replayed',
         'occurrence_id': 'g8:rgb:1', 'monotonic_ns': 1000, 'clock': 'host_monotonic_ns',
         'domain': 'replay', 'topic': 'rgb', 'source_uid': g_uid,
         'source_time': g_ht, 'replay_recv_ts': g_rt},
        {'schema': 'tmr-r4-flow-v1', 'event_id': 2, 'stage': 'accept_train',
         'occurrence_id': 'g8:rgb:1', 'monotonic_ns': 1100, 'clock': 'host_monotonic_ns',
         'iteration': 1, 'frame_uid': 0},
    ]
    _add_valid_step(ev_rows, [('g8:rgb:1', g_uid, g_ht, g_rt, 1)], 1200, it=1, seq=1, tok='tok-g8-mix')
    p_g8mix = _finalize_jsonl(fix_dir / 't6_global8_mix' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_g8mix), str(replay_sub), str(fix_dir / 't6_global8_mix' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t6.global8_ledger_against_fix_rejected',
          res['gradient_attribution_closed'] is False
          and res['stale_epoch_or_replay_mismatches'] >= 1
          and res['identity_conflicts'] >= 1, res)

    # T6c: Post-checkpoint stale cutoff (R4 has iteration 5 > terminal_000002.pth)
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=1)
    t = _add_valid_step(ev_rows, [occs[0]], t, it=5, seq=1, tok='tok-post-ckpt')
    p_ckpt = _finalize_jsonl(fix_dir / 't6_post_ckpt' / 'events.jsonl', ev_rows)
    ckpt_file = fix_dir / 't6_post_ckpt' / 'terminal_000002.pth'
    ckpt_file.write_bytes(b'stub')
    res = prepare_mod.b1_gradient_roster(str(p_ckpt), str(replay_sub), str(fix_dir / 't6_post_ckpt' / 'out.json'),
                                         split_path=str(SPLIT_PATH), checkpoint_path=str(ckpt_file),
                                         allow_unclosed_audit=True)
    check('t6.post_checkpoint_iteration_rejected',
          res['gradient_attribution_closed'] is False and res['post_checkpoint_events'] >= 1, res)

    # T6c2: Post-R3-terminal rgb_update_seq cutoff
    r3_stale = fix_dir / 't6_post_ckpt' / 'r3_terminal_stale.json'
    r3_stale.write_text(json.dumps({'iteration': 5, 'rgb_update_seq': 0, 'stop_gate_valid': True}))
    res_r3 = prepare_mod.b1_gradient_roster(str(p_ckpt), str(replay_sub), str(fix_dir / 't6_post_ckpt' / 'out_r3.json'),
                                            split_path=str(SPLIT_PATH), r3_terminal_path=str(r3_stale),
                                            allow_unclosed_audit=True)
    check('t6.post_r3_terminal_seq_rejected',
          res_r3['gradient_attribution_closed'] is False and res_r3['post_checkpoint_events'] >= 1, res_r3)

    # T6d: Reused step_token / non-monotonic rgb_update_seq
    ev_rows, occs, t = _base_ledger_rows(replay_sub, n=2)
    t = _add_valid_step(ev_rows, [occs[0]], t, it=1, seq=2, tok='tok-dup')
    t = _add_valid_step(ev_rows, [occs[1]], t, it=2, seq=1, tok='tok-dup')
    p_seq = _finalize_jsonl(fix_dir / 't6_stale_seq_tok' / 'events.jsonl', ev_rows)
    res = prepare_mod.b1_gradient_roster(str(p_seq), str(replay_sub), str(fix_dir / 't6_stale_seq_tok' / 'out.json'),
                                         split_path=str(SPLIT_PATH), allow_unclosed_audit=True)
    check('t6.nonmonotonic_seq_or_reused_token_rejected',
          res['gradient_attribution_closed'] is False
          and res['identity_conflicts'] >= 1
          and res['order_violations'] >= 1, res)


def run_r1_inventory_and_legacy_checks(wc_dir: Path, prepare_mod, tmp_root: Path):
    # T7a: Check train_b1_r1.sh referenced scripts/configs exist and CLI flags exist in workcopy train_slam.py
    sh_text = (B1_DIR / 'train_b1_r1.sh').read_text()
    train_src = (wc_dir / 'train_slam.py').read_text()
    # Extract TRAIN_ARGV flags only
    m = re.search(r'TRAIN_ARGV=\((.*?)\n\)', sh_text, re.DOTALL)
    check('t7.train_b1_r1_has_TRAIN_ARGV', m is not None)
    train_flags = re.findall(r'--([a-zA-Z0-9_]+)', m.group(1))
    # Verify all flags parse with workcopy arguments.ArgumentParser (CPU only)
    for flag in train_flags:
        # Check either explicit add_argument or OptimizationParams/ModelParams/PipelineParams attribute
        in_train = ('--' + flag) in train_src
        in_args = flag in (wc_dir / 'arguments' / '__init__.py').read_text()
        check('t7.flag_supported_' + flag, in_train or in_args, flag)

    # Check referenced host paths in prepare_b1_r1.py / train_b1_r1.sh / b1_tls_prepare.py
    for p in (
        ROOT / 'config' / 'pinhole_oxford_320x240.yaml',
        OX / 'integration' / 'tools' / 'oxford_guard.py',
        OX / 'integration' / 'inputs' / 'official_cam0_split.json',
        OX / 'eval' / 'o2' / 'manifest_official_cam0_128.json',
        OX / 'diagnostics' / 'oxf_b1_cpu_fix' / 'candidate_configs' / 'release_plan_candidate.json',
        OX / 'diagnostics' / 'oxf_b1_cpu_fix' / 'candidate_configs' / 'r3_manifest_candidate.json',
        OX / 'assets' / 'downloads' / 'merged-cloud-1cm.pcd',
        OX / 'assets' / 'downloads' / 'gt-tum.txt',
        FIX_REPLAY / 'manifest.jsonl',
    ):
        check('t7.path_exists_' + p.name, p.is_file(), str(p))

    # T7b: b1_leak_watchdog SplitChecker + LeakWatchdog CPU R4 sqlite leak detection test
    wd_mod = _load_module('b1_leak_watchdog', B1_DIR / 'b1_leak_watchdog.py')
    run_dir = tmp_root / 'wd_test_run'
    (run_dir / 'r4').mkdir(parents=True, exist_ok=True)
    if str(wc_dir) not in sys.path:
        sys.path.insert(0, str(wc_dir))
    from utils.tmr_flow import FlowLedger
    fl = FlowLedger(run_dir / 'r4', run_id='wd_test')
    wd = wd_mod.LeakWatchdog(run_dir, str(SPLIT_PATH))
    check('t7.watchdog_clean_empty', wd.scan_once() is None)
    fl.event('accept_test', 'wd:rgb:1', iteration=1)
    hit = wd.scan_once()
    fl.db.close()
    check('t7.watchdog_detects_accept_test_in_sqlite',
          hit is not None and hit[0] == 'r4_events' and hit[1] == 'accept_test_emitted', hit)

    # T7c: b1_tls_prepare._fix_source_last on real FIX replay
    tls_mod = _load_module('b1_tls_prepare', B1_DIR / 'b1_tls_prepare.py')
    last_ts = tls_mod._fix_source_last(FIX_REPLAY)
    check('t7.tls_prepare_fix_source_last', abs(last_ts - 1710257026.4747427) < 1e-6, last_ts)

    # T7d: Legacy admitted_from_probe compatibility check (global8 probe -> temp output)
    g8_probe = OX / 'runs' / '20261113T_oxford_user_entry_global8' / 'frame_identity_probe.jsonl'
    if g8_probe.is_file():
        legacy_out = tmp_root / 'legacy_admitted.json'
        adm = prepare_mod.admitted_from_probe(str(g8_probe), str(legacy_out))
        check('t7.legacy_admitted_from_probe_preserved',
              adm.get('schema') == 'oxford-o2-admitted-train-v1' and adm.get('unique_admitted', 0) > 0,
              adm.get('unique_admitted'))


wc_dir_global = None


def main():
    global wc_dir_global
    check('env.cuda_not_initialized_start', not torch.cuda.is_initialized())
    _install_cpu_ros_and_knn_stubs()
    prepare_mod = _load_module('oxford_eval_prepare', PREPARE_PY)

    # Check build_b1_workcopy --check first
    chk = subprocess.run(
        [sys.executable, str(B1_DIR / 'build_b1_workcopy.py'), '--check'],
        capture_output=True, text=True, check=False,
    )
    check('t0.build_b1_workcopy_check', chk.returncode == 0, chk.stdout.strip())

    with tempfile.TemporaryDirectory(prefix='oxf_b1_r2_a_') as td:
        tmp_root = Path(td)
        wc_dir_global = _assemble_workcopy(tmp_root)
        replay_sub = _make_fix_subset(tmp_root, n_kfs=25, n_pcs=4)

        _run_real_producer_flow(wc_dir_global, replay_sub, tmp_root, prepare_mod, light_audit=False, tag='full')
        _run_real_producer_flow(wc_dir_global, replay_sub, tmp_root, prepare_mod, light_audit=True, tag='light')
        run_consumer_fixtures(prepare_mod, replay_sub, tmp_root)
        run_r1_inventory_and_legacy_checks(wc_dir_global, prepare_mod, tmp_root)

    check('env.cuda_not_initialized_end', not torch.cuda.is_initialized())
    passed = sum(1 for r in RESULTS if r['passed'])
    print('SUMMARY: %d/%d checks passed (CPU-only; CUDA synchronization explicitly mocked)'
          % (passed, len(RESULTS)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
