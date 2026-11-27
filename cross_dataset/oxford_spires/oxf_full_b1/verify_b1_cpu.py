#!/usr/bin/env python3
"""OXF-FULL-B1 CPU-only verification:
1. Real FIX replay CausalReplayBridge._load + recv_ts vs 360 s / 420 s budget analysis.
2. End-to-end CausalReplayBridge._load + bootstrap_pause -> assembled OXF-GATE
   CameraProvider + PointCloudProvider + A3ObservationQueue + CameraHistory +
   RepresentativeReplayPool counterexamples (train, in, out, unknown, missing).
3. Direct-to-provider bypass counterexamples recording exact real behavior of
   CameraProvider._a6_cache_observation, _append_accepted_camera, _history,
   _replay_pool, and PointCloudProvider.

No CUDA, no ROS runtime, no downloads, no core source edits.
"""
import importlib.util
import json
import os
import queue
import sys
import tempfile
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
OUT_JSON = OX / 'diagnostics' / 'oxf_full_b1' / 'b1_cpu_gate_summary.json'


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


def _assemble_workcopy(tmp_root):
    spec = importlib.util.spec_from_file_location(
        'build_workcopy', str(GATE_DIR / 'build_workcopy.py'))
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    wc_dir = Path(tempfile.mkdtemp(prefix='oxf_b1_wc_', dir=str(tmp_root))) / 'repo'
    builder.assemble(str(wc_dir))
    return wc_dir


class _DummyGaussians(object):
    """Minimal CPU stub for PointCloudProvider bootstrap/extend tests."""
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


def _make_kf_npz(path, uid, ns, recv_ts, x_pos, md5_seed=0):
    img = np.full((24, 32, 3), (md5_seed % 200) + 20, dtype=np.uint8)
    pose = np.eye(4, dtype=np.float32)
    pose[0, 3] = -float(x_pos)
    src = float(ns) / 1e9
    np.savez_compressed(
        path,
        image=img,
        pose=pose,
        ts=np.float64(recv_ts),
        header_ts=np.float64(src),
        recv_ts=np.float64(recv_ts),
        odom_header_ts=np.float64(src),
        fx=np.float32(160.0), fy=np.float32(160.0),
        cx=np.float32(15.5), cy=np.float32(11.5),
        calib_width=np.int32(32), calib_height=np.int32(24),
        image_width_input=np.int32(32), image_height_input=np.int32(24),
        image_md5=np.str_(f'md5_{md5_seed:06d}'),
        oxford_source_uid=np.str_(uid),
        oxford_split=np.str_('train'),  # deliberately test forged 'train' label on test UIDs!
        oxford_source_header_ns=np.int64(ns),
        oxford_publication_ns=np.int64(int(recv_ts * 1e9)),
        oxford_recv_mono_ns=np.int64(int(recv_ts * 1e9)),
        oxford_image_domain=np.str_('virtual320'),
    )


def _make_pc_npz(path, color_uid, ref_ns, recv_ts, has_color=True, seed=42):
    n = 150
    xyz = np.random.RandomState(seed).randn(n, 3).astype(np.float32) + float(seed) * 0.5
    rgb = np.full((n, 3), 0.4, dtype=np.float32)
    normals = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (n, 1))
    np.savez_compressed(
        path,
        xyz=xyz, rgb=rgb, normals=normals,
        count=np.int32(n),
        ts=np.float64(ref_ns / 1e9),
        header_ts=np.float64(ref_ns / 1e9),
        recv_ts=np.float64(recv_ts),
        publication_ts=np.float64(recv_ts),
        oxford_source_uid=np.str_(f'cloud:{int(recv_ts)}.000000000:camera_init:{n}x1'),
        oxford_color_source_uid=np.str_(color_uid),
        oxford_color_source_split=np.str_('train'),  # deliberately test forged 'train' label!
        oxford_scan_begin_ns=np.int64(0),
        oxford_scan_end_ns=np.int64(0),
        oxford_reference_ns=np.int64(ref_ns),
    )


def analyze_real_fix_replay(wc_dir, split_data):
    from utils.causal_replay import CausalReplayBridge
    from utils.oxford_source import Cam0SplitIndex

    split = Cam0SplitIndex.load(str(SPLIT_PATH))
    t0 = time.monotonic()
    br = CausalReplayBridge(
        str(FIX_REPLAY), split, queue.Queue(maxsize=32), queue.Queue(),
        speed=1.0, bootstrap_pause=True)
    load_sec = time.monotonic() - t0

    # Also test split_index=None behavior as noted in landing
    br_nosplit = CausalReplayBridge(
        str(FIX_REPLAY), None, queue.Queue(maxsize=32), queue.Queue(),
        speed=1.0, max_events=10)

    ev0 = br._events[0]
    ev_last = br._events[-1]
    kf_idx = next(i for i, e in enumerate(br._events) if e['kind'] == 'keyframe')
    pc_idx = next(i for i, e in enumerate(br._events) if e['kind'] == 'cloud')
    boot_idx = max(kf_idx, pc_idx)
    next_ev = br._events[boot_idx + 1]

    last_out_uid = sorted(split_data['out'])[-1]
    _s, _ns = last_out_uid.split(':', 1)[1].split('.')
    last_out_ts = int(_s) + int(_ns) / 1e9

    milestones = {}
    for name, target_src in [
        ('target_last_out', last_out_ts),
        ('target_355s', br.source_first + 355.0),
        ('target_360s', br.source_first + 360.0),
        ('replay_end', br.source_last),
    ]:
        le_list = [e for e in br._events if e['source_ts'] <= target_src]
        ge_list = [e for e in br._events if e['source_ts'] >= target_src]
        last_le = le_list[-1]
        first_ge = ge_list[0] if ge_list else None
        milestones[name] = {
            'target_source_ts': float(target_src),
            'target_source_offset_sec': float(target_src - br.source_first),
            'last_le_kind': last_le['kind'],
            'last_le_uid': last_le['uid'],
            'last_le_source_offset_sec': float(last_le['source_ts'] - br.source_first),
            'last_le_recv_offset_sec': float(last_le['recv_ts'] - br._min_recv),
            'last_le_after_boot_recv_sec': float(last_le['recv_ts'] - next_ev['recv_ts']),
            'first_ge_uid': None if first_ge is None else first_ge['uid'],
            'first_ge_source_offset_sec': None if first_ge is None else float(first_ge['source_ts'] - br.source_first),
            'first_ge_recv_offset_sec': None if first_ge is None else float(first_ge['recv_ts'] - br._min_recv),
            'first_ge_after_boot_recv_sec': None if first_ge is None else float(first_ge['recv_ts'] - next_ev['recv_ts']),
        }

    # What source offset is reached at recv_offset = 400s, 405s, 410s, 415s?
    wall_budget_probes = {}
    for w in (395.0, 400.0, 405.0, 410.0, 415.0):
        sub = [e for e in br._events if (e['recv_ts'] - next_ev['recv_ts']) <= w]
        wall_budget_probes[str(int(w))] = {
            'events_reached': len(sub),
            'max_source_offset_sec': float(max(e['source_ts'] for e in sub) - br.source_first),
            'last_uid': sub[-1]['uid'],
        }

    in_set = set(split_data['in'])
    out_set = set(split_data['out'])
    loaded_uids = {e['uid'] for e in br._events}
    in_overlap = sorted(loaded_uids & in_set)
    out_overlap = sorted(loaded_uids & out_set)

    return {
        'replay_dir': str(FIX_REPLAY),
        'load_wall_sec': round(load_sec, 3),
        'split_index_none_defaults_to_train_confirmed': len(br_nosplit._events) == 10 and br_nosplit._stats['skipped_test'] == 0,
        'events_total': len(br._events),
        'keyframes_total': sum(1 for e in br._events if e['kind'] == 'keyframe'),
        'clouds_total': sum(1 for e in br._events if e['kind'] == 'cloud'),
        'skipped_test': br._stats['skipped_test'],
        'skipped_unknown': br._stats['skipped_unknown'],
        'skipped_no_time': br._stats['skipped_no_time'],
        'official_in_total': len(in_set),
        'official_out_total': len(out_set),
        'official_in_in_loaded_events': len(in_overlap),
        'official_out_in_loaded_events': len(out_overlap),
        'source_first': br.source_first,
        'source_last': br.source_last,
        'source_span_sec': br.source_span_sec,
        'first_recv_ts': br._min_recv,
        'last_recv_ts': br._max_recv,
        'recv_span_sec': br.span_sec,
        'bootstrap_last_idx': boot_idx,
        'bootstrap_recv_offset_sec': float(br._events[boot_idx]['recv_ts'] - br._min_recv),
        'next_after_boot_recv_offset_sec': float(next_ev['recv_ts'] - br._min_recv),
        'milestones': milestones,
        'wall_budget_probes_after_boot': wall_budget_probes,
        'feasible_360s_within_420s_hard_limit_at_1x': (load_sec + milestones['target_360s']['first_ge_after_boot_recv_sec']) <= 420.0,
        'min_wall_load_plus_replay_360s_sec': round(load_sec + milestones['target_360s']['first_ge_after_boot_recv_sec'], 3),
    }


def run_causal_e2e_counterexample(tmp_root, split_data):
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

    rdir = Path(tempfile.mkdtemp(prefix='oxf_b1_ce_', dir=str(tmp_root)))
    (rdir / 'keyframes').mkdir()
    (rdir / 'pointclouds').mkdir()

    base_s = 1710256665
    t_uids = [
        f'cam0:{base_s}.100000000',
        f'cam0:{base_s + 1}.600000000',  # valid train frame 2
        f'cam0:{base_s + 2}.000000000',  # low-motion train frame
        f'cam0:{base_s + 3}.200000000',  # valid train frame 3 (triggers window_size=2 eviction -> replay_pool!)
    ]
    manifest_rows = []
    # Mix valid train, forged-split official in/out, malformed/missing unknown
    kf_specs = [
        (t_uids[0], uid_ns(t_uids[0]), 100.00, 0.0, 1),
        (in_uid, uid_ns(in_uid), 100.05, 0.5, 2),
        (t_uids[1], uid_ns(t_uids[1]), 100.10, 1.0, 3),
        (t_uids[2], uid_ns(t_uids[2]), 100.15, 1.01, 4),  # low-motion!
        (out_uid, uid_ns(out_uid), 100.20, 1.5, 5),
        ('bad_uid_format', uid_ns(t_uids[1]) + 10, 100.25, 2.0, 6),
        ('', uid_ns(t_uids[1]) + 20, 100.27, 2.2, 7),
        (t_uids[3], uid_ns(t_uids[3]), 100.30, 3.0, 8),
    ]
    for idx, (u, ns, recv, xpos, seed) in enumerate(kf_specs):
        p = rdir / 'keyframes' / f'{idx:06d}.npz'
        _make_kf_npz(p, u, ns, recv, xpos, md5_seed=seed)
        manifest_rows.append({'type': 'keyframe', 'idx': idx, 'path': f'keyframes/{idx:06d}.npz'})

    pc_specs = [
        (t_uids[0], uid_ns(t_uids[0]), 100.01),
        (in_uid, uid_ns(in_uid), 100.06),
        (out_uid, uid_ns(out_uid), 100.21),
        ('cam0:bad', uid_ns(t_uids[1]) + 5, 100.26),
        ('', uid_ns(t_uids[1]) + 15, 100.28),
        (t_uids[3], uid_ns(t_uids[3]), 100.31),
    ]
    for idx, (cu, rns, recv) in enumerate(pc_specs):
        p = rdir / 'pointclouds' / f'{idx:06d}.npz'
        _make_pc_npz(p, cu, rns, recv, seed=100 + idx)
        manifest_rows.append({'type': 'pointcloud', 'idx': idx, 'path': f'pointclouds/{idx:06d}.npz'})

    (rdir / 'manifest.jsonl').write_text('\n'.join(json.dumps(r) for r in manifest_rows) + '\n')

    split = Cam0SplitIndex.load(str(SPLIT_PATH))
    kf_q = queue.Queue(maxsize=32)
    pc_q = LatestCloudQueue(4)
    ready_path = Path(tempfile.mkdtemp(prefix='oxf_b1_m_', dir=str(tmp_root))) / 'ready.json'
    br = CausalReplayBridge(
        str(rdir), split, kf_q, pc_q, speed=50.0, bootstrap_pause=True,
        ready_path=str(ready_path), run_id='b1_cpu_e2e_ce')

    a3_obs = A3ObservationQueue()
    pool = RepresentativeReplayPool(capacity=16)
    model_dir = Path(tempfile.mkdtemp(prefix='oxf_b1_model_', dir=str(tmp_root)))
    gaussians = _DummyGaussians()
    g_lock = _DummyLock = __import__('threading').Lock()
    opt = _types.SimpleNamespace(
        position_lr_init=0.00016, position_lr_final=0.0000016,
        position_lr_delay_mult=0.01, position_lr_max_steps=30000,
        feature_lr=0.0025, opacity_lr=0.05, scaling_lr=0.005,
        rotation_lr=0.001, percent_dense=0.01)

    cam_prov = CameraProvider(
        keyframe_queue=kf_q, model_path=str(model_dir),
        fx=160.0, fy=160.0, cx=15.5, cy=11.5, width=32, height=24,
        window_size=2, test_every=0,
        train_accept_min_interval_sec=1.4285714286,
        max_pose_step_m=2.0, max_pose_rot_deg=45.0,
        min_pose_step_m=0.1, min_pose_rot_deg=5.0,
        max_keyframe_age_sec=0.0,
        history_enabled=True,
        replay_pool=pool,
        oxford_split_manifest=str(SPLIT_PATH),
        oxf_gate_source_continuity=True,
        a3_observation_queue=a3_obs,
    )
    pc_prov = PointCloudProvider(
        pointcloud_queue=pc_q, gaussians=gaussians, gaussians_lock=g_lock,
        cameras_extent_fn=lambda: cam_prov.cameras_extent, opt=opt,
        min_new_points=100, enable_pointcloud_sampling=False,
        a5_latest_enabled=True, a5_latest_max=4, a5_observation_queue=a3_obs,
    )

    br.start()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if cam_prov.has_cameras() and pc_prov.is_initialized() and br._pause_consumed.is_set():
            break
        time.sleep(0.01)
    marker = br.mark_ready()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if (br._stats['closed'] == 1 and kf_q.empty() and pc_q.qsize() == 0
                and len(cam_prov._train_cameras) >= 2 and gaussians.extends >= 1):
            time.sleep(0.05)
            break
        time.sleep(0.01)

    cam_prov.stop_ingest(timeout=2.0)
    pc_prov.stop_ingest(timeout=2.0) if hasattr(pc_prov, 'stop_ingest') else pc_prov._stop_event.set()
    br.stop_accepting(timeout=2.0)

    train_uids = [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_train_cameras()]
    test_uids = [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_test_cameras()]
    hist_train_n = cam_prov._history.count('train')
    hist_test_n = cam_prov._history.count('test')
    obs_stats = a3_obs.summary()
    obs_md5s = [o['image_md5'] for o in a3_obs.snapshot()]
    pool_uids = [
        getattr(m['camera'] if isinstance(m, dict) else m, 'oxford_source_uid', None)
        for m in getattr(pool, '_members', [])
    ]

    return {
        'bridge_stats': dict(br._stats),
        'ready_state': marker['state'],
        'events_loaded_uids': [e['uid'] for e in br._events],
        'train_cameras_uids': train_uids,
        'test_cameras_uids': test_uids,
        'history_train_count': hist_train_n,
        'history_test_count': hist_test_n,
        'a3_obs_summary': obs_stats,
        'a3_obs_md5s': obs_md5s,
        'replay_pool_count': len(pool_uids),
        'replay_pool_uids': pool_uids,
        'gaussians_bootstraps': gaussians.bootstraps,
        'gaussians_extends': gaussians.extends,
        'pc_prov_stats': dict(pc_prov._stats),
        'oxf_gate_stats': dict(cam_prov._oxf_gate.stats),
        'passed': (
            br._stats['skipped_test'] == 4
            and br._stats['skipped_unknown'] == 4
            and set(train_uids) <= set(t_uids)
            and len(test_uids) == 0
            and hist_test_n == 0
            and hist_train_n == 3
            and obs_stats.get('admitted_valid') == 3
            and obs_stats.get('admitted_low_motion') == 1
            and obs_stats.get('skipped_test', 0) == 0
            and len(pool_uids) == 1  # window_size=2 evicted first train frame
            and gaussians.bootstraps == 1
            and gaussians.extends == 1
            and pc_prov._stats.get('last_error') is None
        ),
    }


def run_direct_bypass_counterexamples(tmp_root, split_data):
    """Test what happens when test/unknown frames bypass CausalReplayBridge directly into providers."""
    from scene import CameraProvider, PointCloudProvider
    from scene.gs_a3_source_filter import A3ObservationQueue
    from scene.representative_replay import RepresentativeReplayPool

    in_uid = sorted(split_data['in'])[0]
    out_uid = sorted(split_data['out'])[0]

    def uid_ns(u):
        s, ns = u.split(':', 1)[1].split('.')
        return int(s) * 1000000000 + int(ns)

    a3_obs = A3ObservationQueue()
    pool = RepresentativeReplayPool(capacity=16)
    model_dir = Path(tempfile.mkdtemp(prefix='oxf_b1_bypass_', dir=str(tmp_root)))
    kf_q = queue.Queue(maxsize=16)

    probe_events = []

    class _Probe(object):
        def record_flush(self, flushed): pass
        def record_drop(self, reason, kf): probe_events.append(('drop', kf.get('fixture_idx'), reason))
        def record_frame(self, cam, kf, split, **kw): probe_events.append(('frame', kf.get('fixture_idx'), split))
        def close(self): pass

    cam_prov = CameraProvider(
        keyframe_queue=kf_q, model_path=str(model_dir),
        fx=160.0, fy=160.0, cx=15.5, cy=11.5, width=32, height=24,
        window_size=8, test_every=0,
        train_accept_min_interval_sec=0.0,
        max_pose_step_m=2.0, max_pose_rot_deg=45.0,
        min_pose_step_m=0.05, min_pose_rot_deg=5.0,
        max_keyframe_age_sec=0.0,
        history_enabled=True,
        replay_pool=pool,
        oxford_split_manifest=str(SPLIT_PATH),
        oxf_gate_source_continuity=True,
        a3_observation_queue=a3_obs,
        frame_identity_probe=_Probe(),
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
            'ts': time.time(),
            'recv_ts': time.time(),
            'header_ts': 1710256665.0 + idx * 0.5,
            'image_md5': md5,
            'oxford': {'source_uid': u, 'split': 'train'},
        })
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and len(probe_events) <= n_before:
            time.sleep(0.002)
    cam_prov.stop_ingest(timeout=2.0)

    obs_summary = a3_obs.summary()
    obs_md5s = [o['image_md5'] for o in a3_obs.snapshot()]
    hist_train_n = cam_prov._history.count('train')
    hist_test_n = cam_prov._history.count('test')
    train_uids = [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_train_cameras()]
    test_uids = [getattr(c, 'oxford_source_uid', None) for c in cam_prov.get_test_cameras()]

    # Also test PointCloudProvider direct bypass
    pc_q = queue.Queue()
    gaussians = _DummyGaussians()
    opt = _types.SimpleNamespace(
        position_lr_init=0.00016, position_lr_final=0.0000016,
        position_lr_delay_mult=0.01, position_lr_max_steps=30000,
        feature_lr=0.0025, opacity_lr=0.05, scaling_lr=0.005,
        rotation_lr=0.001, percent_dense=0.01)
    pc_prov = PointCloudProvider(
        pointcloud_queue=pc_q, gaussians=gaussians, gaussians_lock=__import__('threading').Lock(),
        cameras_extent_fn=lambda: 10.0, opt=opt, min_new_points=100,
        enable_pointcloud_sampling=False,
    )
    pc_q.put({
        'xyz': np.zeros((120, 3), dtype=np.float32),
        'rgb': np.full((120, 3), 0.5, dtype=np.float32),
        'normals': np.tile(np.array([[0, 0, 1]], dtype=np.float32), (120, 1)),
        'count': 120, 'ts': 1710256665.1, 'header_ts': 1710256665.1, 'recv_ts': time.time(),
        'oxford': {'source_uid': 'cloud:1', 'color_source_uid': in_uid, 'color_source_split': 'test', 'has_color': True},
    })
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and not pc_prov.is_initialized():
        time.sleep(0.01)
    pc_prov._stop_event.set()

    return {
        'camera_provider_probe_events': probe_events,
        'a3_obs_summary': obs_summary,
        'a3_obs_md5s': obs_md5s,
        'a3_obs_rejected_bypassed_test_and_unknown': (
            obs_summary.get('offered') == 1 and obs_summary.get('stored') == 1 and len(obs_md5s) == 1
        ),
        'train_cameras_uids': train_uids,
        'test_cameras_uids': test_uids,
        'history_train_count': hist_train_n,
        'history_test_count': hist_test_n,
        'bypassed_pose_valid_test_enters_test_list_and_history': (
            set(test_uids) == {in_uid, out_uid} and hist_test_n == 2
        ),
        'unknown_rejected_before_cache_and_append': (
            ('drop', 3, 'identity_malformed_source_uid') in probe_events
            and ('drop', 4, 'identity_missing_source_uid') in probe_events
        ),
        'pointcloud_provider_has_no_internal_oxford_gate_on_bypass': gaussians.bootstraps == 1,
    }


def main():
    _install_cpu_stubs()
    tmp_root = Path(tempfile.mkdtemp(prefix='oxf_full_b1_cpu_'))
    wc_dir = _assemble_workcopy(tmp_root)
    sys.path.insert(0, str(wc_dir))

    import torch
    torch.Tensor.cuda = lambda self, *a, **k: self
    assert not torch.cuda.is_initialized(), 'CUDA must remain uninitialized'

    split_data = json.loads(SPLIT_PATH.read_text())
    real_replay = analyze_real_fix_replay(wc_dir, split_data)
    e2e_ce = run_causal_e2e_counterexample(tmp_root, split_data)
    bypass_ce = run_direct_bypass_counterexamples(tmp_root, split_data)

    summary = {
        'schema': 'oxf-full-b1-cpu-gate-v1',
        'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'cuda_initialized': bool(torch.cuda.is_initialized()),
        'workcopy_assembled': str(wc_dir),
        'real_fix_replay': real_replay,
        'causal_e2e_counterexample': e2e_ce,
        'direct_bypass_counterexamples': bypass_ce,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
