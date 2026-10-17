#!/usr/bin/env python3
"""Minimal D4 lock test: camera accept completes while writer map_lock is held."""
import json
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import scene  # noqa: E402

# The minimal test does not need a ROS master: the provider only reads this
# one parameter while processing the queued keyframe.
import rospy  # noqa: E402
rospy.get_param = lambda *args, **kwargs: False
for _name in ('loginfo_throttle', 'logwarn_throttle', 'logerr_throttle',
              'loginfo', 'logwarn', 'logerr'):
    setattr(rospy, _name, lambda *args, **kwargs: None)


class FakeProbe:
    def __init__(self):
        self.map_lock = threading.RLock()
        self.stop_gate = None
        self.frozen = False
        self.accepted = threading.Event()
        self.camera_offers = 0

    def stop_requested(self):
        return False

    def offer_camera(self, cam):
        self.camera_offers += 1
        return True

    def accept_camera(self, cam, split):
        self.accepted.set()


def keyframe():
    return {
        'image': np.zeros((24, 32, 3), dtype=np.uint8),
        'pose': np.eye(4, dtype=np.float32),
        'ts': time.time(),
        'header_ts': time.time(),
        'recv_ts': time.time(),
        'odom_header_ts': time.time(),
        'flow_occurrence_id': 'test:rgb:1',
        'input_provenance': None,
    }


def main():
    with tempfile.TemporaryDirectory() as td:
        q = queue.Queue()
        probe = FakeProbe()
        provider = scene.CameraProvider(
            q, td, 32., 32., 16., 12., 32, 24,
            window_size=8, test_every=0, max_keyframe_age_sec=0,
            min_pose_step_m=0, min_pose_rot_deg=0, r3_probe=probe)
        writer_held = threading.Event()
        release = threading.Event()

        def hold_writer():
            with probe.map_lock:
                writer_held.set()
                if not release.wait(3.0):
                    raise RuntimeError('writer lock release timeout')

        holder = threading.Thread(target=hold_writer)
        holder.start()
        assert writer_held.wait(1.0)
        q.put(keyframe())
        ok = probe.accepted.wait(2.0)
        still_held = writer_held.is_set() and holder.is_alive()
        release.set()
        holder.join(timeout=2.0)
        provider.stop_ingest(timeout=2.0)
        result = dict(
            schema='tmr-d4-lock-accept-test-v1', ok=bool(ok and still_held),
            camera_accept_completed_while_writer_held=bool(ok),
            writer_lock_still_held_during_accept=bool(still_held),
            camera_offers=int(probe.camera_offers),
            train_cameras=len(provider.get_train_cameras()))
        out = ROOT / 'output/s6/tmr_preflight/dynamic_order_live_lock/checks/lock_accept.json'
        out.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
        print(json.dumps(result, indent=2, sort_keys=True))
        if not result['ok']:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
