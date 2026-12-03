"""Compare R2 background corner pairs vs smooth spatially-dispersed background surfaces."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from scripts.front_motion_r1.motion import K, gray, tracks
from scripts.front_motion_r2.paired import pairs


def local_depth_ptp(depth, uv):
    uv_arr = np.asarray(uv, dtype=np.float64)
    if uv_arr[0] < 0 or uv_arr[1] < 0:
        return None, None, 'missing'
    x, y = (2 * uv_arr).astype(int)
    h, w = depth.shape[:2]
    if x >= w or y >= h:
        return None, None, 'missing'
    values = depth[max(0, y - 2):min(h, y + 3), max(0, x - 2):min(w, x + 3)]
    values = values[(values >= 300) & (values <= 12000)]
    if values.size < 5:
        return None, None, 'missing'
    ptp = float(np.ptp(np.percentile(values, [10, 90])))
    if ptp > 200:
        return None, None, 'edge'
    return float(np.median(values)) * 0.001, ptp, 'valid'


def spatial_stats(uvs, depths):
    if len(uvs) == 0:
        return dict(
            cells_8x6=0,
            cells_16x12=0,
            u_span=0.0,
            v_span=0.0,
            std_u=0.0,
            std_v=0.0,
            z_p10=None,
            z_med=None,
            z_p90=None,
        )
    arr = np.asarray(uvs, dtype=np.float64)
    z = np.asarray(depths, dtype=np.float64)
    return dict(
        cells_8x6=len({(int(u // 40), int(v // 40)) for u, v in arr}),
        cells_16x12=len({(int(u // 20), int(v // 20)) for u, v in arr}),
        u_span=float(arr[:, 0].max() - arr[:, 0].min()),
        v_span=float(arr[:, 1].max() - arr[:, 1].min()),
        std_u=float(np.std(arr[:, 0])),
        std_v=float(np.std(arr[:, 1])),
        z_p10=float(np.percentile(z, 10)),
        z_med=float(np.median(z)),
        z_p90=float(np.percentile(z, 90)),
    )


def sample_bg_smooth(cur, prev, z1, z0, bg_mask, r, tvec, R, step=4, cell_sz=20):
    ys, xs = np.mgrid[4:236:step, 4:316:step]
    pts = np.stack([xs.ravel(), ys.ravel()], axis=1)
    pts = pts[bg_mask[pts[:, 1], pts[:, 0]] > 0]
    cand = []
    rej = Counter()
    for u, v in pts:
        z, ptp, why = local_depth_ptp(z1, np.array([u, v], dtype=np.float64))
        if z is None:
            rej['cur_grid_' + why] += 1
        else:
            cand.append((u, v, z, ptp))
    if not cand:
        return np.empty((0, 3)), [], dict(rej), np.empty((0, 2))

    arr = np.array(cand, dtype=np.float64)
    p0 = arr[:, :2].reshape(-1, 1, 2).astype(np.float32)
    lk = dict(winSize=(21, 21), maxLevel=3)
    p1, ok1, _ = cv2.calcOpticalFlowPyrLK(cur, prev, p0, None, **lk)
    p0b, ok2, _ = cv2.calcOpticalFlowPyrLK(prev, cur, p1, None, **lk)
    fb = np.linalg.norm((p0b - p0)[:, 0], axis=1)
    xyz = np.stack(
        [(arr[:, 0] - K[0, 2]) * arr[:, 2] / K[0, 0], (arr[:, 1] - K[1, 2]) * arr[:, 2] / K[1, 1], arr[:, 2]],
        axis=1,
    )
    pred = cv2.projectPoints(xyz, r, tvec, K, None)[0][:, 0]
    reproj = np.linalg.norm(p1[:, 0] - pred, axis=1)
    lk_ok = (
        (ok1.ravel() > 0)
        & (ok2.ravel() > 0)
        & (fb <= 1.0)
        & (p1[:, 0, 0] >= 0)
        & (p1[:, 0, 0] < 320)
        & (p1[:, 0, 1] >= 0)
        & (p1[:, 0, 1] < 240)
    )
    rej['lk_fail'] += int((~lk_ok).sum())
    keep = lk_ok & (reproj <= 2.0)
    rej['reproj_fail'] += int((lk_ok & (reproj > 2.0)).sum())

    by_cell = {}
    t_flat = tvec.ravel()
    for k in np.where(keep)[0]:
        uv = p0[k, 0].astype(np.float64)
        xy = p1[k, 0].astype(np.float64)
        z, ptp1 = arr[k, 2], arr[k, 3]
        pz, _, why = local_depth_ptp(z0, xy)
        if pz is None:
            rej['past_' + why] += 1
            continue
        ray_u = np.array([(uv[0] - K[0, 2]) / K[0, 0], (uv[1] - K[1, 2]) / K[1, 1], 1.0])
        ray_x = np.array([(xy[0] - K[0, 2]) / K[0, 0], (xy[1] - K[1, 2]) / K[1, 1], 1.0])
        pr = R @ (ray_u * z) + t_flat
        delta = ray_x * pz - pr
        if pr[2] <= 0 or abs(delta[2]) > 0.5:
            rej['inconsistent'] += 1
            continue
        cell = (int(uv[1] // cell_sz), int(uv[0] // cell_sz))
        by_cell.setdefault(cell, []).append((ptp1, float(reproj[k]), delta, z, uv))

    res, depths, uvs = [], [], []
    for _, items in sorted(by_cell.items()):
        items.sort(key=lambda x: (x[0], x[1]))
        _, _, delta, z, uv = items[0]
        res.append(delta)
        depths.append(z)
        uvs.append(uv)
    return np.array(res).reshape(-1, 3), depths, dict(rej), np.array(uvs).reshape(-1, 2)


def old_bg_with_uv(p_in, q_in, z1, z0, R, tvec):
    bg, depths, rejects = pairs(p_in, q_in, z1, z0, R, tvec.ravel())
    uvs = []
    t_flat = tvec.ravel()
    for uv, xy in zip(p_in, q_in):
        z, _, _ = local_depth_ptp(z1, uv)
        pz, _, _ = local_depth_ptp(z0, xy)
        if z is None or pz is None:
            continue
        ray_u = np.array([(uv[0] - K[0, 2]) / K[0, 0], (uv[1] - K[1, 2]) / K[1, 1], 1.0])
        ray_x = np.array([(xy[0] - K[0, 2]) / K[0, 0], (xy[1] - K[1, 2]) / K[1, 1], 1.0])
        pr = R @ (ray_u * z) + t_flat
        d = ray_x * pz - pr
        if pr[2] > 0 and abs(d[2]) <= 0.5:
            uvs.append(uv)
    return bg, depths, rejects, np.array(uvs).reshape(-1, 2)


def decide_region(two, z0, bg, bias, sigma, delta, reg_z, reg_reasons):
    if z0 is None or len(bg) < 15:
        return dict(
            two=two,
            axial=False,
            joint=False,
            reason='no_past_depth' if z0 is None else 'background_depth',
            support=len(reg_z),
            rejects=reg_reasons,
        )
    if len(reg_z) < 3:
        return dict(two=two, axial=False, joint=False, reason='region_depth', support=len(reg_z), rejects=reg_reasons)
    vec = np.median(delta, axis=0)
    thresh = max(0.04, 0.002 * float(np.median(reg_z)) ** 2, 3.0 * sigma)
    dz = float(vec[2] - bias)
    axial = bool(abs(dz) > thresh)
    return dict(
        two=two,
        axial=axial,
        joint=bool(two or axial),
        reason='measured',
        support=len(reg_z),
        rejects=reg_reasons,
        dz=dz,
        threshold=float(thresh),
        median_xyz=vec.tolist(),
    )


def run_frame(cur, prev, z1, z0, mask):
    n, components = cv2.connectedComponents(mask)
    blank = lambda: [dict(two=False, axial=False, joint=False, reason='pose') for _ in range(n - 1)]
    stats = dict(
        pose=False,
        old=dict(bg_pairs=0, regions=blank()),
        new=dict(bg_pairs=0, regions=blank()),
    )
    if n == 1 or z1 is None:
        return stats
    bg_mask = 255 - cv2.dilate(mask, np.ones((9, 9), np.uint8))
    p, q, xyz = tracks(cur, prev, z1, bg_mask)
    if len(p) < 15:
        return stats
    ok, r, t, idx = cv2.solvePnPRansac(
        xyz, q, K, None, iterationsCount=150, reprojectionError=2.0, confidence=0.995, flags=cv2.SOLVEPNP_EPNP
    )
    if not ok or idx is None or len(idx) < max(15, len(q) / 2):
        return stats
    i = idx[:, 0]
    r, t = cv2.solvePnPRefineLM(xyz[i], q[i], K, None, r, t)
    R = cv2.Rodrigues(r)[0]
    stats.update(pose=True, inliers=len(i))

    arms = {}
    for arm_name in ('old', 'new'):
        if z0 is None:
            bg, depths, rej, uvs = np.empty((0, 3)), [], {}, np.empty((0, 2))
        elif arm_name == 'old':
            bg, depths, rej, uvs = old_bg_with_uv(p[i], q[i], z1, z0, R, t)
        else:
            bg, depths, rej, uvs = sample_bg_smooth(cur, prev, z1, z0, bg_mask, r, t, R)
        arm_info = dict(
            bg_pairs=len(bg),
            bg_rejects=rej,
            spatial=spatial_stats(uvs, depths),
            regions=[dict(two=False, axial=False, joint=False, reason='tracks') for _ in range(n - 1)],
        )
        if len(bg) >= 15:
            bias = float(np.median(bg[:, 2]))
            sigma = float(1.4826 * np.median(np.abs(bg[:, 2] - bias)))
            arm_info.update(bias=bias, sigma=sigma)
        else:
            bias, sigma = None, None
        arms[arm_name] = (bg, bias, sigma, arm_info)

    for j in range(1, n):
        rp, rq, rxyz = tracks(cur, prev, z1, (components == j).astype(np.uint8) * 255)
        if len(rq) < 3:
            for arm_name in ('old', 'new'):
                arms[arm_name][3]['regions'][j - 1]['tracks'] = len(rq)
            continue
        pred = cv2.projectPoints(rxyz, r, t, K, None)[0][:, 0]
        pix = float(np.median(np.linalg.norm(rq - pred, axis=1)))
        two = bool(pix > 2.5)
        delta, reg_z, reg_reasons = pairs(rp, rq, z1, z0, R, t.ravel()) if z0 is not None else (np.empty((0, 3)), [], {})
        for arm_name in ('old', 'new'):
            bg, bias, sigma, arm_info = arms[arm_name]
            row = decide_region(two, z0, bg, bias, sigma, delta, reg_z, reg_reasons)
            row['tracks'] = len(rq)
            row['pix'] = pix
            arm_info['regions'][j - 1] = row

    stats['old'] = arms['old'][3]
    stats['new'] = arms['new'][3]
    return stats


def run_root(root: Path, maskdir: Path, verify_csv: Path = None):
    logs = {}
    samples = json.loads((root / 'samples.json').read_text())
    f, h = root / 'frames', root / 'history'
    for s in samples:
        t = str(s['stamp'])
        z1 = cv2.imread(str(f / f'{t}.png'), -1) if 'depth_stamp' in s else None
        z0 = cv2.imread(str(h / f'{t}.png'), -1) if 'past_depth_stamp' in s else None
        logs[t] = run_frame(
            gray(f / f'{t}.jpg'), gray(h / f'{t}.jpg'), z1, z0, cv2.imread(str(maskdir / f'{t}.png'), 0)
        )
    if verify_csv is not None:
        ref_rows = list(csv.DictReader(verify_csv.open()))
        comps = {}
        for row in ref_rows:
            t = str(row['stamp'])
            if t not in comps:
                comps[t] = cv2.connectedComponents(cv2.imread(str(maskdir / f'{t}.png'), 0))[1]
            j = int(comps[t][int(float(row['y'])), int(float(row['x']))])
            assert j == int(row['region'])
            old_r = logs[t]['old']['regions'][j - 1]
            assert logs[t]['old']['bg_pairs'] == int(row['background_pairs']), (t, logs[t]['old']['bg_pairs'], row['background_pairs'])
            assert int(old_r['two']) == int(row['two']), row
            assert int(old_r['axial']) == int(row['axial']), row
            assert int(old_r['joint']) == int(row['joint']), row
            assert old_r['reason'] == row['reason'], row
    (root / 'paired_r3.json').write_text(json.dumps(logs, indent=2))
    return logs


if __name__ == '__main__':
    root, maskdir = map(Path, sys.argv[1:3])
    vcsv = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    run_root(root, maskdir, vcsv)
