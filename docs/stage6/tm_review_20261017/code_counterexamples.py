#!/usr/bin/env python3
"""Execute selected production methods on CPU tensors; no ROS/GPU imports."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace
import torch
ROOT=Path(__file__).resolve().parents[3];OUT=Path(__file__).resolve().parent

def method(file,cls,name):
    tree=ast.parse((ROOT/file).read_text())
    c=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls)
    return next(n for n in c.body if isinstance(n,ast.FunctionDef) and n.name==name)

# A never-observed point shares a voxel with two observed low-gradient points.
node=method('scene/gaussian_model.py','GaussianModel','_merge_close_points_impl');scope={'torch':torch}
exec(compile(ast.Module(body=[node],type_ignores=[]),'production_merge_method','exec'),scope)
merged=[];pruned=[]
x=torch.tensor([[.001,0,0],[.002,0,0],[.003,0,0]])
m=SimpleNamespace(get_xyz=x,merge_pre_densify_stats=True,merge_grad_accum=torch.zeros(3,1),merge_grad_denom=torch.tensor([[1.],[1.],[0.]]),
    get_scaling=torch.ones(3,2)*.001,_rotation=torch.tensor([[1.,0,0,0]]*3),get_opacity=torch.ones(3,1)*.5,
    _features_dc=torch.zeros(3,1,3),_features_rest=torch.zeros(3,3,3))
m.append_merged_points=lambda *args,**kw:merged.append(len(args[0]))
m.prune_points=lambda mask:pruned.append(mask.tolist())
scope['_merge_close_points_impl'](m,torch.arange(3),.02,1e-3,2,1.5,.75,False,False,0.,False)
merge_result=dict(group_size=3,unobserved_members=1,merged_output_count=sum(merged),pruned_masks=pruned,
    expected_per_plan='reject the entire voxel group; merged_output_count=0')
# Same method on a rejected high-gradient group keeps the accumulator untouched.
m.merge_grad_denom=torch.ones(3,1);m.merge_grad_accum=torch.ones(3,1)
scope['_merge_close_points_impl'](m,torch.arange(3),.02,1e-3,2,1.5,.75,False,False,0.,False)
merge_result['stats_after_rejected_merge_attempt']=m.merge_grad_accum.tolist()
# Priority allocator can only select from the stale cached stack, not the current window.
nodes=[method('train_slam.py','BudgetAllocator',n) for n in ['__init__','_uid','note_selected','forced_index']]
cls=ast.ClassDef(name='BudgetAllocator',bases=[],keywords=[],body=nodes,decorator_list=[])
space={};exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),'production_budget_allocator','exec'),space)
alloc=space['BudgetAllocator'](SimpleNamespace(new_frame_priority_n=5,history_replay_every=0))
old=SimpleNamespace(frame_uid=0);new=SimpleNamespace(frame_uid=1)
priority_result=dict(cached_stack=[old.frame_uid],current_provider_window=[old.frame_uid,new.frame_uid],
    chosen_uid=[old][alloc.forced_index([old])].frame_uid,unseen_new_uid=new.frame_uid)
(OUT/'code_counterexamples.json').write_text(json.dumps(dict(merge=merge_result,priority=priority_result),indent=2))
print(json.dumps(dict(merge=merge_result,priority=priority_result),indent=2))
