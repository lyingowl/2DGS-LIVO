"""CPU checks for KF-END-2 submit/lock/completion evidence (no GPU/ROS)."""
import json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from utils.submit_ledger import SubmitLedger, submit_after_lock


def run():
    checks=[]
    def check(name, cond, detail=None):
        if not cond: raise AssertionError('%s failed: %r' % (name,detail))
        checks.append(dict(name=name,ok=True,detail=detail))

    events=[]
    off=SubmitLedger(enabled=False, sink=lambda *a,**k: events.append((a,k)))
    check('default_off_no_event', off.request('t',request_ns=1) is None and events==[])

    events=[]
    led=SubmitLedger(enabled=True, sink=lambda stage,oid,**k: events.append((stage,k)), deadline_ns=1000)
    led.request('t1',iteration=1,request_ns=100)
    led.acquired('t1',acquire_ns=120)
    check('production_submit_after_lock', submit_after_lock(led,'t1',iteration=1,now_ns=130) is True)
    rec=led.completion('t1',completion_ns=1100)
    check('pre_deadline_submit_post_deadline_completion',
          rec is not None and rec['in_window'] is False
          and rec['status']=='completion_after_deadline'
          and rec['completion_ns']-rec['submit_ns']==970,rec)
    check('completion_contaminates', led.counts['completion_after_deadline']==1)

    led.request('t2',iteration=2,request_ns=900)
    led.acquired('t2',acquire_ns=1100)
    check('lock_crosses_deadline', any(e[0]=='optimizer_lock_acquired' and e[1]['crossed_deadline'] for e in events))
    check('production_submit_after_lock_rejects', submit_after_lock(led,'t2',iteration=2,now_ns=1200) is False)
    check('post_deadline_reject', led.counts['rejected']==1)

    led.request('dup',request_ns=10)
    led.request('dup',request_ns=11)
    check('duplicate_token', led.counts['duplicate_token']==1 and led.pending.get('dup') is not None)

    bounded=SubmitLedger(enabled=True, sink=lambda stage,oid,**k: events.append((stage,k)), capacity=2)
    for i in range(3):
        bounded.request('b%d'%i,request_ns=i)
    check('bounded_pending', bounded.counts['pending_evicted']==1 and len(bounded.pending)==2)

    led.request('drain',request_ns=2000)
    summary=led.drain(at_ns=2100)
    check('shutdown_drain', summary['pending']>=1 and summary['counts']['request']>=4
          and any(e[0]=='optimizer_submit_drained' for e in events), summary)

    src=(ROOT/'train_slam.py').read_text()
    check('production_flag_default_off',
          "--tmr_submit_ledger', action='store_true', default=False" in src)
    check('production_calls_opt_in',
          "submit_ledger.request(" in src and "submit_after_lock(" in src
          and "submit_ledger.completion(" in src)
    check('r4_only_rejected', 'requires R3 present' in src)

    return dict(schema='tmr-kf-end2-cpu-v1',ok=True,checks=checks,n_checks=len(checks),
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))

if __name__=='__main__':
    print(json.dumps(run(),indent=2,sort_keys=True,default=str))
