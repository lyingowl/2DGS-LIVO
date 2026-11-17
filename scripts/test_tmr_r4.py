#!/usr/bin/env python3
"""R4 CPU controlled production interfaces and service-adversary tests, no live run."""
import argparse
import io
from collections import Counter, OrderedDict
from contextlib import ExitStack
from copy import deepcopy
import json
import os
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as S
import unittest
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts/audit_geom_gate/rostub'),str(ROOT)]
os.environ.setdefault('MPLCONFIGDIR','/tmp/tmr-r4-mpl')
import numpy as np
import torch
from utils.tmr_flow import FlowLedger, SCHEMA, NS, assess, flow_integrity
OUT=ROOT/'output/s6/tmr_r4_delivery'


def bind_fixture(rows):
    # Trusted construction only; adversarial tests reindex WITHOUT this repair.
    rows[:]=[r for r in rows if r['stage']!='optimizer_step_verified']
    rows.sort(key=lambda r:r['monotonic_ns'])
    seq=0;completed=[];extra=[]
    for r in rows:
        if r['stage']=='optimizer_completed':
            seq+=1;r['rgb_update_seq']=seq;r['map_epoch']=seq;completed.append(r)
            r['step_token']='fixture-step:'+str(seq)
            extra.append(dict(schema=SCHEMA,event_id=0,stage='optimizer_step_verified',occurrence_id=None,clock='host_monotonic_ns',monotonic_ns=r['monotonic_ns']-1,step_token=r['step_token'],changed=True,before_digest='before:'+str(seq),after_digest='after:'+str(seq)))
        if r['stage']=='preview_published' and 'capture_id' not in r:
            capture=r['capture_monotonic_ns']
            state=max((x for x in completed if x['monotonic_ns']<=capture),key=lambda x:x['rgb_update_seq'],default=None)
            r['rgb_update_seq']=state['rgb_update_seq'] if state else 0
            r['map_epoch']=state['map_epoch'] if state else 0
            r['capture_id']='capture:'+str(len(extra))
            extra.append(dict(schema=SCHEMA,event_id=0,stage='state_captured',occurrence_id=None,clock='host_monotonic_ns',monotonic_ns=capture,capture_id=r['capture_id'],map_epoch=r['map_epoch'],rgb_update_seq=r['rgb_update_seq']))
            extra.append(dict(schema=SCHEMA,event_id=0,stage='preview_render_completed',occurrence_id=None,clock='host_monotonic_ns',monotonic_ns=r['render_complete_monotonic_ns'],capture_id=r['capture_id']))
    rows+=extra;rows.sort(key=lambda r:r['monotonic_ns'])
    selections={};captures={};renders={}
    for i,r in enumerate(rows):
        r['event_id']=i+1
        if r['stage']=='selected':selections[r['occurrence_id']]=r['event_id']
        if r['stage']=='optimizer_completed':
            r['participant_occurrence_ids']=[r['occurrence_id']]
            r['selection_event_ids']=[selections.get(r['occurrence_id'])]
            verified=next(x for x in rows if x['stage']=='optimizer_step_verified' and x['step_token']==r['step_token'])
            verified['participant_occurrence_ids']=r['participant_occurrence_ids'];verified['selection_event_ids']=r['selection_event_ids']
            r['optimizer_verification_event_id']=verified['event_id']
        if r['stage']=='state_captured':captures[r['capture_id']]=r['event_id']
        if r['stage']=='preview_render_completed':renders[r['capture_id']]=r['event_id']
        if r['stage']=='preview_published':
            r['capture_event_id']=captures[r['capture_id']]
            r['render_complete_event_id']=renders[r['capture_id']]


def fixture():
    rows=[]
    def add(stage,oid=None,t=0,**kw):
        rows.append(dict(schema=SCHEMA,event_id=len(rows)+1,stage=stage,occurrence_id=oid,
                         monotonic_ns=int(t*NS),clock='host_monotonic_ns',**kw))
    add('ready',t=0)
    for i in range(20):
        oid='rgb:%d'%i;t=6+i*.2
        for stage,dt in [('source_published',-.01),('rgb_received',0),('synced',.01),('enqueued',.02),('dequeued',.03),('accept_train',.04),('selected',.05)]:
            add(stage,oid,t+dt)
        add('optimizer_completed',oid,t+.1,completion_evidence='cuda_event_synchronize',finite_loss=True,effective_gradient=True,rgb_update_seq=i+1)
    for i in range(435):
        t=5.+(i+.5)/3
        add('preview_published',t=t,rgb_update_seq=i+1,map_epoch=i+1,capture_monotonic_ns=int((t-.1)*NS),render_complete_monotonic_ns=int((t-.01)*NS),bound_to_capture=True)
    for stage,dt in [('source_published',0),('rgb_received',.01),('synced',.02),('enqueued',.03),('dequeued',.04),('accept_train',.05),('selected',.06)]:
        add(stage,'warmup',1.+dt)
    for i in range(435):
        add('selected','warmup',5.+(i+.5)/3-.20001)
        add('optimizer_completed','warmup',5.+(i+.5)/3-.2,completion_evidence='cuda_event_synchronize',finite_loss=True,effective_gradient=True,rgb_update_seq=0)
    add('run_end',t=150.)
    # IDs ordered by timestamp emulate the production lock, stable ties preserved.
    rows.sort(key=lambda x:x['monotonic_ns'])
    bind_fixture(rows)
    context=dict(evidence_kind='synthetic_controlled',candidate_comparison=False,
                 resources=dict(no_oom=True,cache_limits_ok=True,single_inflight_ok=True,whole_card_peak_bytes=100,whole_card_total_bytes=200))
    return rows,context


class ServiceTests(unittest.TestCase):
    def save(self,name,result):
        (OUT/(name+'.json')).write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    def test_pass_fixture_not_measured(self):
        rows,ctx=fixture();r=assess(rows,ctx)
        self.assertTrue(r['realtime_pass']);self.assertFalse(r['measured_realtime'])
        self.assertEqual(len(r['preview']['rates_29_5s']),29)
        self.save('service_controlled_pass',r)
    def test_deadline_exact_and_no_completion(self):
        rows,ctx=fixture();done=next(r for r in rows if r['stage']=='optimizer_completed' and r['occurrence_id']=='rgb:0');recv=next(r for r in rows if r.get('occurrence_id')==done['occurrence_id'] and r['stage']=='rgb_received')
        done['monotonic_ns']=recv['monotonic_ns']+NS
        self.assertEqual(assess(rows,ctx)['checks']['train_timely']['numerator'],20)
        done['monotonic_ns']+=1
        self.assertEqual(assess(rows,ctx)['checks']['train_timely']['numerator'],19)
        for d in [r for r in rows if r['stage']=='optimizer_completed' and r['occurrence_id']!='warmup'][:2]:d['completion_evidence']='cpu_enqueue'
        r=assess(rows,ctx);self.assertFalse(r['checks']['train_timely']['value']);self.save('cpu_enqueue_not_completion',r)
    def test_uncompleted_and_empty(self):
        rows,ctx=fixture()
        for r in rows:
            if r['stage']=='optimizer_completed':r['stage']='skip';r['reason']='test_no_completion'
        result=assess(rows,ctx);self.assertFalse(result['checks']['train_timely']['value']);self.assertEqual(result['training']['completed_coverage'],0)
        self.save('uncompleted',result)
        rows=[r for r in rows if not r.get('occurrence_id')]
        for i,r in enumerate(rows):r['event_id']=i+1
        self.assertIsNone(assess(rows,ctx)['checks']['train_timely']['value'])
    def test_last_second_and_early_truncation(self):
        rows,ctx=fixture();template=[deepcopy(r) for r in rows if r.get('occurrence_id')=='rgb:0' and r['stage']!='optimizer_completed']
        for r in template:
            r['occurrence_id']='tail';r['monotonic_ns']+=int(143.5*NS)
        rows+=template;rows.sort(key=lambda x:x['monotonic_ns'])
        for i,r in enumerate(rows):r['event_id']=i+1
        result=assess(rows,ctx);self.assertEqual(len(result['training']['right_censored_last_second']),1);self.assertEqual(result['checks']['train_timely']['denominator'],20)
        end=next(r for r in rows if r['stage']=='run_end');end['monotonic_ns']=145*NS
        result=assess(rows,ctx);self.assertEqual(result['window']['elapsed_sec'],140.);self.assertIsNone(result['checks']['window']['value']);self.save('boundary_truncation',result)
    def test_repeated_stale_missing_and_boundary_gaps(self):
        rows,ctx=fixture()
        for r in rows:
            if r['stage']=='preview_published':r['rgb_update_seq']=1
        result=assess(rows,ctx);self.assertFalse(result['checks']['preview_rate']['value']);self.assertFalse(result['checks']['preview_freshness']['value'])
        rows,ctx=fixture()
        for r in rows:
            if r['stage']=='preview_published':r['capture_monotonic_ns']-=2*NS
        self.assertFalse(assess(rows,ctx)['checks']['preview_freshness']['value'])
        rows=[r for r in rows if r['stage']!='preview_published']
        for i,r in enumerate(rows):r['event_id']=i+1
        result=assess(rows,ctx);self.assertFalse(result['checks']['preview_rate']['value']);self.assertEqual(result['preview']['max_gap_sec'],145.)
        self.save('no_preview',result)
    def test_deleted_duplicate_unknown_clock(self):
        rows,ctx=fixture();rows.pop(4)
        self.assertFalse(assess(rows,ctx)['checks']['integrity']['value'])
        rows,ctx=fixture();rows[4]['event_id']=rows[3]['event_id']
        self.assertFalse(assess(rows,ctx)['checks']['integrity']['value'])
        rows,ctx=fixture();rows[4]['clock']='ros_time'
        self.assertFalse(assess(rows,ctx)['checks']['integrity']['value'])
        rows,ctx=fixture();rows=[r for r in rows if r['stage']!='source_published']
        for i,r in enumerate(rows):r['event_id']=i+1
        bind_fixture(rows)
        result=assess(rows,ctx);self.assertIsNone(result['checks']['integrity']['value']);self.save('old_log_unknown_upstream',result)
    def test_drop_and_acceptance_cannot_shrink_denominator(self):
        rows,ctx=fixture();ctx.update(candidate_comparison=True,control_accepted_ids=['rgb:%d'%i for i in range(30)])
        self.assertFalse(assess(rows,ctx)['checks']['accepted_protection']['value'])
        for r in rows:
            if r.get('occurrence_id')=='rgb:0' and r['stage']=='enqueued':r['stage']='drop_full'
        result=assess(rows,ctx);self.assertFalse(result['checks']['integrity']['value'])
        # Independent service failure dominates missing upstream evidence.
        rows,ctx=fixture();ctx['resources']={'no_oom':False}
        result=assess(rows,ctx);self.assertFalse(result['realtime_pass'])
    def test_preview_orphan_seq_stale_epoch_and_repeated(self):
        rows,ctx=fixture()
        for r in rows:
            if r['stage']=='preview_published':r['rgb_update_seq']+=100000
        result=assess(rows,ctx);self.assertEqual(result['preview']['effective_count'],0);self.assertFalse(result['checks']['preview_rate']['value'])
        rows,ctx=fixture()
        for r in rows:
            if r['stage']=='preview_published':r['map_epoch']=0
        result=assess(rows,ctx);self.assertEqual(result['preview']['effective_count'],0)
        self.save('preview_orphan_or_stale_epoch',result)

    def test_selection_and_capture_tampering_after_reindex(self):
        for stage in ('selected','state_captured','preview_render_completed'):
            rows,ctx=fixture();rows=[r for r in rows if r['stage']!=stage]
            for i,r in enumerate(rows):r['event_id']=i+1
            result=assess(rows,ctx);self.assertIsNot(result['realtime_pass'],True)
            self.save('delete_'+stage+'_reindexed',result)
        rows,ctx=fixture()
        for r in rows:
            if r['stage']=='preview_published':r['map_epoch']+=100000
        result=assess(rows,ctx);self.assertFalse(result['realtime_pass']);self.save('forged_publish_epoch',result)
        rows,ctx=fixture();capture=next(r for r in rows if r['stage']=='state_captured');capture['map_epoch']+=1
        self.assertFalse(assess(rows,ctx)['realtime_pass'])
        rows,ctx=fixture();capture=next(r for r in rows if r['stage']=='state_captured');capture.pop('map_epoch')
        self.assertFalse(assess(rows,ctx)['realtime_pass'])
        rows,ctx=fixture();duplicate=deepcopy(next(r for r in rows if r['stage']=='state_captured'));rows.append(duplicate);rows.sort(key=lambda r:r['monotonic_ns'])
        for i,r in enumerate(rows):r['event_id']=i+1
        self.assertFalse(assess(rows,ctx)['realtime_pass'])
    def test_mixed_participant_selection_joins(self):
        rows,ctx=fixture()
        # Later first-frame completion may represent effective gradients for two
        # accepted participants. Both selection parent IDs are mandatory.
        done=next(r for r in rows if r['stage']=='optimizer_completed' and r.get('occurrence_id')=='rgb:1')
        parents=[max((r for r in rows if r['stage']=='selected' and r['occurrence_id']==oid and r['monotonic_ns']<=done['monotonic_ns']),key=lambda r:r['event_id']) for oid in ('rgb:0','rgb:1')]
        done['participant_occurrence_ids']=['rgb:0','rgb:1'];done['selection_event_ids']=[r['event_id'] for r in parents]
        verified=next(r for r in rows if r['event_id']==done['optimizer_verification_event_id'])
        verified['participant_occurrence_ids']=done['participant_occurrence_ids'];verified['selection_event_ids']=list(done['selection_event_ids'])
        self.assertEqual(flow_integrity(rows)['status'],'complete')
        done['selection_event_ids'][0]=None
        self.assertEqual(flow_integrity(rows)['status'],'invalid')

    def test_source_complete_tap_eviction_is_unknown(self):
        rows,ctx=fixture()
        extra=[('source_published',7.),('rgb_received',7.01),('sync_observation_lost',7.02)]
        for stage,t in extra:
            rows.append(dict(schema=SCHEMA,event_id=0,stage=stage,occurrence_id='unpaired_source_complete',monotonic_ns=int(t*NS),clock='host_monotonic_ns',reason='tap_cache_eviction; not ATS evidence'))
        rows.sort(key=lambda r:r['monotonic_ns'])
        # IDs must be repaired as trusted construction BEFORE testing F3.
        bind_fixture(rows)
        result=assess(rows,ctx);self.assertEqual(result['integrity']['status'],'partial');self.assertIsNone(result['realtime_pass'])
        self.assertEqual(result['integrity']['per_occurrence']['unpaired_source_complete']['disposition'],'in_flight')
        self.save('source_complete_ATS_outcome_unknown',result)

    def test_quantile_29_zero_bins(self):
        rows,ctx=fixture();rows=[r for r in rows if r['stage'] not in ('preview_published','state_captured','preview_render_completed')];rows.pop()
        for i in range(29):
            for j in range(i):
                t=5.+i*5+(j+.5)*5/max(1,i)
                newseq=10000+len(rows)
                rows.append(dict(schema=SCHEMA,event_id=0,stage='selected',occurrence_id='warmup',monotonic_ns=int((t-.002)*NS),clock='host_monotonic_ns'))
                rows.append(dict(schema=SCHEMA,event_id=0,stage='optimizer_completed',occurrence_id='warmup',monotonic_ns=int((t-.001)*NS),clock='host_monotonic_ns',rgb_update_seq=newseq,map_epoch=0,completion_evidence='cuda_event_synchronize',finite_loss=True,effective_gradient=True))
                rows.append(dict(schema=SCHEMA,event_id=0,stage='preview_published',occurrence_id=None,monotonic_ns=int(t*NS),clock='host_monotonic_ns',rgb_update_seq=newseq,map_epoch=i,capture_monotonic_ns=int((t-.0005)*NS),render_complete_monotonic_ns=int((t-.0001)*NS),bound_to_capture=True))
        rows.append(dict(schema=SCHEMA,event_id=0,stage='run_end',occurrence_id=None,monotonic_ns=150*NS,clock='host_monotonic_ns'))
        rows.sort(key=lambda x:x['monotonic_ns'])
        for i,r in enumerate(rows):r['event_id']=i+1
        bind_fixture(rows)
        r=assess(rows,ctx);self.assertAlmostEqual(r['preview']['p10_hz'],.56);self.assertEqual(r['preview']['rates_29_5s'][0],0.)
        self.save('quantile_linear_29',r)


class ProductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack=ExitStack()
        for name in ('zeros','ones','empty','tensor','full'):
            original=getattr(torch,name)
            def cpu(*a,_original=original,**kw):
                if str(kw.get('device','')).startswith('cuda'):kw['device']='cpu'
                return _original(*a,**kw)
            cls.stack.enter_context(mock.patch.object(torch,name,cpu))
        cls.stack.enter_context(mock.patch.object(torch.Tensor,'cuda',lambda t,*a,**k:t))
        class Sub:
            def __init__(self,*a,**kw):self.callbacks=[]
            def registerCallback(self,f):self.callbacks.append(f)
            def signal(self,msg):
                for f in self.callbacks:f(msg)
        class ATS:
            def __init__(self,subs,**kw):self.subs=subs
            def registerCallback(self,f):self.callback=f
        cls.stack.enter_context(mock.patch.dict(sys.modules,{'message_filters':S(Subscriber=Sub,ApproximateTimeSynchronizer=ATS)}))
        import ros_bridge
        cls.bridge_class=ros_bridge.SLAMDataBridge
        import scene
        cls.scene=scene
    @classmethod
    def tearDownClass(cls):cls.stack.close()
    def bridge(self,name):
        root=OUT/name;root.mkdir(exist_ok=True)
        flow=FlowLedger(root)
        return self.bridge_class(flow=flow),flow
    def msgs(self,i):
        stamp=S(to_sec=lambda:float(i))
        image=S(header=S(stamp=stamp,frame_id='camera'),width=16,height=12,encoding='rgb8',step=48,data=np.full((12,16,3),i,dtype=np.uint8).tobytes())
        odom=S(header=S(stamp=stamp),pose=S(pose=S(position=S(x=0.,y=0.,z=0.),orientation=S(x=0.,y=0.,z=0.,w=1.))))
        return image,odom
    def send(self,b,i):
        im,od=self.msgs(i);b.img_sub.signal(im);b.odom_sub.signal(od);b.sync_callback(im,od)
    def wait(self,pred):
        until=time.monotonic()+3
        while time.monotonic()<until:
            if pred():return
            time.sleep(.01)
        self.fail('Provider did not reach controlled boundary')
    def test_bridge_full_flush_lowmotion_split_and_unknown(self):
        b,f=self.bridge('controlled_rgb')
        b.keyframe_queue=queue.Queue(maxsize=3)
        for i in range(1,5):self.send(b,i)
        p=self.scene.CameraProvider(b.keyframe_queue,str(OUT/'rgb_provider'),16,16,8,6,16,12,window_size=2,test_every=2,max_keyframe_age_sec=0,min_pose_step_m=0,min_pose_rot_deg=0,flow=f)
        try:
            self.wait(lambda:p._total_ingested==1)
            self.send(b,5);self.wait(lambda:p._total_ingested==2)
            p._min_pose_step_m=.1;p._min_pose_rot_deg=5
            self.send(b,6);self.wait(lambda:any(r['stage']=='policy_reject' for r in f.rows()))
            # Receive-only input stays in flight; bounded tap eviction observed separately.
            im,_=self.msgs(7);b.img_sub.signal(im)
        finally:p.shutdown()
        result=f.close({'evidence_kind':'controlled_bridge_provider'})
        self.assertEqual(result['integrity']['conservation_residual'],0)
        stages=[r['stage'] for r in f.rows()] if False else result['integrity']['per_occurrence']
        allstages=Counter(s for item in stages.values() for s in item['stages'])
        self.assertEqual(allstages['flush'],2);self.assertEqual(allstages['drop_full'],1)
        self.assertEqual(allstages['accept_train'],1);self.assertEqual(allstages['accept_test'],1)
        self.assertEqual(result['integrity']['status'],'partial')
    def test_real_receive_tap_eviction_late_sync_and_duplicate_header(self):
        b,f=self.bridge('source_complete_real_tap')
        messages=[];oids=[]
        for _ in range(65):
            image,odom=self.msgs(10);messages.append(image)
            oid=b._flow_receive('rgb',image);oids.append(oid)
            received=next(r for r in reversed(f.rows()) if r['stage']=='rgb_received')
            f.event('source_published',oid,at_ns=received['monotonic_ns']-1,evidence='controlled_source_fixture')
        self.assertEqual(len(set(oids)),65)
        self.assertEqual(len(b._flow_inputs),64)
        od=b._flow_receive('odom',odom)
        received=next(r for r in reversed(f.rows()) if r['stage']=='odom_received')
        f.event('source_published',od,at_ns=received['monotonic_ns']-1,evidence='controlled_source_fixture')
        # Actual callback after the receive index is lost has no invented join.
        b.sync_callback(messages[0],odom)
        rows=f.rows();self.assertTrue(any(r['stage']=='synced' and r.get('missing_receive_tap') for r in rows))
        audit=flow_integrity(rows)
        self.assertEqual(audit['status'],'partial');self.assertTrue(any('ATS disposition unknown' in r for r in audit['unknown']))
        self.assertEqual(audit['per_occurrence'][oids[0]]['disposition'],'in_flight')
        f.close({'evidence_kind':'controlled_receive_tap'})
    def test_gpu_observer_sync_before_credit(self):
        root=OUT/'gpu_observer_cpu_control';root.mkdir(exist_ok=True);f=FlowLedger(root)
        oid=f.new_occurrence('rgb');camera={'flow_occurrence_id':oid};marks=[]
        class Event:
            def record(self,stream):marks.append('record')
            def synchronize(self):marks.append('synchronized')
        model=S(get_xyz=torch.zeros(4,3),map_epoch=42,claim_optimizer_receipt=lambda *args:True)
        receipt=S(token='cpu-order-only-step',changed=True,before_digest='before',after_digest='after')
        for stage in ('source_published','rgb_received','synced','enqueued','dequeued','accept_train'):
            f.event(stage,oid)
        selected=f.event('selected',oid)
        with mock.patch.object(torch.cuda,'Event',Event),mock.patch.object(torch.cuda,'current_stream',lambda device:None):
            result=f.gpu_completed(camera,model,True,True,1,selected['event_id'],step_result=receipt)
            self.assertEqual(marks,['record','synchronized'])
            self.assertEqual(result['completion_evidence'],'cuda_event_synchronize')
            receipt=S(token='cpu-order-only-step-2',changed=True,before_digest='before',after_digest='after')
            f.gpu_completed(camera,model,False,False,2,selected['event_id'],step_result=receipt)
        self.assertEqual(sum(r['stage']=='optimizer_completed' for r in f.rows()),1)
        self.assertEqual(f.rgb_update_seq,1)
        captured=f.capture(model);rendered=f.render_completed(captured)
        f.event('preview_published',**captured,**rendered,bound_to_capture=True)
        audit=flow_integrity(f.rows());self.assertEqual(audit['status'],'complete')
        f.close({'evidence_kind':'CPU_mocked_cuda_event_order_only'})

    def test_cloud_real_sampling_gate_and_watermarks(self):
        b,f=self.bridge('controlled_cloud')
        cloud=S(header=S(stamp=S(to_sec=lambda:3.)),point_step=12,data=np.array([[0.,0.,1.],[1.,0.,1.]],dtype=np.float32).tobytes(),width=2,height=1,fields=[S(name='x',offset=0),S(name='y',offset=4),S(name='z',offset=8)])
        b.pc_callback(cloud);data=b.pointcloud_queue.get_nowait()
        model=S(_r4_flow=f,get_xyz=torch.zeros(4,3))
        with mock.patch.object(threading.Thread,'start',lambda self:None):
            p=self.scene.PointCloudProvider(queue.Queue(),model,threading.RLock(),lambda:1.,S(),min_new_points=1,model_initialized=True,enable_pointcloud_sampling=False,ema_loss_fn=lambda:1.)
        p._process_cloud(data)
        rows=f.rows();out=[r for r in rows if r['stage']=='cloud_outcome'];self.assertEqual(out[0]['reason'],'loss_gate')
        self.assertEqual([r['sampled_points'] for r in rows if r['stage']=='cloud_sampled'],[2])
        self.assertEqual(out[0]['sampled_points'],2)
        result=f.close({'evidence_kind':'controlled_cloud_provider'});self.assertEqual(result['integrity']['conservation_residual'],0)
    def test_r3_close_uses_captured_booleans(self):
        from utils.tmr_boundary import R3Probe
        def probe(checkpoints, targets=(120.0, 140.0)):
            p=object.__new__(R3Probe)
            p._closed=False;p._ambiguous_md5=set();p.targets=list(targets)
            p.manifest=dict(checkpoints=list(checkpoints))
            p.ledger=S(summary=lambda:{})
            p._write_manifest=lambda:None
            closed=S(close=lambda:None)
            p.events=p.measurements=p.attempts=p.ledger_close=p.history=closed
            p.ledger.close=closed.close
            return p
        missing=probe([dict(captured=False),dict(captured=False)])
        missing.close()
        self.assertFalse(missing.manifest['checkpoint_captured'])
        self.assertFalse(missing.manifest['all_target_barriers_captured'])
        partial=probe([dict(captured=True),dict(captured=False)])
        partial.close()
        self.assertTrue(partial.manifest['checkpoint_captured'])
        self.assertFalse(partial.manifest['all_target_barriers_captured'])
        empty=probe([])
        empty.close()
        self.assertFalse(empty.manifest['checkpoint_captured'])
        self.assertFalse(empty.manifest['all_target_barriers_captured'])
        full=probe([dict(captured=True),dict(captured=True)])
        full.close()
        self.assertTrue(full.manifest['checkpoint_captured'])
        self.assertTrue(full.manifest['all_target_barriers_captured'])

    def test_pending_stop_reject_is_emitted_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'stop_once'
            f=FlowLedger(root)
            f.bind_common_deadline(time.monotonic_ns()-2*NS, 0.0,
                                   target_progress_sec=1.0, rate=1.0)
            with mock.patch.object(threading.Thread,'start',lambda self:None):
                p=self.scene.CameraProvider(queue.Queue(),str(root),16,16,8,6,16,12,
                                            window_size=2,test_every=2,
                                            max_keyframe_age_sec=0,
                                            min_pose_step_m=0,min_pose_rot_deg=0,flow=f)
            p._r3_pending_kf={'flow_occurrence_id':'run:rgb:10976'}
            # Real production ingest loop; with the fix it emits one terminal
            # policy_reject for the retained pending occurrence and returns.
            p._ingest_loop_impl()
            rows=f.rows()
            rejects=[r for r in rows if r['stage']=='policy_reject'
                     and r.get('occurrence_id')=='run:rgb:10976']
            self.assertEqual(len(rejects),1)
            self.assertEqual(rejects[0].get('reason'),'measurement_budget_end')
            self.assertIsNone(p._r3_pending_kf)
            p._stop_event.set()

    def test_r3_ready_budget_binding(self):
        from utils.tmr_boundary import R3Probe
        def probe(wall, config):
            p=object.__new__(R3Probe);p.wall_budget_sec=wall;p.started_monotonic_ns=5*NS
            p.config=config;p.manifest={};p._write_manifest=lambda:None
            return p
        # Legacy manifest: no explicit field -> 150 s accepted.
        p=probe(150.,{})
        p.bind_r4_ready(15*NS)
        self.assertEqual(p.ready_monotonic_ns,15*NS);self.assertEqual(p.manifest['startup_elapsed_sec'],10.)
        self.assertIn('ready+150.000000000s',p.manifest['wall_budget_semantics'])
        with self.assertRaisesRegex(ValueError,'150.000000000'):probe(140.,{}).bind_r4_ready(20*NS)
        # Explicit 160 s deadline -> wall 160 accepted; mismatched 170 rejected.
        p=probe(160.,{'deadline_offset_sec':160.})
        p.bind_r4_ready(15*NS)
        self.assertEqual(p.ready_monotonic_ns,15*NS)
        self.assertIn('ready+160.000000000s',p.manifest['wall_budget_semantics'])
        with self.assertRaisesRegex(ValueError,'160.000000000'):probe(170.,{'deadline_offset_sec':160.}).bind_r4_ready(20*NS)

    def test_r3_explicit_wall_budget_validation(self):
        from utils.tmr_boundary import expected_r3_wall_budget_sec
        self.assertEqual(expected_r3_wall_budget_sec({}),150.)
        self.assertEqual(expected_r3_wall_budget_sec({'deadline_offset_sec':160.}),160.)
        for bad in (0,-1,float('nan'),float('inf'),'x',None):
            with self.assertRaises(ValueError):expected_r3_wall_budget_sec({'deadline_offset_sec':bad})

    def test_r3_explicit_wall_poll_not_early(self):
        import utils.tmr_boundary as tb
        p=object.__new__(tb.R3Probe)
        p.common_deadline_ns=None;p.before_terminal=None;p.map_lock=threading.RLock()
        p.stop_gate=None;p.terminal_enabled=False;p.frozen=False;p.pending_topics=set()
        p.targets=[140.0];p.target_index=0;p.wall_budget_sec=160.;p.ready_monotonic_ns=0
        p.started_monotonic_ns=0;p.manifest={};p.model=S(map_epoch=0)
        p._event=lambda *a,**k:None;p._write_manifest=lambda:None
        with mock.patch.object(tb.time,'monotonic_ns',lambda:int(150.5*NS)):
            self.assertIsNone(p.poll_checkpoint());self.assertFalse(p.frozen)
        with mock.patch.object(tb.time,'monotonic_ns',lambda:int(160.0*NS)):
            self.assertEqual(p.poll_checkpoint(),[]);self.assertTrue(p.frozen)
            self.assertIn('diagnostic wall budget',p.manifest['stop_status'])


if __name__=='__main__':
    from collections import Counter
    parser=argparse.ArgumentParser();parser.add_argument('--out',default=str(OUT));args=parser.parse_args();OUT=Path(args.out);OUT.mkdir(parents=True,exist_ok=True)
    suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromTestCase(ServiceTests),unittest.defaultTestLoader.loadTestsFromTestCase(ProductionTests)])
    buffer=io.StringIO()
    result=unittest.TextTestRunner(stream=buffer,verbosity=2).run(suite)
    (OUT/'unittest.log').write_text(buffer.getvalue())
    print(buffer.getvalue())
    (OUT/'test_results.json').write_text(json.dumps(dict(tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped)),indent=2)+'\n')
    sys.exit(not result.wasSuccessful())
