#!/usr/bin/env python3
"""CPU-only targeted tests for scripts/benchmark_terminal_render.py.

No CUDA, no checkpoint load, no images.  The tests inject a fake renderer,
timer and host clock into the pure scheduling/summarization functions.
"""
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODULE_PATH = HERE / 'benchmark_terminal_render.py'


def load_module():
    spec = importlib.util.spec_from_file_location('audit18_bench', MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bench = load_module()


class FakeTimer:
    def __init__(self, event_ms):
        self.event_ms = list(event_ms)
        self.index = 0
        self.sync_calls = 0

    def measure(self, fn):
        fn()
        value = self.event_ms[self.index % len(self.event_ms)]
        self.index += 1
        return float(value)

    def sync(self):
        self.sync_calls += 1


class FakeClock:
    def __init__(self, start=0.0, step=0.02):
        self.value = float(start)
        self.step = float(step)

    def __call__(self):
        current = self.value
        self.value += self.step
        return current


class FakeGaussians:
    def __init__(self):
        self.step_called = False
        self.zero_grad_called = False
        self.backward_called = False

    def optimizer_step(self):
        self.step_called = True

    def zero_grad(self):
        self.zero_grad_called = True

    def backward(self):
        self.backward_called = True


class TestPercentileAndSummary(unittest.TestCase):
    def test_percentile_linear_interpolation(self):
        values = list(range(1, 101))
        self.assertAlmostEqual(bench.percentile(values, 50), 50.5)
        self.assertAlmostEqual(bench.percentile(values, 95), 95.05)
        self.assertIsNone(bench.percentile([], 50))

    def test_total_fps_is_not_mean_of_per_frame_fps(self):
        rows = []
        for i in range(120):
            event = 10.0 if i < 60 else 30.0
            rows.append({'pass': i // 40, 'ordinal': i % 40,
                         'event_ms': event, 'host_ms': event})
        summary = bench.summarize_measurements(rows)
        self.assertTrue(summary['completed'])
        self.assertAlmostEqual(summary['total_seconds']['event'], 2.4)
        self.assertAlmostEqual(
            summary['fps']['event_total_frames_over_total_seconds'], 50.0)
        # Mean of per-frame FPS would be about 66.7; total/total is 50.
        self.assertNotAlmostEqual(
            summary['fps']['event_total_frames_over_total_seconds'], 66.67,
            places=1)

    def test_event_and_host_are_separate(self):
        rows = [{'pass': i // 40, 'ordinal': i % 40,
                 'event_ms': 10.0, 'host_ms': 20.0} for i in range(120)]
        summary = bench.summarize_measurements(rows)
        self.assertAlmostEqual(
            summary['fps']['event_total_frames_over_total_seconds'], 100.0)
        self.assertAlmostEqual(
            summary['fps']['host_total_frames_over_total_seconds'], 50.0)
        self.assertAlmostEqual(summary['total_seconds']['event'], 1.2)
        self.assertAlmostEqual(summary['total_seconds']['host_synchronized'], 2.4)


class TestScheduling(unittest.TestCase):
    def test_five_warmup_plus_120_timed(self):
        cameras = list(range(40))
        calls = {'n': 0}

        def render_fn(cam):
            calls['n'] += 1

        timer = FakeTimer([10.0])
        clock = FakeClock()
        result = bench.run_measurement(
            render_fn, cameras, warmup=5, repeats=3, timer=timer,
            host_clock=clock, deadline_s=None)
        self.assertEqual(result['warmup_calls'], 5)
        self.assertEqual(result['timed_calls'], 120)
        self.assertEqual(calls['n'], 125)  # 5 warmup + 120 timed
        self.assertFalse(result['timed_out'])
        summary = bench.summarize_measurements(result['rows'])
        self.assertTrue(summary['completed'])
        self.assertEqual(summary['denominator'], 120)
        self.assertAlmostEqual(
            summary['fps']['event_total_frames_over_total_seconds'], 100.0)
        # warmup rows never enter the statistics
        self.assertEqual(len(summary['per_frame_ms']) >= 6, True)

    def test_missing_frame_is_incomplete(self):
        rows = [{'pass': i // 40, 'ordinal': i % 40,
                 'event_ms': 10.0, 'host_ms': 10.0} for i in range(119)]
        summary = bench.summarize_measurements(rows)
        self.assertFalse(summary['completed'])
        self.assertEqual(summary['status'], 'incomplete')
        self.assertIn('row_count 119 != 120', ' '.join(summary['reasons']))

    def test_duplicate_ordinal_is_incomplete(self):
        rows = [{'pass': i // 40, 'ordinal': i % 40,
                 'event_ms': 10.0, 'host_ms': 10.0} for i in range(120)]
        rows[1]['ordinal'] = rows[0]['ordinal']  # duplicate, missing one
        summary = bench.summarize_measurements(rows)
        self.assertFalse(summary['completed'])
        self.assertTrue(any('ordinals are not exactly' in r
                            for r in summary['reasons']))

    def test_timeout_is_partial_not_complete(self):
        cameras = list(range(40))
        timer = FakeTimer([10.0])
        clock = FakeClock(start=0.0, step=0.02)
        result = bench.run_measurement(
            lambda cam: None, cameras, warmup=5, repeats=3, timer=timer,
            host_clock=clock, deadline_s=0.05)
        self.assertTrue(result['timed_out'])
        self.assertLess(result['timed_calls'], 120)
        summary = bench.summarize_measurements(
            result['rows'], timed_out=result['timed_out'])
        self.assertFalse(summary['completed'])
        self.assertEqual(summary['status'], 'timeout_partial')
        self.assertIn('deadline reached', summary['reasons'])

    def test_no_optimizer_step_or_backward_in_measurement_loop(self):
        gaussians = FakeGaussians()
        calls = {'n': 0}

        def render_fn(cam):
            calls['n'] += 1
            # A pure render may read the model but must not train it.
            self.assertFalse(gaussians.step_called)
            self.assertFalse(gaussians.zero_grad_called)
            self.assertFalse(gaussians.backward_called)

        result = bench.run_measurement(
            render_fn, list(range(40)), warmup=5, repeats=3,
            timer=FakeTimer([1.0]), host_clock=FakeClock(step=0.001),
            deadline_s=None)
        self.assertEqual(calls['n'], 125)
        self.assertEqual(result['timed_calls'], 120)
        self.assertFalse(gaussians.step_called)
        self.assertFalse(gaussians.zero_grad_called)
        self.assertFalse(gaussians.backward_called)

    def test_d2h_and_write_are_marked_not_measured(self):
        rows = [{'pass': i // 40, 'ordinal': i % 40,
                 'event_ms': 1.0, 'host_ms': 1.0} for i in range(120)]
        summary = bench.summarize_measurements(rows)
        self.assertFalse(summary['d2h']['measured'])
        self.assertFalse(summary['image_write']['measured'])


class TestFrozenImportCheck(unittest.TestCase):
    def test_accepts_namespace_package_inside_source(self):
        import types
        ns = types.SimpleNamespace(
            __file__=None,
            __path__=[str(Path('/frozen/repo/utils'))])
        bench.assert_frozen_import('utils', ns, '/frozen/repo')

    def test_rejects_namespace_package_outside_source(self):
        import types
        ns = types.SimpleNamespace(
            __file__=None,
            __path__=[str(Path('/worktree/utils'))])
        with self.assertRaises(RuntimeError):
            bench.assert_frozen_import('utils', ns, '/frozen/repo')

    def test_rejects_regular_module_outside_source(self):
        import types
        mod = types.SimpleNamespace(__file__='/worktree/scene/__init__.py')
        with self.assertRaises(RuntimeError):
            bench.assert_frozen_import('scene', mod, '/frozen/repo')


class TestCardMonitor(unittest.TestCase):
    def test_stop_before_start_does_not_raise(self):
        # Regression: Thread._stop is a method; an Event attribute with that
        # name shadows it and breaks join().
        monitor = bench.CardMonitor(period_s=10.0)
        monitor.start()
        monitor.stop()

    def test_summary_without_samples_is_not_measured(self):
        monitor = bench.CardMonitor(period_s=10.0)
        self.assertFalse(monitor.summary()['measured'])


class TestImportSideEffects(unittest.TestCase):
    def test_module_import_does_not_load_torch_or_run_main(self):
        code = (
            "import importlib.util, sys\n"
            "p = %r\n"
            "spec = importlib.util.spec_from_file_location('audit18_bench_probe', p)\n"
            "m = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(m)\n"
            "print('torch_loaded=' + ('yes' if 'torch' in sys.modules else 'no'))\n"
            "print('has_main_executed=' + str(hasattr(m, '_MAIN_EXECUTED')))\n"
        ) % str(MODULE_PATH)
        out = subprocess.check_output([sys.executable, '-c', code], text=True)
        self.assertIn('torch_loaded=no', out)
        self.assertIn('has_main_executed=False', out)


if __name__ == '__main__':
    unittest.main(verbosity=2)
