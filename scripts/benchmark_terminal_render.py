#!/usr/bin/env python3
"""AUDIT-18 R0-F: pure render-only benchmark of the TB-1 / A6 Q_clean endpoint.

This is a new, functionally named tool.  It does not modify the frozen A6
source, the checkpoint, the fixed-40 manifest, the original evaluator, or the
training code.  It only loads the terminal checkpoint and the frozen cameras
and measures repeated ``gaussian_renderer.render`` calls.

Contract (docs/arch/render_benchmark_interface.md):
  * source root is ``output/stage_sota/gs_a6/source/repo`` and is placed first
    on ``sys.path`` before importing renderer/scene/utils;
  * checkpoint and manifest are the frozen TB-1 A6 inputs;
  * model + all 40 cameras are preloaded outside the render timing;
  * 5 warmup renders are excluded, then 3 passes x 40 = 120 timed renders;
  * CUDA-event GPU-only and synchronized host-wall timings are reported
    separately; FPS is total frames / total seconds, not a mean of per-frame
    FPS; per-frame p50/p95 are reported;
  * D2H copies and image writes are not performed (recorded as not measured);
  * no training, optimizer step/zero_grad, or backward is called;
  * one GPU session is bounded by 60 s and a partial run is never labelled
    fixed-40 complete.

CPU tests live in ``scripts/test_benchmark_terminal_render.py``.
"""
import argparse
import csv
import json
import math
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = REPO_ROOT / 'output/stage_sota/gs_a6/source/repo'
DEFAULT_CHECKPOINT = (
    REPO_ROOT / 'output/stage_sota/gs_a6/runs/Q_clean/attempts/'
    '20261106T110636Z_a6_qc/a6_qc/terminal_checkpoint/terminal_004462.pth')
DEFAULT_MANIFEST = (
    REPO_ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
    'fixed40_eval_manifest.json')
DEFAULT_OUT = REPO_ROOT / 'output/graduation/audit18/render_benchmark'
EXPECTED_IDENTITIES = 40
EXPECTED_ITERATION = 4462
WARMUP = 5
REPEATS = 3
EXPECTED_TIMED = EXPECTED_IDENTITIES * REPEATS
SCHEMA = 'audit18-r0f-render-benchmark-v1'


# ---------------------------------------------------------------------------
# Pure scheduling / summarization helpers (CPU-testable, no torch).
# ---------------------------------------------------------------------------
def percentile(values, p):
    """Linear-interpolation percentile (same convention as numpy default)."""
    if not values:
        return None
    xs = sorted(float(v) for v in values)
    if len(xs) == 1:
        return xs[0]
    rank = (len(xs) - 1) * (float(p) / 100.0)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    if lo == hi:
        return xs[lo]
    return xs[lo] + (xs[hi] - xs[lo]) * (rank - lo)


def run_measurement(render_fn, cameras, *, warmup=WARMUP, repeats=REPEATS,
                    timer, host_clock, deadline_s=None):
    """Run warmup + timed passes using injected renderer/timer/clock.

    ``timer.sync()`` must synchronize the device; ``timer.measure(fn)`` must
    return the CUDA-event elapsed milliseconds for one ``render_fn`` call.
    ``host_clock`` returns monotonic seconds.  This function never touches an
    optimizer or the image contents.
    """
    n = len(cameras)
    if n == 0:
        raise ValueError('no cameras')
    warmup_calls = 0
    for i in range(warmup):
        render_fn(cameras[i % n])
        warmup_calls += 1
    timer.sync()

    rows = []
    timed_out = False
    for pass_index in range(repeats):
        for ordinal, cam in enumerate(cameras):
            now = host_clock()
            if deadline_s is not None and now >= deadline_s:
                timed_out = True
                break
            t0 = now
            event_ms = timer.measure(lambda c=cam: render_fn(c))
            t1 = host_clock()
            rows.append({
                'pass': pass_index,
                'ordinal': ordinal,
                'event_ms': float(event_ms),
                'host_ms': (t1 - t0) * 1000.0,
            })
            if deadline_s is not None and host_clock() >= deadline_s:
                timed_out = True
                break
        if timed_out:
            break
    return {
        'rows': rows,
        'warmup_calls': warmup_calls,
        'timed_calls': len(rows),
        'timed_out': bool(timed_out),
    }


def validate_schedule(rows, *, cameras=EXPECTED_IDENTITIES, repeats=REPEATS,
                      expected_total=EXPECTED_TIMED):
    """Return (ok, reasons).  Missing/duplicate ordinals are failures."""
    reasons = []
    if len(rows) != expected_total:
        reasons.append('row_count %d != %d' % (len(rows), expected_total))
    by_pass = {}
    for row in rows:
        by_pass.setdefault(int(row['pass']), []).append(int(row['ordinal']))
    if sorted(by_pass) != list(range(repeats)):
        reasons.append('pass ids %r != %r' % (sorted(by_pass), list(range(repeats))))
    for pass_index, ordinals in sorted(by_pass.items()):
        if len(ordinals) != cameras:
            reasons.append('pass %d count %d != %d'
                           % (pass_index, len(ordinals), cameras))
        if sorted(ordinals) != list(range(cameras)):
            reasons.append('pass %d ordinals are not exactly 0..%d'
                           % (pass_index, cameras - 1))
    return (not reasons), reasons


def summarize_measurements(rows, *, cameras=EXPECTED_IDENTITIES,
                           repeats=REPEATS, expected_total=EXPECTED_TIMED,
                           warmup_calls=WARMUP, timed_out=False):
    """Summarize timed rows.  Total FPS uses total frames / total seconds."""
    ok, reasons = validate_schedule(
        rows, cameras=cameras, repeats=repeats, expected_total=expected_total)
    completed = bool(ok and not timed_out)
    event_ms = [r['event_ms'] for r in rows]
    host_ms = [r['host_ms'] for r in rows]
    event_total_s = sum(event_ms) / 1000.0
    host_total_s = sum(host_ms) / 1000.0
    out = {
        'completed': completed,
        'status': 'complete' if completed else (
            'timeout_partial' if timed_out else 'incomplete'),
        'reasons': reasons + (['deadline reached'] if timed_out else []),
        'warmup_calls': int(warmup_calls),
        'timed_calls': len(rows),
        'expected_timed_calls': int(expected_total),
        'denominator': len(rows),
        'fps': {
            'event_total_frames_over_total_seconds':
                (len(rows) / event_total_s) if event_total_s > 0 else None,
            'host_total_frames_over_total_seconds':
                (len(rows) / host_total_s) if host_total_s > 0 else None,
            'note': 'total frames / total seconds; not a mean of per-frame FPS',
        },
        'total_seconds': {
            'event': event_total_s,
            'host_synchronized': host_total_s,
        },
        'per_frame_ms': {
            'event_p50': percentile(event_ms, 50),
            'event_p95': percentile(event_ms, 95),
            'event_min': min(event_ms) if event_ms else None,
            'event_max': max(event_ms) if event_ms else None,
            'host_p50': percentile(host_ms, 50),
            'host_p95': percentile(host_ms, 95),
            'host_min': min(host_ms) if host_ms else None,
            'host_max': max(host_ms) if host_ms else None,
        },
        'd2h': {'measured': False, 'note': 'no device-to-host image copy performed'},
        'image_write': {'measured': False, 'note': 'no image written'},
    }
    return out


# ---------------------------------------------------------------------------
# CPU preflight: paths + frozen manifest/checkpoint identity, no CUDA.
# ---------------------------------------------------------------------------
def load_frozen_manifest_checked(manifest_path, source_root):
    """Load and fail-closed validate the frozen 40 package (CPU only)."""
    sys.path.insert(0, str(source_root))
    sys.path.insert(0, str(source_root / 'scripts'))
    from utils import terminal_eval as te

    payload = json.loads(Path(manifest_path).read_text())
    frozen_path = Path(payload.get('frozen_manifest') or '')
    if not frozen_path.is_file():
        raise RuntimeError('frozen manifest missing: %s' % frozen_path)
    # Do not add a separate manifest SHA gate here.  The frozen recovery
    # chain below already validates the 40 identities and images.
    manifest = te.load_manifest(
        str(manifest_path), frozen_manifest=str(frozen_path),
        verify_images=True)
    cameras = manifest.get('cameras') or []
    if len(cameras) != EXPECTED_IDENTITIES:
        raise RuntimeError('expected %d cameras, got %d'
                           % (EXPECTED_IDENTITIES, len(cameras)))
    identities = [str(c.get('image_md5')) for c in cameras]
    if len(set(identities)) != EXPECTED_IDENTITIES:
        raise RuntimeError('fixed-40 identities are not distinct')
    if [int(c.get('ordinal', -1)) for c in cameras] != \
            list(range(EXPECTED_IDENTITIES)):
        raise RuntimeError('camera order/ordinals are not 0..39')
    return manifest


def preflight(source_root, checkpoint, manifest_path):
    checkpoint = Path(checkpoint)
    manifest_path = Path(manifest_path)
    if not checkpoint.is_file():
        raise RuntimeError('checkpoint missing: %s' % checkpoint)
    if not manifest_path.is_file():
        raise RuntimeError('manifest missing: %s' % manifest_path)
    manifest = load_frozen_manifest_checked(manifest_path, Path(source_root))
    return {
        'schema': SCHEMA,
        'status': 'preflight_ok',
        'source_root': str(Path(source_root).resolve()),
        'checkpoint': {
            'path': str(checkpoint.resolve()),
            'size_bytes': checkpoint.stat().st_size,
            'mtime_ns': checkpoint.stat().st_mtime_ns,
            'expected_iteration': EXPECTED_ITERATION,
        },
        'manifest': {
            'path': str(manifest_path.resolve()),
            'size_bytes': manifest_path.stat().st_size,
            'mtime_ns': manifest_path.stat().st_mtime_ns,
            'identity_count': len(manifest['cameras']),
            'identity_list_sha256': manifest.get('identity_list_sha256'),
            'rgb_watermark_sec': manifest.get('rgb_watermark_sec'),
            'odom_watermark_sec': manifest.get('odom_watermark_sec'),
        },
        'gpu_session_started': False,
    }


# ---------------------------------------------------------------------------
# GPU path (lazy imports so importing this module is side-effect free).
# ---------------------------------------------------------------------------
class CudaEventTimer:
    def __init__(self, torch):
        self._torch = torch
        self._start = torch.cuda.Event(enable_timing=True)
        self._end = torch.cuda.Event(enable_timing=True)

    def measure(self, fn):
        self._start.record()
        fn()
        self._end.record()
        self._torch.cuda.synchronize()
        return float(self._start.elapsed_time(self._end))

    def sync(self):
        self._torch.cuda.synchronize()


class CardMonitor(threading.Thread):
    """Independent whole-card nvidia-smi sampler (not torch allocator stats)."""

    def __init__(self, period_s=0.2):
        super().__init__(daemon=True)
        self.period_s = float(period_s)
        self.samples = []
        self._stop_event = threading.Event()

    def run(self):
        while not self._stop_event.is_set():
            t = time.monotonic()
            try:
                out = subprocess.check_output(
                    ['nvidia-smi',
                     '--query-gpu=memory.used,utilization.gpu',
                     '--format=csv,noheader,nounits'],
                    text=True, stderr=subprocess.DEVNULL).strip()
                used, util = [float(x.strip()) for x in out.split(',')[:2]]
                self.samples.append(
                    {'t': t, 'memory_used_mib': used, 'utilization_gpu_pct': util})
            except Exception as exc:  # monitoring is evidence, not a gate
                self.samples.append({'t': t, 'error': repr(exc)})
            self._stop_event.wait(self.period_s)

    def stop(self):
        self._stop_event.set()
        self.join(timeout=2.0)

    def summary(self):
        good = [s for s in self.samples if 'memory_used_mib' in s]
        if not good:
            return {'measured': False, 'samples': len(self.samples)}
        return {
            'measured': True,
            'period_s': self.period_s,
            'samples': len(self.samples),
            'first_t': good[0]['t'],
            'last_t': good[-1]['t'],
            'peak_memory_used_mib': max(s['memory_used_mib'] for s in good),
            'peak_utilization_gpu_pct': max(s['utilization_gpu_pct'] for s in good),
            'note': 'whole-card nvidia-smi sampling; not torch allocator peak',
        }


def _run_nvidia_smi(query):
    try:
        return subprocess.check_output(
            ['nvidia-smi', '--query-gpu=' + query,
             '--format=csv,noheader'],
            text=True, stderr=subprocess.DEVNULL).strip()
    except Exception as exc:
        return 'unavailable: %r' % (exc,)


def _run_compute_apps():
    """List other compute processes; uses the separate compute-apps query."""
    try:
        return subprocess.check_output(
            ['nvidia-smi', '--query-compute-apps=pid,process_name,used_memory',
             '--format=csv,noheader'],
            text=True, stderr=subprocess.DEVNULL).strip()
    except Exception as exc:
        return 'unavailable: %r' % (exc,)


def assert_frozen_import(module_name, module, source_root):
    """Fail if a resolved module lives outside the frozen A6 source root."""
    source_root = Path(source_root).resolve()
    module_file = getattr(module, '__file__', None)
    if module_file is None:
        # The frozen ``utils`` is an implicit namespace package.
        search_paths = [Path(p).resolve()
                        for p in getattr(module, '__path__', [])]
        if not search_paths or any(
                source_root not in p.parents and p != source_root
                for p in search_paths):
            raise RuntimeError(
                'imported namespace %s outside frozen source: %s'
                % (module_name, search_paths))
        return
    resolved = Path(module_file).resolve()
    if source_root not in resolved.parents and resolved != source_root:
        raise RuntimeError('imported %s outside frozen source: %s'
                           % (module_name, resolved))


def run_gpu(args):
    session_start = time.monotonic()
    source_root = Path(args.source).resolve()
    if not source_root.is_dir():
        raise RuntimeError('source root missing: %s' % source_root)
    # Put the frozen A6 source (and its scripts dir) ahead of the worktree.
    sys.path.insert(0, str(source_root))
    sys.path.insert(0, str(source_root / 'scripts'))
    import torch
    from gaussian_renderer import render
    from scene.gaussian_model import GaussianModel
    from utils import terminal_eval as te
    from gs_q1_render_quality import _args_defaults, _pipe

    for module_name in ('gaussian_renderer', 'scene', 'utils'):
        module = sys.modules.get(module_name)
        if module is not None:
            assert_frozen_import(module_name, module, source_root)
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA is not available')
    torch.cuda.init()

    manifest = load_frozen_manifest_checked(args.manifest, source_root)
    cameras = te.build_cameras(manifest, device='cuda')
    checkpoint = Path(args.checkpoint)
    model_args, iteration = torch.load(
        str(checkpoint), map_location='cuda', weights_only=False)
    if int(iteration) != EXPECTED_ITERATION:
        raise RuntimeError('checkpoint iteration %r != expected %d'
                           % (iteration, EXPECTED_ITERATION))
    gaussians = GaussianModel(sh_degree=3)
    gaussians.restore(model_args, _args_defaults())
    pipe = _pipe()
    background = torch.zeros(3, device='cuda')
    n_gaussians = int(gaussians.get_xyz.shape[0])
    camera_size = (int(manifest['cameras'][0]['width']),
                   int(manifest['cameras'][0]['height']))
    torch.cuda.synchronize()

    preload_done = time.monotonic()
    preload_s = preload_done - session_start
    if preload_s >= args.max_seconds:
        raise RuntimeError('GPU session preload %.3f s exceeds %.1f s budget'
                           % (preload_s, args.max_seconds))
    deadline = session_start + args.max_seconds
    torch.cuda.reset_peak_memory_stats()

    baseline_apps = _run_compute_apps()
    monitor = CardMonitor(period_s=args.monitor_period)
    monitor.start()
    timer = CudaEventTimer(torch)

    def render_fn(cam):
        # Pure render: no D2H, no write, no optimizer, no backward.
        render(cam, gaussians, pipe, background, scaling_modifier=1.0)

    with torch.inference_mode():
        result = run_measurement(
            render_fn, cameras, warmup=args.warmup, repeats=args.repeats,
            timer=timer, host_clock=time.monotonic, deadline_s=deadline)
    monitor.stop()
    torch.cuda.synchronize()
    session_end = time.monotonic()

    summary = summarize_measurements(
        result['rows'], cameras=len(cameras), repeats=args.repeats,
        expected_total=len(cameras) * args.repeats,
        warmup_calls=result['warmup_calls'],
        timed_out=result['timed_out'])
    summary.update({
        'schema': SCHEMA,
        'gpu_session_wall_sec': session_end - session_start,
        'gpu_budget_sec': args.max_seconds,
        'preload_sec': preload_s,
        'render_timing_sec': session_end - preload_done,
        'device': torch.cuda.get_device_name(0),
        'device_total_memory_mib':
            torch.cuda.get_device_properties(0).total_memory / (1024.0 * 1024.0),
        'software': {
            'torch': torch.__version__,
            'torch_cuda': torch.version.cuda,
            'cudnn': torch.backends.cudnn.version(),
            'driver': _run_nvidia_smi('driver_version'),
            'nvidia_smi_gpu': _run_nvidia_smi('name,memory.total,memory.used,utilization.gpu'),
        },
        'checkpoint': {
            'path': str(checkpoint.resolve()),
            'iteration': int(iteration),
            'size_bytes': checkpoint.stat().st_size,
        },
        'manifest': {
            'path': str(Path(args.manifest).resolve()),
            'identity_count': len(cameras),
            'identity_list_sha256': manifest.get('identity_list_sha256'),
        },
        'camera_order': [int(c['ordinal']) for c in manifest['cameras']],
        'camera_identities': [str(c['image_md5']) for c in manifest['cameras']],
        'n_gaussians': n_gaussians,
        'sh_degree': 3,
        'resolution_width_height': camera_size,
        'full_intrinsics_K': True,
        'background': 'black (zeros)',
        'scaling_modifier': 1.0,
        'peak_alloc_bytes': int(torch.cuda.max_memory_allocated()),
        'peak_alloc_note': 'process PyTorch allocator peak after reset at preload end',
        'whole_card_monitor': monitor.summary(),
        'parallel_load': {
            'baseline_compute_apps': baseline_apps,
            'after_compute_apps': _run_compute_apps(),
        },
        'optimizer_or_training_calls': False,
        'backward_calls': False,
        'd2h_or_write_calls': False,
    })
    return summary, result['rows']


def write_outputs(out_dir, summary, rows, protocol):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'protocol.json').write_text(
        json.dumps(protocol, indent=2, sort_keys=True) + '\n')
    with open(out / 'frames.csv', 'w', newline='') as fh:
        writer = csv.DictWriter(
            fh, fieldnames=['pass', 'ordinal', 'image_md5',
                            'event_ms', 'host_ms'])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                'pass': row['pass'],
                'ordinal': row['ordinal'],
                'image_md5': summary['camera_identities'][row['ordinal']],
                'event_ms': '%.6f' % row['event_ms'],
                'host_ms': '%.6f' % row['host_ms'],
            })
    (out / 'summary.json').write_text(
        json.dumps(summary, indent=2, sort_keys=True) + '\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', default=str(DEFAULT_SOURCE))
    parser.add_argument('--checkpoint', default=str(DEFAULT_CHECKPOINT))
    parser.add_argument('--manifest', default=str(DEFAULT_MANIFEST))
    parser.add_argument('--out-dir', default=str(DEFAULT_OUT))
    parser.add_argument('--warmup', type=int, default=WARMUP)
    parser.add_argument('--repeats', type=int, default=REPEATS)
    parser.add_argument('--max-seconds', type=float, default=60.0)
    parser.add_argument('--monitor-period', type=float, default=0.2)
    parser.add_argument('--preflight', action='store_true',
                        help='CPU-only identity/path checks; no CUDA/checkpoint load')
    args = parser.parse_args(argv)
    if args.warmup != WARMUP or args.repeats != REPEATS:
        # Keep the frozen protocol; a different schedule is a different test.
        raise SystemExit('frozen schedule is %d warmup + %d repeats'
                         % (WARMUP, REPEATS))
    if args.preflight:
        result = preflight(args.source, args.checkpoint, args.manifest)
        out = Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        # Preflight is a CPU check, not the measured protocol.  Do not
        # overwrite a real measurement's protocol.json.
        (out / 'preflight.json').write_text(
            json.dumps(result, indent=2, sort_keys=True) + '\n')
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    protocol = {
        'schema': SCHEMA,
        'created_unix': time.time(),
        'command': ' '.join([sys.executable] + sys.argv),
        'source': str(Path(args.source).resolve()),
        'checkpoint': str(Path(args.checkpoint).resolve()),
        'manifest': str(Path(args.manifest).resolve()),
        'out_dir': str(Path(args.out_dir).resolve()),
        'warmup': args.warmup,
        'repeats': args.repeats,
        'timed_renders': EXPECTED_TIMED,
        'max_seconds': args.max_seconds,
        'monitor_period_sec': args.monitor_period,
        'background': 'black (zeros)',
        'scaling_modifier': 1.0,
        'full_intrinsics_K': True,
        'no_training': True,
        'no_optimizer_step_or_zero_grad': True,
        'no_backward': True,
        'no_d2h_or_image_write': True,
        'fps_definition': 'timed frames / total seconds (event and host separately)',
    }
    summary, rows = run_gpu(args)
    write_outputs(args.out_dir, summary, rows, protocol)
    print(json.dumps({k: summary[k] for k in (
        'status', 'completed', 'timed_calls', 'expected_timed_calls',
        'fps', 'total_seconds', 'per_frame_ms', 'gpu_session_wall_sec',
        'peak_alloc_bytes', 'whole_card_monitor')}, indent=2, sort_keys=True))
    return 0 if summary['completed'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
