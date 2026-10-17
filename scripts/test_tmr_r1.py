#!/usr/bin/env python3
"""R1 actual Provider admission/eviction/cleanup stress and CUDA camera smoke.

CPU stress redirects only Tensor.cuda; real Camera, provider, archive and
lifecycle implementations execute. No fake replacement container is tested.
Each mode runs in a fresh process. --gpu uses the actual CUDA allocations.
"""
import argparse
from contextlib import nullcontext
import csv
import gc
import hashlib
import importlib.util
import contextlib
import io
import json
import os
from pathlib import Path
import queue
import random
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import weakref
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts/audit_geom_gate/rostub')]
os.environ.setdefault('MPLCONFIGDIR', '/tmp/tmr-r1-mpl')
import numpy as np
import torch
import scene
import train_slam as ts
from utils.camera_history import CameraHistory
from utils.frame_lifecycle import FrameLifecycle
from utils.image_identity import camera_image_md5


def rss():
    with open('/proc/self/statm') as stream:
        return int(stream.read().split()[1]) * os.sysconf('SC_PAGE_SIZE')


def frame(uid, height=24, width=32):
    # Distinct physical images; include >256 UID values to avoid accidental MD5
    # collapse. This fixed input does not consume the production Python RNG.
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image.reshape(-1)[:8] = np.frombuffer(int(uid).to_bytes(8, 'little'), dtype=np.uint8)
    return {'image': image, 'pose': np.eye(4, dtype=np.float32),
            'ts': float(uid), 'header_ts': float(uid), 'odom_header_ts': float(uid)}


def make_provider(directory, lifecycle=None, history=False, fixed=(), test_every=0):
    return scene.CameraProvider(
        queue.Queue(), str(directory), 32., 32., 16., 12., 32, 24,
        window_size=32, test_every=test_every, frame_lifecycle=lifecycle,
        max_keyframe_age_sec=0, history_enabled=history, fixed_review_uids=fixed,
        min_pose_step_m=0, min_pose_rot_deg=0)


def add(provider, cam, iteration, holdout=False):
    with provider._cameras_lock:
        provider._append_accepted_camera(cam, holdout, iteration)


def cpu_redirect():
    return mock.patch.object(torch.Tensor, 'cuda', lambda value, *a, **k: value)


def stress(mode, steps, out, gpu=False):
    out.mkdir(parents=True, exist_ok=True)
    # Use TemporaryDirectory so stress data does not become unbounded artifacts.
    with tempfile.TemporaryDirectory(prefix='tmr-r1-') as directory:
        lifecycle = FrameLifecycle(directory + '/lifecycle.csv', mode) if mode in ('fixed', 'history') else None
        provider = make_provider(directory, lifecycle, history=mode == 'history',
                                 fixed=range(60) if mode == 'fixed' else (),
                                 test_every=8 if mode == 'default_holdout' else 0)
        allocator = ts.BudgetAllocator(SimpleNamespace(new_frame_priority_n=0, history_replay_every=0))
        assert allocator._selections is None
        live = weakref.WeakSet()
        stack, selected, stale = [], None, None
        rows, checkpoints = [], {1000, steps}
        checkpoints.update(range(2000, steps + 1, 1000))
        randomizer = random.Random(112)
        pre_rng = random.getstate()
        post_exit_verified = False
        max_live = 0
        start = time.monotonic()
        for i in range(steps):
            cam = scene._keyframe_to_camera(frame(i), i, 32., 32., 16., 12., 32, 24)
            live.add(cam)
            holdout = mode == 'default_holdout' and (i + 1) % 8 == 0
            add(provider, cam, i, holdout)
            if i == 0:
                stale = cam
            if not stack:
                stack = provider.get_train_cameras()
            selected = stack.pop(randomizer.randint(0, len(stack) - 1))
            allocator.note_selected(selected)
            if lifecycle:
                lifecycle.note_selected(selected, i)
                lifecycle.note_updated(selected, i)
            if i == 100:
                if lifecycle:
                    before_updates = lifecycle._record(stale)['n_updates']
                    lifecycle.note_selected(stale, i)
                    lifecycle.note_updated(stale, i)
                    record = lifecycle._records[stale]
                    assert record['exit_iter'] >= 0 and record['n_updates_at_exit'] >= 1
                    assert record['n_updates'] == before_updates + 1
                    post_exit_verified = True
                stale = None
            if provider._history is not None:
                # Force genuine on-demand historical reconstruction and cache churn.
                uid = i if mode == 'history' else i % 60
                if provider._history.contains(uid):
                    loaded = provider._history.camera(uid)
                    assert loaded.image_md5 == camera_image_md5(loaded)
                    if mode == 'history' and lifecycle and i > 32 and i % 50 == 0:
                        # Another object for an old UID followed by the original
                        # old-stack object must not overwrite either increment.
                        old = provider._history.camera(0)
                        lifecycle.note_selected(old, i)
                        lifecycle.note_updated(old, i)
                        del old
                    del loaded
            del cam
            max_live = max(max_live, len(live))
            if i + 1 in checkpoints:
                gc.collect()
                allowed = set(provider.get_train_cameras() + provider.get_test_cameras() + stack)
                if selected is not None:
                    allowed.add(selected)
                if stale is not None:
                    allowed.add(stale)
                assert set(live).issubset(allowed), 'Camera survives outside owners'
                if lifecycle:
                    assert set(lifecycle._records).issubset(allowed), 'counter survives outside owners'
                else:
                    assert provider._history is None
                stats = provider._history.stats() if provider._history else {
                    'cache_frames': 0, 'cache_bytes': 0, 'peak_inflight': 0,
                    'cache_cuda_tensors': 0}
                assert stats['cache_frames'] <= 64 and stats['cache_bytes'] <= 256 * 1024**2
                assert stats['peak_inflight'] <= 1
                rows.append({'accepts': i + 1, 'rss_bytes': rss(),
                             'live_original_cameras': len(live),
                             'window': len(provider.get_train_cameras()), 'stack': len(stack),
                             'holdout': len(provider.get_test_cameras()),
                             'active_lifecycle': len(lifecycle._records) if lifecycle else 0,
                             'budget_counter': 0, **stats})
                del allowed
        assert random.getstate() == pre_rng, 'resource path consumed production RNG'
        rss_growth = rows[-1]['rss_bytes'] - rows[0]['rss_bytes']
        # Legacy default holdouts are deliberately measured, not waved through.
        bounded = rss_growth <= 32 * 1024**2
        if mode != 'default_holdout':
            assert bounded, 'fixed-map auxiliary RSS growth exceeded 32 MiB'
        if lifecycle:
            assert post_exit_verified
            lifecycle.flush()
            with open(lifecycle.event_path, newline='') as stream:
                exit_seen = optimized_after_exit = False
                for record in csv.DictReader(stream):
                    if int(record['frame_uid']) == 0:
                        exit_seen |= record['event'] == 'exit'
                        optimized_after_exit |= (record['event'] == 'optimized'
                                                 and int(record['n_updates_after_exit'] or 0) > 0)
            assert exit_seen and optimized_after_exit
            # Keep raw event witness (UID 0 only), not all 80k stress rows.
            with open(lifecycle.event_path, newline='') as source, (out / (mode + '_uid0_events.csv')).open('w', newline='') as target:
                reader = csv.DictReader(source)
                writer = csv.DictWriter(target, fieldnames=reader.fieldnames)
                writer.writeheader()
                for record in reader:
                    if int(record['frame_uid']) == 0:
                        writer.writerow(record)
        # Explicitly release every stack/in-flight variable, then actual shutdown.
        selected, stale = None, None
        stack.clear()
        provider.shutdown()
        gc.collect()
        assert len(live) == 0
        if lifecycle:
            assert len(lifecycle._records) == 0
            lifecycle.close()
        result = {'mode': mode, 'steps': steps, 'warmup': 1000, 'image_hwc': [24, 32, 3],
                  'admission_interface': 'CameraProvider._append_accepted_camera (same production call)',
                  'device': 'cuda' if gpu else 'cpu (Tensor.cuda redirect only)',
                  'elapsed_sec': time.monotonic() - start,
                  'rss_growth_bytes': rss_growth, 'rss_32mib_pass': bounded,
                  'max_live_original_cameras': max_live, 'post_shutdown_live': len(live),
                  'post_exit_updates_preserved': post_exit_verified if lifecycle else 'not_applicable',
                  'rng_unchanged': random.getstate() == pre_rng,
                  'complete_default_path_bounded': False if mode == 'default_holdout' else 'not_claimed',
                  'legacy_holdout_retained': steps // 8 if mode == 'default_holdout' else 0,
                  'curve': rows}
        (out / (mode + '.json')).write_text(json.dumps(result, indent=2) + '\n')
        with (out / (mode + '_curve.csv')).open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return result


def focused(out):
    checks = {}
    with tempfile.TemporaryDirectory(prefix='tmr-r1-focus-') as directory:
        life = FrameLifecycle(directory + '/life.csv')
        provider = make_provider(directory + '/provider', life, history=True)
        originals = []
        for i in range(100):
            cam = scene._keyframe_to_camera(frame(i), i, 32., 32., 16., 12., 32, 24)
            cam.lidar_depth = torch.ones(24, 32)
            add(provider, cam, i)
            originals.append(cam)
        # Exact baseline domain/order and RNG, after cache eviction as well.
        baseline, current = random.Random(77), random.Random(77)
        outside = originals[:-32]
        expected = [outside[baseline.randint(0, len(outside) - 1)].frame_uid for _ in range(100)]
        actual = []
        for _ in range(100):
            loaded = provider.sample_history_train_camera(current.randint)
            actual.append(loaded.frame_uid)
            del loaded
        assert expected == actual and baseline.getstate() == current.getstate()
        checks['uniform_full_history_order_rng'] = True
        # Double-limit cache: default frame cap then independent byte pressure.
        archive = provider._history
        for uid in range(100):
            cam = archive.camera(uid)
            del cam
        assert archive.stats()['cache_frames'] == 64
        assert all(isinstance(value, np.ndarray) for payload, _ in archive._cache.values()
                   for value in payload.values())
        checks['64_frame_cap_cpu_only_no_depth'] = archive.stats()
        uid, (_, one_size) = next(iter(archive._cache.items()))
        archive.max_bytes = one_size * 2 + 1
        for uid in range(5):
            cam = archive.camera(uid)
            del cam
        assert archive.cache_bytes <= archive.max_bytes and len(archive._cache) <= 2
        checks['independent_byte_cap'] = archive.stats()
        # Reconstruction mutation cannot affect later loads or archive identity.
        cam = archive.camera(0)
        cam.original_image.fill_(.5)
        del cam
        loaded = archive.camera(0)
        assert camera_image_md5(loaded) == originals[0].image_md5
        # Alternating historical object and still-owned original for same UID.
        life.note_selected(originals[0], 100)
        life.note_updated(originals[0], 100)
        life.note_updated(loaded, 101)
        life.note_updated(originals[0], 102)
        assert life._records[originals[0]]['n_updates'] == 3
        checks['same_occurrence_multiple_objects_no_lost_increment'] = True
        del loaded
        # Different occurrences with identical images stay distinct.
        repeated = scene._keyframe_to_camera(frame(0), 1000, 32., 32., 16., 12., 32, 24)
        life.note_entry(repeated, 100)
        assert life.key_of(repeated) != life.key_of(originals[0])
        life.note_updated(repeated, 100)
        assert life._records[repeated]['n_updates'] == 1
        checks['same_md5_distinct_uid'] = True
        # Priority counts follow external object ownership and disappear on GC.
        priority = ts.BudgetAllocator(SimpleNamespace(new_frame_priority_n=5, history_replay_every=0))
        priority.note_selected(repeated)
        assert len(priority._selections) == 1
        ref = weakref.ref(repeated)
        del repeated
        gc.collect()
        assert ref() is None and len(priority._selections) == 0
        # Priority/history coexistence still shares UID selections just as the
        # baseline UID dictionary did, without retaining the UID after owners die.
        a = scene._keyframe_to_camera(frame(2), 2000, 32., 32., 16., 12., 32, 24)
        b = scene._keyframe_to_camera(frame(2), 2000, 32., 32., 16., 12., 32, 24)
        for _ in range(4):
            priority.note_selected(a)
        priority.note_selected(b)
        assert priority.forced_index([a]) is None
        del a, b
        gc.collect()
        assert len(priority._selections) == 0
        checks['priority_counter_weak_release_same_uid_shared'] = True
        # Concurrent requests serialize; no request queue accumulates Camera data.
        errors = []
        def load():
            try:
                cam = archive.camera(0)
                assert cam.frame_uid == 0
            except BaseException as exc:
                errors.append(repr(exc))
        workers = [threading.Thread(target=load) for _ in range(4)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        assert not errors and archive.peak_inflight == 1
        checks['concurrent_request_inflight_1'] = True
        # An indexed frame missing on disk must raise rather than drop support.
        archive._cache.clear()
        archive.cache_bytes = 0
        (archive.directory / '000000000000.npz').unlink()
        try:
            archive.camera(0)
        except FileNotFoundError:
            checks['missing_payload_fails_explicitly'] = True
        else:
            raise AssertionError('missing payload was silently ignored')
        originals.clear()
        provider.shutdown()
        life.close()
    # Production 320x240 RGB payloads independently exercise the byte limit.
    with tempfile.TemporaryDirectory(prefix='tmr-r1-size-') as directory:
        archive = CameraHistory(directory, max_bytes=1024 * 1024)
        for i in range(10):
            kf = frame(i, 240, 320)
            cam = scene._keyframe_to_camera(kf, i, 320., 320., 160., 120., 320, 240)
            archive.add(cam)
            del cam
            loaded = archive.camera(i)
            assert loaded.image_width == 320 and loaded.image_height == 240
            del loaded
        assert archive.stats()['cache_frames'] == 4
        assert archive.stats()['cache_bytes'] <= 1024 * 1024
        checks['320x240_rgb_byte_limit'] = archive.stats()
        # Corrupt payload must fail, and the request slot must be released.
        archive._cache.clear()
        archive.cache_bytes = 0
        (archive.directory / '000000000000.npz').write_bytes(b'broken')
        try:
            archive.camera(0)
        except ValueError:
            checks['corrupt_payload_fails_slot_released'] = archive.inflight == 0
        else:
            raise AssertionError('corrupt payload silently ignored')
        archive.close()
    # Failed payload writes must not publish an index or poison later writes.
    with tempfile.TemporaryDirectory(prefix='tmr-r1-write-') as directory:
        archive = CameraHistory(directory, include_depth=True)
        cam = scene._keyframe_to_camera(frame(1), 1, 32., 32., 16., 12., 32, 24)
        cam.lidar_depth = torch.ones(24, 32)
        with mock.patch('utils.camera_history.os.replace', side_effect=OSError('injected disk failure')):
            try:
                archive.add(cam)
            except OSError:
                assert archive.count() == 0
            else:
                raise AssertionError('write failure silently ignored')
        archive.add(cam)
        loaded = archive.camera(1)
        assert torch.equal(loaded.lidar_depth, cam.lidar_depth)
        assert not any(path.name.endswith('.tmp') for path in Path(directory).iterdir())
        checks['write_failure_no_published_index_replay_depth_roundtrip'] = True
        del loaded, cam
        archive.close()
    # Compare real eager replay source against the start-of-task module. R1
    # removes only its extra historical references; sampling/support is identical.
    from replay_bridge import ReplayCameraProvider
    baseline_path = ROOT / 'output/s6/tmr_r1_delivery/baseline/replay_bridge.py'
    spec = importlib.util.spec_from_file_location('tmr_r1_replay_baseline', baseline_path)
    baseline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(baseline)
    with tempfile.TemporaryDirectory(prefix='tmr-r1-replay-') as directory:
        root = Path(directory)
        with (root / 'manifest.jsonl').open('w') as manifest:
            for uid in range(48):
                name = '%06d.npz' % uid
                np.savez(root / name, **frame(uid), fx=32., fy=32.)
                manifest.write(json.dumps({'type': 'keyframe', 'idx': uid, 'path': name}) + '\n')
        def ids(cameras):
            return [cam.frame_uid for cam in cameras]
        with contextlib.redirect_stdout(io.StringIO()):
            old = baseline.ReplayCameraProvider(directory, window_size=8, test_every=8,
                                                 ingest_every_n_iters=1)
            new = ReplayCameraProvider(directory, window_size=8, test_every=8,
                                       ingest_every_n_iters=1)
            for iteration in range(1, 50):
                assert old.advance(iteration) == new.advance(iteration)
                assert ids(old.get_train_cameras()) == ids(new.get_train_cameras())
                assert ids(old.get_test_cameras()) == ids(new.get_test_cameras())
        assert len(old._all_cameras) == len(new._all_cameras) == 48
        assert new._history is None and not hasattr(new, '_train_history')
        assert len(old._train_history) == 42
        assert not (root / 'camera_history').exists()
        checks['replay_baseline_order_support_48_eager_source_unchanged'] = True
        new.shutdown()
        old.shutdown()
    # Fixed-set production report must release each constructed Camera rather
    # than keep them through its frame_rows aggregation buffer.
    with tempfile.TemporaryDirectory(prefix='tmr-r1-report-') as directory:
        provider = make_provider(directory, fixed=range(12))
        for uid in range(12):
            cam = scene._keyframe_to_camera(frame(uid), uid, 32., 32., 16., 12., 32, 24)
            add(provider, cam, uid)
            del cam
        # Evict originals so only archive reconstruction serves the fixed set.
        with provider._cameras_lock:
            provider._train_cameras.clear()
        observed = weakref.WeakSet()
        live_during = []
        def render(cam, *args):
            observed.add(cam)
            live_during.append(len(observed))
            return {'render': cam.original_image + .01}
        tensor_to = torch.Tensor.to
        def cpu_to(tensor, *args, **kwargs):
            if args and str(args[0]).startswith('cuda'):
                args = ('cpu',) + args[1:]
            if str(kwargs.get('device', '')).startswith('cuda'):
                kwargs['device'] = 'cpu'
            return tensor_to(tensor, *args, **kwargs)
        with mock.patch.object(torch.Tensor, 'to', cpu_to), mock.patch.object(torch.cuda, 'empty_cache'), contextlib.redirect_stdout(io.StringIO()):
            ts.training_report(None, 1, torch.tensor(0.), torch.tensor(0.), ts.l1_loss,
                               0., [1], SimpleNamespace(get_xyz=torch.zeros(4, 3)),
                               provider, render, (), threading.Lock(),
                               fixed_review_uids=list(range(12)), eval_skip_lpips=True,
                               eval_frames_path=directory + '/frames.csv')
        gc.collect()
        assert len(observed) == 0 and max(live_during) <= 1
        with open(directory + '/frames.csv', newline='') as stream:
            records = list(csv.DictReader(stream))
        assert len(records) == 12 and all(row['split'] == 'fixed_set' for row in records)
        checks['production_report_lazy_fixed_set_peak_1_camera'] = True
        provider.shutdown()
    # Explicit old cached stack: snapshot before eviction, optimize only after
    # provider exit, then clear the final stack reference and verify release.
    with tempfile.TemporaryDirectory(prefix='tmr-r1-old-stack-') as directory:
        life = FrameLifecycle(directory + '/life.csv')
        provider = make_provider(directory + '/provider', life)
        for uid in range(32):
            cam = scene._keyframe_to_camera(frame(uid), uid, 32., 32., 16., 12., 32, 24)
            add(provider, cam, uid)
        old_stack = provider.get_train_cameras()
        old_ref = weakref.ref(old_stack[0])
        for uid in range(32, 64):
            cam = scene._keyframe_to_camera(frame(uid), uid, 32., 32., 16., 12., 32, 24)
            add(provider, cam, uid)
        chosen = old_stack.pop(0)
        life.note_selected(chosen, 64)
        life.note_updated(chosen, 64)
        rec = life._record(chosen)
        assert rec['n_updates_at_exit'] == 0 and rec['n_updates'] == 1
        assert rec['first_sel_iter'] > rec['exit_iter']
        del chosen
        gc.collect()
        assert old_ref() is None
        old_stack.clear()
        del cam
        provider.shutdown()
        gc.collect()
        assert len(life._records) == 0
        life.close()
        checks['provider_exit_then_old_stack_update_then_weak_release'] = True
    # A writer still in progress at shutdown is an explicit incomplete archive,
    # and ingest exceptions surface through the real public Provider interfaces.
    with tempfile.TemporaryDirectory(prefix='tmr-r1-stop-') as directory:
        provider = make_provider(directory, history=True)
        entered, release = threading.Event(), threading.Event()
        original_add = provider._history.add
        def slow_add(cam, split):
            entered.set()
            if not release.wait(5):
                raise TimeoutError('test failed to release writer')
            return original_add(cam, split)
        with mock.patch.object(provider._history, 'add', slow_add):
            provider._kf_queue.put(frame(0))
            assert entered.wait(3)
            try:
                provider.shutdown()
            except RuntimeError as exc:
                assert 'did not stop' in str(exc)
            else:
                raise AssertionError('unfinished writer shutdown silently passed')
            release.set()
            provider._ingest_thread.join(3)
        provider.shutdown()
        checks['unfinished_writer_shutdown_explicit_failure'] = True
    with tempfile.TemporaryDirectory(prefix='tmr-r1-ingest-error-') as directory:
        provider = make_provider(directory, history=True)
        with mock.patch.object(provider._history, 'add', side_effect=OSError('injected full disk')):
            provider._kf_queue.put(frame(0))
            provider._ingest_thread.join(3)
        try:
            provider.get_train_cameras()
        except RuntimeError as exc:
            assert isinstance(exc.__cause__, OSError)
        else:
            raise AssertionError('ingest write failure silently passed')
        try:
            provider.shutdown()
        except RuntimeError:
            checks['ingest_write_failure_surfaces_public_interface'] = True
        else:
            raise AssertionError('failed ingest shutdown silently passed')
    # Drive real ingest thread, including the actual queue and accepted path.
    with tempfile.TemporaryDirectory(prefix='tmr-r1-ingest-') as directory:
        provider = make_provider(directory)
        for i in range(12):
            provider._kf_queue.put(frame(i))
            deadline = time.monotonic() + 3
            while provider._cam_id_counter < i + 1:
                provider._check_ingest_error()
                if time.monotonic() > deadline:
                    raise AssertionError('real ingest timeout')
                time.sleep(.001)
        assert provider._history is None
        assert not list(Path(directory).iterdir()), 'default path created historical files'
        provider.shutdown()
        checks['real_ingest_queue_default_no_history_io'] = True
    return checks


def gpu_smoke(out):
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA unavailable; required smoke remains missing')
    # The first Camera invokes cuSOLVER for matrix inverse and creates lazy
    # library workspace. Warm exactly that path before measuring live tensors.
    with tempfile.TemporaryDirectory(prefix='tmr-r1-cuda-warm-') as warm_dir:
        warm_provider = make_provider(warm_dir)
        for uid in range(4):
            warm_cam = scene._keyframe_to_camera(frame(uid, 240, 320), uid,
                                                320., 320., 160., 120., 320, 240)
            del warm_cam
        warm_provider.shutdown()
        del warm_provider
    torch.cuda.synchronize()
    gc.collect()
    before = {'allocated': torch.cuda.memory_allocated(), 'reserved': torch.cuda.memory_reserved()}
    with tempfile.TemporaryDirectory(prefix='tmr-r1-gpu-') as directory:
        provider = make_provider(directory, history=True)
        weak = weakref.WeakSet()
        for i in range(128):
            cam = scene._keyframe_to_camera(frame(i, 240, 320), i, 320., 320., 160., 120., 320, 240)
            cam.lidar_depth = torch.ones(240, 320, device='cuda')
            weak.add(cam)
            add(provider, cam, i)
            del cam
        gc.collect()
        torch.cuda.synchronize()
        assert len(weak) == 32
        during = {'allocated': torch.cuda.memory_allocated(), 'reserved': torch.cuda.memory_reserved()}
        for i in range(128):
            cam = provider._history.camera(i)
            assert cam.world_view_transform.is_cuda
            assert cam.lidar_depth is None
            del cam
        assert all(not torch.is_tensor(value) for payload, _ in provider._history._cache.values()
                   for value in payload.values())
        stats = provider._history.stats()
        provider.shutdown()
        gc.collect()
        torch.cuda.synchronize()
        after = {'allocated': torch.cuda.memory_allocated(), 'reserved': torch.cuda.memory_reserved()}
        assert len(weak) == 0
        assert after['allocated'] == before['allocated'], (before, after)
    result = {'device': torch.cuda.get_device_name(), 'before_bytes': before,
              'during_bytes': during, 'after_bytes': after, 'history_stats': stats,
              'post_shutdown_live': len(weak), 'allocated_returns_to_baseline': True,
              'scope': 'real Camera GPU transforms/depth and archive lifecycle; no training'}
    (out / 'gpu_smoke.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['off', 'fixed', 'history', 'default_holdout'])
    parser.add_argument('--steps', type=int, default=20000)
    parser.add_argument('--out', type=Path, default=ROOT / 'output/s6/tmr_r1_delivery/tests')
    parser.add_argument('--gpu', action='store_true')
    parser.add_argument('--gpu-only', action='store_true')
    parser.add_argument('--focused-only', action='store_true')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.gpu_only:
        print(json.dumps(gpu_smoke(args.out)), flush=True)
        return
    if args.focused_only:
        with cpu_redirect():
            checks = focused(args.out)
        (args.out / 'focused_checks.json').write_text(json.dumps(checks, indent=2) + '\n')
        print(json.dumps(checks), flush=True)
        return
    if args.mode:
        with cpu_redirect():
            result = stress(args.mode, args.steps, args.out)
        print(json.dumps({k: v for k, v in result.items() if k != 'curve'}), flush=True)
        return
    summary = {'checks': {}, 'modes': {}, 'gpu': 'not_requested'}
    with cpu_redirect():
        summary['checks'] = focused(args.out)
    for mode in ('off', 'fixed', 'history', 'default_holdout'):
        command = [sys.executable, '-B', __file__, '--mode', mode,
                   '--steps', str(args.steps), '--out', str(args.out)]
        completed = subprocess.run(command, text=True, capture_output=True)
        (args.out / (mode + '.log')).write_text(completed.stdout + completed.stderr)
        summary['modes'][mode] = {'command': command, 'exit_code': completed.returncode}
        if completed.returncode:
            (args.out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
            raise RuntimeError(mode + ' stress failed: ' + completed.stderr[-3000:])
        summary['modes'][mode]['result'] = json.loads((args.out / (mode + '.json')).read_text())
        print('finished', mode, flush=True)
    if args.gpu:
        summary['gpu'] = gpu_smoke(args.out)
    summary['r1_overall'] = 'partial: legacy default holdout and replay eager retention remain'
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print('R1 stress complete; full production-default boundedness is not claimed', flush=True)


if __name__ == '__main__':
    main()
