#!/usr/bin/env python3
"""Diagnostic local RGB-D pose chain, using TRAIN images only.

PnP corrections are a noisy intervention, not reference poses. Test-frame
corrections are interpolated between train frames without using test RGB-D.
"""
import argparse
import json
from pathlib import Path
import cv2
import numpy as np
from scipy.spatial.transform import Rotation, Slerp
from research_psnr_probe import load_records, write_csv


def relative_pose(d,e):
    a=cv2.cvtColor(d['image'],cv2.COLOR_RGB2GRAY)
    b=cv2.cvtColor(e['image'],cv2.COLOR_RGB2GRAY)
    z=d['lidar_depth']
    yy,xx=np.where(np.isfinite(z)&(z>0)&(z<1e6))
    eig=cv2.cornerMinEigenVal(a,blockSize=5)
    good=eig[yy,xx]>1e-4
    yy,xx=yy[good],xx[good]
    pc=np.c_[(xx-float(d['cx']))/float(d['fx'])*z[yy,xx],
             (yy-float(d['cy']))/float(d['fy'])*z[yy,xx],z[yy,xx]]
    raw=e['pose']@np.linalg.inv(d['pose'])
    target=pc@raw[:3,:3].T+raw[:3,3]
    uv=target[:,:2]/np.maximum(target[:,2:3],1e-8)*[float(e['fx']),float(e['fy'])]+[float(e['cx']),float(e['cy'])]
    ok=(target[:,2]>.2)&(uv[:,0]>=4)&(uv[:,0]<b.shape[1]-4)&(uv[:,1]>=4)&(uv[:,1]<b.shape[0]-4)
    pc,uv,xx,yy=pc[ok],uv[ok],xx[ok],yy[ok]
    if len(pc)<12:
        return None,dict(n_tracks=len(pc),n_inliers=0)
    source=np.c_[xx,yy].astype('float32').reshape(-1,1,2)
    dest,ok,_=cv2.calcOpticalFlowPyrLK(a,b,source,uv.astype('float32').reshape(-1,1,2),
        winSize=(15,15),maxLevel=3,flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
    back,backok,_=cv2.calcOpticalFlowPyrLK(b,a,dest,None,winSize=(15,15),maxLevel=3)
    keep=(ok[:,0]>0)&(backok[:,0]>0)&(np.linalg.norm(back[:,0]-source[:,0],axis=1)<.75)
    pc,dest=pc[keep],dest[keep,0]
    info=dict(n_tracks=len(pc),n_inliers=0)
    if len(pc)<12:
        return None,info
    K=np.array([[float(e['fx']),0,float(e['cx'])],[0,float(e['fy']),float(e['cy'])],[0,0,1.]])
    success,rvec,tvec,idx=cv2.solvePnPRansac(pc.astype('float64'),dest.astype('float64'),K,None,
        iterationsCount=300,reprojectionError=2.,confidence=.999,flags=cv2.SOLVEPNP_EPNP)
    if not success or idx is None or len(idx)<12:
        return None,info
    idx=idx[:,0]
    rvec,tvec=cv2.solvePnPRefineLM(pc[idx].astype('float64'),dest[idx].astype('float64'),K,None,rvec,tvec)
    T=np.eye(4);T[:3,:3]=cv2.Rodrigues(rvec)[0];T[:3,3]=tvec[:,0]
    fit,_=cv2.projectPoints(pc[idx].astype('float64'),rvec,tvec,K,None)
    info.update(n_inliers=len(idx),median_fit_px=float(np.median(np.linalg.norm(fit[:,0]-dest[idx],axis=1))))
    return T,info


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--replay',required=True);p.add_argument('--start',type=int,default=320)
    p.add_argument('--count',type=int,default=25);p.add_argument('--test-every',type=int,default=8)
    p.add_argument('--out',required=True)
    args=p.parse_args();cv2.setRNGSeed(17)
    records=load_records(args.replay,'keyframe')[args.start:args.start+args.count]
    train=[i for i in range(len(records)) if not (args.test_every>0 and (i+1)%args.test_every==0)]
    corrected={train[0]:records[train[0]][1]['pose'].astype('float64')}
    rows=[]
    for i,j in zip(train[:-1],train[1:]):
        uid,d=records[i];vid,e=records[j]
        T,info=relative_pose(d,e)
        # Fail explicitly instead of silently filling an unreliable trajectory.
        if T is None or info['n_inliers']/max(info['n_tracks'],1)<.35:
            raise RuntimeError(f'Insufficient static tracking support: {uid}->{vid}: {info}')
        corrected[j]=T@corrected[i]
        rows.append(dict(uid=uid,target_uid=vid,**info))
    deltas={i:corrected[i]@np.linalg.inv(records[i][1]['pose']) for i in train}
    for i in range(len(records)):
        if i in corrected:
            continue
        left=max(j for j in train if j<i);right=min(j for j in train if j>i)
        times=[float(records[j][1]['ts']) for j in (left,right)]
        ts=float(records[i][1]['ts']);u=(ts-times[0])/(times[1]-times[0])
        delta=np.eye(4)
        delta[:3,:3]=Slerp(times,Rotation.from_matrix(np.stack([deltas[j][:3,:3] for j in (left,right)])))(ts).as_matrix()
        delta[:3,3]=(1-u)*deltas[left][:3,3]+u*deltas[right][:3,3]
        corrected[i]=delta@records[i][1]['pose']
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    payload=dict(method='train_only_sequential_rgbd_pnp',test_every=args.test_every,
                 poses={str(records[i][0]):T.tolist() for i,T in sorted(corrected.items())})
    (out/'poses.json').write_text(json.dumps(payload,indent=2))
    write_csv(out/'pairs.csv',rows)
    print('Pose chain complete:',out)


if __name__=='__main__':main()
