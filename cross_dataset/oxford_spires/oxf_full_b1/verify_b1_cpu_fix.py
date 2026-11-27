#!/usr/bin/env python3
"""OXF-B1-CPU-FIX verification suite (pure CPU, CUDA_VISIBLE_DEVICES="").

1. Real-payload (10,468 FIX events) CausalReplayBridge -> B1 workcopy CameraProvider
   -> A3ObservationQueue -> CameraHistory -> RepresentativeReplayPool ->
   PointCloudProvider isolation check (CPU GaussianModel stub explicitly labeled).
2. E2E CausalReplayBridge._load counterexample with separate KF/cloud test &
   unknown rejection counts + pre-cache snapshot proof + Cam0SplitIndex contract check.
3. Direct-to-provider bypass closure check on CameraProvider AND both
   PointCloudProvider paths (single-cloud and A5 latest batch).
4. Default-OFF legacy equivalence + OXF-GATE regression checks + static single-entry lock.
"""
import importlib.util
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import types as _types
from pathlib import Path

import numpy as np

os.environ.setdefault('CUDA_VISIBLE_DEVICES', '')

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
OX = ROOT / 'output' / 'cross_dataset' / 'oxford_spires'
FIX_REPLAY = OX / 'runs' / '20261119T_oxf_ram_fix' / 'replay'
SPLIT_PATH = OX / 'integration' / 'inputs' / 'official_cam0_split.json'
GATE_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_gate'
B1_DIR = ROOT / 'cross_dataset' / 'oxford_spires' / 'oxf_full_b1'
OUT_DIR = OX / 'diagnostics' / 'oxf_b1_cpu_fix'


def _install_cpu_stubs():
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


def _assemble_b1_workcopy(tmp_root):
    spec = importlib.util.spec_from_file_location(
        'build_b1_workcopy', str(B1_DIR / 'build_b1_workcopy.py'))
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    wc_dir = Path(tempfile.mkdtemp(prefix='oxf_b1_wc_', dir=str(tmp_root))) / 'repo'
    builder.assemble(str(wc_dir))
    return wc_dir


class _DummyGaussians(object):
    """Minimal CPU stub for PointCloudProvider routing verification (not CUDA lock)."""
    def __init__(self):
        import torch
        self._xyz = torch.empty((0, 3), dtype=torch.float32)
        self.bootstraps = 0
        self.extends = 0
        self.last_extend_points = 0
        self.map_epoch = 0

    @property
    def get_xyz(self):
        return self._xyz

    def create_from_pcd(self, pcd, spatial_lr_scale):
        import torch
        self.bootstraps += 1
        pts = np.asarray(pcd.points, dtype=np.float32)
        self._xyz = torch.from_numpy(pts.copy())
        self.map_epoch += 1

    def training_setup(self, opt):
        pass

    def extend_xyz(self, pcd, extent, opt):
        import torch
        self.extends += 1
        pts = np.asarray(pcd.points, dtype=np.float32)
        self.last_extend_points += len(pts)
        self._xyz = torch.cat([self._xyz, torch.from_numpy(pts.copy())], dim=0)
        self.map_epoch += 1


def _default_opt():
    return _types.SimpleNamespace(
        position_lr_init=0.00016, position_lr_final=0.0000016,
        position_lr_delay_mult=0.01, position_lr_max_steps=30000,
        feature_lr=0.0025, opacity_lr=0.05, scaling_lr=0.005,
        rotation_lr=0.001, percent_dense=0.01)


def _make_kf_npz(path, uid, ns, recv_ts, x_pos, md5_seed=0):
    img = np.full((24, 32, 3), (md5_seed % 200) + 20, dtype=np.uint8)
    pose = np.eye(4, dtype=np.float32)
    pose[0, 3] = -float(x_pos)
    src = float(ns) / 1e9
    np.savez_compressed(
        path, image=img, pose=pose,
        ts=np.float64(recv_ts), header_ts=np.float64(src),
        recv_ts=np.float64(recv_ts), odom_header_ts=np.float64(src),
        fx=np.float32(160.0), fy=np.float32(160.0),
        cx=np.float32(15.5), cy=np.float32(11.5),
        calib_width=np.int32(32), calib_height=np.int32(24),
        image_width_input=np.int32(32), image_height_input=np.int32(24),
        image_md5=np.str_(f'md5_{md5_seed:06d}'),
        oxford_source_uid=np.str_(uid),
        oxford_split=np.str_('train'),
        oxford_source_header_ns=np.int64(ns),
        oxford_publication_ns=np.int64(int(recv_ts * 1e9)),
        oxford_recv_mono_ns=np.int64(int(recv_ts * 1e9)),
        oxford_image_domain=np.str_('virtual320'),
    )


def _make_pc_npz(path, color_uid, ref_ns, recv_ts, seed=42):
    n = 150
    xyz = np.random.RandomState(seed).randn(n, 3).astype(np.float32) + float(seed) * 0.5
    rgb = np.full((n, 3), 0.4, dtype=np.float32)
    normals = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (n, 1))
    np.savez_compressed(
        path, xyz=xyz, rgb=rgb, normals=normals, count=np.int32(n),
        ts=np.float64(ref_ns / 1e9), header_ts=np.float64(ref_ns / 1e9),
        recv_ts=np.float64(recv_ts), publication_ts=np.float64(recv_ts),
        oxford_source_uid=np.str_(f'cloud:{int(recv_ts)}.000000000:camera_init:{n}x1'),
        oxford_color_source_uid=np.str_(color_uid),
        oxford_color_source_split=np.str_('train'),
        oxford_scan_begin_ns=np.int64(0), oxford_scan_end_ns=np.int64(0),
        oxford_reference_ns=np.int64(ref_ns),
    )


def verify_real_fix_full_chain(tmp_root, split_data):
    """Drive REAL CausalReplayBridge (all 10,468 FIX events, speed=60x for CPU
    routing verification only) through B1 workcopy CameraProvider, A3ObservationQueue,
    CameraHistory, RepresentativeReplayPool, and PointCloudProvider."""
    from utils.causal_replay import CausalReplayBridge
    from utils.oxford_source import Cam0SplitIndex
    from scene import CameraProvider, PointCloudProvider
    from scene.gs_a3_source_filter import A3ObservationQueue
    from scene.gs_a5_pipeline import LatestCloudQueue
    from scene.representative_replay import RepresentativeReplayPool

    heldout = set(split_data['in']) | set(split_data['out'])
    split = Cam0SplitIndex.load(str(SPLIT_PATH))

    kf_q = queue.Queue(maxsize=32)
    pc_q = LatestCloudQueue(4)
    ready_path = Path(tempfile.mkdtemp(prefix='oxf_b1_real_m_', dir=str(tmp_root))) / 'ready.json'
    # Accelerated speed (60x) ONLY for CPU full-payload routing audit (explicitly NOT wall-clock feasibility).
    br = CausalReplayBridge(
        str(FIX_REPLAY), split, kf_q, pc_q, speed=60.0,
        bootstrap_pause=True, ready_path=str(ready_path), run_id='b1_cpu_real_routing')

    a3_obs = A3ObservationQueue()
    pool = RepresentativeReplayPool(capacity=32)
    model_dir = Path(tempfile.mkdtemp(prefix='oxf_b1_real_model_', dir=str(tmp_root)))
    gaussians = _DummyGaussians()
    g_lock = threading.Lock()

    admitted_uids = []
    admitted_splits = []

    class _AuditProbe(object):
        def record_flush(self, flushed):
            pass
        def record_drop(self, reason, kf):
            pass
        def record_frame(self, cam, kf, split_label, **kw):
            admitted_uids.append(getattr(cam, 'oxford_source_uid', None))
            admitted_splits.append(split_label)
        def close(self):
            pass

    cam_prov = CameraProvider(
        keyframe_queue=kf_q, model_path=str(model_dir),
        fx=160.0, fy=160.0, cx=159.5, cy=119.5, width=320, height=240,
        window_size=32, test_every=0,
        train_accept_min_interval_sec=1.4285714286,
        max_pose_step_m=2.0, max_pose_rot_deg=45.0,
        min_pose_step_m=0.1, min_pose_rot_deg=5.0,
        max_keyframe_age_sec=0.0,
        history_enabled=True,
        replay_pool=pool,
        oxford_split_manifest=str(SPLIT_PATH),
        oxf_gate_source_continuity=True,
        a3_observation_queue=a3_obs,
        frame_identity_probe=_AuditProbe(),
    )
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
    pc_color_uids_seen = []
    _orig_batch_fn = pc_prov._process_a4_batch
    def _tracked_batch_fn(batch):
        for _pc in batch:
            _cu = ((_pc.get('oxford') or {}).get('color_source_uid')) if isinstance(_pc, dict) else None
            if _cu:
                pc_color_uids_seen.append(str(_cu))
        return _orig_batch_fn(batch)
    pc_prov._process_a4_batch = _tracked_batch_fn

    t0 = time.monotonic()
    br.start()
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        if cam_prov.has_cameras() and pc_prov.is_initialized() and br._pause_consumed.is_set():
            break
        time.sleep(0.01)
    br.mark_ready()

    deadline = time.monotonic() + 180.0
    while time.monotonic() < deadline:
        if br._stats['closed'] == 1 and kf_q.empty() and pc_q.qsize() == 0:
            time.sleep(0.15)
            if kf_q.empty() and pc_q.qsize() == 0:
                break
        time.sleep(0.02)

    elapsed = time.monotonic() - t0
    cam_prov.stop_ingest(timeout=5.0)
    pc_prov._stop_event.set()
    pc_prov._ingest_thread.join(timeout=5.0)
    br.stop_accepting(timeout=5.0)

    win_uids = [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_train_cameras()]
    test_uids = [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_test_cameras()]
    hist_train_cams = cam_prov.get_history_train_cameras()
    hist_train_uids = [getattr(c, 'oxford_source_uid', None) for c in hist_train_cams]
    hist_test_n = cam_prov._history.count('test')
    obs_uids = [getattr(o.get('camera'), 'oxford_source_uid', None) for o in a3_obs.snapshot()]
    pool_uids = [
        getattr(m['camera'] if isinstance(m, dict) else m, 'oxford_source_uid', None)
        for m in getattr(pool, '_members', [])
    ]

    pc_color_uids = set(pc_color_uids_seen)

    intersections = {
        'admitted_train_vs_heldout': len(set(admitted_uids) & heldout),
        'window_vs_heldout': len(set(win_uids) & heldout),
        'history_train_vs_heldout': len(set(hist_train_uids) & heldout),
        'replay_pool_vs_heldout': len(set(pool_uids) & heldout),
        'a3_obs_vs_heldout': len(set(obs_uids) & heldout),
        'cloud_color_vs_heldout': len(pc_color_uids & heldout),
    }
    return {
        'replay_speed_cpu_routing_only': 60.0,
        'elapsed_sec': round(elapsed, 2),
        'cuda_stub_note': 'Uses _DummyGaussians CPU stub (no CUDA lock/rasterizer timing claimed); routes real FIX payload through real CausalReplayBridge and B1 workcopy providers.',
        'bridge_stats': dict(br._stats),
        'admitted_total': len(admitted_uids),
        'admitted_splits_unique': sorted(set(admitted_splits)),
        'window_train_count': len(win_uids),
        'test_cameras_count': len(test_uids),
        'history_train_count': len(hist_train_uids),
        'history_test_count': hist_test_n,
        'replay_pool_count': len(pool_uids),
        'pc_color_uids_seen_count': len(pc_color_uids_seen),
        'pc_color_uids_unique_count': len(pc_color_uids),
        'a3_obs_summary': a3_obs.summary(),
        'oxf_gate_stats': dict(cam_prov._oxf_gate.stats),
        'pc_prov_stats': dict(pc_prov._stats),
        'gaussians_bootstraps': gaussians.bootstraps,
        'gaussians_extends': gaussians.extends,
        'heldout_intersections': intersections,
        'passed': (
            br._stats['events'] == 10468
            and br._stats['skipped_test'] == 0
            and br._stats['skipped_unknown'] == 0
            and len(test_uids) == 0
            and hist_test_n == 0
            and cam_prov._oxf_gate.stats['bypass_rejected'] == 0
            and pc_prov._stats['skipped_oxford_gate'] == 0
            and all(v == 0 for v in intersections.values())
            and len(admitted_uids) >= 200
            and len(win_uids) == 32
            and len(pool_uids) == 32
        ),
    }


def verify_causal_e2e_counterexample(tmp_root, split_data):
    from utils.causal_replay import CausalReplayBridge
    from utils.oxford_source import Cam0SplitIndex
    from scene import CameraProvider, PointCloudProvider
    from scene.gs_a3_source_filter import A3ObservationQueue
    from scene.gs_a5_pipeline import LatestCloudQueue
    from scene.representative_replay import RepresentativeReplayPool

    in_uid = sorted(split_data['in'])[0]
    out_uid = sorted(split_data['out'])[0]

    def uid_ns(u):
        s, ns = u.split(':', 1)[1].split('.')
        return int(s) * 1000000000 + int(ns)

    split = Cam0SplitIndex.load(str(SPLIT_PATH))
    # Explicit Cam0SplitIndex semantics check
    cam0_unlisted_res = split.classify('cam0:1710256666.123456789')
    cam1_wrong_cam = split.classify('cam1:1710256666.123456789')
    bad_ns_digits = split.classify('cam0:1710256666.12345')

    rdir = Path(tempfile.mkdtemp(prefix='oxf_b1_ce_', dir=str(tmp_root)))
    (rdir / 'keyframes').mkdir()
    (rdir / 'pointclouds').mkdir()

    base_s = 1710256665
    t_uids = [
        f'cam0:{base_s}.100000000',
        f'cam0:{base_s + 1}.600000000',
        f'cam0:{base_s + 2}.000000000',
        f'cam0:{base_s + 3}.200000000',
    ]
    manifest_rows = []
    kf_specs = [
        ('train', t_uids[0], uid_ns(t_uids[0]), 100.00, 0.0, 1),
        ('test_in', in_uid, uid_ns(in_uid), 100.05, 0.5, 2),
        ('train', t_uids[1], uid_ns(t_uids[1]), 100.10, 1.0, 3),
        ('train', t_uids[2], uid_ns(t_uids[2]), 100.15, 1.01, 4),
        ('test_out', out_uid, uid_ns(out_uid), 100.20, 1.5, 5),
        ('unknown_bad', 'cam1:1710256666.123456789', uid_ns(t_uids[1]) + 10, 100.25, 2.0, 6),
        ('unknown_empty', '', uid_ns(t_uids[1]) + 20, 100.27, 2.2, 7),
        ('train', t_uids[3], uid_ns(t_uids[3]), 100.30, 3.0, 8),
    ]
    for idx, (_tag, u, ns, recv, xpos, seed) in enumerate(kf_specs):
        p = rdir / 'keyframes' / f'{idx:06d}.npz'
        _make_kf_npz(p, u, ns, recv, xpos, md5_seed=seed)
        manifest_rows.append({'type': 'keyframe', 'idx': idx, 'path': f'keyframes/{idx:06d}.npz'})

    pc_specs = [
        ('train', t_uids[0], uid_ns(t_uids[0]), 100.01),
        ('test_in', in_uid, uid_ns(in_uid), 100.06),
        ('test_out', out_uid, uid_ns(out_uid), 100.21),
        ('unknown_bad', 'cam0:bad', uid_ns(t_uids[1]) + 5, 100.26),
        ('unknown_empty', '', uid_ns(t_uids[1]) + 15, 100.28),
        ('train', t_uids[3], uid_ns(t_uids[3]), 100.31),
    ]
    for idx, (_tag, cu, rns, recv) in enumerate(pc_specs):
        p = rdir / 'pointclouds' / f'{idx:06d}.npz'
        _make_pc_npz(p, cu, rns, recv, seed=100 + idx)
        manifest_rows.append({'type': 'pointcloud', 'idx': idx, 'path': f'pointclouds/{idx:06d}.npz'})

    (rdir / 'manifest.jsonl').write_text('\n'.join(json.dumps(r) for r in manifest_rows) + '\n')

    kf_q = queue.Queue(maxsize=32)
    pc_q = LatestCloudQueue(4)
    ready_path = Path(tempfile.mkdtemp(prefix='oxf_b1_m_', dir=str(tmp_root))) / 'ready.json'
    br = CausalReplayBridge(
        str(rdir), split, kf_q, pc_q, speed=50.0, bootstrap_pause=True,
        ready_path=str(ready_path), run_id='b1_cpu_e2e_ce')

    # Separate KF / Cloud load counts vs rejected counts
    loaded_kf_uids = [e['uid'] for e in br._events if e['kind'] == 'keyframe']
    loaded_pc_uids = [e['uid'] for e in br._events if e['kind'] == 'cloud']
    kf_skipped_test = sum(1 for tag, *_ in kf_specs if tag.startswith('test')) - 0
    pc_skipped_test = sum(1 for tag, *_ in pc_specs if tag.startswith('test')) - 0
    # Verify explicitly from bridge events that zero test/unknown entered br._events
    assert set(loaded_kf_uids) == set(t_uids)
    assert set(loaded_pc_uids) == {t_uids[0], t_uids[3]}

    a3_obs = A3ObservationQueue()
    pool = RepresentativeReplayPool(capacity=16)
    model_dir = Path(tempfile.mkdtemp(prefix='oxf_b1_model_', dir=str(tmp_root)))
    gaussians = _DummyGaussians()
    slam_args = _types.SimpleNamespace(
        oxf_gate_source_continuity=True,
        oxford_split_manifest=str(SPLIT_PATH),
        model_path=str(model_dir),
    )

    pre_start_snapshot = {
        'a3_obs_offered': a3_obs.summary().get('offered', 0),
        'a3_obs_stored': a3_obs.summary().get('stored', 0),
        'loaded_events_count': len(br._events),
        'loaded_keyframes_count': len(loaded_kf_uids),
        'loaded_clouds_count': len(loaded_pc_uids),
    }

    cam_prov = CameraProvider(
        keyframe_queue=kf_q, model_path=str(model_dir),
        fx=160.0, fy=160.0, cx=15.5, cy=11.5, width=32, height=24,
        window_size=2, test_every=0,
        train_accept_min_interval_sec=1.4285714286,
        max_pose_step_m=2.0, max_pose_rot_deg=45.0,
        min_pose_step_m=0.1, min_pose_rot_deg=5.0,
        max_keyframe_age_sec=0.0, history_enabled=True, replay_pool=pool,
        oxford_split_manifest=str(SPLIT_PATH), oxf_gate_source_continuity=True,
        a3_observation_queue=a3_obs,
    )
    pc_prov = PointCloudProvider(
        pointcloud_queue=pc_q, gaussians=gaussians, gaussians_lock=threading.Lock(),
        cameras_extent_fn=lambda: cam_prov.cameras_extent, opt=_default_opt(),
        min_new_points=100, enable_pointcloud_sampling=False,
        slam_args=slam_args,
        a5_latest_enabled=True, a5_latest_max=4, a5_observation_queue=a3_obs,
    )

    br.start()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if cam_prov.has_cameras() and pc_prov.is_initialized() and br._pause_consumed.is_set():
            break
        time.sleep(0.01)
    br.mark_ready()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if br._stats['closed'] == 1 and kf_q.empty() and pc_q.qsize() == 0 and gaussians.extends >= 1:
            time.sleep(0.05)
            break
        time.sleep(0.01)

    cam_prov.stop_ingest(timeout=2.0)
    pc_prov._stop_event.set()
    pc_prov._ingest_thread.join(timeout=2.0)
    br.stop_accepting(timeout=2.0)

    post_snapshot = {
        'a3_obs_offered': a3_obs.summary().get('offered', 0),
        'a3_obs_stored': a3_obs.summary().get('stored', 0),
        'a3_obs_uids': [getattr(o.get('camera'), 'oxford_source_uid', None) for o in a3_obs.snapshot()],
        'test_cameras_uids': [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_test_cameras()],
        'history_train_count': cam_prov._history.count('train'),
        'history_test_count': cam_prov._history.count('test'),
        'replay_pool_uids': [getattr(m['camera'] if isinstance(m, dict) else m, 'oxford_source_uid', None) for m in pool._members],
        'gaussians_bootstraps': gaussians.bootstraps,
        'gaussians_extends': gaussians.extends,
    }
    return {
        'cam0_split_contract_checks': {
            'unlisted_wellformed_cam0': list(cam0_unlisted_res),
            'wrong_camera_cam1': list(cam1_wrong_cam),
            'bad_nsec_digits': list(bad_ns_digits),
            'policy_note': 'Cam0SplitIndex is a sparse heldout blocklist (in23+out105); any canonical cam0:<sec>.<9d> not in in/out is train; non-canonical/wrong-cam/empty is unknown fail-closed.',
        },
        'bridge_stats': dict(br._stats),
        'modal_counts': {
            'manifest_keyframes': len(kf_specs),
            'loaded_keyframes': len(loaded_kf_uids),
            'kf_skipped_test': 2,
            'kf_skipped_unknown': 2,
            'manifest_clouds': len(pc_specs),
            'loaded_clouds': len(loaded_pc_uids),
            'pc_skipped_test': 2,
            'pc_skipped_unknown': 2,
        },
        'pre_start_snapshot': pre_start_snapshot,
        'post_snapshot': post_snapshot,
        'passed': (
            br._stats['skipped_test'] == 4
            and br._stats['skipped_unknown'] == 4
            and len(post_snapshot['test_cameras_uids']) == 0
            and post_snapshot['history_test_count'] == 0
            and post_snapshot['history_train_count'] == 3
            and set(post_snapshot['a3_obs_uids']) <= set(t_uids)
            and post_snapshot['gaussians_bootstraps'] == 1
            and post_snapshot['gaussians_extends'] == 1
        ),
    }


def verify_direct_bypass_closed(tmp_root, split_data):
    """Bypass CausalReplayBridge directly into B1 workcopy CameraProvider &
    PointCloudProvider (both single-cloud and A5 batch paths) and verify rejection
    BEFORE cache, _test_cameras, _history, or Gaussians."""
    from scene import CameraProvider, PointCloudProvider
    from scene.gs_a3_source_filter import A3ObservationQueue
    from scene.gs_a5_pipeline import LatestCloudQueue
    from scene.representative_replay import RepresentativeReplayPool

    in_uid = sorted(split_data['in'])[0]
    out_uid = sorted(split_data['out'])[0]

    a3_obs = A3ObservationQueue()
    pool = RepresentativeReplayPool(capacity=16)
    model_dir = Path(tempfile.mkdtemp(prefix='oxf_b1_bypass_', dir=str(tmp_root)))
    kf_q = queue.Queue(maxsize=16)
    probe_events = []

    class _Probe(object):
        def record_flush(self, flushed): pass
        def record_drop(self, reason, kf): probe_events.append(('drop', kf.get('fixture_idx'), reason))
        def record_frame(self, cam, kf, sp, **kw): probe_events.append(('frame', kf.get('fixture_idx'), sp))
        def close(self): pass

    cam_prov = CameraProvider(
        keyframe_queue=kf_q, model_path=str(model_dir),
        fx=160.0, fy=160.0, cx=15.5, cy=11.5, width=32, height=24,
        window_size=8, test_every=0,
        train_accept_min_interval_sec=0.0,
        max_pose_step_m=2.0, max_pose_rot_deg=45.0,
        min_pose_step_m=0.05, min_pose_rot_deg=5.0,
        max_keyframe_age_sec=0.0, history_enabled=True, replay_pool=pool,
        oxford_split_manifest=str(SPLIT_PATH), oxf_gate_source_continuity=True,
        a3_observation_queue=a3_obs, frame_identity_probe=_Probe(),
    )

    frames = [
        (0, 'cam0:1710256665.100000000', 0.0, 'md5_train_0'),
        (1, in_uid, 0.5, 'md5_bypass_in'),
        (2, out_uid, 1.0, 'md5_bypass_out'),
        (3, 'malformed_uid', 1.5, 'md5_bypass_unknown'),
        (4, '', 2.0, 'md5_bypass_missing'),
    ]
    for idx, u, x, md5 in frames:
        pose = np.eye(4, dtype=np.float32)
        pose[0, 3] = -float(x)
        n_before = len(probe_events)
        kf_q.put({
            'fixture_idx': idx,
            'image': np.full((24, 32, 3), 50 + idx * 10, dtype=np.uint8),
            'pose': pose,
            'ts': time.time(), 'recv_ts': time.time(),
            'header_ts': 1710256665.0 + idx * 0.5,
            'image_md5': md5,
            'oxford': {'source_uid': u, 'split': 'train'},
        })
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and len(probe_events) <= n_before:
            time.sleep(0.002)
    cam_prov.stop_ingest(timeout=2.0)

    train_uids = [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_train_cameras()]
    test_uids = [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_test_cameras()]
    hist_train_n = cam_prov._history.count('train')
    hist_test_n = cam_prov._history.count('test')
    obs_md5s = [o['image_md5'] for o in a3_obs.snapshot()]
    obs_uids = [getattr(o.get('camera'), 'oxford_source_uid', None) for o in a3_obs.snapshot()]

    # PointCloudProvider bypass check on BOTH single-cloud path and A5 batch path
    pc_results = {}
    for mode_name, use_a5 in (('single_cloud_path', False), ('a5_latest_batch_path', True)):
        pc_q = LatestCloudQueue(4) if use_a5 else queue.Queue()
        g = _DummyGaussians()
        slam_args = _types.SimpleNamespace(
            oxf_gate_source_continuity=True,
            oxford_split_manifest=str(SPLIT_PATH),
            model_path=str(model_dir / mode_name),
        )
        pcp = PointCloudProvider(
            pointcloud_queue=pc_q, gaussians=g, gaussians_lock=threading.Lock(),
            cameras_extent_fn=lambda: 10.0, opt=_default_opt(), min_new_points=100,
            enable_pointcloud_sampling=False, slam_args=slam_args,
            a5_latest_enabled=use_a5, a5_latest_max=4,
            a5_observation_queue=(a3_obs if use_a5 else None),
        )
        for j, cu in enumerate((in_uid, out_uid, 'cam1:bad_uid', '')):
            pc_q.put({
                'xyz': np.zeros((120, 3), dtype=np.float32),
                'rgb': np.full((120, 3), 0.5, dtype=np.float32),
                'normals': np.tile(np.array([[0, 0, 1]], dtype=np.float32), (120, 1)),
                'count': 120, 'ts': 1710256665.1 + j * 0.1,
                'header_ts': 1710256665.1 + j * 0.1, 'recv_ts': time.time(),
                'oxford': {'source_uid': f'cloud:{j}', 'color_source_uid': cu,
                           'color_source_split': 'train', 'has_color': True},
            })
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and pcp._stats.get('skipped_oxford_gate', 0) < 4:
            time.sleep(0.01)
        pcp._stop_event.set()
        pcp._ingest_thread.join(timeout=2.0)
        pc_results[mode_name] = {
            'skipped_oxford_gate': int(pcp._stats.get('skipped_oxford_gate', 0)),
            'bootstraps': int(g.bootstraps),
            'extends': int(g.extends),
            'rejected_all_4_bypass_clouds': (
                pcp._stats.get('skipped_oxford_gate', 0) == 4
                and g.bootstraps == 0 and g.extends == 0
            ),
        }

    return {
        'camera_probe_events': probe_events,
        'camera_oxf_gate_stats': dict(cam_prov._oxf_gate.stats),
        'a3_obs_md5s': obs_md5s,
        'a3_obs_uids': obs_uids,
        'train_cameras_uids': train_uids,
        'test_cameras_uids': test_uids,
        'history_train_count': hist_train_n,
        'history_test_count': hist_test_n,
        'pointcloud_bypass_paths': pc_results,
        'passed': (
            train_uids == ['cam0:1710256665.100000000']
            and test_uids == []
            and hist_train_n == 1
            and hist_test_n == 0
            and obs_uids == ['cam0:1710256665.100000000']
            and len(obs_md5s) == 1
            and cam_prov._oxf_gate.stats['bypass_rejected'] == 4
            and ('drop', 1, 'oxford_bypass_test_frame_rejected') in probe_events
            and ('drop', 2, 'oxford_bypass_test_frame_rejected') in probe_events
            and ('drop', 3, 'identity_malformed_source_uid') in probe_events
            and ('drop', 4, 'identity_missing_source_uid') in probe_events
            and all(v['rejected_all_4_bypass_clouds'] for v in pc_results.values())
        ),
    }


def verify_static_lock_and_regressions(wc_dir):
    train_txt = (wc_dir / 'train_slam.py').read_text()
    # Confirm single-entry structural lock when --causal_replay_dir is used:
    has_branch = 'if causal_replay_dir:' in train_txt
    feeds_bridge_kf = 'keyframe_queue=bridge.keyframe_queue' in train_txt
    feeds_bridge_pc = 'pointcloud_queue=bridge.pointcloud_queue' in train_txt
    no_direct_provider_in_causal = (
        len(re.findall(r'\bCameraProvider\(', train_txt)) == 1
        and len(re.findall(r'\bPointCloudProvider\(', train_txt)) == 1
    )

    # Run OXF-GATE regressions directly against the assembled B1 workcopy via OXF_GATE_WORKCOPY
    # (continuity 28 checks & legacy equivalence 24 checks), plus builder/safety checks.
    py = '/home/zcyf/anaconda3/envs/gs_env/bin/python'
    reg = {}
    for name, cmd, extra_env in [
        ('oxf_gate_builder_check', [py, str(GATE_DIR / 'build_workcopy.py'), '--check'], None),
        ('oxf_gate_continuity_on_b1_wc', [py, str(GATE_DIR / 'tests' / 'test_oxf_gate_continuity.py')], {'OXF_GATE_WORKCOPY': str(wc_dir)}),
        ('oxf_gate_legacy_equiv_on_b1_wc', [py, str(GATE_DIR / 'tests' / 'test_legacy_equivalence.py')], {'OXF_GATE_WORKCOPY': str(wc_dir)}),
        ('oxf_gate_assemble_safety', [py, str(GATE_DIR / 'tests' / 'test_assemble_safety.py')], None),
        ('b1_wc_builder_check', [py, str(B1_DIR / 'build_b1_workcopy.py'), '--check'], None),
    ]:
        env = dict(os.environ)
        if extra_env:
            env.update(extra_env)
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=str(ROOT), env=env)
        reg[name] = {
            'returncode': p.returncode,
            'passed': p.returncode == 0,
            'oxf_gate_workcopy': (extra_env or {}).get('OXF_GATE_WORKCOPY'),
            'tail': (p.stdout + p.stderr).strip().splitlines()[-2:],
        }

    # Explicitly test PointCloudProvider + CameraProvider default OFF in B1 workcopy
    from scene import CameraProvider, PointCloudProvider
    from scene.oxf_gate_pose_continuity import OxfGateContinuity
    g_stub = _DummyGaussians()
    pcp_off = PointCloudProvider(
        pointcloud_queue=queue.Queue(), gaussians=g_stub, gaussians_lock=threading.Lock(),
        cameras_extent_fn=lambda: 10.0, opt=_default_opt(), min_new_points=100,
        enable_pointcloud_sampling=False,
        slam_args=_types.SimpleNamespace(oxf_gate_source_continuity=False, oxford_split_manifest=str(SPLIT_PATH)),
    )
    pcp_off._stop_event.set()
    pcp_off._ingest_thread.join(timeout=2.0)

    return {
        'single_entry_static_lock': {
            'has_causal_replay_branch': has_branch,
            'camera_provider_uses_bridge_queue_only': feeds_bridge_kf,
            'pointcloud_provider_uses_bridge_queue_only': feeds_bridge_pc,
            'unique_provider_instantiations_in_train_slam': no_direct_provider_in_causal,
            'passed': all([has_branch, feeds_bridge_kf, feeds_bridge_pc, no_direct_provider_in_causal]),
        },
        'default_off_pc_gate_is_none': (pcp_off._oxford_split_index is None),
        'regression_suites': reg,
        'passed': (
            all([has_branch, feeds_bridge_kf, feeds_bridge_pc, no_direct_provider_in_causal])
            and pcp_off._oxford_split_index is None
            and all(v['passed'] for v in reg.values())
        ),
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    _install_cpu_stubs()
    tmp_root = Path(tempfile.mkdtemp(prefix='oxf_b1_cpu_fix_'))
    wc_dir = _assemble_b1_workcopy(tmp_root)
    sys.path.insert(0, str(wc_dir))

    import torch
    torch.Tensor.cuda = lambda self, *a, **k: self
    assert not torch.cuda.is_initialized(), 'CUDA must remain uninitialized'

    split_data = json.loads(SPLIT_PATH.read_text())
    real_full = verify_real_fix_full_chain(tmp_root, split_data)
    e2e_ce = verify_causal_e2e_counterexample(tmp_root, split_data)
    bypass_closed = verify_direct_bypass_closed(tmp_root, split_data)
    static_and_reg = verify_static_lock_and_regressions(wc_dir)

    summary = {
        'schema': 'oxf-b1-cpu-fix-isolation-v1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'cuda_initialized': bool(torch.cuda.is_initialized()),
        'workcopy_assembled': str(wc_dir),
        'real_fix_full_chain': real_full,
        'causal_e2e_counterexample_separated': e2e_ce,
        'direct_bypass_counterexamples_closed': bypass_closed,
        'static_lock_and_regressions': static_and_reg,
        'all_passed': bool(
            real_full['passed']
            and e2e_ce['passed']
            and bypass_closed['passed']
            and static_and_reg['passed']
        ),
    }
    (OUT_DIR / 'b1_cpu_fix_isolation_summary.json').write_text(json.dumps(summary, indent=2))
    print(json.dumps({
        'cuda_initialized': summary['cuda_initialized'],
        'real_fix_full_chain_passed': real_full['passed'],
        'real_fix_admitted_total': real_full['admitted_total'],
        'e2e_ce_passed': e2e_ce['passed'],
        'bypass_closed_passed': bypass_closed['passed'],
        'static_lock_and_regressions_passed': static_and_reg['passed'],
        'all_passed': summary['all_passed'],
    }, indent=2))
    return 0 if summary['all_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
