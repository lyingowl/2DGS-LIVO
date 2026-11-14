import json,collections,statistics
R3='/home/zcyf/Project/2d-gaussian-splatting/output/s6/gs_service_s3/package/attempts/attempt_20261031T015911Z/ctl_s0/model/tmr_r3/events.jsonl'
A='/home/zcyf/Project/2d-gaussian-splatting/output/s6/gs_service_s3/package/attempts/attempt_20261031T015911Z/ctl_s0/r4/events.jsonl'
mm=[json.loads(l) for l in open(R3)]
mm=[r for r in mm if r.get('event')=='map_mutation' and r.get('kind')=='pointcloud_extend']
rows=[json.loads(l) for l in open(A)]
by=collections.defaultdict(list)
for r in rows: by[r['stage']].append(r)
ready=by['ready'][0]['monotonic_ns']; t0=ready+5*10**9; t1=by['measurement_stop'][0]['monotonic_ns']
dur=[(r['completion_monotonic_ns']-r['start_monotonic_ns'])/1e6 for r in mm]
sub2c=[(r['completion_monotonic_ns']-r['submit_monotonic_ns'])/1e6 for r in mm]
print('extend n',len(mm),'start->completion mean',round(statistics.mean(dur),2),'submit->completion mean',round(statistics.mean(sub2c),2),'sum_s',round(sum(sub2c)/1000,2))
inW=[r for r in mm if t0<=r['start_monotonic_ns']<t1]
print('extend in W', len(inW), 'sum start->completion in W (s)', round(sum((r['completion_monotonic_ns']-r['start_monotonic_ns']) for r in inW)/1e9,2))
# lock wait overlap with extend holding interval [start, completion]
waits=[]
for tok_r in by['optimizer_lock_acquired']:
    acq=tok_r['acquire_monotonic_ns']; req=tok_r['monotonic_ns']
    if not (t0<=acq<t1): continue
    w0=tok_r['acquire_monotonic_ns']-tok_r['lock_request_to_acquire_ns']
    ov=0
    for r in mm:
        a,b=r['start_monotonic_ns'],r['completion_monotonic_ns']
        ov+=max(0,min(b,acq)-max(a,w0))
    waits.append((tok_r['lock_request_to_acquire_ns']/1e6, ov/1e6))
tot=sum(w for w,_ in waits); ovl=sum(o for _,o in waits)
print('lock waits n',len(waits),'sum wait ms',round(tot,1),'overlap with pointcloud_extend hold ms',round(ovl,1), 'share',round(ovl/tot,3) if tot else None)
print('wait>20ms count',sum(w>20 for w,_ in waits), 'of which overlap>0', sum(1 for w,o in waits if w>20 and o>0))

sel=sorted(by['selected'], key=lambda r:r['monotonic_ns'])
syn={r['token']:r for r in by['optimizer_sync_completed']}
res=sorted(r['monotonic_ns'] for r in by['resources'])
def ov(a,b,r):
    return max(0,min(b,r['completion_monotonic_ns'])-max(a,r['start_monotonic_ns']))
tails=[]
for i,s in enumerate(sel[:-1]):
    if not (t0<=s['monotonic_ns']<t1): continue
    tok='iter:%d'%s['iteration']
    if tok not in syn: continue
    a=syn[tok]['completion_monotonic_ns']; b=sel[i+1]['monotonic_ns']
    o=sum(ov(a,b,r) for r in mm)
    hasres=any(a<=x<b for x in res)
    tails.append(((b-a)/1e6, o/1e6, hasres))
tot=sum(t for t,_,_ in tails); oo=sum(o for _,o,_ in tails)
print('tail total ms',round(tot,1),'extend-inflight overlap ms',round(oo,1),'share',round(oo/tot,3))
w=[t for t,o,_ in tails if o>0]; print('tails overlapping extend', len(w), 'of', len(tails))
import statistics
for flag in (True,False):
    ts=[t for t,o,h in tails if h==flag]; os_=[o for t,o,h in tails if h==flag]
    print('resources in tail' if flag else 'no resources', len(ts), 'tail mean', round(statistics.mean(ts),1), 'extend overlap mean', round(statistics.mean(os_),1), 'frac tail overlapping extend', round(sum(os_)/sum(ts),3))
