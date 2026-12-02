"""Apply the preregistered joint gate on held-out samples."""
import json
from pathlib import Path
import sys

root=Path(sys.argv[1])
score=json.loads((root/'scores.json').read_text())
old,new=[score['test_frames'][key][0] for key in ('old','new')]
p=score['test_points']
def count(pool, label, decision):
    return p.get(','.join((pool,label,decision)),0)
def total(pool,label):
    return sum(count(pool,label,d) for d in ('keep','reject'))
stat=total('old','static')
mov=total('old','moving')
extra=sum(total('new_only',v) for v in ('static','moving','unknown'))
bad=extra-total('new_only','moving')
def criterion(n,k,fn):
    return dict(numerator=k,denominator=n,passed=fn(k,n))
criteria=dict(partial=criterion(new['near'],new['near_hits'],
                                lambda k,n:n>=3 and k>old['near_hits'] and 3*k>=2*n),
              static=criterion(stat,count('old','static','keep'),lambda k,n:n>=3 and 4*k>=3*n),
              moving=criterion(mov,count('old','moving','reject'),lambda k,n:n>=3 and 3*k>=2*n),
              extra=criterion(extra,bad,lambda k,n:n==0 or 3*k<=n))
result=dict(criteria=criteria,qualifies=all(v['passed'] for v in criteria.values()))
print(json.dumps(result,indent=2))
