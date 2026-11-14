import json,collections,statistics
A='/home/zcyf/Project/2d-gaussian-splatting/output/s6/gs_service_s3/package/attempts/attempt_20261031T015911Z/ctl_s0/r4/events.jsonl'
rows=[json.loads(l) for l in open(A)]
by=collections.defaultdict(list)
for r in rows: by[r['stage']].append(r)
ready=by['ready'][0]['monotonic_ns']; t0=ready+5*10**9; t1=by['measurement_stop'][0]['monotonic_ns']
sel=sorted([r for r in by['selected']], key=lambda r:r['monotonic_ns'])
req={r['token']:r for r in by['optimizer_submit_request']}
lock={r['token']:r for r in by['optimizer_lock_acquired']}
sub={r['token']:r for r in by['optimizer_step_submitted']}
syn={r['token']:r for r in by['optimizer_sync_completed']}
comp={}
for r in by['optimizer_completed']: comp[r['step_token']]=r
seg=collections.defaultdict(list)
ms=lambda a,b:(b-a)/1e6
for i,s in enumerate(sel[:-1]):
    if not (t0<=s['monotonic_ns']<t1): continue
    tok='iter:%d'%s['iteration']
    if tok not in req or tok not in lock or tok not in sub or tok not in syn: continue
    nxt=sel[i+1]['monotonic_ns']
    seg['selected->submit_request'].append(ms(s['monotonic_ns'],req[tok]['request_monotonic_ns']))
    seg['submit_request->lock_acq(wait)'].append(ms(req[tok]['request_monotonic_ns'],lock[tok]['acquire_monotonic_ns']))
    seg['lock_held(render/loss/bwd/densify)'].append(ms(lock[tok]['acquire_monotonic_ns'],sub[tok]['submit_monotonic_ns']))
    seg['submit->gpu_sync_completed'].append(ms(sub[tok]['submit_monotonic_ns'],syn[tok]['completion_monotonic_ns']))
    seg['sync_completed->next_selected'].append(ms(syn[tok]['completion_monotonic_ns'],nxt))
    seg['TOTAL selected->next'].append(ms(s['monotonic_ns'],nxt))
for k,v in seg.items():
    print(f'{k:40s} n={len(v)} mean={statistics.mean(v):.2f} p50={statistics.median(v):.2f} max={max(v):.1f} sum_s={sum(v)/1000:.2f}')
