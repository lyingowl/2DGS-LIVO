#!/usr/bin/env python3
"""Sequential, non-overwriting GPU experiments for the 2026-10-16 PSNR audit."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--out', default='output/research_psnr_20261016/runs')
parser.add_argument('--suite', choices=['projection', 'compression', 'alignment'], default='projection')
args = parser.parse_args()
OUT = ROOT / args.out
OUT.mkdir(parents=True, exist_ok=True)
REPLAY = 'output/s6/r3q0_ctl001/replay'

def run(name, projection, seed, count, start=320, extra=(), poses=''):
    dest = OUT / name
    if (dest/'point_cloud/iteration_10000/point_cloud.ply').exists():
        print('SKIP completed:',name,flush=True)
        return
    if (dest/'probe_manifest.json').exists():
        raise RuntimeError(f'Incomplete existing run: {dest}; choose a new output root before retrying')
    dest.mkdir(exist_ok=True)
    cmd = [sys.executable, '-u', 'scripts/research_psnr_probe.py', 'train',
           '--projection', projection, '--poses', poses, '--', '-s', 'dummy', '-m', str(dest),
           '--port', '0',
           '--offline_replay_dir', REPLAY, '--calib_yaml', 'config/pinhole_m3dgr.yaml',
           '--window_size','0','--test_every','8','--replay_ingest_every_n_iters','0',
           '--replay_start_keyframe',str(start),'--replay_max_keyframes',str(count),
           '--opacity_reset_value','0.1','--seed',str(seed),'--iterations','10000',
           '--test_iterations','1000','2900','3100','5900','6100','8900','9100','10000',
           '--save_iterations','10000'] + list(extra)
    print('START',name,time.strftime('%F %T'),flush=True)
    (dest/'command.json').write_text(json.dumps(cmd,indent=2))
    with (dest/'train.log').open('w') as f:
        subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,check=True)
    print('DONE',name,time.strftime('%F %T'),flush=True)

if __name__=='__main__':
    if args.suite == 'projection':
        run('recorded_N25s320_seed1','recorded',1,25)
        run('legacy_N25s320_seed2','legacy',2,25)
        run('recorded_N25s320_seed2','recorded',2,25)
        run('legacy_N1s320_seed1','legacy',1,1)
        run('legacy_N5s320_seed1','legacy',1,5)
    elif args.suite == 'compression':
        run('legacy_N25s320_nomerge_seed1','legacy',1,25,extra=['--merge_every','0'])
        run('legacy_N25s320_noreset_seed1','legacy',1,25,extra=['--opacity_reset_interval','100000'])
        run('legacy_N25s320_nomerge_noreset_seed1','legacy',1,25,
            extra=['--merge_every','0','--opacity_reset_interval','100000'])
    else:
        run('recorded_N25s320_nodepth_seed1','recorded',1,25,extra=['--disable_lidar_depth_loss'])
        run('recorded_N25s320_pnp_nodepth_seed1','recorded',1,25,extra=['--disable_lidar_depth_loss'],
            poses='output/research_psnr_20261016/pose_chain/poses.json')
    print('ALL_DONE',flush=True)
