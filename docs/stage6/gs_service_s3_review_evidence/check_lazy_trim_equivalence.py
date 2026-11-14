import sys, random
import numpy as np
from pathlib import Path
ROOT=Path('/home/zcyf/Project/2d-gaussian-splatting')
sys.path[:0]=[str(ROOT/'scripts/audit_geom_gate/rostub'), str(ROOT)]
import train_slam as ts
def mk():
    return ts.DynamicVoxelMap(voxel_size=0.1, min_hits=2, max_age_sec=10.0, min_observation_dt=0.01,
        observation_window_sec=2.0, ordered=True, clock_domain=ts.PROCESS_CLOCK_DOMAIN,
        expected_stream_id='stream', pair_max_dt_sec=0.1)
def run(seq, reads):
    m=mk(); base=1_000_000_000
    out=[]
    for i,(t,pts) in enumerate(seq):
        ev=dict(evidence_id='e%d'%i, recv_mono_ns=base+i*1000, clock_domain=ts.PROCESS_CLOCK_DOMAIN,
                source_ts=t, stream_id='stream', pair_source_ts=t, pair_max_dt_sec=0.1)
        m.update(np.asarray(pts,dtype=np.float32), t, evidence=ev)
        if reads[i]:
            m.confirmed_with_evidence(m.latest_observation_ts); m.contains(np.asarray(pts,dtype=np.float32), m.latest_observation_ts)
    now=m.latest_observation_ts
    c,conf,ages,evd=m.confirmed_with_evidence(now)
    k=m.contains(np.asarray([[0.05,0.05,0.05],[1.05,0.05,0.05],[2.05,0.05,0.05]],dtype=np.float32), now)
    return c.tolist(), conf.tolist(), ages.tolist(), len(evd), k.tolist(), sorted(len(v['observation_ts']) for v in m.cells.values()), len(m.cells)
rng=random.Random(0); nonempty=0; bad=0; N=400
for trial in range(N):
    n=rng.randint(3,25); t=1.0; seq=[]
    for _ in range(n):
        t+=rng.choice([0.0,0.02,0.1,0.3,0.6,0.9])
        if rng.random()<0.1: t_eff=t
        k=rng.randint(1,3); pts=[[rng.choice([0.05,1.05,2.05]), 0.05, 0.05] for _ in range(k)]
        seq.append((round(t,6),pts))
    reads_a=[rng.random()<0.5 for _ in seq]
    a=run(seq, reads_a); b=run(seq, [False]*len(seq))
    if a[0]: nonempty+=1
    if a!=b:
        bad+=1
        if bad<=3: print('MISMATCH', trial, a, b)
print('trials',N,'nonempty_final',nonempty,'mismatches',bad)
