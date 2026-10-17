#!/usr/bin/env python3
"""R3a only: CPU lock/ownership checks and optional one-existing-map CUDA probe."""
import argparse
import csv
import gc
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts/audit_geom_gate/rostub'), str(ROOT)]
os.environ.setdefault('MPLCONFIGDIR', '/tmp/tmr-r3a-mpl')
import numpy as np
import psutil
import torch
from utils.render_snapshot import (FIELDS, RenderSnapshotSlot, load_state,
                                   render_inputs, save_state, state_digest)
from utils.rgb_metrics import metric_record


def info():
    return dict(map_epoch=0, iteration=5000, cloud_ingest_seq=None,
                cloud_source_time_max=None, rgb_update_seq=None, bag_progress_sec=None,
                boundary_status='offline checkpoint: production epoch/watermarks unavailable')


def fixture():
    model = SimpleNamespace(active_sh_degree=1, max_sh_degree=1)
    for name, shape in zip(FIELDS, [(4, 3), (4, 1, 3), (4, 3, 3), (4, 1), (4, 2), (4, 4)]):
        setattr(model, name, torch.nn.Parameter(torch.ones(shape)))
    return model, SimpleNamespace(compute_cov3D_python=False, depth_ratio=0.)


class OwnershipTests(unittest.TestCase):
    def test_detach_config_and_original_mutation(self):
        model, pipe = fixture()
        background = torch.zeros(3)
        metadata = info()
        with RenderSnapshotSlot().capture(model, threading.Lock(), pipe, background,
                                          lambda: metadata) as (state, observations):
            digest = state_digest(state)
            with torch.no_grad():
                for name in FIELDS:
                    source, frozen = getattr(model, name), state['tensors'][name]
                    self.assertNotEqual(source.data_ptr(), frozen.data_ptr())
                    self.assertIsNone(frozen.grad_fn)
                    self.assertFalse(frozen.requires_grad)
                    source.add_(5.)
                background.add_(1.)
            pipe.depth_ratio = 1.
            metadata['map_epoch'] = 999
            self.assertEqual(state_digest(state), digest)
            self.assertEqual(observations['cpu_tensor_bytes'], 364)

    def test_one_inflight_and_exception_release(self):
        model, pipe = fixture()
        slot = RenderSnapshotSlot()
        args = (model, threading.Lock(), pipe, torch.zeros(3), info)
        with slot.capture(*args):
            with self.assertRaisesRegex(RuntimeError, 'already in flight'):
                with slot.capture(*args):
                    pass
        with self.assertRaisesRegex(ValueError, 'deliberate'):
            with slot.capture(*args):
                raise ValueError('deliberate')
        with slot.capture(*args):
            pass
        with self.assertRaisesRegex(ValueError, 'missing state'):
            with slot.capture(*args[:-1], lambda: {}):
                pass
        with slot.capture(*args):
            pass

    def test_shared_lock_writer_consistency(self):
        model, pipe = fixture()
        shared = threading.Lock()
        held, release = threading.Event(), threading.Event()
        metadata = info()

        def writer():
            with shared, torch.no_grad():
                held.set()
                release.wait(timeout=5)
                for name in FIELDS:
                    setattr(model, name, torch.cat([getattr(model, name).detach()] * 2))
                metadata['map_epoch'] = 1

        thread = threading.Thread(target=writer)
        thread.start()
        self.assertTrue(held.wait(timeout=5))
        timer = threading.Timer(.05, release.set)
        timer.start()
        with RenderSnapshotSlot().capture(model, shared, pipe, torch.zeros(3),
                                          lambda: metadata) as (state, observations):
            self.assertEqual(state['n_gaussians'], 8)
            self.assertEqual(state['metadata']['map_epoch'], 1)
            self.assertGreater(observations['lock_wait_ms'], 10.)
            before = state_digest(state)
            with shared, torch.no_grad():
                model._xyz.zero_()
                metadata['map_epoch'] = 2
            self.assertEqual(state_digest(state), before)
        thread.join(timeout=5)
        timer.join(timeout=5)
        self.assertFalse(thread.is_alive())

    def test_roundtrip_and_corruption_rejection(self):
        model, pipe = fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'snapshot.pt'
            with RenderSnapshotSlot().capture(model, threading.Lock(), pipe, torch.zeros(3), info) as (state, _):
                save_state(state, path)
                self.assertEqual(state_digest(load_state(path)), state_digest(state))
            payload = torch.load(path, weights_only=False)
            payload['state']['tensors']['_xyz'][0, 0] += 1
            torch.save(payload, path)
            with self.assertRaisesRegex(ValueError, 'digest mismatch'):
                load_state(path)


def sha(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


class ResourceMonitor:
    """RSS poll and whole-card nvidia-smi samples, distinct from allocator peaks."""
    def __init__(self, out):
        self.out = out
        self.stop = threading.Event()
        self.rss = []
        self.stages = []

    def __enter__(self):
        self.stream = open(self.out / 'whole_card_50ms.csv', 'w')
        self.process = subprocess.Popen(['nvidia-smi', '--query-gpu=timestamp,memory.used,memory.total',
                                         '--format=csv,noheader,nounits', '--loop-ms=50'],
                                        stdout=self.stream, stderr=subprocess.STDOUT)
        def poll():
            process = psutil.Process()
            while not self.stop.is_set():
                self.rss.append((time.monotonic_ns(), process.memory_info().rss))
                self.stop.wait(.005)
        self.thread = threading.Thread(target=poll, daemon=True)
        self.thread.start()
        return self

    def mark(self, stage):
        self.stages.append(dict(stage=stage, monotonic_ns=time.monotonic_ns(),
                                rss_bytes=psutil.Process().memory_info().rss,
                                cuda_allocated_bytes=torch.cuda.memory_allocated(),
                                cuda_reserved_bytes=torch.cuda.memory_reserved()))

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
        self.process.terminate()
        self.process.wait(timeout=5)
        self.stream.close()
        with open(self.out / 'rss_5ms.csv', 'w') as stream:
            writer = csv.writer(stream)
            writer.writerow(['monotonic_ns', 'rss_bytes'])
            writer.writerows(self.rss)
        # Also persist allocator/card evidence if an OOM or render failure
        # unwinds the probe before the success-only return below.
        (self.out / 'resource_summary.json').write_text(json.dumps(self.summary(), indent=2) + '\n')

    def summary(self):
        samples = []
        for line in (self.out / 'whole_card_50ms.csv').read_text().splitlines():
            parts = line.split(',')
            if len(parts) == 3:
                try:
                    samples.append(dict(timestamp=parts[0].strip(), used_mib=int(parts[1]), total_mib=int(parts[2])))
                except ValueError:
                    pass
        return dict(rss_observed_peak_bytes=max([r[1] for r in self.rss] + [0]),
                    rss_poll_interval_ms=5, stages=self.stages,
                    cuda_allocated_peak_bytes=torch.cuda.max_memory_allocated(),
                    cuda_reserved_peak_bytes=torch.cuda.max_memory_reserved(),
                    whole_card_observed_peak_mib=max([s['used_mib'] for s in samples] + [0]),
                    whole_card_total_mib=samples[0]['total_mib'] if samples else None,
                    whole_card_samples=len(samples), whole_card_requested_interval_ms=50,
                    whole_card_peak_is_sampled_lower_bound=True,
                    whole_card_sampling_status='observed' if samples else 'missing')


def gpu_probe(args, out, result):
    from scene.gaussian_model import GaussianModel
    from replay_bridge import _keyframe_to_camera
    from gaussian_renderer import render, _SCREENSPACE_MODE
    assert torch.cuda.is_available(), 'CUDA unavailable; stop rather than claim pass'
    torch.cuda.init()
    torch.cuda.reset_peak_memory_stats()
    timings = {}

    def timed(name, function, cuda=False):
        start = time.monotonic_ns()
        value = function()
        if cuda:
            torch.cuda.synchronize()
        timings[name] = (time.monotonic_ns() - start) / 1e6
        return value

    checkpoint, cfgpath, replay = Path(args.checkpoint), Path(args.config), Path(args.replay)
    cfg = json.loads(cfgpath.read_text())
    entries = [json.loads(line) for line in (replay / 'manifest.jsonl').read_text().splitlines()]
    keyframes = sorted([e for e in entries if e['type'] == 'keyframe'], key=lambda e: e['idx'])
    assert len({e['idx'] for e in keyframes}) == len(keyframes), 'ambiguous replay manifest'
    # Freeze deterministic first/middle/last, independent of image quality.
    selected = [keyframes[i] for i in (0, len(keyframes) // 2, len(keyframes) - 1)]
    result['inputs'] = dict(checkpoint=str(checkpoint), checkpoint_bytes=checkpoint.stat().st_size,
                            checkpoint_sha256=sha(checkpoint), config=str(cfgpath), config_sha256=sha(cfgpath),
                            replay=str(replay), manifest_sha256=sha(replay / 'manifest.jsonl'),
                            available_keyframes=len(keyframes), selection='first/middle/last manifest keyframe',
                            cameras=[], renderer_sha256=sha(ROOT / 'gaussian_renderer/__init__.py'),
                            screenspace_mode=_SCREENSPACE_MODE)
    (out / 'input_manifest.json').write_text(json.dumps(result['inputs'], indent=2) + '\n')
    with ResourceMonitor(out) as monitor:
        monitor.mark('before_checkpoint_load')
        payload = timed('checkpoint_cpu_load_ms', lambda: torch.load(checkpoint, map_location='cpu', weights_only=False))
        captured, iteration = payload
        assert len(captured) in (12, 13), 'unsupported checkpoint field count'
        model = GaussianModel(int(cfg['sh_degree']))
        model.active_sh_degree = int(captured[0])
        # Legacy 12-field input is ONLY read for RGB rendering. Training ON
        # restore still rejects it; optimizer/statistics are never installed.
        mapping = dict(zip(('_xyz', '_features_dc', '_features_rest', '_scaling', '_rotation', '_opacity'), captured[1:7]))
        timed('checkpoint_render_fields_to_cuda_ms',
              lambda: [setattr(model, name, tensor.detach().to('cuda', copy=True)) for name, tensor in mapping.items()], True)
        result['checkpoint'] = dict(iteration=int(iteration), field_count=len(captured),
                                    n_gaussians=int(model._xyz.shape[0]), max_sh_degree=model.max_sh_degree,
                                    active_sh_degree=model.active_sh_degree,
                                    loader='read-only render field extraction; no restore/training_setup/optimizer')
        del payload, captured, mapping
        gc.collect()
        monitor.mark('source_render_fields_on_cuda')
        pipe = SimpleNamespace(compute_cov3D_python=cfg['compute_cov3D_python'],
                               depth_ratio=cfg['depth_ratio'], convert_SHs_python=False, debug=False)
        background = torch.full((3,), float(cfg['white_background']), device='cuda')
        cameras = []
        for entry in selected:
            path = replay / entry['path']
            with np.load(path, allow_pickle=False) as data:
                record = {k: data[k] for k in data.files if k != 'lidar_depth'}
            camera = _keyframe_to_camera(record, entry['idx'], entry['idx'])
            cameras.append(camera)
            result['inputs']['cameras'].append(dict(idx=entry['idx'], path=str(path), sha256=sha(path),
                                                    image_md5=camera.image_md5,
                                                    resolution=[camera.image_width, camera.image_height]))
        (out / 'input_manifest.json').write_text(json.dumps(result['inputs'], indent=2) + '\n')

        def predict(camera, inputs):
            m, p, bg = inputs
            with torch.no_grad():
                return render(camera, m, p, bg)['render'].clamp(0., 1.).cpu()

        timed('first_render_warmup_ms', lambda: predict(cameras[0], (model, pipe, background)), True)
        predictions = [timed('original_render_%s_ms' % camera.uid,
                             lambda c=camera: predict(c, (model, pipe, background)), True) for camera in cameras]
        monitor.mark('before_capture')
        shared, held, release = threading.Lock(), threading.Event(), threading.Event()
        def contender():
            with shared:
                held.set()
                release.wait(timeout=5)
        contender_thread = threading.Thread(target=contender)
        contender_thread.start()
        assert held.wait(timeout=5)
        release_timer = threading.Timer(.05, release.set)
        release_timer.start()
        metadata = info()
        metadata['iteration'] = int(iteration)
        metadata['renderer_screenspace_mode'] = _SCREENSPACE_MODE
        metadata['renderer_sha256'] = result['inputs']['renderer_sha256']
        with RenderSnapshotSlot().capture(model, shared, pipe, background, lambda: metadata) as (state, observations):
            result['capture'] = observations
            monitor.mark('captured_cpu_snapshot')
            digest = timed('snapshot_hash_ms', lambda: state_digest(state))
            result['snapshot_digest'] = digest
            path = out / 'render_snapshot.pt'
            timed('snapshot_save_ms', lambda: save_state(state, path))
            result['snapshot_file'] = dict(path=str(path), bytes=path.stat().st_size, sha256=sha(path),
                                          persistence='torch.save close; no fsync durability benchmark')
            with shared, torch.no_grad():
                for name in FIELDS:
                    getattr(model, name).add_(.125)
                background.add_(.25)
                model.active_sh_degree = 0
                pipe.depth_ratio = 1.
            torch.cuda.synchronize()
            assert state_digest(state) == digest, 'source mutation changed snapshot'
            result['independence'] = dict(all_six_source_fields_mutated=True, background_mutated=True,
                                          active_sh_and_pipe_mutated=True, snapshot_digest_unchanged=True)
            modified = timed('mutated_source_render_ms', lambda: predict(cameras[0], (model, pipe, background)), True)
            result['independence']['changed_source_rgb_max_abs'] = float((modified - predictions[0]).abs().max())
            assert result['independence']['changed_source_rgb_max_abs'] > 0
            del modified
            reloaded = timed('snapshot_reload_ms', lambda: load_state(path))
            assert state_digest(reloaded) == digest
            monitor.mark('same_snapshot_reloaded_cpu')
            restored = timed('snapshot_restore_to_cuda_ms', lambda: render_inputs(reloaded), True)
            assert restored[0].optimizer is None
            monitor.mark('snapshot_render_fields_on_cuda_source_retained')
            rows = []
            for camera, original in zip(cameras, predictions):
                prediction = timed('restored_render_%s_ms' % camera.uid,
                                   lambda c=camera: predict(c, restored), True)
                first = metric_record(original, camera.original_image, image_md5=camera.image_md5,
                                      eval_event_id='r3a-original-%s' % camera.uid)
                second = metric_record(prediction, camera.original_image, image_md5=camera.image_md5,
                                       eval_event_id='r3a-reload-%s' % camera.uid)
                row = dict(idx=camera.uid, image_md5=camera.image_md5, original=first, restored=second,
                           abs_psnr_difference_db=abs(first['psnr'] - second['psnr']),
                           rgb_max_abs_difference=float((prediction - original).abs().max()))
                assert first['valid'] and second['valid'] and row['abs_psnr_difference_db'] < 1e-4
                rows.append(row)
            result['comparisons'] = rows
            result['cpu_snapshot_residency'] = dict(logical_inflight_snapshots=1, simultaneous_cpu_representations=2,
                                                    total_cpu_tensor_bytes=observations['cpu_tensor_bytes'] * 2,
                                                    reason='capture and reloaded representation retained for explicit digest comparison')
            del restored, reloaded
        contender_thread.join(timeout=5)
        release_timer.join(timeout=5)
        monitor.mark('after_render_release')
        result['timings_ms'] = timings
    result['resources'] = monitor.summary()
    result['scope'] = dict(no_training=True, no_live=True, gpu_serial=True, optimizer_copied=False,
                            single_logical_inflight=1, contention='controlled 50ms holder, not production contention',
                            missing=['production epoch advancement', 'real exit events', 'input watermarks',
                                     'live scheduling/throughput', 'PLY roundtrip', 'long-run CPU bounds'],
                            production_training_memory_included=False,
                            gpu_load='source render fields + serial restored render fields; no optimizer/front-end')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gpu', action='store_true')
    parser.add_argument('--out', default='output/s6/tmr_r3a_delivery')
    parser.add_argument('--checkpoint', default='output/s6/tm1_meas_s0/chkpnt5000.pth')
    parser.add_argument('--config', default='output/s6/tm1_meas_s0/slam_cfg.json')
    parser.add_argument('--replay', default='output/s6/r3q0_ctl001/replay')
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    result = dict(argv=sys.argv, status='running', gpu_requested=args.gpu)
    runner = unittest.TextTestRunner(verbosity=2)
    tests = runner.run(unittest.defaultTestLoader.loadTestsFromTestCase(OwnershipTests))
    result['cpu_tests'] = dict(run=tests.testsRun, failures=len(tests.failures), errors=len(tests.errors))
    try:
        assert tests.wasSuccessful(), 'CPU ownership checks failed'
        if args.gpu:
            gpu_probe(args, out, result)
        result['status'] = 'pass' if args.gpu else 'cpu_pass_gpu_not_run'
    except Exception as error:
        result['status'] = 'failed_stop'
        result['error'] = repr(error)
        result['traceback'] = traceback.format_exc()
        traceback.print_exc()
    finally:
        resource_path = out / 'resource_summary.json'
        if args.gpu and resource_path.exists():
            result['resources'] = json.loads(resource_path.read_text())
        (out / ('results_gpu.json' if args.gpu else 'results_cpu.json')).write_text(json.dumps(result, indent=2) + '\n')
    return 0 if result['status'] in ('pass', 'cpu_pass_gpu_not_run') else 1


if __name__ == '__main__':
    raise SystemExit(main())
