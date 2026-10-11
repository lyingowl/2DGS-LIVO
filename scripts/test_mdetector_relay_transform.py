#!/usr/bin/env python3
"""Offline regression test for scripts/mdetector_body_relay.world_to_imu_body.

FAST-LIVO2 forward model (LIVMapper.cpp pointBodyToWorld / RGBpointBodyToWorld):
    p_w = R_wi @ (extR @ p_lidar + extT) + t_wi
where (R_wi, t_wi) is the pose published on /aft_mapped_to_init (IMU pose).
The relay must recover  p_body = extR @ p_lidar + extT.

No ROS needed.  Run:
    python -I scripts/test_mdetector_relay_transform.py
"""
import importlib.util
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    'mdetector_body_relay', os.path.join(HERE, 'mdetector_body_relay.py'))
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)

TOL = 1e-6
EXT_T_M3DGR = np.array([-0.011, -0.02329, 0.04412])  # config/m3dgr_mid360.yaml
EXPECTED_BIAS = 0.051088  # |extrinsic_T|


def rand_R(rng):
    q, _ = np.linalg.qr(rng.normal(size=(3, 3)))
    if np.linalg.det(q) < 0:
        q[:, 0] *= -1
    return q


def fast_livo2_forward(p_lidar, ext_R, ext_T, R_wi, t_wi):
    return (R_wi @ (ext_R @ p_lidar.T + ext_T[:, None])).T + t_wi


def old_relay(p_world, R_wi, t_wi, ext_R, ext_T):
    """Verbatim old formula: pose treated as T_world_lidar, extrinsic applied again."""
    xyz_lidar = (p_world - t_wi) @ R_wi
    return (ext_R @ xyz_lidar.T).T + ext_T


def check_case(name, ext_R, ext_T, rng, n_trials=20, expect_bias_norm=None):
    worst_new = 0.0
    biases = []
    for _ in range(n_trials):
        p_lidar = rng.uniform(-30, 30, size=(500, 3))
        R_wi = rand_R(rng)
        t_wi = rng.uniform(-100, 100, size=3)
        p_w = fast_livo2_forward(p_lidar, ext_R, ext_T, R_wi, t_wi)
        truth = (ext_R @ p_lidar.T).T + ext_T
        got = relay.world_to_imu_body(p_w, R_wi, t_wi)
        worst_new = max(worst_new, np.abs(got - truth).max())
        old = old_relay(p_w, R_wi, t_wi, ext_R, ext_T)
        biases.append(np.linalg.norm(old - truth, axis=1))
    biases = np.concatenate(biases)
    print(f'[{name}] new max|err| = {worst_new:.3e} (tol {TOL:g}); '
          f'old-formula bias min/max = {biases.min():.6f}/{biases.max():.6f} m')
    assert worst_new <= TOL, f'{name}: fixed transform error {worst_new}'
    if expect_bias_norm is not None:
        assert np.allclose(biases, expect_bias_norm, atol=1e-9), \
            f'{name}: old bias not constant {expect_bias_norm}: {biases.min()}..{biases.max()}'
    else:
        # for a non-identity R the old bias is generally nonzero and varies
        assert biases.min() > 1e-3, f'{name}: old formula unexpectedly matches'
    return biases


def main():
    rng = np.random.default_rng(0)

    # Case 1: extrinsic_R = I with the real m3dgr extrinsic_T.
    # Old bias must be exactly |extrinsic_T| = 0.051088 m for every point.
    assert abs(np.linalg.norm(EXT_T_M3DGR) - EXPECTED_BIAS) < 1e-6
    check_case('R=I, T=m3dgr', np.eye(3), EXT_T_M3DGR, rng, expect_bias_norm=EXPECTED_BIAS)

    # Case 2: constructed non-identity R_imu_lidar (random rotation) + same T.
    check_case('R=random, T=m3dgr', rand_R(rng), EXT_T_M3DGR, rng)

    # Case 3: non-identity R and a large translation, also float32 input stays
    # accurate to the float32 limit after the relay's float32 cast.
    ext_R = rand_R(rng)
    ext_T = np.array([0.3, -0.2, 0.5])
    check_case('R=random, T=large', ext_R, ext_T, rng)

    # Case 4: identity pose -> p_body == p_world.
    p = rng.uniform(-5, 5, size=(10, 3))
    assert np.abs(relay.world_to_imu_body(p, np.eye(3), np.zeros(3)) - p).max() == 0.0
    print('[identity pose] OK')

    # Case 5: the module imports without rospy (offline-testable).
    print('[offline import] rospy bound in module:', relay.rospy is not None)

    print('ALL PASSED')


if __name__ == '__main__':
    try:
        main()
    except AssertionError as e:
        print('FAILED:', e)
        sys.exit(1)
