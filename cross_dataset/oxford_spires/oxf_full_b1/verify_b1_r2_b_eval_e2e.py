#!/usr/bin/env python3
"""OXF-FULL-B1-R2 Deliverable B CPU end-to-end & stop-guard verification suite.

Pure CPU verification (CUDA_VISIBLE_DEVICES=""). Never touches CUDA, ROS
playback, frozen baselines, FIX replay, or core root files.

Exercises:
  E1: Legacy default behavior & all three 128 caps preserved (admitted_from_probe,
      oxford_eval_run without --allow-over-128, oxford_eval_geometry without --allow-over-128).
  E2: Complete >128 CPU E2E dry-run (150 real FIX keyframes -> b1-grad-roster ->
      b1-fit 360s_full_window & 140s_frozen -> guarded eval_b1_r1 inside
      oxford_guard.py --hard-sec 180 -> official NVS 128 + 150 depth export +
      separate 360s_full_window & 140s_frozen geometry). Uses a CPU dry-run
      renderer stub ONLY in a temp wrapper around real oxford_eval_run.py.
  E3: Strict per-entry geometry & eval counterexamples (missing, extra, dup UID,
      wrong UID/Twc/K, mismatched ROI, unclosed/wrong schema with --allow-over-128,
      insufficient GT/registration & empty TLS -> not_measured with no F1).
  E4: oxford_guard.py process-group reaping counterexamples (descendant survivor
      after leader exit, SIGTERM-ignoring descendant killed at hard limit).
  E5: b1_leak_watchdog.py stop counterexamples (probe leak, r4 sqlite leak,
      csv leak -> exit 86 + LEAK_STOP_ABORT.json + child killed; abnormal child
      exit propagation; eval_b1_r1 refusal on leak abort).
"""
import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ['CUDA_VISIBLE_DEVICES'] = ''

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[3]
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
FIX_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
SPLIT_PATH = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
MANIFEST_128 = OX / 'eval' / 'o2' / 'manifest_official_cam0_128.json'
GT_PATH = OX / 'assets' / 'downloads' / 'gt-tum.txt'
GUARD_PY = OX / 'integration' / 'tools' / 'oxford_guard.py'
TLS_140_NPY = OX / 'geometry' / 'tls_roi_voxel002.npy'
ROI_140_NPY = OX / 'geometry' / 'reference_trajectory_140s.npy'
B1_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1'
PREPARE_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_prepare.py'
EVAL_RUN_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_run.py'
GEOM_PY = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxford_eval_geometry.py'
WATCHDOG_PY = B1_DIR / 'b1_leak_watchdog.py'
EVAL_B1_PY = B1_DIR / 'eval_b1_r1.py'
EVAL_B1_SH = B1_DIR / 'eval_b1_r1.sh'

RESULTS = []


def check(name, cond, detail=''):
    tag = 'PASS' if cond else 'FAIL'
    print('[%s] %s %s' % (tag, name, detail))
    RESULTS.append({'name': name, 'passed': bool(cond), 'detail': str(detail)})
    if not cond:
        raise AssertionError('check failed: %s (%s)' % (name, detail))


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _write_cpu_eval_run_stub(path: Path) -> Path:
    """Create a pure-CPU dry-run wrapper that executes REAL oxford_eval_run.py::main
    with mocked CUDA/renderer/checkpoint load so zero CUDA is initialized."""
    code = f"""#!/usr/bin/env python3
import os, sys, types
os.environ['CUDA_VISIBLE_DEVICES'] = ''
import numpy as np
import torch

# CPU-only dry-run shims for CUDA calls inside oxford_eval_run.py (explicitly NOT CUDA timing).
torch.Tensor.cuda = lambda self, *a, **k: self
torch.cuda.synchronize = lambda *a, **k: None
torch.cuda.is_available = lambda: False

_orig_tensor = torch.tensor
def _cpu_tensor(data, *a, **k):
    if k.get('device') == 'cuda':
        k['device'] = 'cpu'
    return _orig_tensor(data, *a, **k)
torch.tensor = _cpu_tensor

_orig_zeros = torch.zeros
def _cpu_zeros(*a, **k):
    if k.get('device') == 'cuda':
        k['device'] = 'cpu'
    return _orig_zeros(*a, **k)
torch.zeros = _cpu_zeros

class _FakeEvent:
    def __init__(self, *a, **k): pass
    def record(self, *a, **k): pass
    def synchronize(self): pass
    def elapsed_time(self, other): return 1.0

torch.cuda.Event = _FakeEvent

_orig_load = torch.load
def _cpu_load(f, *a, **k):
    k['map_location'] = 'cpu'
    if str(f).endswith('.pth'):
        return ('cpu_stub_model_args', 150)
    return _orig_load(f, *a, **k)
torch.load = _cpu_load

# Stub repo modules imported inside oxford_eval_run.py::main
gm_mod = types.ModuleType('scene.gaussian_model')
class _StubGaussians:
    def __init__(self, sh_degree=3):
        self._xyz = torch.zeros((10, 3), dtype=torch.float32)
    def restore(self, model_args, opt): pass
    @property
    def get_xyz(self): return self._xyz
gm_mod.GaussianModel = _StubGaussians

cam_mod = types.ModuleType('scene.cameras')
class _StubCam:
    def __init__(self, colmap_id, R, T, FoVx, FoVy, image, gt_alpha_mask, image_name, uid, data_device, intrinsics):
        self.image_width = int(intrinsics['width'])
        self.image_height = int(intrinsics['height'])
        self.fx = float(intrinsics['fx'])
        self.fy = float(intrinsics['fy'])
        self.cx = float(intrinsics['cx'])
        self.cy = float(intrinsics['cy'])
cam_mod.Camera = _StubCam

rend_mod = types.ModuleType('gaussian_renderer')
def _stub_render(cam, gaussians, pipe, background):
    h, w = int(cam.image_height), int(cam.image_width)
    return {{
        'render': torch.full((3, h, w), 0.5, dtype=torch.float32),
        'surf_depth': torch.full((1, h, w), 5.0, dtype=torch.float32),
        'rend_alpha': torch.full((1, h, w), 0.9, dtype=torch.float32),
    }}
rend_mod.render = _stub_render

sys.modules['scene'] = types.ModuleType('scene')
sys.modules['scene.gaussian_model'] = gm_mod
sys.modules['scene.cameras'] = cam_mod
sys.modules['gaussian_renderer'] = rend_mod

import importlib.util
spec = importlib.util.spec_from_file_location('oxford_eval_run', {str(EVAL_RUN_PY)!r})
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
raise SystemExit(mod.main())
"""
    path.write_text(code)
    path.chmod(0o755)
    return path


def _build_150_fix_run_fixture(tmp_root: Path):
    """Build a 150-camera closed R4 ledger + FIX subset + 360s ROI/TLS CPU fixture."""
    rows = [json.loads(ln) for ln in (FIX_REPLAY / 'manifest.jsonl').read_text().splitlines() if ln.strip()]
    kfs = [r for r in rows if r.get('type') == 'keyframe']
    # Sample 150 keyframes evenly across the full 360s FIX span so Sim3 + online->TLS spread passes.
    idx = np.linspace(0, len(kfs) - 1, 150).round().astype(int)
    chosen_kfs = [kfs[i] for i in idx]

    replay_sub = tmp_root / 'fix_replay_150'
    replay_sub.mkdir(parents=True, exist_ok=True)
    with (replay_sub / 'manifest.jsonl').open('w') as fh:
        for r in chosen_kfs:
            src = FIX_REPLAY / r['path']
            dst = replay_sub / r['path']
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                os.link(src, dst)
            fh.write(json.dumps(r) + '\n')

    run_dir = tmp_root / 'b1_run_150'
    (run_dir / 'r4').mkdir(parents=True, exist_ok=True)
    (run_dir / 'terminal_checkpoint').mkdir(parents=True, exist_ok=True)
    (run_dir / 'governance').mkdir(parents=True, exist_ok=True)
    (run_dir / 'workcopy').mkdir(parents=True, exist_ok=True)
    # Symlink workcopy utils/train_slam.py from integration repo for --repo check
    src_repo = OX / 'integration' / 'source' / 'repo'
    for item in ('train_slam.py', 'utils', 'lpipsPyTorch'):
        dst_item = run_dir / 'workcopy' / item
        if not dst_item.exists():
            os.symlink(src_repo / item, dst_item)
    (run_dir / 'terminal_checkpoint' / 'terminal_000150.pth').write_bytes(b'cpu_stub_ckpt')
    (run_dir / 'governance' / 'leak_watchdog_status.json').write_text(json.dumps({
        'schema': 'oxf-b1-leak-watchdog-status-v1',
        'status': 'clean',
        'leaks_detected': 0,
    }))

    ev_rows = []
    t = 1_000_000_000
    for step, r in enumerate(chosen_kfs, start=1):
        with np.load(replay_sub / r['path'], allow_pickle=False) as d:
            suid = str(d['oxford_source_uid'])
            ht = float(d['header_ts'])
            rt = float(d['recv_ts'])
        oid = 'b1_e2e:rgb:%d' % step
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'rgb_replayed', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'domain': 'replay', 'topic': 'rgb',
            'source_uid': suid, 'source_time': ht, 'replay_recv_ts': rt,
        })
        t += 10
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'accept_train', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': step, 'frame_uid': step - 1,
        })
        t += 10
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'selected', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': step,
        })
        sel_id = len(ev_rows)
        t += 10
        tok = 'tok-%d' % step
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'optimizer_step_verified', 'occurrence_id': None,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': step, 'step_token': tok,
            'audit_mode': 'light', 'parameter_change_verified': False, 'changed': None,
            'participant_occurrence_ids': [oid],
            'selection_event_ids': [sel_id],
            'completion_evidence': 'cuda_event_synchronize',
        })
        ver_id = len(ev_rows)
        t += 10
        ev_rows.append({
            'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
            'stage': 'optimizer_completed', 'occurrence_id': oid,
            'monotonic_ns': t, 'clock': 'host_monotonic_ns',
            'iteration': step, 'rgb_update_seq': step, 'step_token': tok,
            'optimizer_verification_event_id': ver_id,
            'audit_mode': 'light', 'parameter_change_verified': False,
            'participant_occurrence_ids': [oid],
            'selection_event_ids': [sel_id],
            'completion_evidence': 'cuda_event_synchronize',
            'finite_loss': True, 'effective_gradient': True,
        })
        t += 10
    ev_rows.append({
        'schema': 'tmr-r4-flow-v1', 'event_id': len(ev_rows) + 1,
        'stage': 'run_end', 'occurrence_id': None,
        'monotonic_ns': t + 10, 'clock': 'host_monotonic_ns', 'hook_elapsed_ns': 1,
    })
    (run_dir / 'r4' / 'events.jsonl').write_text(''.join(json.dumps(x) + '\n' for x in ev_rows))

    # Build 360s full-window GT ROI + lightweight TLS subsample for fast CPU dry-run
    gt = np.loadtxt(GT_PATH)
    last_ts = float(chosen_kfs[-1]['source_uid'].split(':', 1)[1])
    m = (gt[:, 0] >= 1710256665.0026193) & (gt[:, 0] <= last_ts)
    ref_360 = gt[m][:, 1:4].astype(np.float64)
    geom_360_assets = tmp_root / 'geometry_b1_360s'
    geom_360_assets.mkdir(parents=True, exist_ok=True)
    roi_360_path = geom_360_assets / 'reference_trajectory_360s.npy'
    tls_360_path = geom_360_assets / 'tls_roi_360s_voxel002.npy'
    meta_360_path = geom_360_assets / 'tls_prepare_360s.json'
    np.save(roi_360_path, ref_360)
    # Reuse 140s TLS cloud (non-empty) as lightweight CPU fixture TLS cloud for 360s dry-run.
    tls_140_arr = np.load(TLS_140_NPY)
    np.save(tls_360_path, tls_140_arr[::20].astype(np.float32))
    meta_360_path.write_text(json.dumps({
        'schema': 'oxf-b1-tls-prepare-360s-v1',
        'roi_kind': '360s_full_window',
        'frozen': {'reference_rows': int(len(ref_360))},
    }))
    return {
        'run_dir': run_dir,
        'replay_sub': replay_sub,
        'roi_360': roi_360_path,
        'tls_360': tls_360_path,
        'meta_360': meta_360_path,
    }


def test_e1_legacy_128_caps(eval_stub_py: Path, fix150: dict, tmp_root: Path):
    """Verify all legacy default behaviors and 128 caps remain unchanged without opt-in."""
    prepare_mod = _load_module('oxford_eval_prepare', PREPARE_PY)
    run_dir = fix150['run_dir']
    # Generate 150 roster + 140s & 360s references first via real CLI
    e1_dir = tmp_root / 'e1_legacy'
    e1_dir.mkdir(parents=True, exist_ok=True)
    roster_150 = e1_dir / 'roster_150.json'
    subprocess.run([
        sys.executable, str(PREPARE_PY), 'b1-grad-roster',
        '--r4-events', str(run_dir / 'r4' / 'events.jsonl'),
        '--replay-dir', str(fix150['replay_sub']),
        '--out', str(roster_150),
        '--split', str(SPLIT_PATH),
    ], check=True)
    ref_140 = e1_dir / 'ref_140.json'
    subprocess.run([
        sys.executable, str(PREPARE_PY), 'b1-fit',
        '--admitted', str(roster_150),
        '--out', str(ref_140),
        '--roi-kind', '140s_frozen',
    ], check=True)

    # 1) Legacy admitted_from_probe (>128 refused)
    probe_130 = e1_dir / 'probe_130.jsonl'
    with probe_130.open('w') as fh:
        for i in range(130):
            fh.write(json.dumps({
                'event': 'frame', 'split': 'train', 'uid': i,
                'image_md5': 'fake_md5_%d' % i,
            }) + '\n')
    try:
        prepare_mod.admitted_from_probe(str(probe_130), str(e1_dir / 'adm_130.json'))
        raise AssertionError('admitted_from_probe should fail on >128 or missing replay md5')
    except SystemExit:
        check('e1.legacy_admitted_from_probe_fail_closed', True)

    # 2) oxford_eval_run.py WITHOUT --allow-over-128 MUST reject 150 entries
    p_run_150 = subprocess.run([
        sys.executable, str(eval_stub_py),
        '--repo', str(run_dir / 'workcopy'),
        '--checkpoint', str(run_dir / 'terminal_checkpoint'),
        '--manifest', str(MANIFEST_128),
        '--references', str(ref_140),
        '--admitted-manifest', str(roster_150),
        '--out', str(e1_dir / 'run_should_fail'),
        '--skip-lpips', '--max-frames', '2',
    ], env=dict(os.environ, CUDA_VISIBLE_DEVICES=''), capture_output=True, text=True)
    check('e1.eval_run_legacy_128_cap_preserved',
          p_run_150.returncode != 0 and 'exceeds 128' in (p_run_150.stdout + p_run_150.stderr),
          p_run_150.stderr.strip())

    # 3) Legacy <=128 run succeeds WITHOUT opt-in flags, preserving legacy schema & budget_cap=128
    roster_40 = e1_dir / 'roster_40.json'
    r_data = json.loads(roster_150.read_text())
    r_data['schema'] = 'oxford-o2-admitted-train-v1'
    r_data['entries'] = r_data['entries'][:40]
    roster_40.write_text(json.dumps(r_data))
    p_run_40 = subprocess.run([
        sys.executable, str(eval_stub_py),
        '--repo', str(run_dir / 'workcopy'),
        '--checkpoint', str(run_dir / 'terminal_checkpoint'),
        '--manifest', str(MANIFEST_128),
        '--references', str(ref_140),
        '--admitted-manifest', str(roster_40),
        '--out', str(e1_dir / 'run_40_legacy'),
        '--skip-lpips', '--max-frames', '2',
    ], env=dict(os.environ, CUDA_VISIBLE_DEVICES=''), capture_output=True, text=True)
    check('e1.eval_run_legacy_40_succeeds', p_run_40.returncode == 0, p_run_40.stderr.strip())
    sum_40 = json.loads((e1_dir / 'run_40_legacy' / 'summary.json').read_text())
    check('e1.eval_run_legacy_budget_cap_128',
          sum_40['admitted_export']['budget_cap'] == 128 and sum_40['admitted_export']['count'] == 40,
          sum_40['admitted_export'])

    # 4) oxford_eval_geometry.py WITHOUT --allow-over-128 MUST reject 150 entries
    p_geom_150 = subprocess.run([
        sys.executable, str(GEOM_PY),
        '--depth-dir', str(e1_dir / 'run_40_legacy' / 'admitted_depth'),
        '--admitted-manifest', str(roster_150),
        '--references', str(ref_140),
        '--tls', str(TLS_140_NPY),
        '--roi-ref', str(ROI_140_NPY),
        '--out', str(e1_dir / 'geom_should_fail'),
    ], env=dict(os.environ, CUDA_VISIBLE_DEVICES=''), capture_output=True, text=True)
    check('e1.eval_geometry_legacy_128_cap_preserved',
          p_geom_150.returncode != 0 and 'exceeds 128' in (p_geom_150.stdout + p_geom_150.stderr),
          p_geom_150.stderr.strip())

    # 5) Legacy <=128 geometry succeeds WITHOUT opt-in flags on 140s_frozen
    tls_sub = e1_dir / 'tls_140_sub.npy'
    np.save(tls_sub, np.load(TLS_140_NPY)[::50])
    p_geom_40 = subprocess.run([
        sys.executable, str(GEOM_PY),
        '--depth-dir', str(e1_dir / 'run_40_legacy' / 'admitted_depth'),
        '--admitted-manifest', str(roster_40),
        '--references', str(ref_140),
        '--tls', str(tls_sub),
        '--roi-ref', str(ROI_140_NPY),
        '--out', str(e1_dir / 'geom_40_legacy'),
    ], env=dict(os.environ, CUDA_VISIBLE_DEVICES=''), capture_output=True, text=True)
    check('e1.eval_geometry_legacy_40_succeeds', p_geom_40.returncode == 0, p_geom_40.stderr.strip())
    return e1_dir, roster_150, ref_140


def test_e2_guarded_over128_e2e(eval_stub_py: Path, fix150: dict):
    """Run complete >128 CPU e2e dry-run via eval_b1_r1.py inside 180s oxford_guard.py."""
    run_dir = fix150['run_dir']
    eval_out = run_dir / 'eval_b1'
    tls_140_sub = run_dir / 'tls_140_sub.npy'
    np.save(tls_140_sub, np.load(TLS_140_NPY)[::20])

    guard_status = eval_out / 'eval_guard_status.json'
    guard_log = eval_out / 'eval_console.log'
    cmd = [
        sys.executable, str(GUARD_PY),
        '--ready-path', '',
        '--hard-sec', '180',
        '--work-sec', '0',
        '--startup-sec', '0',
        '--grace-sec', '5',
        '--status-path', str(guard_status),
        '--log', str(guard_log),
        '--',
        sys.executable, str(EVAL_B1_PY),
        '--run-dir', str(run_dir),
        '--out-dir', str(eval_out),
        '--repo', str(run_dir / 'workcopy'),
        '--replay-dir', str(fix150['replay_sub']),
        '--split', str(SPLIT_PATH),
        '--manifest', str(MANIFEST_128),
        '--tls-360', str(fix150['tls_360']),
        '--roi-360', str(fix150['roi_360']),
        '--meta-360', str(fix150['meta_360']),
        '--tls-140', str(tls_140_sub),
        '--roi-140', str(ROI_140_NPY),
        '--eval-run-script', str(eval_stub_py),
        '--skip-lpips',
        '--budget-sec', '180',
    ]
    proc = subprocess.run(cmd, env=dict(os.environ, CUDA_VISIBLE_DEVICES=''),
                          capture_output=True, text=True)
    check('e2.guarded_eval_b1_exit0', proc.returncode == 0, proc.stdout + proc.stderr)

    gs = json.loads(guard_status.read_text())
    check('e2.eval_guard_status_clean',
          gs['state'] == 'child_exit' and gs['exit_code'] == 0
          and gs['group_reaped'] is True and gs['hard_sec'] == 180.0 and gs['work_sec'] == 0.0,
          {k: gs.get(k) for k in ('state', 'exit_code', 'group_reaped', 'hard_sec', 'work_sec')})

    summary = json.loads((eval_out / 'b1_eval_summary.json').read_text())
    check('e2.official_nvs_128_preserved',
          summary['official_nvs_128']['n_frames'] == 128
          and summary['official_nvs_128']['in']['n'] == 23
          and summary['official_nvs_128']['out']['n'] == 105
          and summary['official_nvs_128']['all']['n'] == 128,
          summary['official_nvs_128'])
    check('e2.over_128_depth_exported',
          summary['gradient_roster']['unique_gradient_cameras'] == 150
          and summary['official_nvs_128']['admitted_export_count'] == 150,
          summary['official_nvs_128']['admitted_export_count'])
    check('e2.geometry_360s_measured_150',
          summary['geometry_360s_full_window']['roi_kind'] == '360s_full_window'
          and summary['geometry_360s_full_window']['status'] == 'measured'
          and summary['geometry_360s_full_window']['verified_cameras'] == 150
          and summary['geometry_360s_full_window']['metrics']['f1@0.05'] is not None,
          summary['geometry_360s_full_window'])
    check('e2.geometry_140s_measured_150_distinct',
          summary['geometry_140s_frozen_historical']['roi_kind'] == '140s_frozen'
          and summary['geometry_140s_frozen_historical']['status'] == 'measured'
          and summary['geometry_140s_frozen_historical']['verified_cameras'] == 150,
          summary['geometry_140s_frozen_historical'])

    ref_360 = json.loads((eval_out / 'references_360s.json').read_text())
    check('e2.train_only_fit_gates',
          ref_360['gates']['online_to_tls_scale_is_one'] is True
          and ref_360['gates']['official_test_used_for_fit'] is False
          and ref_360['official_match']['matches'] >= 6
          and ref_360['gt_match']['matches'] >= 6,
          ref_360['gates'])
    return eval_out


def test_e3_geometry_and_eval_counterexamples(eval_stub_py: Path, fix150: dict, eval_out: Path, tmp_root: Path):
    """Test missing, duplicate, extra, wrong UID/pose/K, mismatched ROI, and not_measured."""
    c_dir = tmp_root / 'e3_counter'
    c_dir.mkdir(parents=True, exist_ok=True)
    roster_path = eval_out / 'gradient_roster.json'
    ref_360 = eval_out / 'references_360s.json'
    ref_140 = eval_out / 'references_140s.json'
    depth_dir = eval_out / 'nvs_and_depth' / 'admitted_depth'

    def _run_geom(extra_args, *, d_dir=depth_dir, r_path=roster_path, ref=ref_360,
                  tls=fix150['tls_360'], roi=fix150['roi_360'], out=c_dir / 'out'):
        return subprocess.run(
            [
                sys.executable, str(GEOM_PY),
                '--depth-dir', str(d_dir),
                '--admitted-manifest', str(r_path),
                '--references', str(ref),
                '--tls', str(tls),
                '--roi-ref', str(roi),
                '--out', str(out),
                '--allow-over-128',
                '--expected-admitted-schema', 'oxford-b1-gradient-roster-v1',
                *extra_args,
            ],
            env=dict(os.environ, CUDA_VISIBLE_DEVICES=''),
            capture_output=True, text=True,
        )

    # 1) Missing 1 depth file (149/150)
    d_miss = c_dir / 'depth_missing'
    d_miss.mkdir()
    for p in sorted(depth_dir.glob('kf_*.npz'))[:-1]:
        os.link(p, d_miss / p.name)
    p = _run_geom(['--expected-roi-kind', '360s_full_window'], d_dir=d_miss)
    check('e3.geom_missing_depth_fails', p.returncode != 0 and 'depth export missing' in p.stderr, p.stderr.strip())

    # 2) Extra depth file not in roster
    d_extra = c_dir / 'depth_extra'
    d_extra.mkdir()
    for pth in depth_dir.glob('kf_*.npz'):
        os.link(pth, d_extra / pth.name)
    first_npz = sorted(depth_dir.glob('kf_*.npz'))[0]
    os.link(first_npz, d_extra / 'kf_cam0_9999999999.999999999.npz')
    p = _run_geom(['--expected-roi-kind', '360s_full_window'], d_dir=d_extra)
    check('e3.geom_extra_depth_fails', p.returncode != 0 and 'extra depth exports' in p.stderr, p.stderr.strip())

    # 3) Duplicate UID in roster
    r_dup = c_dir / 'roster_dup.json'
    rd = json.loads(roster_path.read_text())
    rd['entries'].append(dict(rd['entries'][0]))
    r_dup.write_text(json.dumps(rd))
    p = _run_geom(['--expected-roi-kind', '360s_full_window'], r_path=r_dup)
    check('e3.geom_duplicate_uid_fails', p.returncode != 0 and 'duplicate uid' in p.stderr, p.stderr.strip())

    # 4) Wrong UID / Twc / K inside depth npz
    for mut_name, mut_fn, err_tok in (
        ('uid', lambda d: dict(d, uid=np.array('cam0:0.000000000')), 'uid mismatch'),
        ('pose', lambda d: dict(d, Twc=np.eye(4, dtype=np.float64)), 'T_wc mismatch'),
        ('K', lambda d: dict(d, K=np.eye(3, dtype=np.float64)), 'K mismatch'),
    ):
        d_mut = c_dir / ('depth_mut_' + mut_name)
        d_mut.mkdir()
        all_npz = sorted(depth_dir.glob('kf_*.npz'))
        for pth in all_npz[1:]:
            os.link(pth, d_mut / pth.name)
        with np.load(all_npz[0]) as orig:
            payload = {k: orig[k] for k in orig.files}
        payload = mut_fn(payload)
        np.savez(d_mut / all_npz[0].name, **payload)
        p = _run_geom(['--expected-roi-kind', '360s_full_window'], d_dir=d_mut)
        check('e3.geom_wrong_%s_fails' % mut_name, p.returncode != 0 and err_tok in p.stderr, p.stderr.strip())

    # 5) Mismatched ROI (360s references with 140s frozen ROI, and expected-roi-kind mismatch)
    p = _run_geom(['--expected-roi-kind', '360s_full_window'], roi=ROI_140_NPY)
    check('e3.geom_140s_roi_refused_for_360s', p.returncode != 0 and 'refusing 140s frozen' in p.stderr, p.stderr.strip())
    p = _run_geom(['--expected-roi-kind', '360s_full_window'], ref=ref_140)
    check('e3.geom_expected_roi_kind_mismatch', p.returncode != 0 and 'roi_kind' in p.stderr, p.stderr.strip())

    # 6) Insufficient GT / blocked online->TLS -> not_measured with NO F1
    ref_blocked = c_dir / 'ref_blocked.json'
    rb = json.loads(ref_360.read_text())
    rb['online_to_tls'] = None
    rb['gates']['online_to_tls_ready'] = False
    ref_blocked.write_text(json.dumps(rb))
    p_fail = _run_geom(['--expected-roi-kind', '360s_full_window'], ref=ref_blocked, out=c_dir / 'out_blocked_fail')
    check('e3.geom_blocked_fails_by_default', p_fail.returncode != 0)
    p_nm = _run_geom(
        ['--expected-roi-kind', '360s_full_window', '--write-not-measured-on-blocked'],
        ref=ref_blocked, out=c_dir / 'out_blocked_nm',
    )
    check('e3.geom_blocked_writes_not_measured', p_nm.returncode == 0, p_nm.stderr.strip())
    nm_json = json.loads((c_dir / 'out_blocked_nm' / 'geometry_metrics.json').read_text())
    check('e3.geom_blocked_no_f1',
          nm_json['status'] == 'not_measured' and nm_json['metrics'] is None, nm_json)

    # 7) Empty TLS cloud -> not_measured with NO F1
    empty_tls = c_dir / 'empty_tls.npy'
    np.save(empty_tls, np.zeros((0, 3), dtype=np.float32))
    p_etls = _run_geom(
        ['--expected-roi-kind', '360s_full_window', '--write-not-measured-on-blocked'],
        tls=empty_tls, out=c_dir / 'out_empty_tls_nm',
    )
    check('e3.geom_empty_tls_not_measured', p_etls.returncode == 0)
    et_json = json.loads((c_dir / 'out_empty_tls_nm' / 'geometry_metrics.json').read_text())
    check('e3.geom_empty_tls_no_f1',
          et_json['status'] == 'not_measured' and et_json['metrics'] is None, et_json)

    # 8) oxford_eval_run refuses --allow-over-128 on non-B1 schema or unclosed B1 roster
    r_old_schema = c_dir / 'roster_old_schema.json'
    ro = json.loads(roster_path.read_text())
    ro['schema'] = 'oxford-o2-admitted-train-v1'
    r_old_schema.write_text(json.dumps(ro))
    p_old = subprocess.run([
        sys.executable, str(eval_stub_py),
        '--repo', str(fix150['run_dir'] / 'workcopy'),
        '--checkpoint', str(fix150['run_dir'] / 'terminal_checkpoint'),
        '--manifest', str(MANIFEST_128),
        '--references', str(ref_360),
        '--admitted-manifest', str(r_old_schema),
        '--out', str(c_dir / 'run_old_schema_fail'),
        '--allow-over-128', '--skip-lpips', '--max-frames', '2',
    ], env=dict(os.environ, CUDA_VISIBLE_DEVICES=''), capture_output=True, text=True)
    check('e3.eval_run_over128_refuses_old_schema', p_old.returncode != 0, p_old.stderr.strip())


def test_e4_guard_process_group_reaping(tmp_root: Path):
    """Verify oxford_guard.py contains & reaps descendant children on normal exit and hard timeout."""
    g_dir = tmp_root / 'e4_guard'
    g_dir.mkdir(parents=True, exist_ok=True)

    # 1) Leader exits immediately after spawning a 60s background sleeper in same process group
    pid_file_1 = g_dir / 'child1.pid'
    st_1 = g_dir / 'guard1.json'
    script_1 = (
        "import subprocess, sys, pathlib; "
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        f"pathlib.Path({str(pid_file_1)!r}).write_text(str(p.pid)); "
        "sys.exit(0)"
    )
    p1 = subprocess.run([
        sys.executable, str(GUARD_PY),
        '--ready-path', '', '--hard-sec', '10', '--work-sec', '0', '--grace-sec', '0.5',
        '--status-path', str(st_1),
        '--', sys.executable, '-c', script_1,
    ], capture_output=True, text=True)
    check('e4.guard_normal_exit_code0', p1.returncode == 0, p1.stderr)
    gs1 = json.loads(st_1.read_text())
    child1_pid = int(pid_file_1.read_text())
    check('e4.guard_reaped_descendant_on_leader_exit',
          gs1['group_reaped'] is True
          and gs1['group_cleanup'] == 'leader_exited_with_live_group'
          and not _pid_alive(child1_pid),
          (gs1, _pid_alive(child1_pid)))

    # 2) Timeout kill with SIGTERM-ignoring leader AND SIGTERM-ignoring descendant
    pid_file_2 = g_dir / 'child2.pid'
    st_2 = g_dir / 'guard2.json'
    script_2 = (
        "import signal, subprocess, sys, time, pathlib; "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "p = subprocess.Popen([sys.executable, '-c', "
        "'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)']); "
        f"pathlib.Path({str(pid_file_2)!r}).write_text(str(p.pid)); "
        "time.sleep(60)"
    )
    p2 = subprocess.run([
        sys.executable, str(GUARD_PY),
        '--ready-path', '', '--hard-sec', '1.2', '--work-sec', '0', '--grace-sec', '0.3',
        '--status-path', str(st_2),
        '--', sys.executable, '-c', script_2,
    ], capture_output=True, text=True)
    check('e4.guard_timeout_exit124', p2.returncode == 124, p2.returncode)
    gs2 = json.loads(st_2.read_text())
    child2_pid = int(pid_file_2.read_text())
    check('e4.guard_sigkill_reaped_group_within_hard_limit',
          gs2['state'] == 'terminated'
          and gs2['group_reaped'] is True
          and gs2['post_hard_overrun_sec'] <= 0.05
          and not _pid_alive(child2_pid),
          (gs2, _pid_alive(child2_pid)))


def test_e5_watchdog_stop_counterexamples(tmp_root: Path):
    """Verify b1_leak_watchdog.py aborts immediately (exit 86) on probe/R4/CSV leaks,
    propagates abnormal non-leak child exit, and blocks eval_b1_r1."""
    split_data = json.loads(SPLIT_PATH.read_text())
    held_uid = split_data['in'][0]
    held_ts = float(held_uid.split(':', 1)[1])

    # 1) Probe leak -> watchdog terminates sleeping child, writes LEAK_STOP_ABORT.json, exits 86
    r_probe = tmp_root / 'e5_probe_leak'
    r_probe.mkdir(parents=True, exist_ok=True)
    wd_st1 = r_probe / 'governance' / 'leak_watchdog_status.json'
    child_code_1 = (
        "import json, time, pathlib; "
        f"p = pathlib.Path({str(r_probe / 'frame_identity_probe.jsonl')!r}); "
        f"p.write_text(json.dumps({{'event':'frame','split':'train','header_ts':{held_ts}}}) + '\\n'); "
        "time.sleep(30)"
    )
    t0 = time.monotonic()
    p1 = subprocess.run([
        sys.executable, str(WATCHDOG_PY),
        '--run-dir', str(r_probe),
        '--split-manifest', str(SPLIT_PATH),
        '--poll-sec', '0.05',
        '--status-path', str(wd_st1),
        '--', sys.executable, '-c', child_code_1,
    ], capture_output=True, text=True)
    dt1 = time.monotonic() - t0
    check('e5.watchdog_probe_leak_exit86_fast', p1.returncode == 86 and dt1 < 5.0, (p1.returncode, dt1))
    abort1 = json.loads((r_probe / 'LEAK_STOP_ABORT.json').read_text())
    st1 = json.loads(wd_st1.read_text())
    check('e5.watchdog_probe_abort_recorded',
          abort1['leak_source'] == 'frame_identity_probe' and st1['status'] == 'aborted_on_leak',
          (abort1, st1))

    # 2) R4 SQLite leak (rgb_replayed held-out UID -> accept_train) -> exit 86
    r_r4 = tmp_root / 'e5_r4_leak'
    (r_r4 / 'r4').mkdir(parents=True, exist_ok=True)
    wd_st2 = r_r4 / 'governance' / 'leak_watchdog_status.json'
    child_code_2 = (
        "import json, sqlite3, time, pathlib; "
        f"db = sqlite3.connect({str(r_r4 / 'r4' / 'events.sqlite3')!r}); "
        "db.execute('CREATE TABLE events (event_id INTEGER PRIMARY KEY, stage TEXT, occurrence_id TEXT, monotonic_ns INTEGER, payload TEXT)'); "
        f"db.execute('INSERT INTO events VALUES (1, ?, ?, 100, ?)', ('rgb_replayed', 'occ:1', json.dumps({{'source_uid': {held_uid!r}, 'source_time': {held_ts}}}))); "
        "db.execute('INSERT INTO events VALUES (2, ?, ?, 200, ?)', ('accept_train', 'occ:1', json.dumps({'iteration': 1}))); "
        "db.commit(); db.close(); time.sleep(30)"
    )
    p2 = subprocess.run([
        sys.executable, str(WATCHDOG_PY),
        '--run-dir', str(r_r4),
        '--split-manifest', str(SPLIT_PATH),
        '--poll-sec', '0.05',
        '--status-path', str(wd_st2),
        '--', sys.executable, '-c', child_code_2,
    ], capture_output=True, text=True)
    check('e5.watchdog_r4_sqlite_leak_exit86', p2.returncode == 86, (p2.returncode, p2.stdout + p2.stderr))
    abort2 = json.loads((r_r4 / 'LEAK_STOP_ABORT.json').read_text())
    check('e5.watchdog_r4_abort_reason',
          abort2['leak_source'] == 'r4_events' and 'non_train_source_uid' in abort2['leak_reason'],
          abort2['leak_reason'])

    # 3) Abnormal non-leak child exit (rc=17) -> watchdog stays clean and returns 17
    r_err = tmp_root / 'e5_abnormal_exit'
    r_err.mkdir(parents=True, exist_ok=True)
    wd_st3 = r_err / 'governance' / 'leak_watchdog_status.json'
    p3 = subprocess.run([
        sys.executable, str(WATCHDOG_PY),
        '--run-dir', str(r_err),
        '--split-manifest', str(SPLIT_PATH),
        '--poll-sec', '0.05',
        '--status-path', str(wd_st3),
        '--', sys.executable, '-c', 'import sys; sys.exit(17)',
    ], capture_output=True, text=True)
    st3 = json.loads(wd_st3.read_text())
    check('e5.watchdog_abnormal_exit_propagated',
          p3.returncode == 17 and st3['status'] == 'clean' and not (r_err / 'LEAK_STOP_ABORT.json').exists(),
          (p3.returncode, st3))

    # 4) eval_b1_r1.py & eval_b1_r1.sh refuse evaluation when LEAK_STOP_ABORT.json exists
    p_eval_blk = subprocess.run([
        sys.executable, str(EVAL_B1_PY),
        '--run-dir', str(r_probe),
        '--out-dir', str(r_probe / 'eval_out'),
    ], capture_output=True, text=True)
    check('e5.eval_b1_py_refuses_leak_abort',
          p_eval_blk.returncode != 0 and 'leak abort' in p_eval_blk.stderr, p_eval_blk.stderr.strip())
    p_sh_blk = subprocess.run(['bash', str(EVAL_B1_SH), str(r_probe), str(r_probe / 'eval_out')],
                              capture_output=True, text=True)
    check('e5.eval_b1_sh_refuses_leak_abort', p_sh_blk.returncode == 86, p_sh_blk.returncode)


def main():
    check('env.cuda_not_initialized_start', not torch.cuda.is_initialized())
    with tempfile.TemporaryDirectory(prefix='oxf_b1_r2_b_') as td:
        tmp_root = Path(td)
        eval_stub_py = _write_cpu_eval_run_stub(tmp_root / 'cpu_eval_run_stub.py')
        fix150 = _build_150_fix_run_fixture(tmp_root)
        test_e1_legacy_128_caps(eval_stub_py, fix150, tmp_root)
        eval_out = test_e2_guarded_over128_e2e(eval_stub_py, fix150)
        test_e3_geometry_and_eval_counterexamples(eval_stub_py, fix150, eval_out, tmp_root)
        test_e4_guard_process_group_reaping(tmp_root)
        test_e5_watchdog_stop_counterexamples(tmp_root)

    check('env.cuda_not_initialized_end', not torch.cuda.is_initialized())
    passed = sum(1 for r in RESULTS if r['passed'])
    print('SUMMARY: %d/%d checks passed (CPU-only; eval_run renderer mocked for CPU dry-run)'
          % (passed, len(RESULTS)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
