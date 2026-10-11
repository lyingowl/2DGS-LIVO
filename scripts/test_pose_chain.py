#!/usr/bin/env python
"""E-S6-R3/P1: pose_chain gate tests (CPU only, no ROS master needed).

1. default (lidar_legacy) odom_to_matrix == pre-change odom_to_matrix (from
   `git show HEAD:ros_bridge.py`) element-wise exactly (np.array_equal), same inputs.
2. imu_fastlivo == hand-written FAST-LIVO2 chain (vio.cpp:30-33,57-58,1431-1432):
   Rli=extR^T, Pli=-extR^T extT, Rci=Rcl Rli, Pci=Rcl Pli+Pcl,
   Rcw=Rci Rwi^T, Pcw=-Rci Rwi^T Pwi + Pci   (max abs err < 1e-9).
3. loader: priority / agreement / no identity fallback; bridge refuses imu_fastlivo w/o extrinsic.
Run: python scripts/test_pose_chain.py
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
import types

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import ros_bridge  # noqa: E402

FASTLIVO_CFG = '/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml'
CALIB_V2 = os.path.join(REPO, 'config/pinhole_m3dgr_v2_imu.yaml')
CALIB_V1 = os.path.join(REPO, 'config/pinhole_m3dgr.yaml')

n_pass = n_fail = 0


def check(name, ok, detail=''):
    global n_pass, n_fail
    if ok:
        n_pass += 1
    else:
        n_fail += 1
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def load_head_module():
    src = subprocess.check_output(['git', 'show', 'HEAD:ros_bridge.py'], cwd=REPO, text=True)
    d = tempfile.mkdtemp(prefix='pose_chain_head_')
    p = os.path.join(d, 'ros_bridge_head.py')
    with open(p, 'w') as f:
        f.write(src)
    spec = importlib.util.spec_from_file_location('ros_bridge_head', p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def bare_bridge(cls, T_cl, **attrs):
    b = object.__new__(cls)
    b._verbose_logs = False
    b._pose_lock = threading.Lock()
    b.T_lidar_camera = T_cl
    for k, v in attrs.items():
        setattr(b, k, v)
    return b


def fake_odom(q, p):
    ns = types.SimpleNamespace
    return ns(pose=ns(pose=ns(position=ns(x=p[0], y=p[1], z=p[2]),
                              orientation=ns(x=q[0], y=q[1], z=q[2], w=q[3]))))


def quat_to_R(q):
    x, y, z, w = q
    return np.array([[1 - 2*y*y - 2*z*z, 2*x*y - 2*z*w, 2*x*z + 2*y*w],
                     [2*x*y + 2*z*w, 1 - 2*x*x - 2*z*z, 2*y*z - 2*x*w],
                     [2*x*z - 2*y*w, 2*y*z + 2*x*w, 1 - 2*x*x - 2*y*y]])


def main():
    import yaml
    with open(CALIB_V1) as f:
        T_cl = np.array(yaml.safe_load(f)['T_lidar_camera'], dtype=np.float64)
    with open(FASTLIVO_CFG) as f:
        ext = yaml.safe_load(f)['extrin_calib']
    extR = np.array(ext['extrinsic_R'], dtype=np.float64).reshape(3, 3)
    extT = np.array(ext['extrinsic_T'], dtype=np.float64)
    Rcl = np.array(ext['Rcl'], dtype=np.float64).reshape(3, 3)
    Pcl = np.array(ext['Pcl'], dtype=np.float64)
    check('T_lidar_camera(yaml) == FAST-LIVO2 Rcl/Pcl',
          np.array_equal(T_cl[:3, :3], Rcl) and np.array_equal(T_cl[:3, 3], Pcl))

    rng = np.random.default_rng(20261011)
    N = 2000
    qs = rng.normal(size=(N, 4))
    qs /= np.linalg.norm(qs, axis=1, keepdims=True)
    ps = rng.uniform(-50, 50, size=(N, 3))

    head = load_head_module()
    b_old = bare_bridge(head.SLAMDataBridge, T_cl)
    b_def = bare_bridge(ros_bridge.SLAMDataBridge, T_cl, pose_chain='lidar_legacy',
                        T_imu_lidar=None, _T_lidar_imu=None)
    T_il, src = ros_bridge.load_imu_lidar_extrinsic(fastlivo_config=FASTLIVO_CFG)
    b_imu = bare_bridge(ros_bridge.SLAMDataBridge, T_cl, pose_chain='imu_fastlivo',
                        T_imu_lidar=T_il, _T_lidar_imu=np.linalg.inv(T_il))

    n_eq = 0
    max_err_imu = 0.0
    max_dc = 0.0
    for q, p in zip(qs, ps):
        msg = fake_odom(q, p)
        a = b_old.odom_to_matrix(msg)
        d = b_def.odom_to_matrix(msg)
        n_eq += int(np.array_equal(a, d) and a.dtype == d.dtype and a.shape == d.shape)
        # FAST-LIVO2 hand chain
        Rwi, Pwi = quat_to_R(q), np.asarray(p, dtype=np.float64)
        Rli = extR.T
        Pli = -extR.T @ extT
        Rci = Rcl @ Rli
        Pci = Rcl @ Pli + Pcl
        Rcw = Rci @ Rwi.T
        Pcw = -Rci @ Rwi.T @ Pwi + Pci
        e = b_imu.odom_to_matrix(msg)
        max_err_imu = max(max_err_imu, np.abs(e[:3, :3] - Rcw).max(), np.abs(e[:3, 3] - Pcw).max(),
                          np.abs(e[3] - [0, 0, 0, 1]).max())
        # camera-centre difference legacy vs imu (expect |extT| when extR=I)
        Ca = -a[:3, :3].T @ a[:3, 3]
        Ce = -e[:3, :3].T @ e[:3, 3]
        max_dc = max(max_dc, abs(np.linalg.norm(Ca - Ce) - np.linalg.norm(extT)))
    check('default lidar_legacy == HEAD odom_to_matrix (np.array_equal)', n_eq == N, f'{n_eq}/{N}')
    check('imu_fastlivo == hand Rci=Rcl*Rli,Pci=Rcl*Pli+Pcl chain', max_err_imu < 1e-9,
          f'max_abs_err={max_err_imu:.3e}')
    # sanity only (not the 1e-9 chain criterion): camera centres are recovered via
    # -R^T t at |p|<=~87 m, so round-off scales with |p|; tol = 1e-9*(1+|p|max).
    tol_dc = 1e-9 * (1.0 + np.abs(ps).max() * np.sqrt(3))
    check('| |C_legacy-C_imu| - |extT| | small (scaled tol)', max_dc < tol_dc,
          f'|extT|={np.linalg.norm(extT):.6f} dev={max_dc:.3e} tol={tol_dc:.1e}')

    # compose_w2c helper mirrors the bridge
    q, p = qs[0], ps[0]
    Two = np.eye(4); Two[:3, :3] = quat_to_R(q); Two[:3, 3] = p
    check('compose_w2c(lidar_legacy) == T_cl@inv(T)',
          np.array_equal(ros_bridge.compose_w2c(T_cl, Two), T_cl @ np.linalg.inv(Two)))

    # loader
    T_y, src_y = ros_bridge.load_imu_lidar_extrinsic(calib_yaml=CALIB_V2)
    check('loader calib_yaml T_imu_lidar == fastlivo extrinsic', np.abs(T_y - T_il).max() <= 1e-12, src_y)
    T_b, src_b = ros_bridge.load_imu_lidar_extrinsic(fastlivo_config=FASTLIVO_CFG, calib_yaml=CALIB_V2)
    check('loader priority fastlivo_config > calib_yaml', src_b.startswith('fastlivo_config:'), src_b)
    for name, kw in [('no source', {}), ('v1 yaml lacks T_imu_lidar', {'calib_yaml': CALIB_V1}),
                     ('missing file', {'fastlivo_config': '/nonexistent.yaml'})]:
        try:
            ros_bridge.load_imu_lidar_extrinsic(**kw)
            check(f'loader raises: {name}', False)
        except (ValueError, OSError) as ex:
            check(f'loader raises: {name}', True, type(ex).__name__)
    d = tempfile.mkdtemp(prefix='pose_chain_cfg_')
    bad = os.path.join(d, 'bad.yaml')
    with open(bad, 'w') as f:
        yaml.safe_dump({'T_imu_lidar': [[1, 0, 0, 0.5], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}, f)
    try:
        ros_bridge.load_imu_lidar_extrinsic(fastlivo_config=FASTLIVO_CFG, calib_yaml=bad)
        check('loader raises on fastlivo/calib mismatch', False)
    except ValueError:
        check('loader raises on fastlivo/calib mismatch', True)
    try:
        ros_bridge.SLAMDataBridge(T_lidar_camera=T_cl, pose_chain='imu_fastlivo', T_imu_lidar=None)
        check('bridge refuses imu_fastlivo without T_imu_lidar', False)
    except ValueError:
        check('bridge refuses imu_fastlivo without T_imu_lidar', True)

    print(f'\n{n_pass}/{n_pass + n_fail} passed')
    return 0 if n_fail == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
