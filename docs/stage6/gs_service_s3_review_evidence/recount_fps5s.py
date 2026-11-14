import json,collections,statistics
A='/home/zcyf/Project/2d-gaussian-splatting/output/s6/gs_service_s3/package/attempts/attempt_20261031T015911Z/ctl_s0/r4/events.jsonl'
rows=[json.loads(l) for l in open(A)]
by=collections.defaultdict(list)
for r in rows: by[r['stage']].append(r)
ready=by['ready'][0]['monotonic_ns']; t1=by['measurement_stop'][0]['monotonic_ns']
def windows(stage, cond=lambda r: True):
    c=collections.Counter()
    for r in by[stage]:
        if cond(r) and ready+5*10**9<=r['monotonic_ns']<t1:
            c[int((r['monotonic_ns']-ready)/1e9//5)]+=1
    ws=[c[i] for i in range(1,int((t1-ready)/1e9//5)+1) if (i*5)<((t1-ready)/1e9)]
    return ws
oc=windows('optimizer_completed', lambda r: r.get('completion_evidence')=='cuda_event_synchronize')
sel=windows('selected')
for name,ws in [('completed',oc),('selected',sel)]:
    print(name,'windows',len(ws),'values',ws)
    print('  median fps(5s)',statistics.median(ws)/5,'mean fps',round(statistics.mean(ws)/5,3),'overall',round(sum(ws)/((t1-ready)/1e9-5),3))
