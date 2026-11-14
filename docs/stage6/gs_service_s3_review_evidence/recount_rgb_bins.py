import json,collections
A='/home/zcyf/Project/2d-gaussian-splatting/output/s6/gs_service_s3/package/attempts/attempt_20261031T015911Z/ctl_s0/r4/events.jsonl'
rows=[json.loads(l) for l in open(A)]
by=collections.defaultdict(list)
for r in rows: by[r['stage']].append(r)
ready=by['ready'][0]['monotonic_ns']; t0=ready+5*10**9; t1=by['measurement_stop'][0]['monotonic_ns']
def topic(r):
    oc=r.get('occurrence_id') or ''
    for t in ('rgb','odom','cloud'):
        if ':%s:'%t in oc: return t
    return r.get('topic','?')
slo=collections.Counter((r['stage'],topic(r)) for r in by['sync_observation_lost'])
print('sync_lost by topic', slo)
print('sync_lost rgb after', [ (round((r['monotonic_ns']-ready)/1e9,3), r['reason']) for r in by['sync_observation_lost'] if topic(r)=='rgb'])
stages=['rgb_received','synced','enqueued','dequeued','accept_train','policy_reject']
bins=collections.defaultdict(collections.Counter)
for st in stages:
    for r in by[st]:
        if topic(r)!='rgb' and st!='rgb_received': continue
        ns=r['monotonic_ns']
        bins[int((ns-ready)/1e9//5*5)][st]+=1
print('bin', stages)
for b in sorted(bins): print(b, [bins[b][s] for s in stages])
# per-stage RGB max gap within [t0,t1)
for st in stages:
    ts=sorted(r['monotonic_ns'] for r in by[st] if topic(r)=='rgb' and t0<=r['monotonic_ns']<t1)
    g=[(b-a)/1e9 for a,b in zip(ts,ts[1:])]
    print(st,'n',len(ts),'max gap',round(max(g),3) if g else None, 'first',round((ts[0]-ready)/1e9,3) if ts else None,'last',round((ts[-1]-ready)/1e9,3) if ts else None)
# RGB source-progress: last accept & last rgb
src=lambda r: r.get('bag_progress_sec')
print('rgb_received max bag_progress', max(src(r) for r in by['rgb_received']))
print('accept_train max bag_progress?', [k for k in by['accept_train'][0].keys()])
