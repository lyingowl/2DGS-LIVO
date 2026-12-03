"""Unit tests for FRONT-MOTION-R3 background surface sampling and scoring."""
import csv
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
from scripts.front_motion_r1.motion import K
from scripts.front_motion_r3.paired_compare import local_depth_ptp, run_frame, spatial_stats
from scripts.front_motion_r3.score import evaluate_promotion, score_dataset


def _synth_scene(dz_region=0.0, corner_depth_edges=False, z0_present=True):
    rng = np.random.default_rng(7)
    h, w = 240, 320
    # Textured background image
    cur_bg = rng.integers(30, 225, (h, w), dtype=np.uint8)
    cur_bg = cv2.GaussianBlur(cur_bg, (3, 3), 0.8)
    # Place a textured foreground rectangle at [120:190, 60:180]
    mask = np.zeros((h, w), dtype=np.uint8)
    mask[60:180, 120:190] = 255
    cur = cur_bg.copy()
    # Smooth depth map at 480x640 (2x scale) in mm: background 3000 mm, foreground 2000 mm
    z1 = np.full((480, 640), 3000, dtype=np.uint16)
    z1[120:360, 240:380] = 2000
    if corner_depth_edges:
        # Put high-contrast corners on background AND inject sharp depth edges at corners so old PnP corners fail local_depth
        # Create strong texture only near sparse dots that have depth discontinuities in 5x5
        cur_bg = np.full((h, w), 128, dtype=np.uint8)
        for y in range(20, 220, 30):
            for x in range(20, 300, 30):
                if 110 <= x <= 200 and 50 <= y <= 190:
                    continue
                cur_bg[y - 2:y + 3, x - 2:x + 3] = 240
                cur_bg[y - 1:y + 2, x - 1:x + 2] = 20
                # Sharp depth step right next to the corner in z1
                z1[2 * y:2 * y + 3, 2 * x:2 * x + 3] = 3500
        # Add gentle smooth sine-wave texture so LK tracks on smooth surfaces without creating corners
        yy, xx = np.mgrid[0:h, 0:w]
        smooth_tex = 20.0 * np.sin(xx / 9.0) * np.cos(yy / 9.0)
        cur = np.clip(cur_bg.astype(np.float64) + smooth_tex, 0, 255).astype(np.uint8)
        for y in range(20, 220, 30):
            for x in range(20, 300, 30):
                if 110 <= x <= 200 and 50 <= y <= 190:
                    continue
                cur[y - 2:y + 3, x - 2:x + 3] = 250
                cur[y - 1:y + 2, x - 1:x + 2] = 10
        # Ensure foreground also has strong corners
        cur[60:180, 120:190] = np.clip(128 + 60.0 * np.sin(xx[60:180, 120:190] / 3.0) * np.cos(yy[60:180, 120:190] / 3.0), 0, 255).astype(np.uint8)

    # Pure z-translation of camera: prev camera is shifted by tz = +0.08 m relative to cur
    # i.e. P_past = P_cur + [0, 0, 0.08]
    tz = 0.08
    prev = np.zeros_like(cur)
    for v in range(h):
        for u in range(w):
            z = z1[2 * v, 2 * u] * 0.001
            if 120 <= u < 190 and 60 <= v < 180:
                z_move = z + dz_region
            else:
                z_move = z
            x_w = (u - K[0, 2]) * z / K[0, 0]
            y_w = (v - K[1, 2]) * z / K[1, 1]
            # Project to past
            zp = z_move + tz
            up = int(round(K[0, 0] * (x_w / zp) + K[0, 2]))
            vp = int(round(K[1, 1] * (y_w / zp) + K[1, 2]))
            if 0 <= up < w and 0 <= vp < h:
                prev[vp, up] = cur[v, u]
    # Fill any 1px warp holes cleanly
    prev = cv2.inpaint(prev, (prev == 0).astype(np.uint8), 2, cv2.INPAINT_TELEA)

    z0 = None
    if z0_present:
        z0 = np.full((480, 640), int((3.0 + tz) * 1000), dtype=np.uint16)
        z0[120:360, 240:380] = int((2.0 + tz + dz_region) * 1000)
        # Warp z0 properly via ray geometry on foreground
        yy, xx = np.mgrid[0:480, 0:640]
        # Simple analytical past depth for static background is 3000+80=3080, foreground shifted slightly
        # Use exact inverse mapping for clean synthetic z0
        z0_clean = np.full((480, 640), int(round((3.0 + tz) * 1000)), dtype=np.uint16)
        for v2 in range(100, 380):
            for u2 in range(220, 400):
                # Ray in past
                xp = (u2 / 2.0 - K[0, 2]) / K[0, 0]
                yp = (v2 / 2.0 - K[1, 2]) / K[1, 1]
                z_fg = 2.0 + tz + dz_region
                uc = K[0, 0] * (xp * z_fg / 2.0) + K[0, 2]
                vc = K[1, 1] * (yp * z_fg / 2.0) + K[1, 2]
                if 120 <= uc < 190 and 60 <= vc < 180:
                    z0_clean[v2, u2] = int(round(z_fg * 1000))
        z0 = z0_clean
    return cur, prev, z1, z0, mask


def test_synthetic_static_and_axial():
    cur, prev, z1, z0, mask = _synth_scene(dz_region=0.0, corner_depth_edges=False, z0_present=True)
    st = run_frame(cur, prev, z1, z0, mask)
    assert st['pose'], 'pose should succeed'
    assert st['new']['bg_pairs'] >= 15
    assert abs(st['new']['bias']) < 0.03
    assert not st['new']['regions'][0]['axial']

    cur, prev, z1, z0, mask = _synth_scene(dz_region=0.20, corner_depth_edges=True, z0_present=True)
    st2 = run_frame(cur, prev, z1, z0, mask)
    assert st2['pose'], 'pose should succeed even with corner depth edges'
    assert st2['old']['bg_pairs'] < 15, f"expected old bg_pairs < 15, got {st2['old']['bg_pairs']}"
    assert st2['new']['bg_pairs'] >= 15, f"expected new bg_pairs >= 15, got {st2['new']['bg_pairs']}"
    assert st2['new']['regions'][0]['axial'], f"expected new to detect axial motion: {st2['new']['regions'][0]}"


def test_missing_past_depth_fallback():
    cur, prev, z1, _, mask = _synth_scene(dz_region=0.0, corner_depth_edges=False, z0_present=False)
    st = run_frame(cur, prev, z1, None, mask)
    assert st['pose']
    assert st['new']['bg_pairs'] == 0
    assert st['new']['regions'][0]['joint'] is False
    assert st['new']['regions'][0]['reason'] == 'no_past_depth'


def test_score_empty_and_unblock_accounting():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / 'samples.json').write_text(json.dumps([{'id': 'F01', 'stamp': 100}]))
        mask = np.zeros((240, 320), dtype=np.uint8)
        mask[10:30, 10:30] = 255
        mask[50:70, 50:70] = 255
        cv2.imwrite(str(p / '100.png'), mask)
        (p / 'paired_r3.json').write_text(json.dumps({
            '100': {
                'pose': True,
                'old': {
                    'bg_pairs': 5,
                    'spatial': {'cells_8x6': 2, 'cells_16x12': 3, 'u_span': 10.0, 'v_span': 10.0},
                    'regions': [
                        {'two': True, 'axial': False, 'joint': False, 'reason': 'background_depth'},
                        {'two': False, 'axial': False, 'joint': False, 'reason': 'background_depth'},
                    ],
                },
                'new': {
                    'bg_pairs': 25,
                    'bias': 0.0,
                    'sigma': 0.02,
                    'spatial': {'cells_8x6': 10, 'cells_16x12': 25, 'u_span': 200.0, 'v_span': 150.0},
                    'regions': [
                        {'two': True, 'axial': False, 'joint': True, 'reason': 'measured'},
                        {'two': False, 'axial': True, 'joint': True, 'reason': 'measured', 'dz': 0.15, 'threshold': 0.06},
                    ],
                },
            }
        }))
        res_empty = score_dataset(p, p, [], 'empty_')
        assert res_empty['inconclusive'] is True and res_empty['qualifies'] is False

        pts = [
            {'id': 'P01', 'stamp': 100, 'x': 15, 'y': 15, 'label': 'moving'},
            {'id': 'P02', 'stamp': 100, 'x': 55, 'y': 55, 'label': 'moving'},
        ]
        res = score_dataset(p, p, pts, 't_')
        assert res['gained_over_two_2d_unblock_ids'] == ['P01']
        assert res['gained_over_two_pure_axial_ids'] == ['P02']
        assert res['new_vs_two_gain_regions'] == 1
        assert res['gates']['retain_old_moving_regions'] is True


def test_local_depth_and_spatial_edge_cases():
    depth = np.full((480, 640), 3000, dtype=np.uint16)
    z, ptp, why = local_depth_ptp(depth, (10.0, 20.0))
    assert z == 3.0 and ptp == 0.0 and why == 'valid'
    assert local_depth_ptp(depth, (-1.0, 10.0)) == (None, None, 'missing')
    assert local_depth_ptp(depth, (-0.25, 2.0)) == (None, None, 'missing')
    assert local_depth_ptp(depth, (320.0, 10.0)) == (None, None, 'missing')
    empty_sp = spatial_stats([], [])
    assert set(empty_sp.keys()) == {'cells_8x6', 'cells_16x12', 'u_span', 'v_span', 'std_u', 'std_v', 'z_p10', 'z_med', 'z_p90'}
    assert empty_sp['z_med'] is None


def test_csv_support_fallback_and_cross_window_promotion():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / 'samples.json').write_text(json.dumps([{'id': 'F42', 'stamp': 200}]))
        mask = np.zeros((240, 320), dtype=np.uint8)
        mask[10:30, 10:30] = 255
        cv2.imwrite(str(p / '200.png'), mask)
        (p / 'paired_r3.json').write_text(json.dumps({
            '200': {
                'pose': True,
                'old': {
                    'bg_pairs': 22,
                    'bias': -0.15,
                    'sigma': 0.16,
                    'spatial': spatial_stats([], []),
                    'regions': [{'two': True, 'axial': False, 'joint': True, 'reason': 'measured', 'support': 5, 'tracks': 34, 'pix': 3.39}],
                },
                'new': {
                    'bg_pairs': 9,
                    'spatial': spatial_stats([], []),
                    'regions': [{'two': True, 'axial': False, 'joint': False, 'reason': 'background_depth', 'tracks': 34, 'pix': 3.39}],
                },
            }
        }))
        pts = [{'id': 'P46', 'stamp': 200, 'x': 15, 'y': 15, 'label': 'moving'}]
        res = score_dataset(p, p, pts, 'f42_')
        rows = list(csv.DictReader((p / 'f42_scored_r3.csv').open()))
        assert rows[0]['pairs'] == '5'
        assert res['gates']['retain_old_moving_regions'] is False

    base_gates = {'prereq': True, 'static': True, 'moving': True, 'risk': True, 'retain_old_moving_regions': True}
    w1 = {'gates': {**base_gates, 'extra_over_two_regions': True}, 'new_vs_two_gain_regions': 1}
    w2 = {'gates': {**base_gates, 'extra_over_two_regions': False}, 'new_vs_two_gain_regions': 0}
    assert evaluate_promotion([w1])['qualifies'] is False
    assert evaluate_promotion([w1, w2])['qualifies'] is True
    assert evaluate_promotion([w2, w2])['qualifies'] is False
    w3 = {'gates': {**base_gates, 'moving': False, 'extra_over_two_regions': False}, 'new_vs_two_gain_regions': 0}
    assert evaluate_promotion([w1, w3])['qualifies'] is False


if __name__ == '__main__':
    test_synthetic_static_and_axial()
    test_missing_past_depth_fallback()
    test_score_empty_and_unblock_accounting()
    test_local_depth_and_spatial_edge_cases()
    test_csv_support_fallback_and_cross_window_promotion()
    print('ALL_R3_UNIT_TESTS_PASS')
