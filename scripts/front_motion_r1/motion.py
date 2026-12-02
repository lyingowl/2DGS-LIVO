"""Test region motion with and without RGB-D ego-motion subtraction at half resolution."""
import json
import sys
import time
from pathlib import Path
import cv2
import numpy as np

K=np.array([[607.79772949218/2,0,328.79772949218/2],[0,607.83526613281/2,245.53321838378/2],[0,0,1.]])
cv2.setNumThreads(1)
cv2.setRNGSeed(19)

def tracks(current,previous,depth,mask):
    xy=cv2.goodFeaturesToTrack(current,600,.008,3,mask=mask)
    empty=(np.empty((0,2)),np.empty((0,2)),np.empty((0,3)))
    if xy is None:return empty
    lk=dict(winSize=(21,21),maxLevel=3)
    uv,ok,_=cv2.calcOpticalFlowPyrLK(current,previous,xy,None,**lk)
    back,ok2,_=cv2.calcOpticalFlowPyrLK(previous,current,uv,None,**lk)
    keep=(ok.ravel()>0)&(ok2.ravel()>0)&(np.linalg.norm((back-xy)[:,0],axis=1)<=1)
    xy=xy[:,0][keep]; uv=uv[:,0][keep]
    orig=[];dest=[];cloud=[]
    for (u,v),(x,y) in zip(xy,uv):
        if not (0<=x<320 and 0<=y<240):continue
        a,b=int(2*u),int(2*v)
        patch=depth[max(0,b-2):b+3,max(0,a-2):a+3]
        valid=patch[(patch>=300)&(patch<=12000)]
        if valid.size<5:continue
        z=np.median(valid)*.001
        orig.append((u,v)); dest.append((x,y)); cloud.append(((u-K[0,2])*z/K[0,0],(v-K[1,2])*z/K[1,1],z))
    if not orig:return empty
    return tuple(np.array(x,dtype=np.float64) for x in (orig,dest,cloud))

def gray(p):
    return cv2.resize(cv2.imread(str(p),cv2.IMREAD_GRAYSCALE),(320,240))

def estimate(cur,prev,depth,mask):
    labels_count,labels=cv2.connectedComponents(mask)
    uncomp=np.zeros_like(mask); comp=np.zeros_like(mask)
    stats=dict(background=0,inliers=0,pose_ok=False,regions=[])
    if depth is None or labels_count==1:return uncomp,comp,stats
    # Leave a band around the semantic contour out of the camera-pose fit.
    bg=255-cv2.dilate(mask,np.ones((9,9),np.uint8))
    _,q,xyz=tracks(cur,prev,depth,bg)
    stats['background']=len(q)
    if len(q)<15:return uncomp,comp,stats
    ok,r,t,inliers=cv2.solvePnPRansac(xyz,q,K,None,iterationsCount=150,reprojectionError=2.,
                                        confidence=.995,flags=cv2.SOLVEPNP_EPNP)
    n=len(inliers) if ok and inliers is not None else 0
    stats['inliers']=n
    if n<15 or n<len(q)/2:return uncomp,comp,stats
    stats['pose_ok']=True
    r,t=cv2.solvePnPRefineLM(xyz[inliers[:,0]],q[inliers[:,0]],K,None,r,t)
    for j in range(1,labels_count):
        area=labels==j
        p,q,xyz=tracks(cur,prev,depth,area.astype(np.uint8)*255)
        if len(q)<3:
            stats['regions'].append(dict(support=len(q)));continue
        predicted=cv2.projectPoints(xyz,r,t,K,None)[0][:,0]
        raw=float(np.median(np.linalg.norm(q-p,axis=1)))
        residual=float(np.median(np.linalg.norm(q-predicted,axis=1)))
        if raw>2.5:uncomp[area]=255
        if residual>2.5:comp[area]=255
        stats['regions'].append(dict(support=len(q),raw=raw,residual=residual))
    return uncomp,comp,stats

if __name__=='__main__':
    root,history,masks,out=map(Path,sys.argv[1:]);out.mkdir(exist_ok=True)
    rows={}
    for s in json.loads((root/'samples.json').read_text()):
        tick=time.perf_counter()
        t=str(s['stamp']); frames=root/'frames'
        depth=cv2.imread(str(frames/(t+'.png')),-1) if 'depth_stamp' in s else None
        u,c,stats=estimate(gray(frames/(t+'.jpg')),gray(history/(t+'.jpg')),depth,cv2.imread(str(masks/(t+'.png')),0))
        stats['ms']=(time.perf_counter()-tick)*1000;rows[t]=stats
        for k,m in [('raw',u),('comp',c)]:cv2.imwrite(str(out/(t+k+'.png')),m)
    (out/'motion.json').write_text(json.dumps(rows,indent=2))
