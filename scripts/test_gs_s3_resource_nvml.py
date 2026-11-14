#!/usr/bin/env python3
"""GS-S3 CPU regression: NVML whole-card sampling + R4 resource fields.

Mocks ``pynvml`` and ``subprocess.run`` so no GPU query and no child process is
started.  Verifies success, the legacy nvidia-smi fallback, both-unavailable
status, and the unchanged ``resources`` peak/field semantics.
"""
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

import torch

import utils.tmr_flow as flow

MIB = 1024 * 1024


class FakeMem:
    def __init__(self, used, total):
        self.used = used
        self.total = total


class FakeNVML:
    def __init__(self, used=1234 * MIB, total=6144 * MIB,
                 fail_init=False, fail_query=False):
        self.used = used
        self.total = total
        self.fail_init = fail_init
        self.fail_query = fail_query
        self.init_calls = 0
        self.index_calls = []
        self.query_calls = 0

    def nvmlInit(self):
        self.init_calls += 1
        if self.fail_init:
            raise RuntimeError('nvml init failed')

    def nvmlDeviceGetHandleByIndex(self, index):
        self.index_calls.append(index)
        return 'handle-%d' % index

    def nvmlDeviceGetMemoryInfo(self, handle):
        self.query_calls += 1
        if self.fail_query:
            raise RuntimeError('nvml query failed')
        return FakeMem(self.used, self.total)


class FakeProc:
    def __init__(self, stdout='2048, 6144\n', returncode=0):
        self.stdout = stdout
        self.returncode = returncode


class FakeSubprocess:
    def __init__(self, proc=None, exc=None):
        self.proc = proc
        self.exc = exc
        self.calls = 0
        self.SubprocessError = subprocess.SubprocessError

    def run(self, *args, **kwargs):
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        return self.proc if self.proc is not None else FakeProc()


class ResourceNVMLTest(unittest.TestCase):
    def setUp(self):
        self._saved = (flow._NVML_MODULE, flow._NVML_HANDLE, flow._NVML_STATUS,
                       flow.subprocess, sys.modules.get('pynvml'))
        flow._NVML_MODULE = None
        flow._NVML_HANDLE = None
        flow._NVML_STATUS = None

    def tearDown(self):
        (flow._NVML_MODULE, flow._NVML_HANDLE, flow._NVML_STATUS,
         flow.subprocess, saved_pynvml) = self._saved
        if saved_pynvml is None:
            sys.modules.pop('pynvml', None)
        else:
            sys.modules['pynvml'] = saved_pynvml

    def _use_nvml(self, fake):
        sys.modules['pynvml'] = fake

    def test_nvml_success_does_not_spawn_subprocess(self):
        fake = FakeNVML()
        self._use_nvml(fake)
        proc = FakeSubprocess(exc=AssertionError('subprocess must not run'))
        flow.subprocess = proc
        used, total, status = flow.FlowLedger._whole_card_sample()
        self.assertEqual((used, total), (1234 * MIB, 6144 * MIB))
        self.assertEqual(status, 'sampled_1hz_lower_bound')
        self.assertEqual(proc.calls, 0)
        self.assertEqual(fake.index_calls, [0])
        self.assertEqual(fake.query_calls, 1)

    def test_nvml_init_failure_falls_back_to_nvidia_smi(self):
        fake = FakeNVML(fail_init=True)
        self._use_nvml(fake)
        proc = FakeSubprocess(proc=FakeProc('2048, 6144\n'))
        flow.subprocess = proc
        used, total, status = flow.FlowLedger._whole_card_sample()
        self.assertEqual((used, total), (2048 * MIB, 6144 * MIB))
        self.assertEqual(status, 'sampled_1hz_lower_bound')
        self.assertEqual(proc.calls, 1)
        self.assertEqual(flow._NVML_STATUS, 'unavailable')

    def test_nvml_query_failure_falls_back_to_nvidia_smi(self):
        fake = FakeNVML(fail_query=True)
        self._use_nvml(fake)
        proc = FakeSubprocess(proc=FakeProc('1024, 6144\n'))
        flow.subprocess = proc
        used, total, status = flow.FlowLedger._whole_card_sample()
        self.assertEqual((used, total), (1024 * MIB, 6144 * MIB))
        self.assertEqual(status, 'sampled_1hz_lower_bound')
        self.assertEqual(proc.calls, 1)

    def test_both_unavailable_returns_unavailable(self):
        self._use_nvml(FakeNVML(fail_init=True))
        flow.subprocess = FakeSubprocess(proc=FakeProc('', returncode=9))
        used, total, status = flow.FlowLedger._whole_card_sample()
        self.assertIsNone(used)
        self.assertIsNone(total)
        self.assertTrue(status.startswith('unavailable'))

    def test_resource_fields_and_peak_are_unchanged(self):
        used_sequence = [1 * 1024 * MIB, 2 * 1024 * MIB, 1536 * MIB]
        state = {'i': 0}

        def sample():
            value = used_sequence[min(state['i'], len(used_sequence) - 1)]
            state['i'] += 1
            return value, 6 * 1024 * MIB, 'sampled_1hz_lower_bound'

        saved_sample = flow.FlowLedger._whole_card_sample
        saved_cuda = (torch.cuda.memory_allocated, torch.cuda.memory_reserved,
                      torch.cuda.max_memory_allocated, torch.cuda.max_memory_reserved)
        flow.FlowLedger._whole_card_sample = staticmethod(sample)
        torch.cuda.memory_allocated = lambda *a, **k: 10
        torch.cuda.memory_reserved = lambda *a, **k: 20
        torch.cuda.max_memory_allocated = lambda *a, **k: 30
        torch.cuda.max_memory_reserved = lambda *a, **k: 40

        class _Xyz:
            shape = (123, 3)

        class _Model:
            get_xyz = _Xyz()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = flow.FlowLedger(Path(tmp) / 'r4')
                try:
                    for _ in range(3):
                        ledger.resource(_Model(), force=True)
                    rows = [r for r in ledger.rows() if r['stage'] == 'resources']
                finally:
                    ledger.close()
            self.assertEqual(len(rows), 3)
            last = rows[-1]
            self.assertEqual(last['n_gaussians'], 123)
            self.assertEqual(last['cuda_allocated_bytes'], 10)
            self.assertEqual(last['cuda_reserved_bytes'], 20)
            self.assertEqual(last['whole_card_peak_bytes'], 2 * 1024 * MIB)
            self.assertEqual(last['whole_card_total_bytes'], 6 * 1024 * MIB)
            self.assertEqual(last['whole_card_sampled_peak_bytes'], 2 * 1024 * MIB)
            self.assertEqual(last['whole_card_sample_count'], 3)
            self.assertEqual(last['whole_card_sample_hz'], 1)
            self.assertEqual(last['whole_card_peak_semantics'],
                             'sampled lower bound; not a true device peak')
            self.assertEqual(last['whole_card_status'], 'sampled; peak is a lower bound')
        finally:
            flow.FlowLedger._whole_card_sample = saved_sample
            (torch.cuda.memory_allocated, torch.cuda.memory_reserved,
             torch.cuda.max_memory_allocated, torch.cuda.max_memory_reserved) = saved_cuda

    def test_resource_unavailable_status_is_preserved(self):
        saved_sample = flow.FlowLedger._whole_card_sample
        saved_cuda = (torch.cuda.memory_allocated, torch.cuda.memory_reserved,
                      torch.cuda.max_memory_allocated, torch.cuda.max_memory_reserved)
        flow.FlowLedger._whole_card_sample = staticmethod(
            lambda: (None, None, 'unavailable: pynvml_unavailable'))
        torch.cuda.memory_allocated = lambda *a, **k: 0
        torch.cuda.memory_reserved = lambda *a, **k: 0
        torch.cuda.max_memory_allocated = lambda *a, **k: 0
        torch.cuda.max_memory_reserved = lambda *a, **k: 0

        class _Xyz:
            shape = (1, 3)

        class _Model:
            get_xyz = _Xyz()

        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = flow.FlowLedger(Path(tmp) / 'r4')
                try:
                    ledger.resource(_Model(), force=True)
                    row = next(r for r in ledger.rows() if r['stage'] == 'resources')
                finally:
                    ledger.close()
            self.assertEqual(row['whole_card_status'], 'unavailable: pynvml_unavailable')
            self.assertIsNone(row['whole_card_peak_bytes'])
            self.assertIsNone(row['whole_card_total_bytes'])
        finally:
            flow.FlowLedger._whole_card_sample = saved_sample
            (torch.cuda.memory_allocated, torch.cuda.memory_reserved,
             torch.cuda.max_memory_allocated, torch.cuda.max_memory_reserved) = saved_cuda


if __name__ == '__main__':
    unittest.main(verbosity=2)
