#!/usr/bin/env python3
"""OXF-FULL-B1-R3 comprehensive CPU verification suite (pure CPU, CUDA_VISIBLE_DEVICES="").

Exercises:
  S0: R3 workcopy build/check/assemble, isolated subprocess imports, OXF-GATE
      regressions (28 + 24), and legacy CausalReplayBridge equivalence.
  S1: Strict B1-R3 config & replay identity validation (positive + 6 negative cases).
  S2: Exact reproduction of the failed B1-R1 host run (real FIX first events ->
      CausalReplayBridge without source_bag_run_id -> R3 -> both real providers
      -> queues empty yet uninitialized/no camera -> no READY -> measurement_stopped).
  S3: Positive end-to-end R3 fix (real FIX events in real recv_ts order -> R3 ->
      both real providers -> full bootstrap+camera gate -> real mark_ready() ->
      post-READY release -> zero leak) + partial-bootstrap (queue-empty
      insufficient) & bootstrap_timeout counterexamples.
  S4: Negative R3 & leak counterexamples (wrong source_bag_run_id, wrong replay,
      held-out in/out & unknown UID via replay and direct provider bypass).
  S5: Caller/eval gate counterexamples ("exit 0 does not release eval"): real
      failed B1-R1 run dir + isolated missing READY / bootstrap_timeout /
      measurement_stopped / missing checkpoint / unclosed R4 + valid positive.
  S6: Depth boundary read-only verification against historical oxf_entry_compensation1.
"""
from __future__ import annotations

import importlib.util
import json
import os
import queue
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

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
FIX_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
GLOBAL8_REPLAY = OX / 'runs' / '20261113T_oxford_user_entry_global8' / 'replay'
FAILED_R1_RUN = OX / 'runs' / '20261119T_oxf_full_b1_r1'
COMP1_RUN = OX / 'runs' / '20261113T_oxford_user_entry_global8' / 'attempts' / '20261117T_oxf_entry_compensation1'
SPLIT_PATH = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
CAND_DIR = OX / 'diagnostics' / 'oxf_b1_cpu_fix' / 'candidate_configs'
GATE_TESTS = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_gate' / 'tests'
R3_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1_r3'
OUT_DIR = OX / 'diagnostics' / 'oxf_full_b1_r3'

RESULTS = []


def check(name, cond, detail=''):
    tag = 'PASS' if cond else 'FAIL'
    print('[%s] %s %s' % (tag, name, detail))
    RESULTS.append({'name': name, 'passed': bool(cond), 'detail': str(detail)})
    if not cond:
        raise AssertionError('check failed: %s (%s)' % (name, detail))


def expect_raises(exc_type, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc_type as exc:
        return str(exc)
    raise AssertionError('expected %s from %s' % (exc_type.__name__, getattr(fn, '__name__', fn)))


def _install_cpu_stubs():
    """Explicit CPU-only ROS / CUDA-extension / tensor.cuda stubs (no CUDA init)."""
    mod = _types.ModuleType('rospy')

    class _Time:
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

    # Explicit CPU tensor stub for Camera.__init__ .cuda() calls; never initializes CUDA.
    torch.Tensor.cuda = lambda self, *a, **k: self


class _DummyGaussians:
    """Explicit CPU GaussianModel stub for PointCloudProvider bootstrap/extend routing."""
    def __init__(self):
        self._xyz = torch.empty((0, 3), dtype=torch.float32)
        self.bootstraps = 0
        self.extends = 0
        self.map_epoch = 0

    @property
    def get_xyz(self):
        return self._xyz

    def create_from_pcd(self, pcd, spatial_lr_scale):
        self.bootstraps += 1
        pts = np.asarray(pcd.points, dtype=np.float32)
        self._xyz = torch.from_numpy(pts.copy())
        self.map_epoch += 1

    def training_setup(self, opt):
        pass

    def extend_xyz(self, pcd, extent, opt):
        self.extends += 1
        pts = np.asarray(pcd.points, dtype=np.float32)
        self._xyz = torch.cat([self._xyz, torch.from_numpy(pts.copy())], dim=0)
        self.map_epoch += 1


def _default_opt():
    return _types.SimpleNamespace(
        position_lr_init=0.00016, position_lr_final=0.0000016,
        position_lr_delay_mult=0.01, position_lr_max_steps=30000,
        feature_lr=0.0025, opacity_lr=0.05, scaling_lr=0.005,
        rotation_lr=0.001, percent_dense=0.01)


def _load_mod(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _wait_until(pred, timeout=10.0, step=0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(step)
    return False


def _make_fix_prefix_subset(tmp_root: Path, n_rows: int = 22, name: str = 'fix_sub') -> Path:
    """Hardlink a contiguous prefix of real FIX manifest rows preserving exact manifest order."""
    rows = [json.loads(ln) for ln in (FIX_REPLAY / 'manifest.jsonl').read_text().splitlines() if ln.strip()]
    chosen = rows[:n_rows]
    sub = tmp_root / name
    sub.mkdir(parents=True, exist_ok=True)
    with (sub / 'manifest.jsonl').open('w') as fh:
        for r in chosen:
            src = FIX_REPLAY / r['path']
            dst = sub / r['path']
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                os.link(src, dst)
            fh.write(json.dumps(r) + '\n')
    return sub


def _make_r3_config(rp: dict, r3_template: dict, bag_run_id: str | None) -> dict:
    cfg = json.loads(json.dumps(r3_template))
    cfg['run_id'] = rp['run_id']
    cfg['mapping']['bag_run_id'] = bag_run_id
    cfg['base_information_status'] = 'new map; Provider observed inputs only'
    return cfg


def _start_pipeline(wc_dir: Path, replay_dir: Path, tmp_root: Path, *,
                    tag: str, run_id: str, source_bag_run_id,
                    r3_bag_run_id: str | None, source_first: float | None = 1710256665.278851,
                    bootstrap_pause: bool = True, bootstrap_timeout_sec: float = 10.0,
                    speed: float = 20.0, attach_bridge_to_cam: bool = False,
                    skip_pc_provider: bool = False):
    from utils.causal_replay import CausalReplayBridge
    from utils.oxford_source import Cam0SplitIndex
    from utils.tmr_boundary import R3Probe
    from utils.tmr_flow import FlowLedger
    from scene import CameraProvider, PointCloudProvider
    from scene.gs_a3_source_filter import A3ObservationQueue
    from scene.gs_a5_pipeline import LatestCloudQueue
    from scene.representative_replay import RepresentativeReplayPool

    run_dir = tmp_root / tag
    model_dir = run_dir / 'model'
    r4_dir = run_dir / 'r4'
    ready_path = run_dir / 'governance' / 'ready_runtime.json'
    model_dir.mkdir(parents=True, exist_ok=True)

    split = Cam0SplitIndex.load(str(SPLIT_PATH))
    r3_cand = json.loads((CAND_DIR / 'r3_manifest_candidate.json').read_text())
    r3_cfg = _make_r3_config({'run_id': run_id}, r3_cand, r3_bag_run_id)
    r3_cfg['base_information_status'] = 'new map; Provider observed inputs only'

    gaussians = _DummyGaussians()
    g_lock = threading.RLock()
    gaussians._r3_map_lock = g_lock
    iter_ref = [0]
    r4_flow = FlowLedger(r4_dir, run_id=f'r4_{tag}')
    gaussians._r4_flow = r4_flow
    r3_probe = R3Probe(
        model_dir / 'tmr_r3', r3_cfg, gaussians, g_lock, None, None, iter_ref,
        evaluate=lambda *a, **k: [],
    )
    gaussians._r3_probe = r3_probe

    kf_q = queue.Queue(maxsize=32)
    pc_q = LatestCloudQueue(4)
    pc_q.set_flow(r4_flow)
    a3_obs = A3ObservationQueue()
    pool = RepresentativeReplayPool(capacity=32)

    bridge = CausalReplayBridge(
        str(replay_dir), split, kf_q, pc_q,
        speed=speed,
        bootstrap_pause=bootstrap_pause,
        ready_path=str(ready_path),
        run_id=run_id,
        bootstrap_timeout_sec=bootstrap_timeout_sec,
        source_first=source_first,
        flow=r4_flow,
        source_bag_run_id=source_bag_run_id,
    )
    cam_prov = CameraProvider(
        keyframe_queue=kf_q, model_path=str(model_dir),
        fx=160.0, fy=160.0, cx=159.5, cy=119.5, width=320, height=240,
        window_size=32, test_every=0,
        train_accept_min_interval_sec=0.0,
        max_pose_step_m=10.0, max_pose_rot_deg=90.0,
        min_pose_step_m=0.0, min_pose_rot_deg=0.0,
        max_keyframe_age_sec=0.0,
        history_enabled=True,
        replay_pool=pool,
        r3_probe=r3_probe,
        flow=r4_flow,
        oxford_split_manifest=str(SPLIT_PATH),
        oxf_gate_source_continuity=True,
        a3_observation_queue=a3_obs,
    )
    if attach_bridge_to_cam:
        cam_prov._bridge = bridge

    pc_prov = None
    if not skip_pc_provider:
        slam_args = _types.SimpleNamespace(
            oxf_gate_source_continuity=True,
            oxford_split_manifest=str(SPLIT_PATH),
            model_path=str(model_dir),
        )
        pc_prov = PointCloudProvider(
            pointcloud_queue=pc_q, gaussians=gaussians, gaussians_lock=g_lock,
            cameras_extent_fn=lambda: cam_prov.cameras_extent, opt=_default_opt(),
            min_new_points=100, enable_pointcloud_sampling=True,
            use_exact_vectorized_dedup=True,
            slam_args=slam_args,
            a5_latest_enabled=True, a5_latest_max=4, a5_observation_queue=a3_obs,
        )
    return {
        'run_dir': run_dir, 'model_dir': model_dir, 'r4_dir': r4_dir,
        'ready_path': ready_path, 'gaussians': gaussians, 'r4_flow': r4_flow,
        'r3_probe': r3_probe, 'bridge': bridge, 'cam_prov': cam_prov,
        'pc_prov': pc_prov, 'kf_q': kf_q, 'pc_q': pc_q, 'a3_obs': a3_obs,
        'pool': pool,
    }


def _stop_pipeline(ctx):
    ctx['cam_prov'].shutdown()
    if ctx['pc_prov'] is not None:
        ctx['pc_prov'].shutdown()
    ctx['bridge'].stop_accepting(timeout=3.0)
    ctx['r3_probe'].close()
    ctx['r4_flow'].close()


# ── S0: Workcopy & Legacy Equivalence ─────────────────────────────────────────
def test_s0_workcopy_and_legacy(tmp_root: Path):
    builder = _load_mod('build_b1_r3_workcopy', R3_DIR / 'build_b1_r3_workcopy.py')
    chk = subprocess.run(
        [sys.executable, str(R3_DIR / 'build_b1_r3_workcopy.py'), '--check'],
        capture_output=True, text=True, check=False,
    )
    check('s0.workcopy_patch_consistent', chk.returncode == 0, chk.stdout.strip())

    wc_dir = tmp_root / 'assembled_r3' / 'repo'
    wc_dir.parent.mkdir(parents=True, exist_ok=True)
    builder.assemble(str(wc_dir))
    check('s0.assembled_exists', (wc_dir / 'utils' / 'causal_replay.py').is_file())

    # Subprocess import isolation check (mirrors prepare_b1_r1._verify_imports)
    code = (
        "import json, os, sys; os.environ['CUDA_VISIBLE_DEVICES']=''; "
        "sys.path.insert(0, '/opt/ros/noetic/lib/python3/dist-packages'); "
        f"sys.path.insert(0, {str(wc_dir)!r}); "
        "import torch, rospy, scene, utils.causal_replay, utils.tmr_boundary, utils.tmr_flow, utils.oxford_source; "
        "print(json.dumps({"
        "  'cuda_init': bool(torch.cuda.is_initialized()),"
        "  'scene': scene.__file__,"
        "  'causal_replay': utils.causal_replay.__file__,"
        "  'tmr_boundary': utils.tmr_boundary.__file__"
        "}))"
    )
    p = subprocess.run(
        [sys.executable, '-c', code],
        env=dict(os.environ, CUDA_VISIBLE_DEVICES='', PYTHONPATH=str(wc_dir)),
        capture_output=True, text=True, check=True,
    )
    info = json.loads(p.stdout.strip().splitlines()[-1])
    check('s0.subprocess_no_cuda_init', info['cuda_init'] is False)
    wc_prefix = str(wc_dir.resolve()) + os.sep
    check('s0.imports_inside_r3_workcopy', all(
        str(Path(info[k]).resolve()).startswith(wc_prefix)
        for k in ('scene', 'causal_replay', 'tmr_boundary')
    ), info)

    # OXF-GATE regression suites against R3 workcopy
    for script_name in ('test_oxf_gate_continuity.py', 'test_legacy_equivalence.py'):
        reg = subprocess.run(
            [sys.executable, str(GATE_TESTS / script_name)],
            env=dict(os.environ, CUDA_VISIBLE_DEVICES='', OXF_GATE_WORKCOPY=str(wc_dir)),
            capture_output=True, text=True, check=False,
        )
        check(f's0.oxf_gate.{script_name}',
              reg.returncode == 0 and 'FAILURES: none' in reg.stdout,
              f'rc={reg.returncode}')

    return wc_dir


# ── S1: Config & Identity Validation ──────────────────────────────────────────
def test_s1_configs_and_interface(wc_dir: Path):
    cfg_mod = _load_mod('config_and_gate_r3', R3_DIR / 'config_and_gate_r3.py')
    rp_cand = json.loads((CAND_DIR / 'release_plan_candidate.json').read_text())
    r3_cand = json.loads((CAND_DIR / 'r3_manifest_candidate.json').read_text())

    if str(wc_dir) not in sys.path:
        sys.path.insert(0, str(wc_dir))
    from utils.tmr_boundary import expected_r3_wall_budget_sec
    from utils.causal_replay import (
        CausalReplayBridge, CausalReplayError, resolve_release_plan_source_bag_run_id)
    from utils.oxford_source import Cam0SplitIndex
    from scene.gs_a5_pipeline import LatestCloudQueue

    rp, r3 = cfg_mod.build_b1_r3_configs(
        rp_cand, r3_cand, run_id='20261119T_oxf_full_b1_r3',
        source_bag_run_id='20261119T_oxf_ram_fix', hard_limit_sec=480.0,
    )
    actual = cfg_mod.validate_b1_r3_configs(
        rp, r3, FIX_REPLAY, SPLIT_PATH,
        expected_r3_wall_budget_fn=expected_r3_wall_budget_sec,
    )
    check('s1.positive_b1_r3_config_valid',
          actual['events_total'] == 10468 and actual['parent_run_name'] == '20261119T_oxf_ram_fix',
          actual)
    check('s1.first_two_events_order_on_disk',
          actual['kf0_uid'] == 'cam0:1710256665.278851035'
          and actual['pc0_color_uid'] == 'cam0:1710256665.328850535'
          and actual['kf0_recv_ts'] < actual['pc0_recv_ts'],
          (actual['kf0_recv_ts'], actual['pc0_recv_ts']))

    # Negative config rejections
    bad_missing = dict(rp); bad_missing.pop('source_bag_run_id')
    expect_raises(cfg_mod.ConfigValidationError, cfg_mod.validate_b1_r3_configs,
                  bad_missing, r3, FIX_REPLAY, SPLIT_PATH)
    check('s1.reject_missing_source_bag_run_id', True)

    for empty_val in ('', '   ', None):
        bad_empty = dict(rp, source_bag_run_id=empty_val)
        expect_raises(cfg_mod.ConfigValidationError, cfg_mod.validate_b1_r3_configs,
                      bad_empty, r3, FIX_REPLAY, SPLIT_PATH)
    check('s1.reject_empty_or_null_source_bag_run_id', True)

    bad_wrong_src = dict(rp, source_bag_run_id='wrong_bag_id')
    expect_raises(cfg_mod.ConfigValidationError, cfg_mod.validate_b1_r3_configs,
                  bad_wrong_src, r3, FIX_REPLAY, SPLIT_PATH)
    check('s1.reject_wrong_source_bag_run_id', True)

    bad_wrong_replay = dict(rp, replay_dir=str(GLOBAL8_REPLAY))
    expect_raises(cfg_mod.ConfigValidationError, cfg_mod.validate_b1_r3_configs,
                  bad_wrong_replay, r3, GLOBAL8_REPLAY, SPLIT_PATH)
    check('s1.reject_wrong_replay_global8', True)

    for relaxed_val in (None, '', rp['run_id']):
        bad_r3 = json.loads(json.dumps(r3))
        bad_r3['mapping']['bag_run_id'] = relaxed_val
        expect_raises(cfg_mod.ConfigValidationError, cfg_mod.validate_b1_r3_configs,
                      rp, bad_r3, FIX_REPLAY, SPLIT_PATH)
    check('s1.reject_relaxed_r3_mapping', True)

    bad_conflated = dict(rp, run_id='20261119T_oxf_ram_fix')
    bad_conflated_r3 = json.loads(json.dumps(r3))
    bad_conflated_r3['run_id'] = '20261119T_oxf_ram_fix'
    expect_raises(cfg_mod.ConfigValidationError, cfg_mod.validate_b1_r3_configs,
                  bad_conflated, bad_conflated_r3, FIX_REPLAY, SPLIT_PATH)
    check('s1.reject_fix_id_in_train_run_id', True)

    # Python interface checks on resolve_release_plan_source_bag_run_id & CausalReplayBridge
    check('s1.legacy_plan_without_field_returns_none',
          resolve_release_plan_source_bag_run_id({'run_id': 'oxford_user_entry_global8'}) is None)
    for bad_val in ('', '   ', None):
        expect_raises(CausalReplayError, resolve_release_plan_source_bag_run_id,
                      {'run_id': 'r3', 'source_bag_run_id': bad_val})
    expect_raises(CausalReplayError, resolve_release_plan_source_bag_run_id,
                  {'run_id': 'r3', 'source_bag_run_id': '20261119T_oxf_ram_fix'},
                  _types.SimpleNamespace(ledger=_types.SimpleNamespace(bag_run_id=None)))
    expect_raises(CausalReplayError, resolve_release_plan_source_bag_run_id,
                  {'run_id': 'r3', 'source_bag_run_id': '20261119T_oxf_ram_fix'},
                  _types.SimpleNamespace(ledger=_types.SimpleNamespace(bag_run_id='other')))
    check('s1.runtime_resolver_refuses_empty_or_relaxed_r3', True)

    split = Cam0SplitIndex.load(str(SPLIT_PATH))
    expect_raises(CausalReplayError, CausalReplayBridge,
                  str(FIX_REPLAY), split, queue.Queue(4), LatestCloudQueue(4),
                  max_events=4, run_id='20261119T_oxf_full_b1_r3', source_bag_run_id='')
    check('s1.bridge_refuses_empty_source_bag_run_id', True)

    # Legacy equivalence: omitting source_bag_run_id keeps provenance == run_id
    br_leg = CausalReplayBridge(
        str(FIX_REPLAY), split, queue.Queue(4), LatestCloudQueue(4),
        max_events=4, run_id='legacy_run_x',
    )
    prov_leg = br_leg._provenance(br_leg._events[0])
    check('s1.legacy_omitted_uses_run_id',
          prov_leg['bag_run_id'] == 'legacy_run_x' and br_leg.run_id == 'legacy_run_x')

    return rp, r3


# ── S2: Old B1-R1 Failure Mode Reproduction ───────────────────────────────────
def test_s2_old_failure_reproduction(wc_dir: Path, tmp_root: Path):
    sub = _make_fix_prefix_subset(tmp_root, n_rows=16, name='s2_fix_sub')
    ctx = _start_pipeline(
        wc_dir, sub, tmp_root, tag='s2_old_r1_fail',
        run_id='20261119T_oxf_full_b1_r1',
        source_bag_run_id=None,  # Old behavior: falls back to run_id
        r3_bag_run_id='20261119T_oxf_ram_fix',
        bootstrap_pause=True, speed=50.0,
    )
    ctx['bridge'].start()
    try:
        # Both queues become empty and bridge pause_consumed fires, yet BOTH providers rejected!
        ok = _wait_until(lambda: ctx['bridge']._pause_consumed.is_set(), timeout=5.0)
        check('s2.prefix_dequeued_queues_empty', ok
              and ctx['kf_q'].empty() and ctx['pc_q'].qsize() == 0)
        # Allow provider threads a brief beat to finish rejecting
        time.sleep(0.15)
        check('s2.providers_rejected_both_streams',
              not ctx['pc_prov'].is_initialized()
              and not ctx['cam_prov'].has_cameras()
              and len(ctx['cam_prov'].get_train_cameras()) == 0
              and len(ctx['cam_prov'].get_test_cameras()) == 0
              and ctx['cam_prov']._history.count('train') == 0
              and ctx['a3_obs'].summary()['stored'] == 0)
        # Mirror train_slam's startup wait gate -> fails closed -> writes measurement_stopped
        boot_ok = ctx['pc_prov'].wait_for_init(timeout=0.3)
        cam_ok = ctx['cam_prov'].wait_for_first_frame(timeout=0.3) if boot_ok else False
        check('s2.startup_gate_fails_no_ready_written',
              (not boot_ok) and (not cam_ok) and (not ctx['ready_path'].exists()))
        if not boot_ok:
            ctx['r3_probe'].frozen = True
            ctx['r3_probe'].manifest['stop_status'] = (
                'insufficient: no valid point-cloud bootstrap before startup budget')
            ctx['r3_probe']._event('measurement_stopped',
                                   reason=ctx['r3_probe'].manifest['stop_status'])
    finally:
        _stop_pipeline(ctx)

    # Verify exact SQLite records match failed host B1-R1
    r3_rows = sqlite3.connect(str(ctx['model_dir'] / 'tmr_r3' / 'inputs.sqlite3')).execute(
        'SELECT topic, input_id, status, payload FROM inputs ORDER BY seq'
    ).fetchall()
    r4_rows = sqlite3.connect(str(ctx['r4_dir'] / 'events.sqlite3')).execute(
        'SELECT stage, payload FROM events ORDER BY event_id'
    ).fetchall()
    r3_reasons = {r[0]: (r[1], r[2], json.loads(r[3]).get('reason')) for r in r3_rows}
    r4_outcomes = [json.loads(p).get('reason') for st, p in r4_rows if st == 'cloud_outcome']
    check('s2.matches_r1_host_sqlite',
          r3_reasons.get('rgb') == ('keyframe:cam0:1710256665.278851035', 'unknown', 'bag run id mismatch')
          and r3_reasons.get('cloud') == ('cloud:cam0:1710256665.328850535', 'unknown', 'bag run id mismatch')
          and 'unknown_provenance' in r4_outcomes,
          {'r3': r3_reasons, 'r4_outcomes': r4_outcomes})


# ── S3: Positive E2E + Partial Bootstrap + Timeout Gates ─────────────────────
def test_s3_positive_and_gate_boundaries(wc_dir: Path, tmp_root: Path, rp: dict):
    # First: REAL unmodified 10,468-event FIX replay at 1x speed through bootstrap -> READY!
    ctx_real = _start_pipeline(
        wc_dir, FIX_REPLAY, tmp_root, tag='s3_real_fix_1x',
        run_id='20261119T_oxf_full_b1_r3',
        source_bag_run_id='20261119T_oxf_ram_fix',
        r3_bag_run_id='20261119T_oxf_ram_fix',
        bootstrap_pause=True, speed=1.0,
    )
    br_real = ctx_real['bridge']
    check('s3.real_fix_10468_loaded',
          len(br_real._events) == 10468
          and br_real._events[0]['kind'] == 'keyframe'
          and br_real._events[0]['uid'] == 'cam0:1710256665.278851035'
          and br_real._events[0]['order'] == 1
          and br_real._events[1]['kind'] == 'cloud'
          and br_real._events[1]['uid'] == 'cam0:1710256665.328850535'
          and br_real._events[1]['order'] == 0,
          (len(br_real._events), br_real._events[0], br_real._events[1]))
    br_real.start()
    try:
        boot_r = ctx_real['pc_prov'].wait_for_init(timeout=10.0)
        cam_r = ctx_real['cam_prov'].wait_for_first_frame(timeout=10.0)
        paused_r = _wait_until(lambda: br_real._pause_consumed.is_set(), timeout=10.0)
        check('s3.real_fix_1x_pre_ready_gate',
              boot_r and cam_r and paused_r
              and not ctx_real['ready_path'].exists()
              and br_real.stats()['events'] == 2
              and ctx_real['gaussians'].bootstraps == 1
              and len(ctx_real['cam_prov'].get_train_cameras()) == 1)
        m_real = br_real.mark_ready()
        check('s3.real_fix_1x_ready_marker',
              ctx_real['ready_path'].is_file()
              and m_real['events_total'] == 10468
              and m_real['run_id'] == '20261119T_oxf_full_b1_r3'
              and m_real['prefix_released_events'] == 2
              and m_real['bootstrap_timeout'] is False
              and m_real['next_event_order'] == 2)
        # Verify post-READY events begin releasing at 1x
        resumed = _wait_until(lambda: br_real.stats()['events'] >= 4, timeout=3.0)
        check('s3.real_fix_1x_resumed_after_ready', resumed, br_real.stats()['events'])
    finally:
        _stop_pipeline(ctx_real)

    # Second: contiguous FIX prefix subset full drain + R3/R4 deadline binding
    sub = _make_fix_prefix_subset(tmp_root, n_rows=22, name='s3_fix_sub')
    ctx = _start_pipeline(
        wc_dir, sub, tmp_root, tag='s3_positive_r3',
        run_id='20261119T_oxf_full_b1_r3',
        source_bag_run_id='20261119T_oxf_ram_fix',
        r3_bag_run_id='20261119T_oxf_ram_fix',
        bootstrap_pause=True, speed=50.0,
    )
    br = ctx['bridge']
    check('s3.real_first_two_events_order',
          br._events[0]['kind'] == 'keyframe'
          and br._events[0]['uid'] == 'cam0:1710256665.278851035'
          and br._events[1]['kind'] == 'cloud'
          and br._events[1]['uid'] == 'cam0:1710256665.328850535',
          (br._events[0], br._events[1]))

    br.start()
    try:
        # Full gate: wait_for_init + wait_for_first_frame + pause_consumed
        boot_ok = ctx['pc_prov'].wait_for_init(timeout=5.0)
        cam_ok = ctx['cam_prov'].wait_for_first_frame(timeout=5.0)
        paused = _wait_until(lambda: br._pause_consumed.is_set(), timeout=5.0)
        check('s3.pre_ready_full_gate_satisfied',
              boot_ok and cam_ok and paused
              and not ctx['ready_path'].exists()
              and br.stats()['events'] == 2
              and br.stats()['ready'] == 0
              and ctx['gaussians'].bootstraps == 1
              and len(ctx['cam_prov'].get_train_cameras()) == 1,
              {'boot_ok': boot_ok, 'cam_ok': cam_ok, 'stats': br.stats()})

        # Verify R3 admitted both prefix items before READY
        r3_summary = ctx['r3_probe'].ledger.summary()
        check('s3.r3_admitted_prefix',
              r3_summary['consumed_before_target'] == {'rgb': 1, 'cloud': 1}
              and r3_summary['rejected_observed'] == {'rgb': 0, 'cloud': 0},
              r3_summary)

        # Call real mark_ready() ONLY after both providers succeeded
        marker = br.mark_ready()
        check('s3.real_ready_marker_written',
              ctx['ready_path'].is_file()
              and marker['state'] == 'runtime-ready'
              and marker['bootstrap_timeout'] is False
              and marker['run_id'] == '20261119T_oxf_full_b1_r3'
              and marker['run_id'] != '20261119T_oxf_ram_fix'
              and marker['prefix_released_events'] == 2
              and marker['prefix_released_keyframes'] == 1
              and marker['prefix_released_clouds'] == 1
              and abs(marker['first_remaining_progress_sec'] - (1710256665.3288505 - 1710256665.278851)) < 1e-4,
              marker)

        # Bind R4 + R3 deadlines just like train_slam.py
        ready_ns = int(marker['ready_monotonic_ns'])
        ctx['r4_flow'].ready(
            bridge_subscribed=True, provider_initialized=True,
            training_ready=True, at_ns=ready_ns,
            source_publication_mapping='bag_record',
        )
        ctx['r3_probe'].bind_r4_ready(ctx['r4_flow'].ready_ns)
        ctx['r4_flow'].bind_common_deadline(
            ready_ns, float(marker['first_remaining_progress_sec']),
            target_progress_sec=360.0, rate=1.0, hard_limit_sec=480.0,
            deadline_offset_sec=419.0,
        )
        rp_copy = dict(rp, first_remaining_progress_sec=float(marker['first_remaining_progress_sec']))
        ctx['r3_probe'].bind_common_deadline(
            ready_ns, float(marker['first_remaining_progress_sec']),
            target_progress_sec=360.0, rate=1.0, hard_limit_sec=480.0,
            release_plan=rp_copy, deadline_offset_sec=419.0,
        )
        check('s3.r3_r4_deadlines_bound',
              ctx['r3_probe'].common_deadline_ns == ready_ns + int(round(419.0 * 1e9))
              and ctx['r4_flow'].common_deadline_ns == ctx['r3_probe'].common_deadline_ns)

        # Verify post-READY events resume and drain cleanly
        done = _wait_until(
            lambda: br.stats()['closed'] == 1 and ctx['kf_q'].empty() and ctx['pc_q'].qsize() == 0,
            timeout=10.0,
        )
        time.sleep(0.1)
        st = br.stats()
        check('s3.post_ready_resumed_and_consumed',
              done and st['released'] == st['event_count'] == 22
              and len(ctx['cam_prov'].get_train_cameras()) >= 2
              and len(ctx['cam_prov'].get_test_cameras()) == 0
              and ctx['cam_prov']._history.count('test') == 0,
              st)
    finally:
        _stop_pipeline(ctx)

    # Partial bootstrap counterexamples: queue empty MUST NOT suffice
    # (A) Camera arrives & is admitted, PointCloudProvider absent -> pc_prov.is_initialized() False
    ctx_a = _start_pipeline(
        wc_dir, sub, tmp_root, tag='s3_partial_no_pc',
        run_id='20261119T_oxf_full_b1_r3',
        source_bag_run_id='20261119T_oxf_ram_fix',
        r3_bag_run_id='20261119T_oxf_ram_fix',
        bootstrap_pause=True, bootstrap_timeout_sec=0.25, speed=50.0,
        skip_pc_provider=True,
    )
    ctx_a['bridge'].start()
    try:
        cam_only_ok = ctx_a['cam_prov'].wait_for_first_frame(timeout=2.0)
        paused_a = _wait_until(lambda: ctx_a['bridge']._pause_consumed.is_set(), timeout=2.0)
        check('s3.partial_no_pc_timeout_no_ready',
              cam_only_ok and paused_a
              and ctx_a['bridge'].stats()['bootstrap_timeout'] == 1
              and not ctx_a['ready_path'].exists())
    finally:
        _stop_pipeline(ctx_a)

    # (B) Cloud bootstrapped, but first keyframe is held-out 'test' (and only 1 kf in replay ->
    # tampered subset with test kf0 + valid cloud0) -> cam_prov.has_cameras() stays False!
    # We test with tampered kf0 having split='in' UID, proving CameraProvider never admits it.
    split = json.loads(SPLIT_PATH.read_text())
    rows = [json.loads(ln) for ln in (FIX_REPLAY / 'manifest.jsonl').read_text().splitlines() if ln.strip()]
    kf0_row = next(r for r in rows if r['type'] == 'keyframe')
    pc0_row = next(r for r in rows if r['type'] == 'pointcloud')
    sub_b = tmp_root / 's3_partial_test_kf'
    (sub_b / 'keyframes').mkdir(parents=True, exist_ok=True)
    (sub_b / 'pointclouds').mkdir(parents=True, exist_ok=True)
    with np.load(FIX_REPLAY / kf0_row['path'], allow_pickle=False) as d:
        kf_pay = {k: d[k] for k in d.files}
    # Force an in23 heldout UID into kf0 and bypass CausalReplayBridge._load by making split=None?
    # Better: pass a train-only cloud0 + a keyframe0 with invalid/wrong provenance or bypass split
    # Actually: if CausalReplayBridge uses split_index, test kf0 is skipped in _load -> CausalReplayError
    # So test CameraProvider with R3 rejecting rgb (e.g. pc0 has valid bag_run_id, kf0 overridden to bad provenance?):
    # Even simpler: verify CausalReplayBridge._load skips test kf0, AND separately test CameraProvider
    # receiving a bypassed test keyframe while PointCloudProvider bootstraps on valid cloud0 ->
    # pc_prov.is_initialized() is True, queues empty, yet cam_prov.has_cameras() is False!
    os.link(FIX_REPLAY / pc0_row['path'], sub_b / pc0_row['path'])
    np.savez_compressed(sub_b / kf0_row['path'], **kf_pay)
    with (sub_b / 'manifest.jsonl').open('w') as fh:
        fh.write(json.dumps(pc0_row) + '\n')

    from utils.oxford_source import Cam0SplitIndex
    from utils.tmr_boundary import R3Probe
    from scene import CameraProvider, PointCloudProvider
    from scene.gs_a5_pipeline import LatestCloudQueue
    r3_cand = json.loads((CAND_DIR / 'r3_manifest_candidate.json').read_text())
    r3_cfg_b = _make_r3_config({'run_id': '20261119T_oxf_full_b1_r3'}, r3_cand, '20261119T_oxf_ram_fix')
    g_b = _DummyGaussians(); lock_b = threading.RLock()
    r3_b = R3Probe(tmp_root / 's3_b_model' / 'tmr_r3', r3_cfg_b, g_b, lock_b, None, None, [0])
    g_b._r3_probe = r3_b
    kf_qb = queue.Queue(8); pc_qb = LatestCloudQueue(4)
    cam_b = CameraProvider(
        keyframe_queue=kf_qb, model_path=str(tmp_root / 's3_b_model'),
        fx=160.0, fy=160.0, cx=159.5, cy=119.5, width=320, height=240,
        window_size=8, test_every=0, r3_probe=r3_b,
        oxford_split_manifest=str(SPLIT_PATH), oxf_gate_source_continuity=True,
    )
    pc_b = PointCloudProvider(
        pointcloud_queue=pc_qb, gaussians=g_b, gaussians_lock=lock_b,
        cameras_extent_fn=lambda: cam_b.cameras_extent, opt=_default_opt(),
        min_new_points=100, slam_args=_types.SimpleNamespace(
            oxf_gate_source_continuity=True, oxford_split_manifest=str(SPLIT_PATH),
            model_path=str(tmp_root / 's3_b_model')),
        a5_latest_enabled=True, a5_latest_max=4,
    )
    with np.load(FIX_REPLAY / pc0_row['path'], allow_pickle=False) as pd:
        pc_msg = {
            'xyz': np.asarray(pd['xyz'], dtype=np.float32),
            'rgb': np.asarray(pd['rgb'], dtype=np.float32),
            'normals': np.asarray(pd['normals'], dtype=np.float32),
            'count': int(pd['count']),
            'ts': float(int(pd['oxford_reference_ns']) / 1e9),
            'input_provenance': {'input_id': 'cloud:' + str(pd['oxford_color_source_uid']),
                                 'bag_progress_sec': 0.05, 'bag_run_id': '20261119T_oxf_ram_fix'},
            'oxford': {'color_source_uid': str(pd['oxford_color_source_uid'])},
        }
    kf_pay_msg = {
        'image': np.asarray(kf_pay['image'], dtype=np.uint8),
        'pose': np.asarray(kf_pay['pose'], dtype=np.float32),
        'ts': float(kf_pay['header_ts']), 'header_ts': float(kf_pay['header_ts']),
        'input_provenance': {'input_id': 'keyframe:' + split['in'][0],
                             'bag_progress_sec': 0.0, 'bag_run_id': '20261119T_oxf_ram_fix'},
        'oxford': {'source_uid': split['in'][0]},
    }
    pc_qb.put(pc_msg)
    kf_qb.put(kf_pay_msg)
    _wait_until(lambda: pc_b.is_initialized() and kf_qb.empty() and pc_qb.qsize() == 0, timeout=3.0)
    time.sleep(0.05)
    check('s3.partial_pc_bootstrapped_test_kf_rejected_no_ready',
          pc_b.is_initialized() and kf_qb.empty() and pc_qb.qsize() == 0
          and not cam_b.has_cameras() and not cam_b.wait_for_first_frame(timeout=0.15))
    cam_b.shutdown(); pc_b.shutdown(); r3_b.close()


# ── S4: Negative R3 & Leak Counterexamples ────────────────────────────────────
def test_s4_negative_counterexamples(wc_dir: Path, tmp_root: Path):
    sub = _make_fix_prefix_subset(tmp_root, n_rows=10, name='s4_fix_sub')

    # 1. Wrong source_bag_run_id -> rejected by R3, zero writes to window/history/a3_obs, no READY
    ctx = _start_pipeline(
        wc_dir, sub, tmp_root, tag='s4_wrong_src_id',
        run_id='20261119T_oxf_full_b1_r3',
        source_bag_run_id='wrong_bag_run_id',
        r3_bag_run_id='20261119T_oxf_ram_fix',
        bootstrap_pause=True, speed=50.0,
    )
    ctx['bridge'].start()
    try:
        _wait_until(lambda: ctx['bridge']._pause_consumed.is_set(), timeout=5.0)
        time.sleep(0.15)
        check('s4.wrong_source_id_rejected_zero_leak',
              not ctx['pc_prov'].is_initialized()
              and not ctx['cam_prov'].has_cameras()
              and len(ctx['cam_prov'].get_train_cameras()) == 0
              and len(ctx['cam_prov'].get_test_cameras()) == 0
              and ctx['cam_prov']._history.count('train') == 0
              and ctx['cam_prov']._history.count('test') == 0
              and ctx['a3_obs'].summary()['stored'] == 0
              and not ctx['ready_path'].exists())
    finally:
        _stop_pipeline(ctx)

    # 2. Test (in/out) & unknown UID in replay manifest are dropped at CausalReplayBridge._load
    from utils.causal_replay import CausalReplayBridge, CausalReplayError
    from utils.oxford_source import Cam0SplitIndex
    from scene.gs_a5_pipeline import LatestCloudQueue
    split_obj = Cam0SplitIndex.load(str(SPLIT_PATH))
    split_raw = json.loads(SPLIT_PATH.read_text())
    rows = [json.loads(ln) for ln in (FIX_REPLAY / 'manifest.jsonl').read_text().splitlines() if ln.strip()]
    kf0_row = next(r for r in rows if r['type'] == 'keyframe')
    pc0_row = next(r for r in rows if r['type'] == 'pointcloud')
    with np.load(FIX_REPLAY / kf0_row['path'], allow_pickle=False) as d:
        kf_base = {k: d[k] for k in d.files}
    with np.load(FIX_REPLAY / pc0_row['path'], allow_pickle=False) as d:
        pc_base = {k: d[k] for k in d.files}

    for kind_label, bad_uid, exp_key in (
        ('in_test', split_raw['in'][0], 'skipped_test'),
        ('out_test', split_raw['out'][0], 'skipped_test'),
        ('unknown_uid', 'cam1:1710256665.278851035', 'skipped_unknown'),
    ):
        tdir = tmp_root / f's4_tamper_{kind_label}'
        (tdir / 'keyframes').mkdir(parents=True, exist_ok=True)
        (tdir / 'pointclouds').mkdir(parents=True, exist_ok=True)
        kfp = dict(kf_base); kfp['oxford_source_uid'] = np.array(bad_uid)
        pcp = dict(pc_base); pcp['oxford_color_source_uid'] = np.array(bad_uid)
        np.savez_compressed(tdir / 'keyframes' / '000000.npz', **kfp)
        np.savez_compressed(tdir / 'pointclouds' / '000000.npz', **pcp)
        (tdir / 'manifest.jsonl').write_text(
            json.dumps({'type': 'keyframe', 'idx': 0, 'path': 'keyframes/000000.npz'}) + '\n'
            + json.dumps({'type': 'pointcloud', 'idx': 0, 'path': 'pointclouds/000000.npz'}) + '\n'
        )
        expect_raises(CausalReplayError, CausalReplayBridge,
                      str(tdir), split_obj, queue.Queue(4), LatestCloudQueue(4),
                      run_id='20261119T_oxf_full_b1_r3', source_bag_run_id='20261119T_oxf_ram_fix')
        check(f's4.replay_rejects_{kind_label}', True)

    # 3. Direct provider bypass with in/out/unknown writes ZERO to window, history, a3_obs, map
    from scene import CameraProvider, PointCloudProvider
    from scene.gs_a3_source_filter import A3ObservationQueue
    from scene.representative_replay import RepresentativeReplayPool
    g = _DummyGaussians(); glock = threading.RLock()
    kq = queue.Queue(16); pq = LatestCloudQueue(4); obs_q = A3ObservationQueue()
    pool = RepresentativeReplayPool(32)
    mdir = tmp_root / 's4_bypass_model'
    cam_p = CameraProvider(
        keyframe_queue=kq, model_path=str(mdir),
        fx=160.0, fy=160.0, cx=159.5, cy=119.5, width=320, height=240,
        window_size=8, test_every=0, max_keyframe_age_sec=0.0,
        history_enabled=True, replay_pool=pool,
        oxford_split_manifest=str(SPLIT_PATH), oxf_gate_source_continuity=True,
        a3_observation_queue=obs_q,
    )
    pc_p = PointCloudProvider(
        pointcloud_queue=pq, gaussians=g, gaussians_lock=glock,
        cameras_extent_fn=lambda: 5.0, opt=_default_opt(), min_new_points=100,
        slam_args=_types.SimpleNamespace(
            oxf_gate_source_continuity=True, oxford_split_manifest=str(SPLIT_PATH),
            model_path=str(mdir)),
        a5_latest_enabled=True, a5_latest_max=4, a5_observation_queue=obs_q,
    )
    for idx_b, bad_uid in enumerate((split_raw['in'][0], split_raw['out'][0], 'cam1:bad', ''), start=1):
        kq.put({
            'image': np.asarray(kf_base['image'], dtype=np.uint8),
            'pose': np.asarray(kf_base['pose'], dtype=np.float32),
            'ts': float(kf_base['header_ts']), 'header_ts': float(kf_base['header_ts']),
            'oxford': {'source_uid': bad_uid},
        })
        pq.put({
            'xyz': np.asarray(pc_base['xyz'], dtype=np.float32),
            'rgb': np.asarray(pc_base['rgb'], dtype=np.float32),
            'normals': np.asarray(pc_base['normals'], dtype=np.float32),
            'count': int(pc_base['count']),
            'ts': float(int(pc_base['oxford_reference_ns']) / 1e9),
            'oxford': {'color_source_uid': bad_uid},
        })
        _wait_until(
            lambda i=idx_b: (cam_p._oxf_gate.stats['bypass_rejected'] >= i
                             and pc_p._stats['skipped_oxford_gate'] >= i),
            timeout=3.0,
        )
    check('s4.direct_provider_bypass_rejected',
          len(cam_p.get_train_cameras()) == 0
          and len(cam_p.get_test_cameras()) == 0
          and cam_p._history.count('train') == 0
          and cam_p._history.count('test') == 0
          and obs_q.summary()['stored'] == 0
          and g.bootstraps == 0
          and cam_p._oxf_gate.stats['bypass_rejected'] == 4
          and pc_p._stats['skipped_oxford_gate'] == 4,
          {'bypass_rejected': cam_p._oxf_gate.stats['bypass_rejected'],
           'pc_skipped': pc_p._stats['skipped_oxford_gate']})
    cam_p.shutdown(); pc_p.shutdown()


# ── S5: Caller Eval Gate Counterexamples ──────────────────────────────────────
def test_s5_eval_gate_exit0_refusal(tmp_root: Path):
    cfg_mod = _load_mod('config_and_gate_r3', R3_DIR / 'config_and_gate_r3.py')

    # 1. Real failed host run (read-only!) -> guard exit_code=0, watchdog=clean, yet REFUSED
    guard_r1 = json.loads((FAILED_R1_RUN / 'governance' / 'guard_status.json').read_text())
    wd_r1 = json.loads((FAILED_R1_RUN / 'governance' / 'leak_watchdog_status.json').read_text())
    err_r1 = expect_raises(cfg_mod.EvalGateError, cfg_mod.check_train_run_ready_for_eval, FAILED_R1_RUN)
    check('s5.refuses_real_failed_b1_r1_despite_exit0',
          guard_r1.get('exit_code') == 0 and wd_r1.get('status') == 'clean'
          and 'missing_ready_runtime' in err_r1
          and 'r3_measurement_stopped' in err_r1
          and 'missing_recoverable_checkpoint' in err_r1,
          err_r1)

    def _make_valid_run(name: str) -> Path:
        rd = tmp_root / name
        (rd / 'governance').mkdir(parents=True, exist_ok=True)
        (rd / 'model' / 'tmr_r3' / 'terminal').mkdir(parents=True, exist_ok=True)
        (rd / 'terminal_checkpoint').mkdir(parents=True, exist_ok=True)
        (rd / 'r4').mkdir(parents=True, exist_ok=True)
        (rd / 'governance' / 'leak_watchdog_status.json').write_text(json.dumps({
            'status': 'clean', 'leaks_detected': 0}))
        (rd / 'governance' / 'guard_status.json').write_text(json.dumps({
            'exit_code': 0, 'ready_wall_sec': 1234.5}))
        (rd / 'governance' / 'release_plan.json').write_text(json.dumps({
            'run_id': '20261119T_oxf_full_b1_r3', 'source_bag_run_id': '20261119T_oxf_ram_fix'}))
        (rd / 'governance' / 'ready_runtime.json').write_text(json.dumps({
            'state': 'runtime-ready', 'bootstrap_timeout': False,
            'prefix_released_events': 2, 'run_id': '20261119T_oxf_full_b1_r3'}))
        (rd / 'model' / 'tmr_r3' / 'events.jsonl').write_text(
            json.dumps({'event': 'terminal_watermark'}) + '\n')
        (rd / 'model' / 'tmr_r3' / 'manifest.json').write_text(
            json.dumps({'stop_status': 'terminal barrier captured'}))
        (rd / 'model' / 'tmr_r3' / 'terminal' / 'manifest.json').write_text('{}')
        (rd / 'terminal_checkpoint' / 'terminal_000100.pth').write_bytes(b'ckpt_stub')
        (rd / 'r4' / 'events.jsonl').write_text(json.dumps({'stage': 'flow_closed'}) + '\n')
        return rd

    # Positive
    ok_rd = _make_valid_run('s5_valid')
    res = cfg_mod.check_train_run_ready_for_eval(ok_rd)
    check('s5.valid_complete_run_allowed', res['checkpoints'] == ['terminal_000100.pth'])

    # Missing READY only
    r_no_ready = _make_valid_run('s5_no_ready')
    (r_no_ready / 'governance' / 'ready_runtime.json').unlink()
    err = expect_raises(cfg_mod.EvalGateError, cfg_mod.check_train_run_ready_for_eval, r_no_ready)
    check('s5.refuses_missing_ready_only', 'missing_ready_runtime' in err, err)

    # bootstrap_timeout=True in READY
    r_boot_to = _make_valid_run('s5_boot_to')
    (r_boot_to / 'governance' / 'ready_runtime.json').write_text(json.dumps({
        'state': 'runtime-ready', 'bootstrap_timeout': True,
        'prefix_released_events': 2, 'run_id': '20261119T_oxf_full_b1_r3'}))
    err = expect_raises(cfg_mod.EvalGateError, cfg_mod.check_train_run_ready_for_eval, r_boot_to)
    check('s5.refuses_ready_bootstrap_timeout', 'ready_bootstrap_timeout' in err, err)

    # R3 measurement_stopped only
    r_mstop = _make_valid_run('s5_mstop')
    (r_mstop / 'model' / 'tmr_r3' / 'events.jsonl').write_text(
        json.dumps({'event': 'measurement_stopped', 'reason': 'insufficient'}) + '\n')
    err = expect_raises(cfg_mod.EvalGateError, cfg_mod.check_train_run_ready_for_eval, r_mstop)
    check('s5.refuses_r3_measurement_stopped_only', 'r3_measurement_stopped' in err, err)

    # Missing recoverable checkpoint only
    r_nockpt = _make_valid_run('s5_nockpt')
    (r_nockpt / 'terminal_checkpoint' / 'terminal_000100.pth').unlink()
    err = expect_raises(cfg_mod.EvalGateError, cfg_mod.check_train_run_ready_for_eval, r_nockpt)
    check('s5.refuses_missing_checkpoint_only', 'missing_recoverable_checkpoint' in err, err)

    # Unclosed R4 only
    r_unclosed_r4 = _make_valid_run('s5_unclosed_r4')
    (r_unclosed_r4 / 'r4' / 'events.jsonl').write_text(json.dumps({'stage': 'rgb_replayed'}) + '\n')
    err = expect_raises(cfg_mod.EvalGateError, cfg_mod.check_train_run_ready_for_eval, r_unclosed_r4)
    check('s5.refuses_unclosed_r4_only', 'r4_events_not_closed' in err, err)


# ── S6: Depth Boundary Read-Only Audit ────────────────────────────────────────
def test_s6_depth_boundary_audit(wc_dir: Path, tmp_root: Path):
    from utils.causal_replay import CausalReplayBridge
    check('s6.causal_bridge_has_no_lidar_depth_api',
          not hasattr(CausalReplayBridge, 'get_lidar_depth_with_metadata'))

    # Run CameraProvider with _bridge = CausalReplayBridge + R3Probe to confirm cam.lidar_depth is None
    sub = _make_fix_prefix_subset(tmp_root, n_rows=6, name='s6_fix_sub')
    ctx = _start_pipeline(
        wc_dir, sub, tmp_root, tag='s6_depth_audit',
        run_id='20261119T_oxf_full_b1_r3',
        source_bag_run_id='20261119T_oxf_ram_fix',
        r3_bag_run_id='20261119T_oxf_ram_fix',
        bootstrap_pause=True, speed=50.0,
        attach_bridge_to_cam=True,
    )
    ctx['bridge'].start()
    try:
        ok = ctx['cam_prov'].wait_for_first_frame(timeout=5.0)
        cam0 = ctx['cam_prov'].get_train_cameras()[0]
        check('s6.camera_accepted_with_lidar_depth_none',
              ok and getattr(cam0, 'lidar_depth', 'SENTINEL') is None
              and getattr(cam0, 'lidar_input_provenance', 'SENTINEL') is None)
        # Check _aux_training_gate from R3 train_slam.py via AST/module load (or direct check)
        train_src = (wc_dir / 'train_slam.py').read_text()
        # Extract _aux_depth_call_decision and _aux_training_gate cleanly without importing ros/cuda
        ns = {}
        start = train_src.index("AUX_DEPTH_POLICIES = ('skip', 'drop_depth_continue_rgb')")
        end = train_src.index("def _compute_lidar_depth_loss(")
        exec(train_src[start:end], ns)
        dec = ns['_aux_training_gate'](
            cam0, policy='skip', use_lidar_depth=True, probe=ctx['r3_probe'])
        check('s6.aux_training_gate_no_aux_depth_continues_rgb',
              dec['action'] == 'use' and dec['status'] == 'no_aux_depth'
              and dec['rgb_status'] == 'admitted',
              dec)
    finally:
        _stop_pipeline(ctx)

    # Read-only comparison against historical oxf_entry_compensation1
    import csv
    comp_log = (COMP1_RUN / 'train_console.log').read_text()
    comp_warn_count = comp_log.count("lidar_depth bind failed: 'CausalReplayBridge' object has no attribute 'get_lidar_depth_with_metadata'")
    r1_warn_count = (FAILED_R1_RUN / 'train_console.log').read_text().count("lidar_depth bind failed: 'CausalReplayBridge' object has no attribute 'get_lidar_depth_with_metadata'")
    with (COMP1_RUN / 'model' / 'loss_log.csv').open() as fh:
        rows = list(csv.DictReader(fh))
    comp_all_zero_depth = all(
        int(r['lidar_valid_pixels']) == 0 and float(r['lidar_depth_loss']) == 0.0
        and r['aux_depth_policy'] == 'skip'
        and int(r['aux_depth_other_skip_total']) == 0
        for r in rows
    )
    check('s6.matches_historical_compensation1_behavior',
          comp_warn_count == 32 and r1_warn_count == 1 and len(rows) == 444 and comp_all_zero_depth,
          {'comp1_warn_count': comp_warn_count, 'r1_warn_count': r1_warn_count,
           'comp1_loss_rows': len(rows), 'all_zero_depth': comp_all_zero_depth})
    return {
        'comp1_lidar_bind_warnings': comp_warn_count,
        'r1_lidar_bind_warnings': r1_warn_count,
        'comp1_loss_log_rows': len(rows),
        'comp1_all_zero_depth_skip_0': comp_all_zero_depth,
    }


def main():
    _install_cpu_stubs()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='oxf_b1_r3_cpu_') as td:
        tmp_root = Path(td)
        wc_dir = test_s0_workcopy_and_legacy(tmp_root)
        rp, _r3 = test_s1_configs_and_interface(wc_dir)
        test_s2_old_failure_reproduction(wc_dir, tmp_root)
        test_s3_positive_and_gate_boundaries(wc_dir, tmp_root, rp)
        test_s4_negative_counterexamples(wc_dir, tmp_root)
        test_s5_eval_gate_exit0_refusal(tmp_root)
        depth_audit = test_s6_depth_boundary_audit(wc_dir, tmp_root)

    cuda_init = bool(torch.cuda.is_initialized())
    check('final.torch_cuda_not_initialized', not cuda_init)

    summary = {
        'schema': 'oxf-b1-r3-cpu-summary-v1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'cuda_visible_devices': os.environ.get('CUDA_VISIBLE_DEVICES'),
        'torch_cuda_initialized': cuda_init,
        'total_checks': len(RESULTS),
        'passed_checks': sum(1 for r in RESULTS if r['passed']),
        'failed_checks': [r['name'] for r in RESULTS if not r['passed']],
        'depth_audit': depth_audit,
        'checks': RESULTS,
    }
    (OUT_DIR / 'b1_r3_cpu_summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(f'\nALL {len(RESULTS)} CHECKS PASSED; cuda_initialized={cuda_init}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
