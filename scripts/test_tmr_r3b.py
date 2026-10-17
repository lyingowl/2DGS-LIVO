#!/usr/bin/env python3
"""R3b controlled production-interface tests; no live/quality/throughput claim.

CPU redirects device allocations only. Real Camera, Provider, GaussianModel,
Adam, FrameLifecycle, bounded camera archive and snapshot consumer execute.
The synthetic provenance explicitly describes fixture input, never old bags.
"""
import argparse
from contextlib import ExitStack
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts/audit_geom_gate/rostub'), str(ROOT), str(ROOT / 'scripts')]
os.environ.setdefault('MPLCONFIGDIR', '/tmp/tmr-r3b-mpl')
import numpy as np
import torch
import scene
from replay_bridge import ReplayCameraProvider, ReplayPointCloudProvider, ReplayRecorder
from scene.gaussian_model import GaussianModel
import scene.gaussian_model as gm
from utils.frame_lifecycle import FrameLifecycle
from utils.render_snapshot import RenderSnapshotSlot, state_digest
from utils.rgb_metrics import metric_record
from utils.tmr_boundary import BoundaryLedger, R3Probe, hash_sample
from test_tmr_r2 import model as gaussian_fixture, options

OUT = ROOT / 'output/s6/tmr_r3b_delivery'


def provenance(input_id, *times, source=True):
    return dict(input_id=input_id, components=[dict(publication_time=1000.+t, source_time=2000.+t if source else None) for t in times])


def camera(uid, progress):
    image = np.zeros((12,16,3), dtype=np.uint8)
    image.reshape(-1)[:8] = np.frombuffer(int(uid).to_bytes(8, 'little'),dtype=np.uint8)
    return scene._keyframe_to_camera(dict(image=image, pose=np.eye(4,dtype=np.float32), ts=2000.+progress,
                                        input_provenance=provenance('rgb:'+str(uid),progress)),
                                     uid,16.,16.,8.,6.,16,12)


def cpu_evaluate(state, cameras):
    # Deliberately scalar-backed synthetic image: proves state isolation/order
    # with real R0 metrics, not CUDA rasterizer parity or scene image quality.
    for cam in cameras:
        image = torch.ones_like(cam.original_image) * float(state['tensors']['_opacity'][0,0].sigmoid())
        yield cam, metric_record(image, cam.original_image, image_md5=cam.image_md5)


def config(cams, target=120.):
    return dict(target_progress_sec=target, frozen_train_md5s=[c.image_md5 for c in cams],
                cal21_md5s=[], hist60_md5s=[], frozen_holdout_md5s=[],
                mapping=dict(publication_origin_sec=1000.,topic_offsets_sec=dict(rgb=0.,cloud=0.)),
                evidence_kind='controlled_fixture; not production source provenance')


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = ExitStack()
        for name in ('zeros','ones','empty','tensor','full'):
            original = getattr(torch,name)
            def cpu(*args,_original=original,**kwargs):
                if str(kwargs.get('device','')).startswith('cuda'):
                    kwargs['device']='cpu'
                return _original(*args,**kwargs)
            cls.stack.enter_context(mock.patch.object(torch,name,cpu))
        cls.stack.enter_context(mock.patch.object(torch.Tensor,'cuda',lambda t,*a,**k:t))
        cls.stack.enter_context(mock.patch.object(gm,'distCUDA2',lambda xyz:torch.full((len(xyz),),.01)))

    @classmethod
    def tearDownClass(cls):
        cls.stack.close()

    def probe(self, directory, cams, evaluate=cpu_evaluate, extra=None):
        m=gaussian_fixture(); lock=threading.RLock();m._r3_map_lock=lock
        cfg=config(cams)
        if extra: cfg.update(extra)
        p=R3Probe(directory,cfg,m,lock,SimpleNamespace(compute_cov3D_python=False,depth_ratio=0.),
                  torch.zeros(3),[10],evaluate=evaluate)
        return p,m,lock

    def test_true_provider_exit_old_stack_and_first_after_exit(self):
        root=Path(tempfile.mkdtemp(prefix='provider_fixture_',dir=OUT))
        cams=[camera(i,112.+i) for i in range(6)]
        p,m,lock=self.probe(root/'probe',cams)
        life=FrameLifecycle(root/'frame_lifecycle.csv','r3b_fixture',map_lock=lock,observer=p.note_lifecycle)
        provider=scene.CameraProvider(queue.Queue(),str(root/'provider'),16,16,8,6,16,12,
                                      window_size=1,test_every=0,max_keyframe_age_sec=0,
                                      frame_lifecycle=life,r3_probe=p)
        try:
            def add(cam):
                with lock,provider._cameras_lock:
                    self.assertTrue(p.ledger.admit('rgb',cam))
                    provider._append_accepted_camera(cam,False,10)
            def update(cam):
                with lock:
                    life.note_selected(cam,10)
                    for group in m.optimizer.param_groups:
                        for tensor in group['params']: tensor.grad=torch.ones_like(tensor)
                    m.optimizer_step();m.optimizer.zero_grad(set_to_none=True)
                    p.ledger.note_rgb_update(cam)
                    life.note_updated(cam,10)
            add(cams[0]);update(cams[0]);add(cams[1])
            # It has truly left Provider, but remains a legitimate old stack ref.
            self.assertNotIn(cams[0],provider.get_train_cameras())
            update(cams[0])
            add(cams[2]);update(cams[1])  # first pick AFTER exit, same iteration
            add(cams[3])                # cam2 never selected before exit
            life.note_selected(cams[3],10);p.note_skip(cams[3],'visibility_gate')
            # cam3 remains in window -> right censored; no fabricated exit.
            rows=p.checkpoint(cams[:4])
            self.assertEqual(len({r['snapshot_digest'] for r in rows}),1)
            with open(root/'probe/train_event_summary.csv') as stream:
                result={int(r['frame_uid']):r for r in csv.DictReader(stream)}
            self.assertEqual(result[0]['status'],'ordered')
            self.assertEqual([int(result[0][f]) for f in ('n_updates_at_exit','n_updates_after_exit','n_updates_total')],[1,1,2])
            self.assertEqual(result[1]['status'],'first_after_exit')
            self.assertEqual(result[2]['status'],'never_selected')
            self.assertEqual(result[3]['status'],'right_censored')
            self.assertEqual(result[3]['first_optimizer_status'],'selected_without_update')
            self.assertEqual(p.ledger.rgb_update_seq,3)  # three completed updates, skip adds none
            self.assertLess(int(result[0]['first_selection_seq']),int(result[0]['first_optimizer_completed_seq']))
            self.assertLess(int(result[0]['exit_seq']),int(result[0]['final_seq']))
        finally:
            provider.shutdown();life.close();p.close()

    def test_all_public_mutations_share_lock_and_advance_epoch(self):
        m=gaussian_fixture();lock=threading.RLock();m._r3_map_lock=lock
        previous=m.map_epoch
        m.oneupSHdegree();self.assertGreater(m.map_epoch,previous)
        previous=m.map_epoch
        m.oneupSHdegree();self.assertEqual(m.map_epoch,previous)  # degree max no-op
        m.reset_opacity(.1);self.assertGreater(m.map_epoch,previous);previous=m.map_epoch
        m.decay_opacity(torch.tensor([1,0,0,0],dtype=torch.bool),.9)
        self.assertGreater(m.map_epoch,previous);previous=m.map_epoch
        for group in m.optimizer.param_groups:
            for t in group['params']:t.grad=torch.ones_like(t)
        m.optimizer_step();self.assertGreater(m.map_epoch,previous)
        done=threading.Event()
        def writer():
            m.reset_opacity(.05);done.set()
        with lock:
            thread=threading.Thread(target=writer);thread.start()
            self.assertFalse(done.wait(.05))
        thread.join(3);self.assertTrue(done.is_set())
        previous=m.map_epoch;m.prune_points(torch.tensor([0,0,0,1],dtype=torch.bool))
        self.assertGreater(m.map_epoch,previous)
        # A completed zero-effective Adam operation must not invent a new epoch.
        for group in m.optimizer.param_groups:
            for tensor in group['params']:
                tensor.grad=torch.zeros_like(tensor)
                for key in ('exp_avg','exp_avg_sq'):
                    m.optimizer.state[tensor][key].zero_()
        previous=m.map_epoch;m.optimizer_step();self.assertEqual(m.map_epoch,previous)
        m._r3_map_lock=None
        with mock.patch('scene.gaussian_model.hashlib.sha256',side_effect=AssertionError('OFF must not checksum')):
            m.optimizer_step()

    def test_snapshot_concurrent_real_writer_and_global_slot(self):
        cams=[camera(10,119.9),camera(11,120.)]
        completed=threading.Event();started=threading.Event();thread=None
        with tempfile.TemporaryDirectory() as tmp:
            p,m,lock=self.probe(tmp,cams)
            for cam in cams:p.ledger.admit('rgb',cam)
            def evaluate(state,cameras):
                nonlocal thread
                def writer():
                    started.set();m.prune_points(torch.tensor([0,0,0,1],dtype=torch.bool));completed.set()
                thread=threading.Thread(target=writer);thread.start()
                self.assertTrue(started.wait(3));self.assertFalse(completed.wait(.04))
                other=RenderSnapshotSlot()
                with self.assertRaisesRegex(RuntimeError,'already in flight'):
                    with other.capture(m,lock,p.pipe,p.background,p.state_info):pass
                yield from cpu_evaluate(state,cameras)
                self.assertFalse(completed.is_set())
            p.evaluate=evaluate
            old=m.map_epoch;rows=p.batch('concurrency',cams)
            self.assertEqual(len(rows),2)
            self.assertEqual({r['map_epoch'] for r in rows},{old})
            self.assertEqual(len({r['snapshot_digest'] for r in rows}),1)
            self.assertEqual({r['n_gaussians'] for r in rows},{4})
            thread.join(3);self.assertTrue(completed.is_set());self.assertGreater(m.map_epoch,old)
            p.close()

    def test_scaling_rejected_and_consumer_failure_releases(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams=[camera(30,120.)];p,m,lock=self.probe(tmp,cams)
            with self.assertRaisesRegex(ValueError,'scaling_modifier'):
                with p.slot.capture(m,lock,p.pipe,p.background,p.state_info,scaling_modifier=.8):pass
            def fail(state,cameras):
                yield from cpu_evaluate(state,cameras)
                raise RuntimeError('controlled consumer failure')
            p.evaluate=fail
            self.assertEqual(p.batch('failure',cams),[])
            p.evaluate=cpu_evaluate
            self.assertEqual(len(p.batch('recovery',cams)),1)
            p.close()
            lines=[json.loads(x) for x in Path(tmp,'measurements.jsonl').read_text().splitlines()]
            self.assertEqual([r['phase'] for r in lines],['recovery'])

    def test_constituent_gate_120_150_unknown_and_publication_only(self):
        for target in (120.,150.):
            with tempfile.TemporaryDirectory() as tmp:
                ledger=BoundaryLedger(tmp,config([])['mapping'],target)
                self.assertTrue(ledger.admit('cloud',{'input_provenance':provenance('ok',target-.2,target)}))
                # Package tail/mean claim is <= target; one component is future.
                bad=dict(ts=target-10,header_ts=target-10,input_provenance=provenance('mixed',target-10,target+.01))
                self.assertFalse(ledger.admit('cloud',bad))
                self.assertFalse(ledger.admit('cloud',dict(ts=0.,header_ts=0.)))
                self.assertTrue(ledger.admit('rgb',dict(input_provenance=provenance('publish_only',target,source=False))))
                self.assertEqual(ledger.rgb_update_seq,0)
                summary=ledger.summary()
                self.assertEqual(summary['counts'],{'cloud:admitted':1,'cloud:future':1,'cloud:unknown':1,'rgb:admitted':1})
                self.assertEqual(summary['boundary_status'],'unknown')
                self.assertEqual(summary['cloud_ingest_seq'],1)
                ledger.close()

    def test_real_cloud_interface_blocks_before_bootstrap_sampling(self):
        cams=[camera(31,120.)]
        with tempfile.TemporaryDirectory() as tmp:
            p,m,lock=self.probe(tmp,cams)
            provider=scene.PointCloudProvider.__new__(scene.PointCloudProvider)
            provider._r3_probe=p
            provider._process_cloud_unchecked=mock.Mock()
            provider._process_cloud(dict(ts=119,input_provenance=provenance('mixed',119,121)))
            provider._process_cloud(dict(ts=119))
            provider._process_cloud_unchecked.assert_not_called()
            provider._process_cloud(dict(input_provenance=provenance('safe',119,120)))
            provider._process_cloud_unchecked.assert_called_once()
            p.close()

    def test_replay_static_incremental_real_exits_and_legacy_unknown(self):
        for incremental in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);cams=[camera(50+i,t) for i,t in enumerate((118.,119.,120.,121.))]
                recorder=ReplayRecorder(str(root/'replay'))
                for cam in cams:recorder.save_keyframe(cam)
                p,m,lock=self.probe(root/'probe',cams)
                life=FrameLifecycle(root/'life.csv','replay_fixture',map_lock=lock,observer=p.note_lifecycle)
                provider=ReplayCameraProvider(str(root/'replay'),window_size=1 if incremental else 4,
                                              test_every=2,ingest_every_n_iters=1 if incremental else 0,
                                              frame_lifecycle=life,r3_probe=p)
                try:
                    if incremental:
                        for iteration in range(1,6):provider.advance(iteration)
                        self.assertEqual([c.frame_uid for c in provider.get_train_cameras()],[2])
                        records=list(life.rows())
                        self.assertEqual(next(r for r in records if r['frame_uid']==0)['exit_reason'],'evicted')
                    else:
                        # Original source split preserved: source 1 is test, 3 is
                        # future/rejected; it never shifts into another split.
                        self.assertEqual([c.frame_uid for c in provider.get_train_cameras()],[0,2])
                    self.assertEqual([c.frame_uid for c in provider.get_test_cameras()],[1])
                    p.checkpoint(p.archived_cameras())
                    self.assertEqual(p.ledger.summary()['counts']['rgb:pending' if incremental else 'rgb:future'],1)
                finally:
                    provider.shutdown();life.close();p.close()
        # Legacy input has a plausible package ts but no actual constituents.
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cam=camera(70,119.);cam.input_provenance=None
            recorder=ReplayRecorder(str(root/'replay'));recorder.save_keyframe(cam)
            p,m,lock=self.probe(root/'probe',[cam])
            provider=ReplayCameraProvider(str(root/'replay'),window_size=4,test_every=0,r3_probe=p)
            self.assertEqual(provider.get_train_cameras(),[])
            self.assertEqual(p.ledger.summary()['boundary_status'],'unknown')
            provider.shutdown();p.close()

    def test_replay_aggregate_bootstrap_does_not_hide_future_component(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cams=[camera(80,120.)];p,m,lock=self.probe(root/'probe',cams)
            recorder=ReplayRecorder(str(root/'replay'))
            for name,times,x in [('safe',(119.,120.),1.),('mixed',(110.,121.),5.),('legacy',(),9.)]:
                cloud=dict(xyz=np.full((4,3),x,dtype=np.float32),rgb=np.ones((4,3),dtype=np.float32),
                           normals=np.zeros((4,3),dtype=np.float32),count=4,ts=2119.)
                if times:cloud['input_provenance']=provenance(name,*times)
                recorder.save_pointcloud(cloud)
            args=SimpleNamespace(**vars(options()),disable_pointcloud_sampling=True,_r3_probe=p)
            provider=ReplayPointCloudProvider(str(root/'replay'),m,lock,lambda:1.,options(),slam_args=args)
            self.assertEqual(len(m.get_xyz),4)
            torch.testing.assert_close(m.get_xyz,torch.ones(4,3))
            provider.r3_retry_deferred()
            counts=p.ledger.summary()['counts']
            self.assertEqual(counts,{'cloud:pending':1,'cloud:unknown':1,'cloud:admitted':1})
            provider.shutdown();p.close()

    def test_recent_cumulative_domains_no_future_and_missing_support(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams=[camera(90+i,t) for i,t in enumerate((100.,115.,120.,121.))]
            frozen=[c.image_md5 for c in cams]
            p,m,lock=self.probe(tmp,[],extra=dict(frozen_holdout_md5s=frozen,cal21_md5s=frozen,hist60_md5s=frozen))
            for cam in cams:
                if p.ledger.admit('rgb',cam):p.accept_camera(cam,'test')
            rows=p.checkpoint(cams)
            self.assertEqual(len(rows),3)
            def ids(name):
                with open(Path(tmp)/(name+'.csv')) as stream:return [r['image_md5'] for r in csv.DictReader(stream)]
            self.assertEqual(ids('recent_holdout_10s'),frozen[1:3])
            self.assertEqual(ids('cumulative_holdout'),frozen[:3])
            self.assertEqual(ids('hist60'),[])
            self.assertEqual(p.manifest['coverage']['cal21']['status'],'insufficient')
            self.assertEqual(p.manifest['target_alignment_status'],'insufficient')  # observed 121 != target 120
            self.assertEqual({r['rgb_update_seq'] for r in rows},{0})
            p.close()

    def test_same_stream_two_barriers_real_provider_pending_and_stop(self):
        root=Path(tempfile.mkdtemp(prefix='dual_provider_',dir=OUT))
        originals=[camera(200+i,t) for i,t in enumerate((119.9,120.1,150.1))]
        p,m,lock=self.probe(root/'probe',originals,
                            extra=dict(checkpoint_targets_sec=[120.,150.],wall_budget_sec=5.))
        life=FrameLifecycle(root/'life.csv','dual_fixture',map_lock=lock,observer=p.note_lifecycle)
        kq,cq=queue.Queue(),queue.Queue()
        cp=scene.CameraProvider(kq,str(root/'camera_provider'),16,16,8,6,16,12,window_size=1,
                                test_every=0,min_pose_step_m=0,min_pose_rot_deg=0,max_keyframe_age_sec=0,
                                frame_lifecycle=life,r3_probe=p)
        pp=scene.PointCloudProvider(cq,m,lock,lambda:1.,options(),min_new_points=1,
                                    enable_pointcloud_sampling=False,enable_online_extend=False,
                                    model_initialized=True,slam_args=SimpleNamespace(_r3_probe=p))
        def wait(predicate):
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                if predicate():return
                time.sleep(.005)
            raise AssertionError('Provider fixture deadline; no checkpoint waits under map lock')
        def rgb(index):
            cam=originals[index]
            image=cam.original_image.permute(1,2,0).mul(255).round().numpy().astype(np.uint8)
            kq.put(dict(image=image,pose=np.eye(4,dtype=np.float32),ts=cam.ts,input_provenance=cam.input_provenance))
        def cloud(index):
            t=(119.9,120.1,150.1)[index]
            cq.put(dict(xyz=np.ones((4,3),dtype=np.float32),rgb=np.ones((4,3),dtype=np.float32),
                        normals=np.zeros((4,3),dtype=np.float32),count=4,ts=2000.+t,
                        input_provenance=provenance('cloud:'+str(index),t)))
        try:
            rgb(0);cloud(0)
            wait(lambda: cp._total_ingested==1 and p.ledger.cloud_ingest_seq==1)
            cloud(1);wait(lambda: 'cloud' in p.pending_topics)
            self.assertIsNone(p.poll_checkpoint())  # one side lags: no false capture
            self.assertFalse(p.manifest['checkpoints'])
            rgb(1);wait(lambda: p.pending_topics=={'rgb','cloud'})
            self.assertIsNotNone(pp._r3_pending_cloud)
            self.assertIsNotNone(cp._r3_pending_kf)
            p.poll_checkpoint()
            self.assertEqual(p.ledger.target,150.)
            wait(lambda: cp._total_ingested==2 and p.ledger.cloud_ingest_seq==2)
            self.assertIsNone(pp._r3_pending_cloud)
            self.assertIsNone(cp._r3_pending_kf)
            rgb(2);cloud(2);wait(lambda: p.pending_topics=={'rgb','cloud'})
            p.poll_checkpoint()
            self.assertTrue(p.frozen)
            self.assertEqual([x['target_progress_sec'] for x in p.manifest['checkpoints']],[120.,150.])
            self.assertEqual([x['information_boundary']['cloud_ingest_seq'] for x in p.manifest['checkpoints']],[1,2])
            self.assertEqual([x['information_boundary']['pending_observed'] for x in p.manifest['checkpoints']],
                             [dict(rgb=1,cloud=1),dict(rgb=1,cloud=1)])
            self.assertEqual(p.ledger.cloud_ingest_seq,2)
            old=m.map_epoch
            with self.assertRaisesRegex(RuntimeError,'terminal'):m.optimizer_step()
            with self.assertRaisesRegex(RuntimeError,'terminal'):m.prune_points(torch.zeros(4,dtype=torch.bool))
            self.assertEqual(m.map_epoch,old)
            for target in (120,150):
                with open(root/f'probe/checkpoint_{target}/train40.csv') as stream:
                    rows=list(csv.DictReader(stream))
                self.assertTrue(rows)
                self.assertEqual(len({r['snapshot_digest'] for r in rows}),1)
                self.assertEqual(len({r['map_epoch'] for r in rows}),1)
                self.assertLessEqual(float(rows[0]['consumed_progress_max']),target)
        finally:
            cp.shutdown();pp.shutdown();life.close();p.close()

    def test_missing_channel_budget_is_insufficient_and_no_post_stop_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            cams=[camera(300,120.1)]
            p,m,lock=self.probe(tmp,cams,extra=dict(checkpoint_targets_sec=[120.,150.],wall_budget_sec=.01))
            self.assertFalse(p.offer('rgb',cams[0]))
            self.assertIsNone(p.poll_checkpoint())
            p.started_monotonic_ns-=100000000
            self.assertEqual(p.poll_checkpoint(),[])
            self.assertTrue(p.frozen)
            self.assertIn('insufficient',p.manifest['stop_status'])
            self.assertEqual(p.manifest['checkpoints'],[])
            with self.assertRaisesRegex(RuntimeError,'terminal'):m.reset_opacity(.1)
            p.close()

    def test_r0_gain_degradation_sign_actual_checkpoint_csv(self):
        results=[]
        for first,exit_psnr,final,expected_G,expected_D in [(10.,20.,15.,10.,5.),(18.,20.,22.,2.,-2.)]:
            root=Path(tempfile.mkdtemp(prefix='gd_contract_',dir=OUT))
            cam=camera(400,120.)
            scores=iter((first,exit_psnr,final))
            def evaluate(state,cameras):
                score=next(scores)
                for current in cameras:
                    prediction=current.original_image.double()+10.**(-score/20.)
                    yield current,metric_record(prediction,current.original_image.double(),image_md5=current.image_md5)
            p,m,lock=self.probe(root/'probe',[cam],evaluate=evaluate)
            life=FrameLifecycle(root/'life.csv','gd_contract',map_lock=lock,observer=p.note_lifecycle)
            try:
                p.ledger.admit('rgb',cam);p.accept_camera(cam,'train')
                life.note_entry(cam,10);life.note_selected(cam,10)
                p.note_skip(cam,'controlled_metric_contract_only')
                life.note_exit(cam,10)
                p.checkpoint([cam])
                with (root/'probe/train_event_summary.csv').open() as stream:
                    row=next(csv.DictReader(stream))
                self.assertEqual(row['status'],'ordered')
                self.assertAlmostEqual(float(row['G']),expected_G,places=8)
                self.assertAlmostEqual(float(row['D']),expected_D,places=8)
                results.append(dict(first_psnr=first,exit_psnr=exit_psnr,final_psnr=final,
                                    G=float(row['G']),D=float(row['D']),fixture=str(root),
                                    definition='R0: G=exit-first, D=exit-final; positive D is regression'))
            finally:
                life.close();p.close()
        (OUT/'gd_contract_results.json').write_text(json.dumps(results,indent=2)+'\n')

    def test_target_schedule_accepts_120_140_and_legacy_120_150(self):
        # Real R3Probe construction plus scheduling through both barriers.
        for targets in ([120.,140.],[120.,150.]):
            with self.subTest(targets=targets), tempfile.TemporaryDirectory() as tmp:
                cams=[camera(600+i,targets[0]-.5) for i in range(2)]
                p,m,lock=self.probe(tmp,cams,extra=dict(checkpoint_targets_sec=targets))
                try:
                    self.assertEqual(p.targets,targets)
                    self.assertEqual(p.ledger.target,targets[0])
                    self.assertFalse(p.frozen)
                    p.checkpoint(cams)          # first barrier
                    self.assertEqual(p.ledger.target,targets[1])
                    self.assertEqual(p.target_index,1)
                    self.assertFalse(p.frozen)
                    self.assertEqual(p.manifest['checkpoints'][-1]['target_progress_sec'],targets[0])
                    p.checkpoint(cams)          # final barrier
                    self.assertTrue(p.frozen)
                    self.assertEqual(p.manifest['checkpoints'][-1]['target_progress_sec'],targets[1])
                    self.assertEqual(p.manifest['checkpoint_targets_sec'],targets)
                finally:
                    p.close()

    def test_single_new_target_140_constructs_without_whitelist(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,m,lock=self.probe(tmp,[camera(610,139.5)],extra=dict(checkpoint_targets_sec=[140.]))
            try:
                self.assertEqual(p.targets,[140.])
                self.assertEqual(p.ledger.target,140.)
            finally:
                p.close()

    def test_invalid_target_schedules_rejected_by_real_probe(self):
        cases={'empty':[],'duplicate':[120.,120.],'unordered':[150.,120.],
               'nan':[120.,float('nan')],'inf':[120.,float('inf')],
               'nonpositive':[0.],'negative':[-10.]}
        for name,targets in cases.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                cfg=config([])
                cfg['checkpoint_targets_sec']=targets
                with self.assertRaises(ValueError):
                    R3Probe(Path(tmp),cfg,None,None,
                            SimpleNamespace(compute_cov3D_python=False,depth_ratio=0.),
                            torch.zeros(3),[10])

    def test_hash_sample_is_quality_blind_no_duplicates(self):
        values=[f'{i:032x}' for i in range(100)]
        self.assertEqual(hash_sample(values),hash_sample(list(reversed(values))))
        self.assertEqual(len(hash_sample(values)),40)
        self.assertEqual(hash_sample(values),sorted(values,key=lambda m:hashlib.sha256(('tmr-probe-v1:'+m).encode()).hexdigest())[:40])
        with self.assertRaises(ValueError):hash_sample(['x','x'])


def main():
    global OUT
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=OUT);args=parser.parse_args();OUT=args.out
    OUT.mkdir(parents=True,exist_ok=True)
    log=io.StringIO()
    result=unittest.TextTestRunner(stream=log,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    (OUT/'test_r3b.log').write_text(log.getvalue())
    print(log.getvalue(),file=sys.stderr)
    (OUT/'test_results.json').write_text(json.dumps(dict(schema='tmr-r3b-tests-v1',tests_run=result.testsRun,failures=len(result.failures),errors=len(result.errors),
                                                      success=result.wasSuccessful(),scope='CPU real interfaces with device redirects; controlled provenance only'),indent=2)+'\n')
    return 0 if result.wasSuccessful() else 1

if __name__=='__main__':sys.exit(main())
