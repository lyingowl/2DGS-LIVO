"""CPU checks for KF-END-3 odom source-chain diagnosis and PAIR-LIVE paths."""
import json, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from utils.tm_pair_live import (BagSourceIndex, PairLiveRecorder,
                                payload_fingerprint, normalized_payload_fingerprint,
                                resolve_output_path)


class _Stamp:
    def __init__(self, sec): self.secs=int(sec); self.nsecs=0
    def to_sec(self): return float(self.secs)
class _Header:
    def __init__(self, seq, sec=1732437229): self.seq=seq; self.stamp=_Stamp(sec); self.frame_id='camera_init'
class _Vec:
    def __init__(self,x=0.,y=0.,z=0.): self.x=x; self.y=y; self.z=z
class _Quat:
    def __init__(self,x=0.,y=0.,z=0.,w=1.): self.x=x; self.y=y; self.z=z; self.w=w
class _Pose:
    def __init__(self,p): self.pose=_Inner(p)
class _Inner:
    def __init__(self,p): self.position=_Vec(*p); self.orientation=_Quat(); self.covariance=[0.0]*9
class _Odom:
    def __init__(self, seq, pos):
        self.header=_Header(seq)
        self.child_frame_id='base_link'
        self.pose=_Pose(pos)
        self.twist=type('T',(),{'twist':type('W',(),{'linear':_Vec(),'angular':_Vec(),'covariance':[0.0]*9})()})()


def run():
    checks=[]
    def check(name,cond,detail=None):
        if not cond: raise AssertionError('%s failed: %r'%(name,detail))
        checks.append(dict(name=name,ok=True,detail=detail))

    a=_Odom(1,(1,2,3)); b=_Odom(2,(1,2,3)); c=_Odom(1,(9,2,3))
    fa,fb,fc=payload_fingerprint('odom',a),payload_fingerprint('odom',b),payload_fingerprint('odom',c)
    na,nb,nc=normalized_payload_fingerprint('odom',a),normalized_payload_fingerprint('odom',b),normalized_payload_fingerprint('odom',c)
    check('raw_seq_sensitive',fa['payload_sha256']!=fb['payload_sha256'])
    check('normalized_seq_ignored',na['payload_sha256_normalized']==nb['payload_sha256_normalized'])
    check('normalized_pose_sensitive',na['payload_sha256_normalized']!=nc['payload_sha256_normalized'])
    cov=_Odom(1,(1,2,3)); cov.pose.pose.covariance[0]=1.0
    child=_Odom(1,(1,2,3)); child.child_frame_id='other'
    check('normalized_covariance_sensitive',
          na['payload_sha256_normalized']!=normalized_payload_fingerprint('odom',cov)['payload_sha256_normalized'])
    check('normalized_child_frame_sensitive',
          na['payload_sha256_normalized']!=normalized_payload_fingerprint('odom',child)['payload_sha256_normalized'])

    # duplicate identical payload -> equivalence class; normalized fallback.
    payload=dict(schema='tmr-pair-live-bag-index-v1',bag={'path':'b','sha256':'s'},
                 lookup={'odom|100|raw':[1,2]},lookup_normalized={'odom|100|norm':[3]},
                 normalized_version='odom-full-v2',
                 records=[{'record_index':1},{'record_index':2},{'record_index':3}])
    idx=BagSourceIndex(payload)
    dup=idx.describe('odom',100,'raw')
    check('duplicate_payload_equivalence',dup['candidate_record_indices']==[1,2]
          and dup['equivalence']=='identical_payload_equivalence_class'
          and dup['source_record_unique'] is False,dup)
    norm=idx.describe('odom',100,'raw-miss','norm')
    check('normalized_match',norm['status']=='normalized_header_seq_match'
          and norm['candidate_record_indices']==[3]
          and norm['normalization']=='header_seq_ignored'
          and norm['source_record_unique'] is False, norm)
    old=BagSourceIndex(dict(payload, lookup_normalized={}, normalized_version=None))
    old_norm=old.describe('odom',100,'raw-miss','norm')
    check('old_index_normalized_unknown',
          old_norm['status']=='unknown_old_index' and old_norm['source_record_unique'] is False,
          old_norm)
    raw_exact=old.describe('odom',100,'raw')
    check('old_index_raw_exact_preserved',
          raw_exact['match_protocol']=='raw_exact'
          and raw_exact['equivalence']=='identical_payload_equivalence_class', raw_exact)

    # path resolved once
    check('path_absolute',resolve_output_path('/a/b.jsonl','/model')=='/a/b.jsonl')
    check('path_relative_once',resolve_output_path('rel/b.jsonl','/model')=='/model/rel/b.jsonl')

    # token reuse is locatable and compact; eviction remains bounded.
    tmp=Path(tempfile.mkdtemp(prefix='kfe_end3_'))
    rec=PairLiveRecorder(tmp/'p.jsonl',bag_index=None,cache_per_channel=1,require_new_file=True)
    m=_Odom(3,(1,2,3))
    rec.observe('odom',m); rec.observe('odom',m)
    s=rec.summary()
    check('token_reuse_locatable',s['token_reused_odom']==1
          and len(s['token_reuse_events'])==1
          and s['token_reuse_events'][0]['previous_runtime_recv_id'] is not None,
          s['token_reuse_events'])
    rec.observe('odom',_Odom(4,(1,2,3)))
    check('cache_bounded_eviction',rec.summary()['evicted_odom']>=1)
    rec.close()
    check('summary_closed',json.loads((tmp/'p.jsonl.summary.json').read_text())['closed'] is True)

    return dict(schema='tmr-kf-end3-cpu-v1',ok=True,checks=checks,n_checks=len(checks),
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))

if __name__=='__main__':
    print(json.dumps(run(),indent=2,sort_keys=True,default=str))
