"""CPU fixture for KF-OBS-P read-only analyzer (actual R4 SQLite columns)."""
import hashlib, json, sqlite3, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
import tm_kf_submit_pilot as pilot

S=10**9
READY=1000*S
DEAD=READY+139869257000


def _fixture(tmp, *, missing=False, budget_drift=False, r3_ready_drift=0, r3_deadline_drift=0):
    a=Path(tmp)/'attempt'; model=a/'ctl_s0/model'; (model/'tmr_r3/terminal').mkdir(parents=True)
    dbp=a/'ctl_s0/r4/events.sqlite3'; dbp.parent.mkdir(parents=True)
    db=sqlite3.connect(dbp); db.execute('CREATE TABLE events (event_id INTEGER PRIMARY KEY, stage TEXT, occurrence_id TEXT, monotonic_ns INTEGER, payload TEXT)')
    rows=[]
    def ev(stage,ns,**kw):
        p=dict(schema='tmr-r4-flow-v1',stage=stage,monotonic_ns=ns,**kw)
        rows.append((stage,ns,json.dumps(p)))
    ev('ready',READY)
    ev('deadline_bound',READY+1,common_deadline_ns=DEAD)
    for token,req,acq,sub,comp in (
            ('t1',READY,READY+1_000_000,READY+2_000_000,DEAD+1_000_000_000),
            ('t2',READY+10_000_000_000,READY+10_001_000_000,READY+10_002_000_000,READY+20_000_000_000),
            ('z',READY+130_000_000_000,READY+130_001_000_000,DEAD-1_000_000_000,DEAD-500_000_000),
            ('a',READY+130_000_000_001,READY+130_001_000_001,DEAD-1_000_000_000,DEAD-499_000_000)):
        ev('optimizer_submit_request',req,token=token,iteration=1,pending_before=0)
        ev('optimizer_lock_acquired',acq,token=token)
        ev('optimizer_step_submitted',sub,token=token)
        ev('optimizer_sync_completed',comp,token=token,completion_monotonic_ns=comp,in_window=comp<DEAD)
    # active reject (request-only) is not missing_submit
    ev('optimizer_submit_request',READY+130_000_000_000,token='late',iteration=2,pending_before=0)
    ev('optimizer_submit_rejected',DEAD+1_000_000_000,token='late',reason='deadline')
    # submit exactly at deadline: excluded from [ready,deadline)
    ev('optimizer_submit_request',READY+130_000_000_000,token='edge',iteration=3,pending_before=0)
    ev('optimizer_lock_acquired',READY+130_001_000_000,token='edge')
    ev('optimizer_step_submitted',DEAD,token='edge')
    ev('optimizer_sync_completed',DEAD+1,token='edge',completion_monotonic_ns=DEAD+1,in_window=False)
    if missing:
        ev('optimizer_submit_request',READY+120_000_000_000,token='missing',iteration=4,pending_before=0)
        ev('optimizer_sync_completed',READY+121_000_000_000,token='orphan',completion_monotonic_ns=READY+121_000_000_000,in_window=True)
        ev('optimizer_submit_request',READY+100_000_000_000,token='neg',iteration=5,pending_before=0)
        ev('optimizer_lock_acquired',READY+100_001_000_000,token='neg')
        ev('optimizer_step_submitted',READY+100_002_000_000,token='neg')
        ev('optimizer_sync_completed',READY+100_001_500_000,token='neg',completion_monotonic_ns=READY+100_001_500_000,in_window=True)
    for i,(stage,ns,payload) in enumerate(rows,1):
        db.execute('INSERT INTO events VALUES(?,?,?,?,?)',(i,stage,None,ns,payload))
    db.commit(); db.close()
    events=[
      {'event':'map_mutation','event_seq':1,'kind':'pointcloud_extend','start_monotonic_ns':READY+100_000_000_000,'submit_monotonic_ns':READY+100_000_000_000,'completion_monotonic_ns':READY+101_000_000_000},
      {'event':'map_mutation','event_seq':2,'kind':'pointcloud_extend','start_monotonic_ns':DEAD-1_000_000_000,'submit_monotonic_ns':DEAD-1_000_000_000,'completion_monotonic_ns':DEAD+1_000_000_000}]
    (model/'tmr_r3/events.jsonl').write_text('\n'.join(json.dumps(e) for e in events)+'\n')
    (model/'tmr_r3/terminal/manifest.json').write_text(json.dumps(dict(common_deadline_monotonic_ns=DEAD+(1_000_000_000 if budget_drift else 0),overrun_contaminated=True,receipt_status='complete')))
    (model/'tmr_r3/manifest.json').write_text(json.dumps(dict(ready_monotonic_ns=READY+r3_ready_drift,common_deadline_monotonic_ns=DEAD+r3_deadline_drift)))
    return a


def run():
    checks=[]
    def check(n,c,d=None):
        if not c: raise AssertionError('%s failed: %r'%(n,d))
        checks.append(dict(name=n,ok=True,detail=d))
    a=_fixture(tempfile.mkdtemp(prefix='kfobs_a_'))
    before=hashlib.sha256((a/'ctl_s0/r4/events.sqlite3').read_bytes()).hexdigest()
    out=a.parent/'analysis/out.json'; r=pilot.analyze(a,out)
    after=hashlib.sha256((a/'ctl_s0/r4/events.sqlite3').read_bytes()).hexdigest()
    check('anchor_valid',r['anchor']['valid'] and r['anchor']['ready_ns']==READY and r['anchor']['deadline_ns']==DEAD,r['anchor'])
    check('observation_true',r['observation_valid'] is True,r['observation_reasons'])
    check('quality_false_overrun',r['quality_endpoint']['legal'] is False and 'terminal_overrun_contaminated' in r['quality_endpoint']['reasons'],r['quality_endpoint'])
    check('opt_full_n4',r['optimizer']['scopes']['full_window']['n']==4,r['optimizer']['scopes']['full_window'])
    check('deadline_exclusive',r['optimizer']['scopes']['full_window']['n']==4
          and 'edge' not in r['optimizer']['scopes']['last20events']['token_order'])
    check('opt_last20_n2',r['optimizer']['scopes']['last20s']['n']==2)
    check('opt_last20_order',r['optimizer']['scopes']['last20events']['token_order']==['t1','t2','a','z'],r['optimizer']['scopes']['last20events'])
    check('post_deadline_completion_contaminated',r['optimizer']['scopes']['full_window']['contaminated']==1)
    check('active_reject_not_missing',r['optimizer']['rejected']==['late'] and 'late' not in r['optimizer']['missing_submit'],r['optimizer'])
    check('lock_stats',r['optimizer']['lock_request_to_acquire']['full_window']['n']==5)
    check('map_separate',r['map_writes']['scopes']['full_window']['n']==2 and r['map_writes']['scopes']['full_window']['contaminated']==1,r['map_writes'])
    check('mapqueue_unknown',r['map_writes']['map_write_queue_depth'] is None and r['map_writes']['map_write_queue_depth_status']=='unknown_no_evidence')
    check('no_side_effect',before==after)
    r_default=pilot.analyze(a)
    check('default_out_outside_attempt',Path(r_default['output']).parent == a.parent.parent/'analysis')
    missing_db=Path(tempfile.mkdtemp(prefix='kfobs_missing_'))/'attempt'
    (missing_db/'ctl_s0/model/tmr_r3/terminal').mkdir(parents=True)
    try: pilot.analyze(missing_db)
    except FileNotFoundError: pass
    else: raise AssertionError('missing R4 db accepted')
    check('missing_db_not_created',not (missing_db/'ctl_s0/r4/events.sqlite3').exists())
    # missing request / orphan completion / negative duration are explicit and
    # excluded from paired quantiles.
    b=_fixture(tempfile.mkdtemp(prefix='kfobs_b_'),missing=True)
    r2=pilot.analyze(b)
    check('missing_submit_isolated',r2['observation_valid'] is False and 'missing' in r2['optimizer']['missing_submit'],r2['optimizer'])
    check('orphan_completion_isolated','orphan' in r2['optimizer']['orphans']['orphan_completion'],r2['optimizer']['orphans'])
    check('negative_duration_isolated','neg' in r2['optimizer']['invalid_records'],r2['optimizer']['invalid_records'])
    check('orphan_not_in_quantiles',r2['optimizer']['scopes']['full_window']['n']==4)
    check('failed_attempt_diagnosable',r2['map_writes']['scopes']['full_window']['n']==2)
    # R3/R4/terminal anchor conflict / budget drift is not judgeable.
    c=_fixture(tempfile.mkdtemp(prefix='kfobs_c_'),budget_drift=True)
    r3=pilot.analyze(c)
    check('anchor_conflict',r3['anchor']['valid'] is False and 'r4_terminal_deadline_conflict' in r3['anchor']['reasons'],r3['anchor'])
    d=_fixture(tempfile.mkdtemp(prefix='kfobs_d_'),r3_ready_drift=500000)
    r4=pilot.analyze(d)
    check('ready_500us_rejected',r4['anchor']['valid'] is False
          and 'r3_r4_ready_conflict' in r4['anchor']['reasons'],r4['anchor'])
    e=_fixture(tempfile.mkdtemp(prefix='kfobs_e_'),r3_deadline_drift=500000)
    r5=pilot.analyze(e)
    check('deadline_500us_rejected',r5['anchor']['valid'] is False
          and 'r3_r4_deadline_conflict' in r5['anchor']['reasons'],r5['anchor'])
    return dict(schema='tmr-kf-submit-pilot-analyze-cpu-v1',ok=True,checks=checks,n_checks=len(checks),
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))
if __name__=='__main__': print(json.dumps(run(),indent=2,sort_keys=True,default=str))
