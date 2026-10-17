"""CPU counterexamples for the pre-ready recv clock check.

    CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
        scripts/test_tm_kf_e_clock_preflight.py
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import train_slam  # noqa: E402
sys.path.insert(0, str(ROOT / 'scripts'))
import tm_kf_e_runner as runner  # noqa: E402


class _Time:
    def __init__(self, value):
        self.value = value

    def to_sec(self):
        return self.value


class _Cam:
    def __init__(self, recv, chosen, header, uid=0):
        self.recv_ts = recv
        self.ts = chosen
        self.header_ts = header
        self.frame_uid = uid
        self.uid = uid


def run():
    checks = []
    tmp = Path(tempfile.mkdtemp(prefix='kfe_clock_')) / 'clock.json'

    def set_clock(param, now, wall):
        train_slam.rospy.get_param = lambda name, default=None: param
        train_slam.rospy.Time = type('T', (), {'now': staticmethod(lambda: _Time(now))})
        train_slam.time.time = lambda: wall

    def check(name, condition, detail=None):
        if not condition:
            raise AssertionError('%s failed: %r' % (name, detail))
        checks.append(dict(name=name, ok=True, detail=detail))

    original = (train_slam.rospy.get_param, train_slam.rospy.Time,
                train_slam.time.time)

    # B1: pin/verify must use the explicit task URI, not ambient ROS_MASTER_URI.
    import os
    import rosgraph
    calls = []

    class _FakeMaster:
        def __init__(self, name, uri):
            self.name, self.uri = name, uri
            self.value = False
            self.set_calls = self.get_calls = 0
            calls.append(self)

        def setParam(self, key, value):
            self.set_calls += 1
            self.value = value

        def getParam(self, key):
            self.get_calls += 1
            return self.value

    real_master = rosgraph.Master
    old_uri = os.environ.get('ROS_MASTER_URI')
    rosgraph.Master = _FakeMaster
    try:
        os.environ['ROS_MASTER_URI'] = 'http://polluted.invalid:1'
        pinned_master = runner._pin_master_param('http://task-local:12345')
        check('pin_uses_explicit_task_uri',
              len(calls) == 1 and calls[0].uri == 'http://task-local:12345'
              and pinned_master is calls[0] and calls[0].set_calls == 1
              and calls[0].get_calls == 1 and calls[0].value is False, calls[0].uri)
        calls.clear()
        class _WrongMaster(_FakeMaster):
            def __init__(self, name, uri):
                super().__init__(name, uri)
                self.value = True

            def setParam(self, key, value):
                self.set_calls += 1  # deliberately does not take effect
        rosgraph.Master = _WrongMaster
        try:
            runner._pin_master_param('http://task-local:12345')
        except RuntimeError as error:
            check('pin_verify_rejects_nonfalse', 'not pinned false' in str(error))
        else:
            raise AssertionError('non-false pin accepted')
    finally:
        rosgraph.Master = real_master
        if old_uri is None:
            os.environ.pop('ROS_MASTER_URI', None)
        else:
            os.environ['ROS_MASTER_URI'] = old_uri
    try:
        set_clock(False, 1000.1, 1000.1)
        cam = _Cam(1000.0, 1000.0, 100.0)
        result = train_slam._verify_recv_clock_contract([cam], evidence_path=str(tmp))
        check('wall_recv_chosen_ok', result['ok'] is True
              and abs(result['rows'][0]['recv_age_sec'] - 0.1) < 1e-6
              and result['rows'][0]['header_age_sec'] > 800,
              result)
        check('evidence_written', json.loads(tmp.read_text())['ok'] is True)

        set_clock(True, 1000.1, 1000.1)
        try:
            train_slam._verify_recv_clock_contract([cam], evidence_path=str(tmp))
        except RuntimeError as error:
            check('sim_true_rejected', 'use_sim_time' in str(error))
        else:
            raise AssertionError('sim true accepted')

        set_clock(False, 1200.0, 1000.0)
        try:
            train_slam._verify_recv_clock_contract([cam], evidence_path=str(tmp))
        except RuntimeError as error:
            check('non_wall_now_rejected', 'not wall' in str(error))
        else:
            raise AssertionError('non-wall now accepted')

        set_clock(False, 1005.5, 1005.5)
        stale = _Cam(1000.0, 1000.0, 100.0)
        try:
            train_slam._verify_recv_clock_contract([stale], evidence_path=str(tmp))
        except RuntimeError as error:
            check('stale_recv_rejected', 'recv_age' in str(error))
        else:
            raise AssertionError('stale recv accepted')

        set_clock(False, 1000.1, 1000.1)
        try:
            train_slam._verify_recv_clock_contract([], evidence_path=str(tmp))
        except RuntimeError as error:
            check('no_camera_rejected', 'no camera' in str(error))
        else:
            raise AssertionError('empty camera list accepted')
    finally:
        train_slam.rospy.get_param, train_slam.rospy.Time, train_slam.time.time = original

    return dict(schema='tmr-kf-e-clock-preflight-cpu-v1', ok=True,
                checks=checks, n_checks=len(checks),
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True, default=str))
