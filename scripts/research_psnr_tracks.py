#!/usr/bin/env python3
"""Sparse RGB-D tracking/PnP diagnostic; pose corrections are NOT ground truth."""
import argparse
import sys
from pathlib import Path
import cv2
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from research_psnr_probe import load_records, write_csv


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--replay',required=True)
    p.add_argument('--out',required=True)
    args=p.parse_args()
    records=load_records(args.replay,'keyframe')
    rows=[]
    cv2.setRNGSeed(17)
    for start in (0,160,320):
        for gap in (1,4):
            selected=records[start:start+25]
            for (uid,d),(vid,e) in zip(selected[:-gap],selected[gap:]):
                a=cv2.cvtColor(d['image'],cv2.COLOR_RGB2GRAY)
                b=cv2.cvtColor(e['image'],cv2.COLOR_RGB2GRAY)
                z=d['lidar_depth']
                yy,xx=np.where(np.isfinite(z)&(z>0)&(z<1e6))
                # Require local texture before using a LiDAR pixel as a feature.
                eig=cv2.cornerMinEigenVal(a,blockSize=5)
                good=eig[yy,xx]>1e-4
                yy,xx=yy[good],xx[good]
                if len(xx)<10:
                    continue
                pc=np.c_[(xx-float(d['cx']))/float(d['fx'])*z[yy,xx],
                         (yy-float(d['cy']))/float(d['fy'])*z[yy,xx],z[yy,xx]]
                world=(pc-d['pose'][:3,3])@d['pose'][:3,:3]
                target=world@e['pose'][:3,:3].T+e['pose'][:3,3]
                uv=target[:,:2]/np.maximum(target[:,2:3],1e-8)*[float(e['fx']),float(e['fy'])]+[float(e['cx']),float(e['cy'])]
                inside=(target[:,2]>.2)&(uv[:,0]>=4)&(uv[:,0]<b.shape[1]-4)&(uv[:,1]>=4)&(uv[:,1]<b.shape[0]-4)
                world,uv,xx,yy=world[inside],uv[inside],xx[inside],yy[inside]
                if len(xx)<10:
                    continue
                source=np.c_[xx,yy].astype('float32').reshape(-1,1,2)
                dest,ok,_=cv2.calcOpticalFlowPyrLK(a,b,source,uv.astype('float32').reshape(-1,1,2),
                    winSize=(15,15),maxLevel=3,flags=cv2.OPTFLOW_USE_INITIAL_FLOW)
                back,backok,_=cv2.calcOpticalFlowPyrLK(b,a,dest,None,winSize=(15,15),maxLevel=3)
                keep=(ok[:,0]>0)&(backok[:,0]>0)&(np.linalg.norm(back[:,0]-source[:,0],axis=1)<.75)
                world,uv,dest=world[keep],uv[keep],dest[keep,0]
                row=dict(region=start,uid=uid,target_uid=vid,gap=gap,n_tracks=len(dest),
                         n_inliers=0,raw_error_median=float('nan'),fit_error_median=float('nan'),
                         rotation_delta_deg=float('nan'),center_delta_m=float('nan'))
                if len(dest)>=12:
                    K=np.array([[float(e['fx']),0,float(e['cx'])],[0,float(e['fy']),float(e['cy'])],[0,0,1.]])
                    success,rvec,tvec,inliers=cv2.solvePnPRansac(world.astype('float64'),dest.astype('float64'),K,None,
                        iterationsCount=200,reprojectionError=2.,confidence=.999,flags=cv2.SOLVEPNP_EPNP)
                    if success and inliers is not None and len(inliers)>=10:
                        idx=inliers[:,0]
                        rvec,tvec=cv2.solvePnPRefineLM(world[idx].astype('float64'),dest[idx].astype('float64'),K,None,rvec,tvec)
                        fit,_=cv2.projectPoints(world[idx].astype('float64'),rvec,tvec,K,None)
                        R=cv2.Rodrigues(rvec)[0]; old=e['pose']
                        theta=np.arccos(np.clip((np.trace(R@old[:3,:3].T)-1)/2,-1,1))
                        row.update(n_inliers=len(idx),raw_error_median=float(np.median(np.linalg.norm(uv[idx]-dest[idx],axis=1))),
                                   fit_error_median=float(np.median(np.linalg.norm(fit[:,0]-dest[idx],axis=1))),
                                   rotation_delta_deg=float(np.degrees(theta)),
                                   center_delta_m=float(np.linalg.norm(-R.T@tvec[:,0]+old[:3,:3].T@old[:3,3])))
                rows.append(row)
    write_csv(args.out,rows)
    print('Tracked pairs:',len(rows))


if __name__=='__main__':
    main()
