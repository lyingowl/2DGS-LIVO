#!/usr/bin/env python3
"""R2 real GaussianModel lifecycle + real scheduled merge/CSV CPU regressions.

Only device transfers and KNN's CUDA distance calculation (append fixture) are
substituted. Adam, append/prune/clone/split/merge/capture/restore are production.
The pre-task source is an immutable oracle for both-gates-OFF compatibility.
"""
import argparse
import copy
import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts/audit_geom_gate/rostub'), str(ROOT)]
os.environ.setdefault('MPLCONFIGDIR', '/tmp/tmr-r2-mpl')
import numpy as np
import torch
import train_slam as ts
import scene.gaussian_model as gm
from scene.gaussian_model import GaussianModel
from utils.graphics_utils import BasicPointCloud

RESULTS = {}
BASELINE = ROOT / 'output/s6/tmr_r2_delivery/baseline/scene/gaussian_model.py'


def options(merge=True, screen=True):
    return SimpleNamespace(percent_dense=.1, position_lr_init=.001,
                           position_lr_final=.0001, position_lr_delay_mult=.01,
                           position_lr_max_steps=1000, feature_lr=.001,
                           opacity_lr=.001, scaling_lr=.001, rotation_lr=.001,
                           merge_pre_densify_stats=merge,
                           screen_prune_pre_densify_radii=screen, use_masked_adam=False)


def scheduler(fov=False, every=1):
    return SimpleNamespace(merge_every=every, use_fov_merge=fov,
                           min_visible_gaussians_for_merge=2, merge_voxel_size=1.,
                           merge_grad_threshold=.1, merge_min_group_points=2,
                           merge_radius_scale=1.5, merge_max_spread_ratio=.75,
                           merge_debug=False, merge_normal_threshold=0.,
                           merge_avg_attributes=False, merge_reset_momentum=False)


def model(merge=True, screen=True, cls=GaussianModel):
    m = cls(1)
    for name, tensor in {
        '_xyz': torch.tensor([[.1,.1,.1],[.11,.1,.1],[.12,.1,.1],[2.1,.1,.1]]),
        '_features_dc': torch.arange(12).reshape(4,1,3).float()/12,
        '_features_rest': torch.ones(4,3,3)*.01,
        '_scaling': torch.log(torch.tensor([[.02,.02],[.03,.03],[.2,.2],[.04,.04]])),
        '_rotation': torch.tensor([[1.,0,0,0]]*4),
        '_opacity': torch.zeros(4,1),
    }.items():
        setattr(m, name, torch.nn.Parameter(tensor.clone()))
    m.spatial_lr_scale=1.
    m.training_setup(options(merge,screen))
    m.max_radii2D=torch.tensor([3.,30.,7.,9.])
    # Non-empty Adam state so append/prune/resume exercise real momentum maps.
    sum((p*p).sum() for group in m.optimizer.param_groups for p in group['params']).backward()
    m.optimizer.step(); m.optimizer.zero_grad(set_to_none=True)
    if merge:
        m.merge_grad_accum[:]=torch.tensor([[.01],[.02],[.03],[.04]])
        m.merge_grad_denom[:]=torch.tensor([[1.],[2.],[3.],[4.]])
    return m


def merge(m, iteration=10, mask=None, **kw):
    params=dict(voxel_size=1.,grad_threshold=.1,min_group_points=2,
                radius_scale=1.5,max_spread_ratio=.75,reset_momentum=False,
                visible_mask=mask,boundary_iteration=iteration)
    params.update(kw)
    return m.merge_close_points(**params)


def serialize(m):
    buf=io.BytesIO(); torch.save(m.capture(),buf); buf.seek(0)
    return torch.load(buf,weights_only=False)


def compare(a,b,include_stats=True):
    for key in ('_xyz','_features_dc','_features_rest','_scaling','_rotation','_opacity',
                'xyz_gradient_accum','denom','max_radii2D'):
        torch.testing.assert_close(getattr(a,key),getattr(b,key),rtol=0,atol=0,equal_nan=True)
    if include_stats:
        for key in ('merge_grad_accum','merge_grad_denom','prune_radii'):
            x,y=getattr(a,key),getattr(b,key)
            if x is None or y is None:
                assert x is y,key
            else: torch.testing.assert_close(x,y,rtol=0,atol=0,equal_nan=True)
        for key in ('merge_cycle_id','merge_last_boundary','merge_densify_since_call'):
            assert getattr(a,key)==getattr(b,key),key
    sa,sb=a.optimizer.state_dict(),b.optimizer.state_dict()
    assert sa['param_groups']==sb['param_groups']
    for key,state in sa['state'].items():
        for name,value in state.items():
            torch.testing.assert_close(value,sb['state'][key][name],rtol=0,atol=0,equal_nan=True)


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.patchers=[]
        for name in ('zeros','ones','empty','tensor','full'):
            original=getattr(torch,name)
            def cpu(*args,_orig=original,**kwargs):
                if str(kwargs.get('device','')).startswith('cuda'): kwargs['device']='cpu'
                return _orig(*args,**kwargs)
            cls.patchers.append(mock.patch.object(torch,name,cpu))
        cls.patchers.append(mock.patch.object(torch.Tensor,'cuda',lambda t,*a,**k:t))
        cls.patchers.append(mock.patch.object(gm,'distCUDA2',lambda xyz:torch.full((len(xyz),),.01)))
        for p in cls.patchers:p.start()

    @classmethod
    def tearDownClass(cls):
        for p in reversed(cls.patchers):p.stop()

    def test_mixed_unobserved_entire_voxel(self):
        m=model(); m.merge_grad_denom[2]=0
        before=m._xyz.detach().clone()
        row=merge(m)
        self.assertEqual(row['n_groups'],2)
        self.assertEqual(row['n_reject_unobserved'],1)
        self.assertEqual(row['n_merged_groups'],0)
        self.assertTrue(torch.equal(m._xyz,before))
        RESULTS['mixed_group']=row

    def test_empty_rejected_insufficient_success_cycles(self):
        rows=[]
        for name in ('empty','high_grad','insufficient','success','fov_none'):
            m=model(); m.merge_grad_accum.fill_(5)
            kwargs={}
            if name=='empty':kwargs['mask']=torch.zeros(4,dtype=torch.bool)
            elif name=='insufficient':kwargs['min_group_points']=20
            elif name=='success':m.merge_grad_accum.fill_(.01)
            if name=='fov_none':
                row=m.merge_close_points_FOV(1.,.1,2,1.5,.75,False,boundary_iteration=20)
            else:row=merge(m,iteration=20,**kwargs)
            self.assertEqual(m.merge_cycle_id,1)
            self.assertEqual(m.merge_last_boundary,20)
            self.assertEqual(int(m.merge_grad_accum.count_nonzero()),0)
            self.assertEqual(int(m.merge_grad_denom.count_nonzero()),0)
            self.assertEqual(row['n_merged_groups'],int(name=='success'))
            rows.append(dict(row,case=name))
        RESULTS['cycles']=rows

    def test_next_cycle_not_polluted(self):
        m=model(); m.merge_grad_accum.fill_(99)
        self.assertEqual(merge(m)['n_merged_groups'],0)
        view=torch.zeros(4,3,requires_grad=True); view.grad=torch.ones(4,3)*.001
        m.add_densification_stats(view,torch.ones(4,dtype=torch.bool))
        row=merge(m,iteration=30)
        self.assertEqual(row['n_merged_groups'],1)
        self.assertEqual(row['cycle_id'],1)
        self.assertEqual(row['previous_boundary'],10)
        RESULTS['next_cycle']=row

    def test_append_prune_clone_split_mapping(self):
        m=model(); old=m.merge_grad_accum.clone(); old_d=m.merge_grad_denom.clone()
        m.prune_radii=m.max_radii2D.clone()
        pcd=BasicPointCloud(points=np.array([[4.,0,0]],np.float32),
                            colors=np.array([[.3,.4,.5]],np.float32),
                            normals=np.zeros((1,3),np.float32))
        m.extend_xyz(pcd,1.,options())
        torch.testing.assert_close(m.merge_grad_accum,torch.cat((old,torch.zeros(1,1))))
        torch.testing.assert_close(m.merge_grad_denom,torch.cat((old_d,torch.zeros(1,1))))
        torch.testing.assert_close(m.prune_radii,torch.tensor([3.,30.,7.,9.,0.]))
        mask=torch.tensor([False,True,False,False,False]); m.prune_points(mask)
        torch.testing.assert_close(m.merge_grad_accum,torch.tensor([[.01],[.03],[.04],[0.]]))
        m.densify_and_clone(torch.tensor([[1.],[0.],[0.],[0.]]),.5,1.)
        torch.testing.assert_close(m.merge_grad_accum,torch.tensor([[.01],[.03],[.04],[0.],[.01]]))
        torch.testing.assert_close(m.prune_radii,torch.tensor([3.,7.,9.,0.,0.]))
        torch.manual_seed(10)
        m.densify_and_split(torch.tensor([[0.],[1.],[0.],[0.],[0.]]),.5,1.)
        torch.testing.assert_close(m.merge_grad_accum,torch.tensor([[.01],[.04],[0.],[.01],[.03],[.03]]))
        torch.testing.assert_close(m.merge_grad_denom,torch.tensor([[1.],[4.],[0.],[1.],[3.],[3.]]))
        torch.testing.assert_close(m.prune_radii,torch.tensor([3.,9.,0.,0.,0.,0.]))
        for key in ('xyz_gradient_accum','denom','max_radii2D','merge_grad_accum','merge_grad_denom','prune_radii'):
            self.assertEqual(len(getattr(m,key)),len(m._xyz))
        RESULTS['propagation']={'n_final':len(m._xyz),'accum':m.merge_grad_accum.tolist(),
                                'denom':m.merge_grad_denom.tolist(),'radii':m.prune_radii.tolist()}

    def test_radii_snapshot_screen_prune(self):
        m=model(); m._scaling.data.fill_(np.log(.02))
        row=m.densify_and_prune(100.,.01,10.,20)
        self.assertEqual(row['n_prune_screen'],1)
        self.assertEqual(len(m._xyz),3)
        self.assertIsNone(m.prune_radii)
        torch.testing.assert_close(m.merge_grad_accum,torch.tensor([[.01],[.03],[.04]]))
        RESULTS['screen_prune']=row

    def test_resume_mid_cycle_and_post_merge(self):
        # Mid-cycle checkpoint before a successful merge must make the same
        # structural decision, including optimizer momentum slicing/appending.
        initial=model(); initial.merge_densify_since_call=2
        resumed=GaussianModel(1); resumed.restore(serialize(initial),options())
        self.assertEqual(merge(initial,10),merge(resumed,10))
        compare(initial,resumed)
        m=model(); merge(m)
        m.merge_grad_accum.fill_(.01); m.merge_grad_denom.fill_(1)
        m.prune_radii=torch.arange(len(m._xyz)).float()
        m.merge_densify_since_call=2
        restored=GaussianModel(1); restored.restore(serialize(m),options())
        compare(m,restored)
        # Independent state storage after restore.
        restored.merge_grad_accum[0]=.02
        self.assertEqual(float(m.merge_grad_accum[0]),float(torch.tensor(.01)))
        restored.merge_grad_accum[0]=.01
        self.assertEqual(merge(m,40),merge(restored,40)); compare(m,restored)
        again=GaussianModel(1); again.restore(serialize(m),options()); compare(m,again)
        RESULTS['resume']={'cycle':m.merge_cycle_id,'boundary':m.merge_last_boundary,
                           'optimizer_states':len(m.optimizer.state),'exact':True}

    def test_old_checkpoint_on_refused_off_compatible(self):
        m=model(False,False); old=serialize(m)[:12]
        for a,b in ((True,False),(False,True),(True,True)):
            with self.assertRaisesRegex(ValueError,'lacks continuous'):
                GaussianModel(1).restore(old,options(a,b))
        restored=GaussianModel(1); restored.restore(old,options(False,False)); compare(m,restored)
        corrupt=list(serialize(model())); corrupt[12]['merge_grad_accum']=torch.zeros(1,1)
        with self.assertRaisesRegex(ValueError,'invalid checkpoint'):
            GaussianModel(1).restore(corrupt,options())
        version=list(serialize(model())); version[12]['stats_version']='future'
        with self.assertRaisesRegex(ValueError,'version'):
            GaussianModel(1).restore(version,options())

    def test_visible_mask_and_exception_abort(self):
        m=model(); original=m.merge_grad_accum.clone()
        for mask in (torch.ones(2,dtype=torch.bool),torch.ones(4,1,dtype=torch.bool),torch.ones(4)):
            with self.assertRaisesRegex(RuntimeError,'visible_mask'):merge(m,mask=mask)
        with mock.patch.object(m,'append_merged_points',side_effect=RuntimeError('injected write failure')):
            with self.assertRaisesRegex(RuntimeError,'write failure'):merge(m)
        self.assertEqual(m.merge_cycle_id,0)
        self.assertIsNone(m.merge_last_boundary)
        torch.testing.assert_close(m.merge_grad_accum,original)

    def test_schedule_log_resume_and_fail_propagation(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'merge.csv'; m=model(); args=scheduler(every=3)
            self.assertIsNone(ts._run_scheduled_gaussian_merge(m,args,None,100,path,100))
            restored=GaussianModel(1); restored.restore(serialize(m),options())
            self.assertIsNone(ts._run_scheduled_gaussian_merge(restored,args,None,200,path,100))
            row=ts._run_scheduled_gaussian_merge(restored,args,None,300,path,100)
            self.assertEqual(row['n_removed'],3);self.assertEqual(row['n_appended'],1)
            self.assertEqual(restored.merge_densify_since_call,0)
            rows=list(csv.DictReader(path.open()))
            self.assertEqual(int(rows[0]['boundary_iteration']),300)
            args=scheduler(fov=True); restored.merge_grad_accum.fill_(100)
            row=ts._run_scheduled_gaussian_merge(restored,args,torch.zeros(len(restored._xyz),dtype=torch.bool),400,path,100)
            self.assertEqual(row['skip_reason'],'insufficient_visible')
            self.assertEqual(restored.merge_cycle_id,2)
            self.assertEqual(int(restored.merge_grad_accum.count_nonzero()),0)
            with self.assertRaisesRegex(RuntimeError,'visible_mask'):
                ts._run_scheduled_gaussian_merge(restored,args,torch.zeros(999,dtype=torch.bool),500,path,100)
            with mock.patch.object(restored,'merge_close_points_FOV',side_effect=RuntimeError('fatal')):
                with self.assertRaisesRegex(RuntimeError,'fatal'):
                    ts._run_scheduled_gaussian_merge(restored,args,torch.ones(len(restored._xyz),dtype=torch.bool),600,path,100)
            RESULTS['schedule_log']=list(csv.DictReader(path.open()))

    def test_rejection_union_not_sum(self):
        m=model();m.merge_grad_denom[2]=0
        row=merge(m,min_group_points=10)
        self.assertEqual(row['n_reject_union'],2)
        self.assertEqual(row['n_reject_size'],2)
        self.assertEqual(row['n_reject_unobserved'],1)
        RESULTS['overlap']=row

    def test_both_off_exact_baseline(self):
        spec=importlib.util.spec_from_file_location('tmr_r2_baseline',BASELINE)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with mock.patch.object(module,'distCUDA2',lambda xyz:torch.full((len(xyz),),.01)):
            for mode in ('merge','densify','prune','empty','fov_none','nan_centroid'):
                old=model(False,False,module.GaussianModel);new=model(False,False)
                if mode=='nan_centroid':
                    old._xyz.data[0,0]=float('nan');new._xyz.data[0,0]=float('nan')
                if mode in ('merge','nan_centroid'):
                    args=dict(voxel_size=1.,grad_threshold=.1,min_group_points=2,
                              radius_scale=1.5,max_spread_ratio=.75,reset_momentum=False)
                    old.merge_close_points(**args);new.merge_close_points(**args)
                elif mode=='densify':
                    old.xyz_gradient_accum.fill_(1);new.xyz_gradient_accum.fill_(1)
                    old.denom.fill_(1);new.denom.fill_(1)
                    torch.manual_seed(42);old.densify_and_prune(.5,.01,1.,20)
                    state_old=torch.random.get_rng_state()
                    torch.manual_seed(42);new.densify_and_prune(.5,.01,1.,20)
                    self.assertTrue(torch.equal(state_old,torch.random.get_rng_state()))
                elif mode=='prune':
                    mask=torch.tensor([False,True,False,False]);old.prune_points(mask);new.prune_points(mask)
                elif mode=='empty':
                    args=dict(voxel_size=1.,grad_threshold=.1,min_group_points=2,
                              radius_scale=1.5,max_spread_ratio=.75,reset_momentum=False,
                              visible_mask=torch.zeros(4,dtype=torch.bool))
                    old.merge_close_points(**args);new.merge_close_points(**args)
                else:
                    for m in (old,new):m.merge_close_points_FOV(1.,.1,2,1.5,.75,False)
                compare(old,new,include_stats=False)
        RESULTS['off_baseline']={'cases':6,'exact_tensors_and_adam':True,'rng_densify_exact':True}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',default='output/s6/tmr_r2_delivery/test_results.json')
    args=parser.parse_args()
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    out=Path(args.out);out.parent.mkdir(parents=True,exist_ok=True)
    log=io.StringIO()
    run=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
    out.with_suffix('.log').write_text(log.getvalue())
    print(log.getvalue(),end='')
    out.write_text(json.dumps({'tests_run':run.testsRun,'failures':len(run.failures),
                              'errors':len(run.errors), 'failure_details':[(str(t),e) for t,e in run.failures], 'error_details':[(str(t),e) for t,e in run.errors], 'results':RESULTS},indent=2)+'\n')
    raise SystemExit(0 if run.wasSuccessful() else 1)


if __name__=='__main__':main()
