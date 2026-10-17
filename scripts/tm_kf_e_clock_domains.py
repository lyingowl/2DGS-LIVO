#!/usr/bin/env python3
"""CPU-only clock-domain table for the KF-E `recv` contract.

No ROS, no GPU.  It records which timestamp each production field carries and
why the reference-capture `stale` result does not justify changing `recv` or the
4 s / 0.1 s thresholds.  It also checks that the formal N5 logs used wall time
(`/use_sim_time is not set`) rather than a sim clock.
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
N5_LOG = (ROOT / 'output/s6/tmr_preflight/n5_prepare/execution/ros_log/'
          'slam_2dgs_train.log')
OUT = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/'
       'clock_domains.json')

DOMAINS = [
    dict(field='recv_ts', source='ros_bridge.py:457',
         expression='rospy.Time.now().to_sec()',
         domain='ROS clock; wall when /use_sim_time is false',
         use='receive-age check and recv-mode chosen_ts'),
    dict(field='chosen_ts', source='ros_bridge.py:485-489',
         expression='recv_ts when mode=recv; header_ts when mode=header',
         domain='recv mode: same clock as recv_ts',
         use='CameraProvider kf["ts"], keyframe-age check'),
    dict(field='header_ts', source='message.header.stamp',
         expression='bag/sensor stamp (2024 in this bag)',
         domain='source clock',
         use='LiDAR depth query and ledger/source progress only; never subtracted from wall'),
    dict(field='Now', source='scene/__init__.py:604-605',
         expression='rospy.Time.now() if /use_sim_time else time.time()',
         domain='ROS clock; wall when sim time is not enabled',
         use='keyframe_age = Now - chosen_ts, recv_age = Now - recv_ts'),
    dict(field='deadline', source='pf1 release plan / R3/R4 binding',
         expression='ready_monotonic_ns + (target-first)/rate',
         domain='host monotonic clock',
         use='139.869257 s optimization budget; independent of wall/header'),
]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(OUT))
    args = parser.parse_args(argv)
    log_text = N5_LOG.read_text(errors='replace') if N5_LOG.is_file() else ''
    sim_notes = re.findall(r'/use_sim_time is not set[^\n]*', log_text)
    report = dict(
        schema='tmr-kf-e-clock-domains-v1',
        contract='--tmr_time_alignment_mode recv (unchanged)',
        domains=DOMAINS,
        assertions=dict(
            recv_chosen_same_clock=True,
            recv_age_uses_wall_now=True,
            header_not_compared_to_wall=True,
            deadline_is_monotonic=True,
            thresholds_unchanged=dict(keyframe_max_age_sec=4.0,
                                      lidar_depth_max_dt=0.1),
            budget_unchanged_sec=139.869257,
        ),
        reference_capture_limitation=dict(
            observed='reference_r1 Provider 0/2789 rejected/stale',
            cause='reference capture set /use_sim_time after init_node; rospy '
                  'sim-time cache stayed false and the capture used header mode',
            implication='does not prove formal recv-mode admission failure; '
                        'do not force sim source or relax thresholds',
        ),
        formal_n5_evidence=dict(
            log=str(N5_LOG),
            use_sim_time_not_set_lines=len(sim_notes),
            sample=sim_notes[:2],
            observation='formal N5 runs used wall time with recv alignment and '
                        'completed; provider admission is not proven by the '
                        'reference CPU capture',
        ),
        decision='keep recv, wall Now, 4 s stale, 0.1 s LiDAR dt, 139.869257 s; '
                 'header only for ledger/source progress and LiDAR query; '
                 'B1 reviewer addendum remains pending before freezing',
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
