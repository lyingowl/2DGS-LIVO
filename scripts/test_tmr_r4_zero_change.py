#!/usr/bin/env python3
"""R4F4 actual GaussianModel/Adam; only CUDA event scheduling uses CPU stand-in."""
import argparse
from copy import copy
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace as S
import unittest
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts'),str(ROOT/'scripts/audit_geom_gate/rostub')]
import torch
import test_tmr_r2 as base
from utils.tmr_flow import FlowLedger,flow_integrity
OUT=ROOT/'output/s6/tmr_r4_zero_change_fix'


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):base.Tests.setUpClass()
    @classmethod
    def tearDownClass(cls):base.Tests.tearDownClass()
    def setUp(self):
        self.model=base.model();self.model._r3_map_lock=threading.RLock()
        self.flow=FlowLedger(OUT/self._testMethodName)
        self.oid=self.flow.new_occurrence('rgb');self.cam=S(flow_occurrence_id=self.oid)
        for stage in ('source_published','rgb_received','synced','enqueued','dequeued','accept_train'):
            self.flow.event(stage,self.oid)
        self.actions=[]
        actions=self.actions
        class Event:
            def record(self,stream):actions.append('record')
            def synchronize(self):actions.append('synchronize')
        self.patches=[mock.patch.object(torch.cuda,'Event',Event),mock.patch.object(torch.cuda,'current_stream',lambda *_:None)]
        for p in self.patches:p.start()
    def tearDown(self):
        self.flow.close({'evidence_kind':'real_CPU_Adam_mocked_cuda_event_only'})
        for p in reversed(self.patches):p.stop()
    def step(self,lr,iteration):
        selected=self.flow.event('selected',self.oid,iteration=iteration)
        for group in self.model.optimizer.param_groups:
            group['lr']=lr
            for p in group['params']:p.grad=torch.ones_like(p)
        before=[p.detach().clone() for group in self.model.optimizer.param_groups for p in group['params']]
        self.model.optimizer_step(_r4_context=dict(participants=[self.oid],selection_event_ids=[selected['event_id']],iteration=iteration))
        receipt=self.model._r3_last_optimizer_result
        same=all(torch.equal(a,p) for a,p in zip(before,[p for g in self.model.optimizer.param_groups for p in g['params']]))
        return selected,receipt,same
    def credit(self,s,r,i):
        return self.flow.gpu_completed(self.cam,self.model,True,True,i,s['event_id'],step_result=r)
    def test_lr_zero_unchanged_not_credited_even_topology_epoch(self):
        s,r,same=self.step(0.,1);self.assertTrue(same);self.assertFalse(r.changed)
        self.model.map_epoch+=100  # unrelated topology cannot prove optimizer changed
        row=self.credit(s,r,1)
        self.assertEqual(row['stage'],'skip');self.assertEqual(row['reason'],'no_parameter_change');self.assertEqual(self.flow.rgb_update_seq,0)
    def test_float32_rounding_unchanged(self):
        with torch.no_grad():
            for group in self.model.optimizer.param_groups:
                for p in group['params']:p.fill_(1e20)
        s,r,same=self.step(1e-10,1);self.assertTrue(same);self.assertFalse(r.changed)
        self.assertEqual(self.credit(s,r,1)['reason'],'no_parameter_change');self.assertEqual(self.flow.rgb_update_seq,0)
    def test_normal_change_then_zero_and_stale_copy_replay(self):
        s1,r1,same=self.step(.01,1);self.assertFalse(same);self.assertTrue(r1.changed)
        self.assertEqual(self.credit(s1,r1,1)['stage'],'optimizer_completed')
        self.assertEqual(self.credit(s1,r1,1)['reason'],'missing_stale_or_mismatched_optimizer_receipt')
        s2,r2,same=self.step(0.,2);self.assertTrue(same);self.assertNotEqual(r1.token,r2.token)
        self.assertEqual(self.credit(s1,r1,1)['reason'],'missing_stale_or_mismatched_optimizer_receipt')
        self.assertEqual(self.credit(s2,copy(r2),2)['reason'],'missing_stale_or_mismatched_optimizer_receipt')
        self.assertEqual(self.credit(s2,r2,2)['reason'],'no_parameter_change');self.assertEqual(self.flow.rgb_update_seq,1)
        self.assertEqual(flow_integrity(self.flow.rows())['status'],'complete')
    def test_selection_and_participant_context_cannot_relabel(self):
        s,r,_=self.step(.01,1)
        wrong=self.flow.event('selected',self.oid,iteration=1)
        self.assertEqual(self.credit(wrong,r,1)['stage'],'skip')
        other=S(flow_occurrence_id='wrong-participant')
        self.assertEqual(self.flow.gpu_completed(other,self.model,True,True,1,s['event_id'],step_result=r)['stage'],'skip')
        self.assertEqual(self.credit(s,r,1)['stage'],'optimizer_completed')
        s2=self.flow.event('selected',self.oid,iteration=2)
        # A multi-participant receipt cannot be credited using the single-camera
        # training observer. Schema can audit multi-participant records, but it
        # must not silently attribute one batch's change to a missing participant.
        self.model.optimizer_step(_r4_context=dict(participants=[self.oid,'other'],selection_event_ids=[s2['event_id'],999],iteration=2))
        receipt=self.model._r3_last_optimizer_result
        self.assertEqual(self.credit(s2,receipt,2)['stage'],'skip')
        self.assertEqual(self.flow.rgb_update_seq,1)
    def test_offline_receipt_deleted_reused_and_changed_forged(self):
        from test_tmr_r4 import fixture
        from utils.tmr_flow import assess
        rows,ctx=fixture();rows=[r for r in rows if r['stage']!='optimizer_step_verified']
        for i,r in enumerate(rows):r['event_id']=i+1
        self.assertFalse(assess(rows,ctx)['realtime_pass'])
        rows,ctx=fixture();done=[r for r in rows if r['stage']=='optimizer_completed'];done[1]['step_token']=done[0]['step_token']
        self.assertFalse(assess(rows,ctx)['realtime_pass'])
        rows,ctx=fixture()
        for r in rows:
            if r['stage']=='optimizer_step_verified':r['changed']=False
        self.assertFalse(assess(rows,ctx)['realtime_pass'])

    def test_failure_invalidates_previous_and_default_off(self):
        s,r,_=self.step(.01,1)
        with mock.patch.object(self.model.optimizer,'step',side_effect=RuntimeError('controlled optimizer failure')):
            with self.assertRaisesRegex(RuntimeError,'controlled'):
                self.model.optimizer_step(_r4_context=dict(participants=[self.oid],selection_event_ids=[s['event_id']],iteration=2))
        self.assertIsNone(self.model._r3_last_optimizer_result)
        self.assertEqual(self.credit(s,r,1)['stage'],'skip')
        m=base.model();self.assertIsNone(m._r3_map_lock)
        with mock.patch.object(m.optimizer,'step',return_value='legacy') as step:
            self.assertEqual(m.optimizer_step(),'legacy');step.assert_called_once_with()
        self.assertFalse(hasattr(m,'_r3_last_optimizer_result'))


if __name__=='__main__':
    import io
    p=argparse.ArgumentParser();p.add_argument('--out',default=str(OUT));a=p.parse_args();OUT=Path(a.out);OUT.mkdir(parents=True,exist_ok=True)
    log=io.StringIO();result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    (OUT/'unittest.log').write_text(log.getvalue());print(log.getvalue())
    (OUT/'test_results.json').write_text(json.dumps(dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors)),indent=2)+'\n')
    sys.exit(not result.wasSuccessful())
