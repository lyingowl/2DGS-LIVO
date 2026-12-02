"""Compare the frozen 2D motion gate and paired-depth extension on identical regions."""
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from scripts.front_motion_r1.motion import K, gray, tracks

def local_depth(depth, uv):
    x,y=(2*uv).astype(int)
    values=depth[max(0,y-2):y+3,max(0,x-2):x+3]
    values=values[(values>=300)&(values<=12000)]
    if values.size<5:return None,'missing'
    if np.ptp(np.percentile(values,[10,90]))>200:return None,'edge'
    return np.median(values)*.001,'valid'

def pairs(p,q,cur,past,R,t):
    residuals=[]; depths=[]; rejects=Counter()
    for uv,xy in zip(p,q):
        z,why=local_depth(cur,uv)
        if z is None:
            rejects['current_'+why]+=1
            continue
        prev_z,why=local_depth(past,xy)
        if prev_z is None:
            rejects['past_'+why]+=1
            continue
        ray=lambda pix:np.array([(pix[0]-K[0,2])/K[0,0],(pix[1]-K[1,2])/K[1,1],1.])
        predicted=R@(ray(uv)*z)+t
        delta=ray(xy)*prev_z-predicted
        if predicted[2]<=0 or abs(delta[2])>.5:
            rejects['inconsistent']+=1
            continue
        residuals.append(delta);depths.append(z)
    return np.array(residuals).reshape(-1,3),depths,dict(rejects)

def run_frame(cur,prev,z1,z0,mask):
    n,components=cv2.connectedComponents(mask)
    regions=[dict(two=False,axial=False,joint=False,reason='pose') for _ in range(n-1)]
    stats=dict(regions=regions,pose=False)
    if n==1 or z1 is None:return stats
    p,q,xyz=tracks(cur,prev,z1,255-cv2.dilate(mask,np.ones((9,9),np.uint8)))
    if len(p)<15:return stats
    ok,r,t,idx=cv2.solvePnPRansac(xyz,q,K,None,iterationsCount=150,reprojectionError=2.,
                                   confidence=.995,flags=cv2.SOLVEPNP_EPNP)
    if not ok or idx is None or len(idx)<max(15,len(q)/2):return stats
    i=idx[:,0]
    r,t=cv2.solvePnPRefineLM(xyz[i],q[i],K,None,r,t)
    R=cv2.Rodrigues(r)[0]
    stats.update(pose=True,inliers=len(i))
    bg=np.empty((0,3))
    if z0 is not None:
        bg,_,stats['bg_rejects']=pairs(p[i],q[i],z1,z0,R,t.ravel())
    stats['bg_pairs']=len(bg)
    if len(bg)>=15:
        bias=float(np.median(bg[:,2]))
        noise=float(1.4826*np.median(abs(bg[:,2]-bias)))
        stats.update(bias=bias,sigma=noise)
    for j,row in enumerate(regions,1):
        p,q,xyz=tracks(cur,prev,z1,(components==j).astype(np.uint8)*255)
        row.update(tracks=len(q),reason='tracks')
        if len(q)<3:continue
        pred=cv2.projectPoints(xyz,r,t,K,None)[0][:,0]
        pix=float(np.median(np.linalg.norm(q-pred,axis=1)))
        row.update(two=bool(pix>2.5),pix=pix,reason='no_past_depth' if z0 is None else 'background_depth')
        if z0 is None or len(bg)<15:continue
        delta,z,reasons=pairs(p,q,z1,z0,R,t.ravel())
        row.update(support=len(z),rejects=reasons,reason='region_depth')
        if len(z)<3:continue
        vector=np.median(delta,axis=0)
        thresh=max(.04,.002*np.median(z)**2,3*noise)
        dz=float(vector[2]-bias)
        axial=bool(abs(dz)>thresh)
        row.update(axial=axial,joint=row['two'] or axial,reason='measured',dz=dz,
                   threshold=float(thresh),median_xyz=vector.tolist())
    return stats

if __name__=='__main__':
    root,maskdir=map(Path,sys.argv[1:])
    logs={}
    for s in json.loads((root/'samples.json').read_text()):
        t=str(s['stamp']);f=root/'frames';h=root/'history'
        def read(folder,key):
            return cv2.imread(str(folder/(t+'.png')),-1) if key in s else None
        logs[t]=run_frame(gray(f/(t+'.jpg')),gray(h/(t+'.jpg')),read(f,'depth_stamp'),
                          read(h,'past_depth_stamp'),cv2.imread(str(maskdir/(t+'.png')),0))
    (root/'paired.json').write_text(json.dumps(logs,indent=2))
