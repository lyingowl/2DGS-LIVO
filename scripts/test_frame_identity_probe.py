"""Minimal viability tests for the T-S6-R3-Q0 frame-identity instrumentation.

CPU-only and ROS-free:
  1. FrameIdentityProbe JSONL schema, md5 payload and counters.
  2. Probe writes nothing when the caller passes no probe (default-OFF gate is
     enforced in train_slam.py; here we assert the CLI default is empty via AST,
     without importing ROS).
  3. s6_compare_frame_identity inner self-test (synthetic cross-run pair).

Run:
  python scripts/test_frame_identity_probe.py
"""

import ast
import json
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np  # noqa: E402

from utils.frame_identity_probe import FrameIdentityProbe, image_md5  # noqa: E402
from scripts.s6_compare_frame_identity import compare  # noqa: E402


class _Cam:
    pass


def test_probe_roundtrip():
    cam = _Cam()
    cam.uid = 7
    cam.ts = 1.5
    cam.header_ts = 1.25
    cam.lidar_cloud_ts = 1.25
    cam.lidar_depth_dt = 0.01
    cam.lidar_depth = None
    cam.image_name = 'frame_000007'
    image = np.zeros((4, 5, 3), dtype=np.uint8)
    kf = {'pose': np.eye(4, dtype=np.float32), 'odom_header_ts': 1.2,
          'recv_ts': 9.9, 'time_mode': 'header', 'image': image,
          'ts': 1.5, 'header_ts': 1.25}
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'probe.jsonl')
        probe = FrameIdentityProbe(path, run_id='unit')
        probe.record_flush([{'ts': 1.0, 'header_ts': 1.0},
                            {'ts': 1.1, 'header_ts': 1.1}])
        probe.record_drop('stale', {'ts': 0.5, 'header_ts': 0.5})
        probe.record_frame(cam, kf, 'test', queue_depth=3)
        probe.close()
        lines = [json.loads(line) for line in open(path)]
        assert [rec['event'] for rec in lines] == ['start', 'flush', 'drop', 'frame', 'end'], lines
        frame = [rec for rec in lines if rec['event'] == 'frame'][0]
        assert frame['uid'] == 7 and frame['split'] == 'test', frame
        assert frame['image_md5'] == image_md5(image), frame
        end = [rec for rec in lines if rec['event'] == 'end'][0]
        assert end['frames'] == 1 and end['flushed'] == 2, end
        assert end['drops'] == {'stale': 1}, end


def test_cli_gate_default_off():
    tree = ast.parse((REPO / 'train_slam.py').read_text())
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'add_argument':
            if node.args and isinstance(node.args[0], ast.Constant) \
                    and node.args[0].value == '--frame_identity_probe_path':
                found.append(node)
    assert len(found) == 1, found
    kw = {k.arg: k.value for k in found[0].keywords}
    assert ast.literal_eval(kw['default']) == '', kw


def test_compare_selftest():
    import scripts.s6_compare_frame_identity as cmp_mod
    assert cmp_mod._selftest() == 0


if __name__ == '__main__':
    test_probe_roundtrip()
    test_cli_gate_default_off()
    test_compare_selftest()
    print('frame-identity viability tests OK')
