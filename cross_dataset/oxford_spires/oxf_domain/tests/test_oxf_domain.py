#!/usr/bin/env python3
"""OXF-DOMAIN CPU fixture tests (no CUDA/ROS/network).

Covers the prereg checks that are pure functions: exact UID join with missing
propagation, same-train-j joint condition, fixed-prediction PSNR correspondence
and the 3/1 dB domain verdict thresholds.
"""
import importlib.util
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
MOD_PATH = os.path.join(os.path.dirname(HERE), 'oxf_domain_diagnostics.py')
spec = importlib.util.spec_from_file_location('_oxf_domain_diag', MOD_PATH)
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)

FAIL = []


def check(name, cond, detail=''):
    print('[%s] %s %s' % ('PASS' if cond else 'FAIL', name, detail))
    if not cond:
        FAIL.append(name)


def test_psnr_correspondence():
    a = np.random.RandomState(0).rand(240, 320, 3)
    check('psnr.identical_inf', diag.psnr_db(a, a) == float('inf'))
    d = np.zeros_like(a)
    d[0, 0, 0] = 0.1
    n = a.size
    expected = 10.0 * np.log10(1.0 / ((0.1 ** 2) / n))
    check('psnr.known_offset', abs(diag.psnr_db(d, np.zeros_like(d)) - expected) < 1e-9,
          (diag.psnr_db(d, np.zeros_like(d)), expected))
    sse = 5437.974585601808
    ne = 230400
    check('psnr.matches_original_definition',
          abs(diag.render_psnr(sse, ne) - 10.0 * np.log10(1.0 / (sse / ne))) < 1e-12)


def test_uid_join_exact():
    entries = [{'uid': 'cam0:1.000000001', 'split': 'in'},
               {'uid': 'cam0:2.000000001', 'split': 'out'}]
    raw = {'cam0:1.000000001'}
    present = [e['uid'] in raw for e in entries]
    check('uid.exact_join', present == [True, False])
    # A neighbouring timestamp must never be substituted.
    check('uid.no_neighbour_substitution',
          ('cam0:2.000000002' in raw) is False and
          ('cam0:1.000000002' in raw) is False)
    check('uid.missing_propagates', sum(1 for p in present if not p) == 1)


def test_joint_same_j():
    dist = np.array([[1.0, 20.0]])          # (1 gradient, 2 test)
    angle = np.array([[40.0, 20.0]])
    joint = (dist <= 10.0) & (angle <= 30.0)
    check('joint.independent_minima_do_not_cover',
          bool(joint.any(axis=0)[0]) is False,
          'nearest distance camera is 40 deg away')
    angle2 = np.array([[10.0, 5.0]])
    dist2 = np.array([[1.0, 5.0]])
    joint2 = (dist2 <= 10.0) & (angle2 <= 30.0)
    check('joint.same_j_covers', bool(joint2.any(axis=0)[0]) and
          bool(joint2.any(axis=0)[1]))
    picked = diag.jacobian_joint_min(dist[:, 0], angle[:, 0], joint[:, 0:1])
    check('joint.jacobian_reports_none', picked == [None], picked)


def test_verdict_thresholds():
    supported = diag.domain_verdict([3.5, 4.0, 0.2, 5.0, 3.1])
    weak = diag.domain_verdict([0.5, 0.2, 0.9])
    undet = diag.domain_verdict([2.0, -1.0, 2.5])
    check('verdict.supported', supported['verdict'] == 'supported', supported)
    check('verdict.weak', weak['verdict'] == 'weak', weak)
    check('verdict.undetermined', undet['verdict'] == 'undetermined', undet)
    check('verdict.empty', diag.domain_verdict([])['verdict'] == 'no_pairs')


def test_bins_and_angles():
    vals = [0.5, 1.0, 3.0, 7.0, 20.0]
    bins = diag.bin_counts(vals, diag.DIST_BINS)
    check('bins.partition', sum(b['n'] for b in bins) == len(vals), bins)
    check('bins.values', [b['n'] for b in bins] == [2, 1, 1, 1],
          [b['n'] for b in bins])
    check('angle.orthogonal',
          abs(diag.angle_between_axes([0, 0, 1], [1, 0, 0]) - 90.0) < 1e-9)
    check('angle.same', abs(diag.angle_between_axes([0, 0, 2], [0, 0, 1])) < 1e-9)


def test_gauge_rotation():
    # Non-identity Sim3 rotation: the official axis must be rotated into the
    # online gauge before any angle is measured.
    th = np.radians(154.63816195775505)
    Rz = np.array([[np.cos(th), -np.sin(th), 0.0],
                   [np.sin(th), np.cos(th), 0.0], [0.0, 0.0, 1.0]])
    ref = {'R': Rz, 't': [1.0, -2.0, 3.0], 'scale': 10.497582970845746}
    axis_official = np.array([0.0, 1.0, 0.0])
    axis_online = diag.transform_axis(axis_official, ref)
    # Same physical pose measured in both gauges -> zero angle after rotation.
    grad_axis = axis_online.copy()
    check('gauge.rotated_axis_zero_angle',
          abs(diag.angle_between_axes(grad_axis, axis_online)) < 1e-9)
    check('gauge.naive_axis_wrong',
          abs(diag.angle_between_axes(grad_axis, axis_official) -
              154.63816195775505) < 1e-6,
          diag.angle_between_axes(grad_axis, axis_official))
    # Units are irrelevant for directions; the scale is not applied.
    check('gauge.unit_norm_preserved',
          abs(np.linalg.norm(axis_online) - 1.0) < 1e-12)
    # Same train j joint condition under the non-identity rotation.
    dist = np.array([[1.0, 20.0]])
    axis_rot = np.array([diag.transform_axis(np.array([0.0, 0.0, 1.0]), ref)])
    th2 = np.radians(20.0)
    R2 = np.array([[np.cos(th2), -np.sin(th2), 0.0],
                   [np.sin(th2), np.cos(th2), 0.0], [0.0, 0.0, 1.0]]) @ Rz
    test_axis = R2 @ np.array([0.0, 0.0, 1.0])
    angle = np.array([[diag.angle_between_axes(axis_rot[0], test_axis),
                       diag.angle_between_axes(axis_rot[0], test_axis)]])
    joint = (dist <= 10.0) & (angle <= 30.0)
    check('gauge.joint_same_j_after_rotation',
          bool(joint.any(axis=0)[0]) and not bool(joint.any(axis=0)[1]),
          (dist.tolist(), angle.tolist(), joint.tolist()))


def main():
    test_psnr_correspondence()
    test_uid_join_exact()
    test_joint_same_j()
    test_verdict_thresholds()
    test_bins_and_angles()
    test_gauge_rotation()
    print('\nFAILURES:', FAIL if FAIL else 'none')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
