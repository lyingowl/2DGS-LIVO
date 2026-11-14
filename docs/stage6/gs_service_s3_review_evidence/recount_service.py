import json,collections
A='/home/zcyf/Project/2d-gaussian-splatting/output/s6/gs_service_s3/package/attempts/attempt_20261031T015911Z/ctl_s0/r4/events.jsonl'
rows=[json.loads(l) for l in open(A)]
by=collections.defaultdict(list)
for r in rows: by[r['stage']].append(r)
ready=by['ready'][0]['monotonic_ns']; t0=ready+5*10**9
t1=by['measurement_stop'][0]['monotonic_ns']
W=lambda ns: t0<=ns<t1
print('ready',ready,'t0',t0,'t1',t1,'W_sec',(t1-t0)/1e9)
oc=by['optimizer_completed']
valid=[r for r in oc if r.get('completion_evidence')=='cuda_event_synchronize' and r.get('finite_loss') is True and r.get('effective_gradient') is True]
print('optimizer_completed total',len(oc),'valid total',len(valid),'valid in W',sum(W(r['monotonic_ns']) for r in valid),'valid in ready..t1',sum(r['monotonic_ns']<t1 for r in valid))
print('unique occurrence ids valid in W', len({r['event_id'] for r in valid if W(r['monotonic_ns'])}))
print('iter range valid in W', min(r['iteration'] for r in valid if W(r['monotonic_ns'])), max(r['iteration'] for r in valid if W(r['monotonic_ns'])))
print('final iteration', max(r['iteration'] for r in oc))
# first update
rgb_rx={r['occurrence_id']:r['monotonic_ns'] for r in by['rgb_received']}
acc=[r for r in by['accept_train'] if W(r['monotonic_ns'])]
print('accept_train in W', len(acc), 'occ unique', len({r['occurrence_id'] for r in acc}))
first={}
for r in sorted(valid,key=lambda x:x['monotonic_ns']):
    for oid in r.get('participant_occurrence_ids',[]):
        first.setdefault(oid,r['monotonic_ns'])
mature=[]; timely=0; nomatch=0
for r in acc:
    oid=r['occurrence_id']; rx=rgb_rx.get(oid)
    if rx is None: nomatch+=1; continue
    if rx < t1-1e9:
        mature.append(oid)
        f=first.get(oid)
        if f is not None and f-rx<=1e9: timely+=1
print('mature',len(mature),'timely',timely,'ratio',timely/len(mature) if mature else None,'nomatch',nomatch)
# gaps of accept_train / rgb_received etc
import statistics
def gaps(stage):
    ts=sorted(r['monotonic_ns'] for r in by[stage] if W(r['monotonic_ns']))
    g=[(b-a)/1e9 for a,b in zip(ts,ts[1:])]
    return len(ts), max(g) if g else None
for st in ['rgb_received','odom_received','synced','enqueued','dequeued','accept_train','optimizer_completed','selected','drop_full','policy_reject','sync_observation_lost']:
    print(st, gaps(st))
# 5 s topic-mixed bins removed; see recount_rgb_bins.py for RGB-only bins.
