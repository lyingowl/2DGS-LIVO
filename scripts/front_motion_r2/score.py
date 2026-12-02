"""Join blinded point labels to region-level tests and apply the independent gates."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path
import cv2

def summarize(rows):
    counts={}
    for arm in ('two','axial','joint'):
        counts[arm]={}
        for label in ('static','moving','unknown'):
            group=[p for p in rows if p['label']==label]
            cut=[p for p in group if p[arm]]
            counts[arm][label]={'cut':len(cut),'n':len(group),
                'cut_regions':len({(p['stamp'],p['region']) for p in cut}),
                'regions':len({(p['stamp'],p['region']) for p in group}),
                'cut_frames':len({p['stamp'] for p in cut}),'frames':len({p['stamp'] for p in group})}
    return counts

def score(source, maskdir, pts):
    logs=json.loads((source/'paired.json').read_text())
    samples={int(r['stamp']):r['id'] for r in json.loads((source/'samples.json').read_text())}
    out=[];components={}
    for p in pts:
        stamp=int(p['stamp'])
        if stamp not in components:
            mask=cv2.imread(str(maskdir/f'{stamp}.png'),0)
            components[stamp]=cv2.connectedComponents(mask)[1]
        j=int(components[stamp][int(p['y']),int(p['x'])])
        assert j>0
        r=logs[str(stamp)]['regions'][j-1]
        out.append(dict(id=p['id'],frame=samples[stamp],stamp=stamp,region=j,label=p['label'],
            x=p['x'],y=p['y'],two=int(r['two']),axial=int(r['axial']),joint=int(r['joint']),
            reason=r['reason'],background_inliers=logs[str(stamp)].get('inliers',0),
            background_pairs=logs[str(stamp)].get('bg_pairs',0),tracks=r.get('tracks',0),pairs=r.get('support',0),
            pix=r.get('pix'),dz=r.get('dz'),threshold=r.get('threshold')))
    with (source/'scored.csv').open('w') as f:
        w=csv.DictWriter(f,out[0].keys(),lineterminator='\n')
        w.writeheader();w.writerows(out)
    gains=[p for p in out if p['label']=='moving' and p['joint'] and not p['two']]
    losses=[p for p in out if p['label']=='moving' and not p['joint'] and p['two']]
    res=dict(counts=summarize(out),gained_ids=[p['id'] for p in gains],lost_ids=[p['id'] for p in losses],
             gain_regions=len({(p['stamp'],p['region']) for p in gains}),
             fallback=dict(Counter(p['reason'] for p in out)),frames=len({p['stamp'] for p in out}))
    joint=res['counts']['joint'];s,m,u=[joint[k] for k in ('static','moving','unknown')]
    cuts=s['cut']+m['cut']+u['cut']
    res['gates']=dict(static=s['n']>=3 and (s['n']-s['cut'])*4>=s['n']*3,
                      moving=m['n']>=3 and m['cut']*3>=m['n']*2,
                      risk=cuts>0 and 3*(s['cut']+u['cut'])<=cuts,extra=res['gain_regions']>0)
    res['qualifies']=all(res['gates'].values())
    (source/'score.json').write_text(json.dumps(res,indent=2))
    print({a:{l:(c['cut'],c['n']) for l,c in v.items()} for a,v in res['counts'].items()},res['gates'],res['gained_ids'],res['lost_ids'],res['fallback'])

if __name__=='__main__':
    root,old=map(Path,sys.argv[1:3])
    records=json.loads((old/'scored_points.json').read_text())
    score(root/'dev',old/'masks',records)
    matched=list(csv.DictReader((root/'dev/scored.csv').open()))
    assert all(r['id']==p['id'] and int(r['two'])==int(p['comp']) for r,p in zip(matched,records))
    if len(sys.argv)>3:
        pts=json.loads((root/'points.json').read_text())['chosen']
        labels=list(csv.DictReader(Path(sys.argv[3]).open()))
        assert len(pts)==len(labels)
        for p,l in zip(pts,labels):
            assert p['id']==l['id'] and l['label'] in ('static','moving','unknown')
            p['label']=l['label']
        score(root,root/'masks',pts)
