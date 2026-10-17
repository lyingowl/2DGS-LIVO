#!/usr/bin/env python3
"""Real ROS online PSNR experiment: existing s6 runner + isolated probe entry."""
import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import s6_run_online as runner


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--smoke',action='store_true')
    p.add_argument('--protocol',default='output/research_psnr_online_20261016/protocol.json')
    args=p.parse_args()
    os.chdir(ROOT)
    base=ROOT/'output/research_psnr_online_20261016';base.mkdir(exist_ok=True)
    # Fail before ROS launch if another experiment owns the shared master.
    if runner.port_in_use(11311):raise SystemExit('ROS master port is occupied; refusing to interfere')
    sequence=[('psnr_live_smoke_v2',1,True)] if args.smoke else [
        ('psnr_live_depth_s1',1,True),('psnr_live_nodepth_s1',1,False),
        ('psnr_live_nodepth_s2',2,False),('psnr_live_depth_s2',2,True)]
    specification=dict(real_ros=True,source_rate=1.0,sequence=sequence,
        protocol=args.protocol,stabilize_sec=5,measure_sec=20 if args.smoke else 145,
        test_split='exact image MD5: known reference holdouts; unknown images MD5 mod 8 == 0',
        quality='first selection, source checkpoints, window exit and final map',
        projection='production FoV projection; no offline PnP',
        reset_value=.1,window_size=32,
        probe_sha256=hashlib.sha256((ROOT/'scripts/research_psnr_live_probe.py').read_bytes()).hexdigest())
    specification_file=base/('smoke_specification.json' if args.smoke else 'specification.json')
    frozen=json.loads(json.dumps(specification))
    if specification_file.exists():
        if json.loads(specification_file.read_text())!=frozen:
            raise RuntimeError('Frozen specification differs; use a new experiment directory and run IDs')
    else:
        specification_file.write_text(json.dumps(specification,indent=2))
    original_start=runner.start
    for run_id,seed,depth in sequence:
        model=ROOT/'output/s6'/run_id
        if (model/'live_final.ply').exists() and (model/'live_probe_summary.json').exists():
            print('SKIP complete',run_id,flush=True);continue
        if model.exists():raise RuntimeError(f'Refusing to overwrite existing run {model}')
        extra_monitors=[]
        def start(cmd,log_path,env=None):
            if Path(log_path).name=='_hz_render.log':
                duration=15 if args.smoke else 60
                for name,topic in [('rgb','/rgb_img'),('odom','/aft_mapped_to_init'),('cloud','/cloud_registered')]:
                    extra_monitors.append(original_start(
                        f'source {runner.ROS_SETUP} && timeout {duration} rostopic hz {topic}',
                        Path(log_path).parent/f'input_{name}_hz.log'))
            if Path(log_path).name=='train_stdout.log':
                cmd=cmd.replace('python -u train_slam.py','python -u scripts/research_psnr_live_probe.py',1)
                extra=['--live-protocol',args.protocol,'--test_every','0','--window_size','32',
                       '--opacity_reset_value','0.1','--save_iterations','999999999',
                       '--loss_plot_interval','0']
                if not depth:extra.append('--disable_lidar_depth_loss')
                cmd+=' '+shlex.join(extra)
            return original_start(cmd,log_path,env=env)
        runner.start=start
        sys.argv=['s6_run_online.py','--run-id',run_id,'--mode','smoke' if args.smoke else 'full',
                  '--measure-sec','20' if args.smoke else '145','--stabilize-sec','5',
                  '--hz-sec','15' if args.smoke else '60','--stamp-sec','15' if args.smoke else '45',
                  '--clock-mode','sim','--no-rviz','--record-replay','--disable-iter-eval','--seed',str(seed)]
        print('START',run_id,'depth',depth,flush=True)
        runner.main()
        for monitor in extra_monitors:
            runner.finish(monitor,timeout=2)
        if not (model/'live_final.ply').exists() or not (model/'live_probe_summary.json').exists():
            raise RuntimeError(f'Run ended without a complete final snapshot: {run_id}')
        summary=json.loads((model/'live_probe_summary.json').read_text())
        if summary['holdout_update_violations']:raise RuntimeError('Held-out camera received optimization')
        print('DONE',run_id,'updates',summary['updates'],'accepted',summary['accepted'],flush=True)
    print('ALL_DONE',flush=True)


if __name__=='__main__':main()
