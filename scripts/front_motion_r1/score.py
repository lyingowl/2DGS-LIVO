"""Summarize frozen visual labels, retaining unknowns in the risk denominator."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path
import cv2

def compare(points,maskdir):
    cache={}
    for p in points:
        for arm in ('raw','comp'):
            key=p['stamp'],arm
            if key not in cache:cache[key]=cv2.imread(str(maskdir/f'{key[0]}{arm}.png'),0)
            p[arm]=int(bool(cache[key][int(p['y']),int(p['x'])]))
    return points

def metrics(rows):
    results={}
    for arm in ('r2','raw','comp'):
        bins=Counter((p['label'],int(p[arm])) for p in rows)
        counts={k:[bins[k,0],bins[k,1]] for k in ('static','moving','unknown')}
        results[arm]=counts
    return results

if __name__=='__main__':
    out=Path(sys.argv[1])
    src=Path('research/experiments/closed/FRONT-MASK-R2/points.csv')
    dev=[dict(id=r['id'],x=float(r['u320']),y=float(r['v240']),stamp=int(r['rgb_stamp_ns']),
              label=r['label'],pool=r['old_reject'],r2=1) for r in csv.DictReader(src.open()) if r['new_reject']=='1']
    dev=compare(dev,out/'motion01')
    # R2 sampled two strata equally. Report each separately.
    res={'dev':{k:metrics([p for p in dev if p['pool']==k]) for k in ('0','1')}}
    if (out/'points.json').exists() and Path(__file__).with_name('labels.csv').exists():
        rows=json.loads((out/'points.json').read_text())['chosen']
        labs=list(csv.DictReader(Path(__file__).with_name('labels.csv').open()))
        assert len(labs)==len(rows)
        for p,l in zip(rows,labs):
            assert p['id']==l['id'] and l['label'] in ('static','moving','unknown')
            p.update(label=l['label'],r2=1)
        rows=compare(rows,out/'motion03')
        res['test']=metrics(rows)
        s,m,u=[res['test']['comp'][k] for k in ('static','moving','unknown')]
        cuts=s[1]+m[1]+u[1]
        res['gates']=dict(static=sum(s)>=3 and 4*s[0]>=3*sum(s),
                          moving=sum(m)>=3 and 3*m[1]>=2*sum(m),
                          risk=cuts>0 and 3*(s[1]+u[1])<=cuts)
        res['qualifies']=all(res['gates'].values())
        (out/'scored_points.json').write_text(json.dumps(rows,indent=2))
    (out/'score.json').write_text(json.dumps(res,indent=2))
    print(json.dumps(res))
