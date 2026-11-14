#!/usr/bin/env python3
"""Targeted CPU tests for the GS-Q2 pre-launch self-check.

No GPU, ROS, bag replay or training is started.  The tests cover:

* the real prepared package + real attempt writers pass the budget validation
  (``run_selfcheck`` with an injected CUDA result);
* one wrong field at a time is intercepted with the field, actual value and
  expected value in the error;
* a CUDA failure exits non-zero and never calls the training entry;
* a passing self-check does reach the training entry with the frozen window.

Run:
  /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_gs_q2_selfcheck.py
"""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import gs_q1_online_quality_complete as entry  # noqa: E402


class SelfCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='gs_q2_selfcheck_test_')
        cls.package = Path(cls.tmp.name) / 'package'
        entry.prepare(cls.package)
        with entry.stop_entry._stop_patches(entry.stop_entry.INDEX):
            with entry._task_train_command():
                scratch = Path(cls.tmp.name) / 'docs'
                cls.docs = entry._materialize_budget_documents(
                    cls.package, scratch)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _validate(self, docs):
        return entry.validate_budget_documents(
            docs['plan'], docs['publisher_plan'], docs['r3'], docs['commands'],
            docs['window'], docs['facts'], docs['fixed40'])

    def test_real_documents_pass(self):
        result = self._validate(copy.deepcopy(self.docs))
        self.assertTrue(result['ok'])
        self.assertEqual(result['target_progress_sec'], 140.0)
        self.assertEqual(result['deadline_offset_sec'], 160.0)
        self.assertEqual(result['hard_limit_sec'], 170.0)
        self.assertEqual(result['stop_margin_sec'], 0.5)
        self.assertEqual(result['input_window']['expected_published_total'],
                         entry.input_window()['expected_published_total'])
        self.assertTrue(result['train_python'].endswith('/python'))

    def test_deadline_offset_mismatch_is_reported(self):
        docs = copy.deepcopy(self.docs)
        docs['plan']['deadline_offset_sec'] = 150.0
        with self.assertRaises(entry.SelfCheckError) as ctx:
            self._validate(docs)
        err = ctx.exception.payload
        self.assertEqual(err['stage'], 'budget')
        self.assertEqual(err['field'], 'release_plan.deadline_offset_sec')
        self.assertEqual(err['actual'], 150.0)
        self.assertEqual(err['expected'], 160.0)
        self.assertIn('150.0', err['message'])
        self.assertIn('160.0', err['message'])

    def test_r3_wall_mismatch_is_reported(self):
        docs = copy.deepcopy(self.docs)
        docs['r3']['wall_budget_sec'] = 170.0
        with self.assertRaises(entry.SelfCheckError) as ctx:
            self._validate(docs)
        err = ctx.exception.payload
        self.assertEqual(err['field'], 'r3.wall_budget_sec')
        self.assertEqual(err['actual'], 170.0)
        self.assertEqual(err['expected'], 160.0)

    def test_publisher_rewrite_without_offset_is_reported(self):
        docs = copy.deepcopy(self.docs)
        argv = list(docs['commands']['publisher'][entry.RUN_ID])
        idx = argv.index('--deadline-offset-sec')
        del argv[idx:idx + 2]
        docs['commands']['publisher'][entry.RUN_ID] = argv
        with self.assertRaises(entry.SelfCheckError) as ctx:
            self._validate(docs)
        err = ctx.exception.payload
        self.assertEqual(err['field'], '--deadline-offset-sec')
        self.assertIn('lacks', err['message'])

    def test_stop_margin_mismatch_is_reported(self):
        docs = copy.deepcopy(self.docs)
        argv = list(docs['commands']['train'][entry.RUN_ID])
        argv[argv.index('--tmr_stop_margin_sec') + 1] = '0.400000000'
        docs['commands']['train'][entry.RUN_ID] = argv
        with self.assertRaises(entry.SelfCheckError) as ctx:
            self._validate(docs)
        err = ctx.exception.payload
        self.assertEqual(err['field'], 'train.argv.stop_margin')
        self.assertEqual(err['actual'], 0.4)
        self.assertEqual(err['expected'], 0.5)

    def test_fixed40_outside_input_window_is_reported(self):
        docs = copy.deepcopy(self.docs)
        docs['fixed40']['max_rgb_progress_sec'] = 141.0
        with self.assertRaises(entry.SelfCheckError) as ctx:
            self._validate(docs)
        err = ctx.exception.payload
        self.assertEqual(err['field'], 'fixed40.max_rgb_progress_sec')
        self.assertEqual(err['actual'], 141.0)

    def test_selfcheck_passes_with_injected_cuda(self):
        calls = {}

        def fake_cuda(interpreter):
            calls['interpreter'] = interpreter
            return dict(ok=True, device_name='fake', tensor_sum=1.0,
                        returncode=0)

        result = entry.run_selfcheck(
            self.package, out_dir=Path(self.tmp.name) / 'selfcheck_ok',
            _cuda_check=fake_cuda)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['stage'], 'passed')
        self.assertEqual(calls['interpreter'], result['budget']['train_python'])
        payload = json.loads(
            (Path(self.tmp.name) / 'selfcheck_ok/selfcheck.json').read_text())
        self.assertTrue(payload['ok'])
        self.assertEqual(payload['budget']['deadline_offset_sec'], 160.0)
        self.assertEqual(list((Path(self.tmp.name) / 'selfcheck_ok').glob(
            'gs_q2_selfcheck_*')), [])

    def test_cuda_failure_is_nonzero_and_never_trains(self):
        def fail_cuda(interpreter):
            raise entry.SelfCheckError(
                'cuda', 'allocation+synchronize',
                dict(returncode=3, error_type='RuntimeError',
                     error='CUDA-capable device(s) is/are busy or unavailable'),
                dict(returncode=0, tensor_sum=1.0),
                'CUDA self-check failed on device 0',
                dict(device_name='NVIDIA GeForce RTX 3060'))

        started = []

        def fake_run(**kwargs):
            started.append(kwargs)
            return dict(ok=True)

        result = entry.run(
            package=self.package, execute=True,
            selfcheck_out=Path(self.tmp.name) / 'selfcheck_cuda_fail',
            _selfcheck=lambda package: entry.run_selfcheck(
                package, out_dir=Path(self.tmp.name) / 'selfcheck_cuda_fail',
                _cuda_check=fail_cuda),
            _runner_run=fake_run)
        self.assertFalse(result['ok'])
        self.assertEqual(result['status'], 'selfcheck_failed')
        self.assertEqual(result['stage'], 'cuda')
        self.assertFalse(result['training_started'])
        self.assertEqual(started, [])
        err = result['selfcheck']['error']
        self.assertEqual(err['field'], 'allocation+synchronize')
        self.assertIn('busy or unavailable', err['actual']['error'])
        self.assertIn('device 0', err['message'])

    def test_budget_failure_is_nonzero_and_never_trains(self):
        started = []

        def fake_run(**kwargs):
            started.append(kwargs)
            return dict(ok=True)

        def fail_budget(package):
            return dict(schema=entry.SCHEMA_SELFCHECK, ok=False, stage='budget',
                        error=dict(stage='budget',
                                   field='release_plan.deadline_offset_sec',
                                   actual=150.0, expected=160.0))

        result = entry.run(package=self.package, execute=True,
                           _selfcheck=fail_budget, _runner_run=fake_run)
        self.assertFalse(result['ok'])
        self.assertEqual(result['stage'], 'budget')
        self.assertEqual(started, [])

    def test_passing_selfcheck_reaches_training_entry(self):
        started = []

        def fake_run(**kwargs):
            started.append(kwargs)
            return dict(ok=True, status='ok')

        result = entry.run(
            package=self.package, execute=True,
            _selfcheck=lambda package: dict(ok=True, stage='passed'),
            _runner_run=fake_run)
        self.assertTrue(result['ok'])
        self.assertEqual(len(started), 1)
        self.assertEqual(started[0]['arm'], entry.RUN_ID)
        self.assertEqual(started[0]['expected_published_total'],
                         entry.input_window()['expected_published_total'])

    def test_main_exit_code_is_nonzero_on_selfcheck_failure(self):
        with mock.patch.object(entry, 'run_selfcheck',
                               return_value=dict(ok=False, stage='budget',
                                                 error={'field': 'x'})):
            code = entry.main(['run', '--package', str(self.package),
                               '--execute'])
        self.assertEqual(code, 1)

    def test_main_exit_code_is_zero_when_run_ok(self):
        with mock.patch.object(entry, 'run_selfcheck',
                               return_value=dict(ok=True, stage='passed')), \
                mock.patch.object(entry, 'run',
                                  return_value=dict(ok=True, status='ok')):
            code = entry.main(['run', '--package', str(self.package),
                               '--execute'])
        self.assertEqual(code, 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
