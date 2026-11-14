import sqlite3,json,sys
path=sys.argv[1]
c=sqlite3.connect(path)
ev=[]
for occ,ns,p in c.execute('select occurrence_id,monotonic_ns,payload from events'):
    d=json.loads(p) if isinstance(p,str) else p
    ev.append((d['stage'],occ,ns,d))
ready=[e for e in ev if e[0]=='ready'][0][2]
ms=[e for e in ev if e[0]=='measurement_stop'][0][2]
rend=[e for e in ev if e[0]=='run_end'][0][2]
dl=[e for e in ev if e[0]=='deadline_bound'][0][3]['common_deadline_ns']
t0=ready+5*10**9; t1=min(dl,rend,ms)
print('t0',t0,'t1',t1,'W',(t1-t0)/1e9)
valid=[]; seen=set()
for s,occ,ns,d in ev:
    if s!='optimizer_completed': continue
    if d.get('completion_evidence')!='cuda_event_synchronize' or d.get('finite_loss') is not True or d.get('effective_gradient') is not True: continue
    if d['step_token'] in seen: continue
    seen.add(d['step_token']); valid.append((ns,occ,d))
inW=[v for v in valid if t0<=v[0]<t1]
print('m1 valid in W',len(inW),'all valid',len(valid),'pre-W',sum(1 for v in valid if v[0]<t0),'rate',len(inW)/((t1-t0)/1e9))
rx={}
for s,occ,ns,d in ev:
    if s=='rgb_received': rx[occ]=ns
acc=[e for e in ev if e[0]=='accept_train' and t0<=e[2]<t1]
print('accept_train in W',len(acc))
mature=[];excl=0;unk=0
for s,occ,ns,d in acc:
    r=rx.get(occ)
    if r is None: unk+=1; continue
    if not (t0<=r<=t1-10**9):
        if t0<=r<t1: excl+=1
        continue
    mature.append((occ,r))
print('mature',len(mature),'excluded last sec',excl,'unknown',unk)
timely=0; unc=0
for occ,r in mature:
    comps=[v[0] for v in valid if (v[1]==occ or occ in v[2].get('participant_occurrence_ids',[])) and v[0]>=r]
    if not comps: unc+=1; continue
    if min(comps)-r<=10**9: timely+=1
print('timely',timely,'uncompleted',unc)
