"""Unit, parity, and blind-lock integrity tests for FRONT-MOTION-R4."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from scripts.front_motion_r4.paired_r4 import (
    R4Config,
    chain_track_pixels,
    compute_bg_noise,
    decide_region_r4,
    precompute_dataset_geom,
    run_frame_r4,
    score_dataset_geom,
    score_horizon_from_geom,
    select_bg_adaptive,
)
from scripts.front_motion_r4.score_r4 import dataset_specs, load_pts, verify_known_parity, verify_label_lock


class TestFrontMotionR4(unittest.TestCase):
    def test_u_unblocks_two_on_all_axial_fallbacks(self):
        noise = dict(bias=0.0, sigma_glob=0.01, sigma_rel=0.001)
        for has_past, bg_ok, reg_z, expected_reason in [
            (False, True, [3.0, 3.0, 3.0], "no_past_depth"),
            (True, False, [3.0, 3.0, 3.0], "background_depth"),
            (True, True, [3.0, 3.0], "region_depth"),
        ]:
            delta = np.zeros((len(reg_z), 3))
            off = decide_region_r4(True, has_past, bg_ok, noise, delta, reg_z, {}, R4Config(U=False))
            on = decide_region_r4(True, has_past, bg_ok, noise, delta, reg_z, {}, R4Config(U=True))
            self.assertEqual(off["reason"], expected_reason)
            self.assertFalse(off["joint"])
            self.assertFalse(on["axial"])
            self.assertTrue(on["joint"])

    def test_a_adaptive_tiers_and_5px_spacing(self):
        # 5 smooth candidates clustered inside two 20x20 cells -> 2 in grid20, 4 in grid10
        def mk_sc(u, v, ptp=10.0, rep=0.2):
            return (ptp, rep, float(u), float(v), np.array([0.0, 0.0, 0.01]), 3.0, np.array([float(u), float(v)]))

        smooth = [
            mk_sc(2, 2, ptp=5.0),
            mk_sc(12, 12, ptp=6.0),
            mk_sc(42, 42, ptp=5.0),
            mk_sc(52, 52, ptp=6.0),
        ]
        # PnP candidates: first at (43, 43) (< 5px from (42,42), must be skipped!), rest spaced across 8x6 grid
        pnp = [
            (0.1, 43.0, 43.0, np.zeros(3), 3.0, np.array([43.0, 43.0])),
            (0.2, 100.0, 100.0, np.zeros(3), 3.0, np.array([100.0, 100.0])),
            (0.3, 180.0, 140.0, np.zeros(3), 3.0, np.array([180.0, 140.0])),
        ]
        bg0, _, _, m0 = select_bg_adaptive(smooth, pnp, adaptive=False)
        self.assertEqual(len(bg0), 2)
        self.assertEqual(m0["tier"], "grid20")

        bg1, _, uvs1, m1 = select_bg_adaptive(smooth, pnp, adaptive=True)
        self.assertEqual(m1["n_grid10"], 4)
        self.assertEqual(m1["n_pnp_added"], 2)
        self.assertEqual(len(bg1), 6)
        self.assertFalse(any(np.allclose(u, [43.0, 43.0]) for u in uvs1))

    def test_a_cells_8x6_guard(self):
        # 15 candidates packed inside a single 8x6 cell -> A=1 must reject axial
        smooth = [
            (5.0, 0.1, float(u), float(v), np.zeros(3), 3.0, np.array([float(u), float(v)]))
            for u in (1, 11, 21, 31)
            for v in (1, 11, 21, 31)
        ]
        geom = dict(
            pose=True,
            inliers=20,
            inlier_cells_8x6=5,
            n_comp=2,
            R=np.eye(3),
            t=np.zeros((3, 1)),
            smooth_cands=smooth,
            pnp_cands=[],
            regions=[dict(valid=True, tracks=5, pix=3.0, rp=np.zeros((0, 2)), rq=np.zeros((0, 2)))],
        )
        z1 = np.full((480, 640), 3000, dtype=np.uint16)
        res_a = score_horizon_from_geom(geom, z1, z1, 0.10, R4Config(U=True, A=True, Z=False, H=False))
        self.assertEqual(res_a["bg_pairs"], 16)
        self.assertEqual(res_a["spatial"]["cells_8x6"], 1)
        self.assertFalse(res_a["bg_valid"])
        self.assertEqual(res_a["regions"][0]["reason"], "background_depth")
        self.assertTrue(res_a["regions"][0]["joint"])

    def test_z_quadratic_noise_scaling(self):
        # Background at z=1.5..2.5 with heteroscedastic sigma_rel=0.005: small sigma_glob, large 3*sigma_rel*z_reg^2 at z=5m
        depths = [1.5 + 0.2 * (i % 6) for i in range(30)]
        signs = np.array([(-1.0 if i % 2 == 0 else 1.0) for i in range(30)])
        dz = 0.005 * (np.array(depths) ** 2) * signs
        bg = np.stack([np.zeros(30), np.zeros(30), dz], axis=1)
        n_off = compute_bg_noise(bg, depths, z_scale=False)
        n_on = compute_bg_noise(bg, depths, z_scale=True)
        delta = np.tile([0.0, 0.0, 0.25], (4, 1))
        reg_z = [5.0, 5.0, 5.0, 5.0]
        r_off = decide_region_r4(False, True, True, n_off, delta, reg_z, {}, R4Config(U=True, A=True, Z=False))
        r_on = decide_region_r4(False, True, True, n_on, delta, reg_z, {}, R4Config(U=True, A=True, Z=True))
        self.assertGreater(r_on["threshold"], r_off["threshold"])
        self.assertTrue(r_off["axial"])
        self.assertFalse(r_on["axial"])

    def test_chain_track_pixels_identity_and_rt_filter(self):
        rng = np.random.default_rng(42)
        base = np.zeros((240, 320), dtype=np.uint8)
        for _ in range(180):
            x, y = int(rng.integers(25, 295)), int(rng.integers(25, 215))
            cv2.circle(base, (x, y), 3, int(rng.integers(120, 255)), -1)
        base = cv2.GaussianBlur(base, (5, 5), 1.0)
        imgs = [base.copy()]
        for dx in (2.0, 4.0, 6.0):
            M = np.float32([[1, 0, dx], [0, 1, 0]])
            imgs.append(cv2.warpAffine(base, M, (320, 240)))
        feats = cv2.goodFeaturesToTrack(imgs[0], 100, 0.01, 5)
        orig, dest, _, st = chain_track_pixels(imgs, feats[:, 0])
        self.assertGreater(st["survived_rt"], 20)
        med_dx = float(np.median(dest[:, 0] - orig[:, 0]))
        self.assertAlmostEqual(med_dx, 6.0, delta=0.5)

    def test_verify_label_lock_rejects_tamper(self):
        with tempfile.TemporaryDirectory() as td:
            csv_p = Path(td) / "lbl.csv"
            csv_p.write_text("id,label,reason\nP01,static,wall\n")
            lock_p = Path(td) / "lock.json"
            digest = hashlib.sha256(csv_p.read_bytes()).hexdigest()
            lock_p.write_text(json.dumps({"datasets": {"d": {"path": str(csv_p), "sha256": digest}}}))
            verify_label_lock(lock_p)
            csv_p.write_text("id,label,reason\nP01,moving,wall\n")
            with self.assertRaises(AssertionError):
                verify_label_lock(lock_p)

    def test_known_parity_and_direct_vs_cached_equiv(self):
        specs = dataset_specs()
        sp = specs["d03_diag"]
        if not sp["hops"].exists():
            self.skipTest("known_hops not present")
        gm = precompute_dataset_geom(sp["root"], sp["masks"], sp["hops"])
        logs0 = score_dataset_geom(gm, R4Config(False, False, False, False))
        pts = load_pts(sp["pts"], sp["labels"])
        # Verify exact match with R3 archived CSV
        from scripts.front_motion_r4.score_r4 import build_point_rows

        rows = build_point_rows(sp["root"], sp["masks"], pts, logs0, logs0, logs0)
        verify_known_parity("d03_diag", rows, sp["r3_csv"])

        # Compare run_frame_r4 directly vs cached score_dataset_geom on one frame
        from scripts.front_motion_r1.motion import gray

        first_t = list(gm.keys())[0]
        entry = gm[first_t]
        hdir = sp["hops"]
        cur = gray(sp["root"] / "frames" / f"{first_t}.jpg")
        h3 = gray(hdir / f"{first_t}_h3.jpg")
        h6 = gray(hdir / f"{first_t}_h6.jpg")
        h9 = gray(hdir / f"{first_t}_h9.jpg")
        mask = cv2.imread(str(sp["masks"] / f"{first_t}.png"), 0)
        cfg = R4Config(True, True, True, True)
        direct = run_frame_r4([cur, h3, h6, h9], entry["z1"], entry["z0"], entry["z9"], mask, entry["dt_h1"], entry["dt_h2"], cfg)
        cached = score_dataset_geom({first_t: entry}, cfg)[first_t]
        self.assertEqual(
            [r["joint"] for r in direct["regions"]],
            [r["joint"] for r in cached["regions"]],
        )
        self.assertEqual(cached["h1"]["bg_pairs"], direct["h1"]["bg_pairs"])
        self.assertEqual(cached["h2"]["bg_pairs"], direct["h2"]["bg_pairs"])

    def test_gate4b_uses_unblocked_2d_not_h1_joint(self):
        rows = [
            dict(stamp=1, frame="F01", region=1, label="moving", two_h1=0, h1_joint=1, r4_joint=1),
        ]
        reg_u2d = {(r["stamp"], r["region"]) for r in rows if r["label"] == "moving" and r["two_h1"]}
        reg_r4 = {(r["stamp"], r["region"]) for r in rows if r["label"] == "moving" and r["r4_joint"]}
        self.assertEqual(reg_u2d, set())
        self.assertEqual(len(reg_r4 - reg_u2d), 1)


if __name__ == "__main__":
    unittest.main()
