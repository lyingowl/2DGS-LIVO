#!/usr/bin/env python3
"""Batch 1 integration regressions. Synthetic CLI gates prove audit logic only."""
import argparse
import copy
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts/audit_geom_gate/rostub'), str(ROOT)]
os.environ.setdefault('MPLCONFIGDIR', '/tmp/tmr-batch1-mpl')
from utils.rgb_metrics import METRIC_VERSION
from utils.run_integrity import audit_run_integrity

OUT = ROOT / 'output/s6/tmr_batch1_fix'
RESULTS = {}


def write(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read(path):
    with Path(path).open(newline='') as stream:
        return list(csv.DictReader(stream))


def fixture(root, mutation='valid'):
    for arm in ('ctl', 'prio5'):
        for seed in (0, 1):
            name = f'tm4_{arm}_s{seed}'
            run = root / 'runs' / name
            raw = root / 'raw' / f's6_{name}_raw_results'
            life, first, evaluated, events = [], [], [], []
            vals = (10, 20, 15) if arm == 'ctl' else (10, 21, 17)
            for uid in range(20):
                md5 = f'{uid:032x}'
                life.append(dict(run_id=name, image_md5=md5, frame_uid=uid,
                                 split='train', n_updates=2, entry_seq=1))
                for event, iteration, count in [('entry', 1, 0), ('optimized', 3, 1), ('optimized', 4, 2)]:
                    events.append(dict(event_schema=1, event_version='lifecycle_events_v1',
                                       event_seq=len(events)+1, run_id=name, event=event,
                                       iteration=iteration, n_updates=count, image_md5=md5,
                                       frame_uid=uid, split='train'))
                for phase, seq, value in zip(('first', 'exit', 'final'), (2, 5, 6), vals):
                    mse = 10 ** (-value / 10)
                    row = dict(metric_schema=2, metric_version=METRIC_VERSION,
                               valid=True, sse_rgb=432*mse, n_elements=432, mse_rgb=mse,
                               psnr=value, mask_id='full', mask_hash='same',
                               eval_event_id=f'{uid}:{phase}', image_md5=md5, frame_uid=uid,
                               run_id=name, split='train', phase=phase, iteration=seq,
                               event_seq=seq, map_epoch=seq, snapshot_mode='frozen_copy')
                    if phase == 'first':
                        row.update(first_eval=1, psnr_full=row.pop('psnr'))
                        first.append(row)
                    else:
                        evaluated.append(row)
            if mutation == 'test_updates_no_events':
                life.append(dict(life[0], image_md5='f'*32, frame_uid=999, split='test', n_updates=7))
            if mutation == 'deleted_event':
                del events[1]
            if mutation == 'duplicate_event':
                events.append(dict(events[-1]))
            if mutation == 'tampered_count':
                events[2]['n_updates'] = 9
            if mutation == 'test_actual_event':
                life[-1].update(split='test', n_updates=0)
                for row in first + evaluated + events:
                    if row['frame_uid'] == 19:
                        row['split'] = 'test'
                first = [r for r in first if r['frame_uid'] != 19]
            if mutation == 'reverse_identity':
                # New MD5 reuses another source's UID, without a same-MD5 drift.
                evaluated.append(dict(evaluated[0], image_md5='e'*32, frame_uid=0,
                                      eval_event_id='reverse-extra'))
            if mutation == 'missing_join':
                evaluated = [r for r in evaluated if not (r['frame_uid'] == 0 and r['phase'] == 'final')]
            if mutation == 'missing_first':
                first = first[1:]
            if mutation == 'wrong_version':
                for row in events:
                    row['event_version'] = 'future_unsupported_v2'
            if mutation == 'wrong_metric_version':
                evaluated[-1]['metric_version']='legacy_or_future_v0'
            if mutation == 'mixed_run':
                events[1]['run_id'] = 'another-run'
            write(run/'frame_lifecycle.csv', life)
            write(run/'prequential_eval.csv', first)
            write(run/'eval_frames.csv', evaluated)
            if mutation not in ('missing_events', 'test_updates_no_events'):
                write(run/'frame_lifecycle_events.csv', events)
            write(run/'fps_log.csv', [dict(sample_source='periodic', wall_time=t, fps=25,
                                          kf_offered_total=n, kf_dropped_total=0)
                                      for t, n in [(101, 100), (241, 2900)]])
            write(raw/'gpu_mem.csv', [{'memory.used [MiB]': '1000 MiB'}])
            (raw/'s6_run_meta.json').write_text(json.dumps(dict(T1_epoch=100, measure_sec=145)))
            (run/'tmr_acceptance_inputs.json').write_text(json.dumps({
                'map_sizes': {str(t): dict(n_gaussians=100, information_watermark='same') for t in (120,150)},
                'service_acceptance': {'pass': True, 'threshold_version': 'planner_v1',
                                       'r3_complete': True, 'r4_complete': True, 'complete': True}}))


class AuditTests(unittest.TestCase):
    def test_cli_counterexamples(self):
        variants = ['test_updates_no_events', 'missing_events', 'valid', 'deleted_event',
                    'duplicate_event', 'tampered_count', 'test_actual_event', 'reverse_identity',
                    'missing_join', 'missing_first', 'wrong_version', 'wrong_metric_version', 'mixed_run']
        outcomes = {}
        for variant in variants:
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                fixture(root, variant)
                report = OUT / 'audit_cli' / (variant+'.json')
                report.parent.mkdir(parents=True, exist_ok=True)
                result = subprocess.run([sys.executable, '-B', str(ROOT/'scripts/s6_analyze_tm4_live.py'),
                                         '--runs', str(root/'runs'), '--raw', str(root/'raw'),
                                         '--out', str(report)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                verdict = json.loads(report.read_text())['verdicts']['prio5']
                audit = verdict['per_seed']['0']['integrity']['candidate_audit']
                outcomes[variant] = dict(cli_exit=result.returncode, adopt=verdict['adopt'],
                                         status=verdict['status'], audit=audit)
                if variant == 'valid':
                    self.assertIs(verdict['adopt'], True)
                    self.assertEqual(audit['status'], 'pass')
                else:
                    self.assertIsNone(verdict['adopt'])
                    self.assertIsNone(verdict['per_seed']['0']['gain_not_below_ctl']['pass'])
                    self.assertIsNone(verdict['per_seed']['0']['regression_strictly_smaller']['pass'])
                    self.assertNotEqual(audit['status'], 'pass')
                if variant in ('test_updates_no_events','test_actual_event'):
                    self.assertEqual(audit['status'], 'invalid')
                if variant in ('missing_events', 'wrong_version', 'wrong_metric_version', 'missing_first', 'missing_join'):
                    self.assertEqual(audit['status'], 'insufficient')
        RESULTS['cli_audit'] = outcomes

    def test_known_resource_failure_dominates_invalid_quality(self):
        from scripts.s6_analyze_tm4_live import frame_values, adoption_checks
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);fixture(root, 'missing_events')
            per={}
            for arm in ('ctl','prio5'):
                for seed in (0,1):
                    value=frame_values(root/'runs'/f'tm4_{arm}_s{seed}')
                    value['throughput_p10']=25 if arm=='ctl' else 24
                    per[(arm,seed)]=value
            verdict=adoption_checks(per)['prio5']
            self.assertIs(verdict['adopt'],False)
            self.assertEqual(verdict['status'],'rejected')

    def test_real_lifecycle_emitter_shared_a3(self):
        from utils.frame_lifecycle import FrameLifecycle
        from scripts.s6_verify_tm1_acceptance import check_a3
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);run=root/'run';run.mkdir();reload=root/'reload'
            tracker=FrameLifecycle(run/'frame_lifecycle.csv',run_id='actual-emitter')
            class Camera:
                def __init__(self, uid, md5):
                    self.uid, self.image_md5 = uid, md5
            train=Camera(1,'a'*32)
            test=Camera(2,'b'*32)
            tracker.note_entry(train,1);tracker.note_holdout(test,1)
            tracker.note_selected(train,2);tracker.note_updated(train,2)
            tracker.note_exit(train,3);tracker.note_updated(train,4);tracker.close()
            life=read(run/'frame_lifecycle.csv')
            write(run/'eval_frames.csv',[dict(r,phase='final',iteration=4,psnr=20) for r in life])
            write(reload/'eval_frames.csv',[dict(r,phase='reload',iteration=4,psnr=20) for r in life])
            write(root/'uids.csv',life)
            result=check_a3(str(run),str(reload),str(root/'uids.csv'))
            self.assertTrue(result['pass'],result)
            self.assertEqual(result['event_format'],'lifecycle_events_v1')
            self.assertEqual(result,audit_run_integrity(run,reload_dir=reload,archived_uid_map=root/'uids.csv'))
            RESULTS['real_lifecycle_shared_a3']=result


class ProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import scripts.test_tmr_r2 as r2
        import scene
        import replay_bridge
        cls.r2=r2;cls.scene=scene;cls.replay=replay_bridge
        r2.Tests.setUpClass()
        r2.ts._install_offline_rospy_fallbacks()

    @classmethod
    def tearDownClass(cls):
        cls.r2.Tests.tearDownClass()

    def startup(self, directory, branch='replay', restored=True, freeze=True,
                eval_only=False, lockfree=False, source=None):
        """Execute actual training() until real Provider + first input complete.

        Camera transport/logger/ROS publishers are fixtures. Checkpoint loading,
        model.restore, both point Providers, queue thread and NPZ input are real.
        A witness stops before render/training; no optimizer step is run here.
        """
        import queue
        import threading
        from unittest import mock
        import numpy as np
        import torch
        r2=self.r2;ts=r2.ts
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
        m=source or r2.model()
        m.merge_cycle_id=8;m.merge_densify_since_call=2;m.merge_last_boundary=700
        checkpoint=directory/'checkpoint.pth'
        if restored:torch.save((m.capture(),713),checkpoint)
        xyz=np.array([[9.,9.,9.],[10.,10.,10.]],dtype=np.float32)
        cloud=dict(xyz=xyz,rgb=np.ones((2,3),np.float32)*.4,
                   normals=np.zeros((2,3),np.float32),ts=1.)
        np.savez(directory/'cloud.npz',**cloud)
        (directory/'manifest.jsonl').write_text(json.dumps({'type':'pointcloud','path':'cloud.npz'})+'\n')
        args=SimpleNamespace(offline_replay_dir=str(directory) if branch=='replay' else '',
                             fx=32.,fy=32.,cx=16.,cy=12.,img_width=32,img_height=24,
                             calib_yaml='',window_size=32,test_every=0,max_pose_step_m=0.,
                             max_pose_rot_deg=0.,lidar_depth_max_dt=.2,
                             freeze_map_after_bootstrap=freeze,eval_only=eval_only,
                             disable_pointcloud_sampling=True,pointcloud_voxel_size=.05,
                             pointcloud_near_keep_prob=1.,pointcloud_mid_keep_prob=1.,
                             pointcloud_far_keep_prob=1.,pointcloud_gray_keep_prob=1.,
                             pointcloud_gray_std_thresh=.02,use_vectorized_dedup=False,
                             use_exact_vectorized_dedup=False,lockfree_dedup=lockfree)
        for key,value in vars(r2.options()).items():
            if not hasattr(args,key):setattr(args,key,value)
        # Online extension buffers 500 points before committing. Preserve that
        # policy and use enough distinct points to actually exercise the append.
        if branch=='online' and not freeze and not eval_only and restored:
            xyz=np.stack((np.arange(500,dtype=np.float32)+9.,np.ones(500)*9.,np.ones(500)*9.),axis=1).astype(np.float32)
            cloud=dict(xyz=xyz,rgb=np.ones((500,3),np.float32)*.4,
                       normals=np.zeros((500,3),np.float32),ts=1.)
        q=queue.Queue();q.put(dict(cloud,count=len(xyz)))
        bridge=SimpleNamespace(pointcloud_queue=q,keyframe_queue=queue.Queue())
        cameras=SimpleNamespace(cameras_extent=1.,get_test_cameras=lambda:[])
        captured={}
        class StopStartup(Exception):pass
        real_replay=self.replay.ReplayPointCloudProvider
        class ReplayWitness(real_replay):
            def __init__(inner,*a,**kw):
                captured['kwargs']=kw.copy()
                super().__init__(*a,**kw);captured['provider']=inner
            def wait_for_init(inner,timeout=0):
                raise StopStartup()
        real_online=self.scene.PointCloudProvider
        class OnlineWitness(real_online):
            def __init__(inner,*a,**kw):
                captured['kwargs']=kw.copy();inner.done=threading.Event()
                # Test fixture has two points for bootstrap/freeze cases.
                kw['min_new_points']=1
                super().__init__(*a,**kw);captured['provider']=inner
            def _process_cloud(inner,pc):
                try:return super()._process_cloud(pc)
                finally:inner.done.set()
            def wait_for_init(inner,timeout=0):
                if not inner.done.wait(5):raise AssertionError('first cloud not processed')
                if 'last_error' in inner._stats:raise AssertionError(inner._stats['last_error'])
                raise StopStartup()
        with mock.patch.object(ts,'prepare_output_and_logger',return_value=None), \
             mock.patch.object(ts,'_peek_replay_input_size',return_value=None), \
             mock.patch.object(ts,'replay_keyframe_time_range',return_value=None), \
             mock.patch.object(ts,'ReplayCameraProvider',return_value=cameras), \
             mock.patch.object(ts,'CameraProvider',return_value=cameras), \
             mock.patch.object(ts,'SLAMDataBridge',return_value=bridge), \
             mock.patch.object(ts.rospy,'init_node',create=True), \
             mock.patch.object(ts.rospy,'Publisher',create=True), \
             mock.patch.object(ts,'ReplayPointCloudProvider',ReplayWitness), \
             mock.patch.object(ts,'PointCloudProvider',OnlineWitness):
            try:
                with self.assertRaises(StopStartup):
                    ts.training(SimpleNamespace(model_path=str(directory),sh_degree=1),r2.options(),
                                SimpleNamespace(),[],[],[],str(checkpoint) if restored else None,args)
            finally:
                if branch=='online' and 'provider' in captured:captured['provider'].shutdown()
        provider=captured['provider']
        self.assertEqual(captured['kwargs']['model_initialized'],restored)
        return m,provider.gaussians,provider,cloud

    def test_training_resume_freeze_and_eval(self):
        r2=self.r2
        records=[]
        for branch in ('replay','online'):
            for eval_only in (False,True):
                for lockfree in ((False,True) if branch=='online' else (False,)):
                    with self.subTest(branch=branch,eval_only=eval_only,lockfree=lockfree), tempfile.TemporaryDirectory() as d:
                        # eval_only freezes even when the user omitted freeze.
                        m,restored,provider,_=self.startup(d,branch,freeze=not eval_only,
                                                         eval_only=eval_only,lockfree=lockfree)
                        r2.compare(m,restored)
                        self.assertTrue(provider.is_initialized())
                        optimizer_id=id(restored.optimizer)
                        # Next due tick is the same cycle and same Adam result.
                        import torch
                        mask=torch.ones(len(m._xyz),dtype=torch.bool)
                        a=r2.ts._run_scheduled_gaussian_merge(m,r2.scheduler(every=3),mask,800,Path(d)/'control.csv',100)
                        b=r2.ts._run_scheduled_gaussian_merge(restored,r2.scheduler(every=3),mask,800,Path(d)/'resumed.csv',100)
                        self.assertEqual(a,b);r2.compare(m,restored)
                        self.assertEqual(id(restored.optimizer),optimizer_id)
                        records.append(dict(branch=branch,eval_only=eval_only,lockfree=lockfree,
                                            points_before=4,cycle_before=8,remainder_before=2,
                                            cycle_after=restored.merge_cycle_id,
                                            remainder_after=restored.merge_densify_since_call,
                                            due_rows_equal=True,all_parameters_adam_stats_equal=True))
        RESULTS['actual_training_resume_freeze_eval']=records

    def test_training_resume_extends_without_rebootstrap(self):
        import torch
        from utils.graphics_utils import BasicPointCloud
        r2=self.r2;records=[]
        for branch,lockfree in [('replay',False),('online',False),('online',True)]:
            with self.subTest(branch=branch,lockfree=lockfree),tempfile.TemporaryDirectory() as d:
                m,resumed,provider,cloud=self.startup(d,branch,freeze=False,lockfree=lockfree)
                m.extend_xyz(BasicPointCloud(points=cloud['xyz'],colors=cloud['rgb'],normals=cloud['normals']),1.,r2.options())
                r2.compare(m,resumed)
                self.assertEqual(resumed.merge_cycle_id,8)
                self.assertEqual(resumed.merge_densify_since_call,2)
                mask=torch.ones(len(m._xyz),dtype=torch.bool)
                a=r2.ts._run_scheduled_gaussian_merge(m,r2.scheduler(every=3),mask,800,Path(d)/'ctl.csv',100)
                b=r2.ts._run_scheduled_gaussian_merge(resumed,r2.scheduler(every=3),mask,800,Path(d)/'resume.csv',100)
                self.assertEqual(a,b);r2.compare(m,resumed)
                records.append(dict(branch=branch,lockfree=lockfree,appended=len(cloud['xyz']),
                                    parameters_adam_stats_and_due_merge_equal=True))
        RESULTS['actual_training_resume_extend']=records

    def test_training_fresh_bootstrap_and_old_checkpoint_rejection(self):
        import torch
        r2=self.r2
        for branch in ('replay','online'):
            with self.subTest(branch=branch), tempfile.TemporaryDirectory() as d:
                _,fresh,provider,_=self.startup(d,branch,restored=False,freeze=True)
                self.assertEqual(len(fresh._xyz),2)
                self.assertEqual(fresh.merge_cycle_id,0)
                self.assertEqual(fresh.merge_densify_since_call,0)
                self.assertTrue(provider.is_initialized())
        with tempfile.TemporaryDirectory() as d:
            old=r2.model(False,False).capture()
            # Existing model contract: remove extension tail from new capture.
            old=old[:12]
            path=Path(d)/'old.pth';torch.save((old,10),path)
            restored=r2.GaussianModel(1)
            with self.assertRaisesRegex(ValueError,'checkpoint|stats|statistics'):
                r2.ts._restore_training_checkpoint(restored,str(path),r2.options())
        RESULTS['fresh_and_old_checkpoint']={'real_fresh_bootstrap_both':True,'old_gate_on_rejected':True}

    def test_fov_configuration_guard_before_streams(self):
        from unittest import mock
        ts=self.r2.ts
        def config(**kw):
            values=dict(use_fov_merge=True,merge_every=5,eval_only=False,
                        freeze_map_after_bootstrap=True,prune_dynamic_gaussians=False)
            values.update(kw);return SimpleNamespace(**values)
        options=SimpleNamespace(densify_from_iter=500,densify_until_iter=15000)
        for branch in ('replay','online'):
            args=config();args.offline_replay_dir='/does-not-exist' if branch=='replay' else ''
            with mock.patch.object(ts,'_peek_replay_input_size') as peek, \
                 mock.patch.object(ts,'SLAMDataBridge') as bridge, \
                 mock.patch.object(ts,'ReplayPointCloudProvider') as replay, \
                 mock.patch.object(ts,'PointCloudProvider') as online:
                with self.assertRaisesRegex(ValueError,'densify/prune'):
                    ts.training(None,options,None,[],[],[],None,args)
                for thing in (peek,bridge,replay,online):thing.assert_not_called()
        no_densify=SimpleNamespace(densify_from_iter=500,densify_until_iter=0)
        for args in (config(use_fov_merge=False),config(merge_every=0),config(eval_only=True)):
            ts._validate_fov_merge_configuration(options,args)
        ts._validate_fov_merge_configuration(no_densify,config())
        for args,reason in [(config(freeze_map_after_bootstrap=False),'append'),
                            (config(prune_dynamic_gaussians=True),'dynamic prune')]:
            with self.assertRaisesRegex(ValueError,reason):
                ts._validate_fov_merge_configuration(no_densify,args)
        # Same-size prune+append is explicitly guarded by enabled sources,
        # without ever inspecting a model length or current visibility mask.
        RESULT=dict(default_global_allowed=True,unsupported_fov_rejected_before_stream=True,
                    append_and_dynamic_rejected=True,no_topology_allowed=True,
                    inactive_merge_and_eval_allowed=True,equal_count_not_used=True)
        RESULTS['fov_startup_guard']=RESULT

    def test_actual_cli_fov_configuration_rejection(self):
        env=os.environ.copy()
        env['PYTHONPATH']=str(ROOT/'scripts/audit_geom_gate/rostub')+os.pathsep+str(ROOT)
        command=[sys.executable,'-B',str(ROOT/'train_slam.py'),'--use_fov_merge',
                 '--offline_replay_dir','/tmr-missing-stream','--model_path','/tmp/tmr-fov-never-created']
        completed=subprocess.run(command,capture_output=True,text=True,env=env)
        (OUT/'fov_cli_stderr.txt').write_text(completed.stderr)
        self.assertEqual(completed.returncode,2,completed.stderr)
        self.assertIn('render visibility has no topology mapping',completed.stderr)
        self.assertNotIn('FileNotFoundError',completed.stderr)
        RESULTS['fov_cli']={'exit_code':completed.returncode,'pre_input_configuration_error':True}

    def test_replay_prequential_resume_future_cloud_and_eval_freeze(self):
        import threading
        import numpy as np
        r2=self.r2
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            for name,ts in [('early',1.),('late',3.)]:
                np.savez(directory/(name+'.npz'),xyz=np.array([[9.+ts,9.,9.]],np.float32),
                         rgb=np.ones((1,3),np.float32)*.4,normals=np.zeros((1,3),np.float32),ts=ts)
            (directory/'manifest.jsonl').write_text(''.join(json.dumps(dict(type='pointcloud',idx=idx,path=name+'.npz'))+'\n' for idx,name in enumerate(('early','late'))))
            for freeze,eval_only in [(False,False),(True,False),(False,True)]:
                m=r2.model();m.merge_cycle_id=8;m.merge_densify_since_call=2
                args=r2.options();args.disable_pointcloud_sampling=True;args.freeze_map_after_bootstrap=freeze
                provider=self.replay.ReplayPointCloudProvider(str(directory),m,threading.Lock(),lambda:1.,r2.options(),args,
                    skip_bootstrap=eval_only,model_initialized=True,prequential_mode=True,first_camera_ts=2.)
                self.assertEqual(len(m._xyz),4 if freeze or eval_only else 5)
                provider.advance(4.)
                self.assertEqual(len(m._xyz),4 if freeze or eval_only else 6)
                self.assertEqual(m.merge_cycle_id,8);self.assertEqual(m.merge_densify_since_call,2)
        RESULTS['prequential_resume']={'initial_and_future_follow_extend_freeze_eval':True}


if __name__ == '__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--audit-only',action='store_true');parser.add_argument('--provider-only',action='store_true')
    parser.add_argument('--out',default=str(OUT/'integration_results.json'))
    args=parser.parse_args()
    suite=unittest.TestSuite()
    if not args.provider_only:suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(AuditTests))
    if not args.audit_only:
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(ProviderTests))
    runner=unittest.TextTestRunner(verbosity=2).run(suite)
    path=Path(args.out);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(dict(tests=runner.testsRun,failures=len(runner.failures),
                                    errors=len(runner.errors),skipped=len(runner.skipped),results=RESULTS),indent=2)+'\n')
    sys.exit(0 if runner.wasSuccessful() else 1)
