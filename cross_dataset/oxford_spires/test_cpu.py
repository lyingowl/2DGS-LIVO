"""CPU fixed-point tests for the CROSS-D1 camera/coordinate/identity chain.

Run:  python3 cross_dataset/oxford_spires/test_cpu.py  (system python is enough)
All tests are deterministic and touch no GPU.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cross_dataset.oxford_spires import identity, projection, transform  # noqa: E402


class TestCamera(unittest.TestCase):
    def setUp(self):
        self.fish = projection.fisheye_from_sensor()
        self.pix = projection.virtual_pixels()
        self.rays = projection.virtual_rays()

    def test_virtual_grid_frozen(self):
        self.assertEqual(projection.virtual_pixels().shape, (320 * 240, 2))
        self.assertAlmostEqual(projection.VIRT_CX, 159.5)
        self.assertAlmostEqual(projection.VIRT_CY, 119.5)

    def test_fisheye_pixel_roundtrip(self):
        uv, valid = projection.virtual_to_fisheye(self.fish)
        self.assertTrue(valid.all(), f"virtual FOV not fully inside fisheye: {valid.sum()}/{len(valid)}")
        ray = self.fish.unproject(uv)
        a = ray / np.linalg.norm(ray, axis=1, keepdims=True)
        b = self.rays / np.linalg.norm(self.rays, axis=1, keepdims=True)
        err = np.linalg.norm(a - b, axis=1)
        self.assertLess(err.max(), 1e-9, "fisheye unproject(project(ray)) angular error")
        uv_back = self.fish.project(ray)
        self.assertLess(np.abs(uv_back - uv).max(), 1e-6, "fisheye pixel round trip")
        uv2, _ = projection.virtual_to_fisheye(self.fish)
        self.assertLess(np.abs(uv2 - uv).max(), 1e-9)

    def test_center_edge_corner_pixels(self):
        # centre pixel + four image corners in pixel-centre coordinates
        pts = np.array([[159.5, 119.5], [0.5, 119.5], [319.5, 119.5], [0.5, 0.5], [319.5, 239.5]])
        x = (pts[:, 0] - projection.VIRT_CX) / projection.VIRT_FX
        y = (pts[:, 1] - projection.VIRT_CY) / projection.VIRT_FY
        rays = np.stack([x, y, np.ones_like(x)], axis=1)
        uv = self.fish.project(rays)
        uv2, _ = projection.virtual_to_fisheye(self.fish)
        for i, p in enumerate(pts):
            j = np.argmin(np.linalg.norm(self.pix - p, axis=1))
            self.assertLess(np.linalg.norm(uv2[j] - uv[i]), 0.5, f"pixel {p} round trip >0.5 px")

    def test_official_pinhole_mapping(self):
        K = {"fl_x": 268.02164569777403, "fl_y": 267.82853180414884, "cx": 496.018117564217,
             "cy": 275.8936746214594, "w": 1000, "h": 534}
        uv, valid = projection.virtual_to_pinhole(K)
        self.assertTrue(valid.all(), f"virtual FOV outside official image: {(~valid).sum()} px")
        # official pixel -> ray -> virtual pixel should round trip exactly (same optical axis)
        x = (uv[:, 0] - K["cx"]) / K["fl_x"]
        y = (uv[:, 1] - K["cy"]) / K["fl_y"]
        vu = x * projection.VIRT_FX + projection.VIRT_CX
        vv = y * projection.VIRT_FY + projection.VIRT_CY
        back = np.stack([vu, vv], axis=1)
        self.assertLess(np.abs(back - self.pix).max(), 1e-9)
        # virtual frame is a strict central crop of the official image
        self.assertTrue((uv[:, 0].min() > 0) and (uv[:, 0].max() < 999))
        self.assertTrue((uv[:, 1].min() > 0) and (uv[:, 1].max() < 533))

    def test_bilinear_ramp(self):
        img = np.arange(20, dtype=np.float64).reshape(4, 5)
        uv = np.array([[2.0, 1.0], [2.5, 1.0], [0.0, 0.0], [4.0, 3.0]])
        out = projection.sample_bilinear(img, uv)[:, 0]
        expect = np.array([img[1, 2], 0.5 * (img[1, 2] + img[1, 3]), img[0, 0], img[3, 4]])
        np.testing.assert_allclose(out, expect, atol=1e-12)

    def test_gl_to_cv(self):
        T = np.eye(4)
        Tcv = projection.gl_to_cv(T)
        # nerfstudio camera looks down -Z; OpenCV looks down +Z
        fwd_gl = -T[:3, 2]
        fwd_cv = Tcv[:3, 2]
        np.testing.assert_allclose(fwd_gl, fwd_cv)
        np.testing.assert_allclose(Tcv[:3, 1], -T[:3, 1])


class TestCoordinates(unittest.TestCase):
    def test_sim3_recovery(self):
        rng = np.random.default_rng(7)
        src = rng.normal(size=(200, 3))
        ang = 0.4
        R = np.array([[np.cos(ang), -np.sin(ang), 0], [np.sin(ang), np.cos(ang), 0], [0, 0, 1]])
        s = 1.7
        t = np.array([2.0, -1.0, 0.5])
        dst = transform.apply_sim3(s, R, t, src)
        s2, R2, t2 = transform.umeyama(src, dst, with_scale=True)
        self.assertAlmostEqual(s2, s, places=9)
        np.testing.assert_allclose(R2, R, atol=1e-9)
        np.testing.assert_allclose(t2, t, atol=1e-9)
        s3, R3, t3 = transform.umeyama(src, dst, with_scale=False)
        self.assertEqual(s3, 1.0)
        self.assertGreater(np.abs(t3 - t).max(), 0.1)  # fixed-scale fit must not absorb a real scale

    def test_pose_chain_and_lever_arm(self):
        # world <- base <- camera, with a non-zero lever arm
        T_wb = np.eye(4)
        T_wb[:3, 3] = [1.0, 2.0, 3.0]
        yaw = np.deg2rad(90)
        T_wb[:3, :3] = np.array([[np.cos(yaw), -np.sin(yaw), 0], [np.sin(yaw), np.cos(yaw), 0], [0, 0, 1]])
        T_bc = np.eye(4)
        T_bc[:3, 3] = [0.1, 0.0, -0.05]
        T_wc = T_wb @ T_bc
        expected_c = T_wb[:3, :3] @ T_bc[:3, 3] + T_wb[:3, 3]
        np.testing.assert_allclose(T_wc[:3, 3], expected_c)
        # camera forward is OpenCV +Z (body +Z here); camera +X becomes body +Y after yaw
        np.testing.assert_allclose(T_wc[:3, 2], [0.0, 0.0, 1.0], atol=1e-12)
        np.testing.assert_allclose(T_wc[:3, 0], [0.0, 1.0, 0.0], atol=1e-12)
        # positive depth: a point 2 m in front of the camera projects with z=2 in camera frame
        p_c = np.array([0.0, 0.0, 2.0, 1.0])
        p_w = T_wc @ p_c
        p_c2 = np.linalg.inv(T_wc) @ p_w
        self.assertAlmostEqual(p_c2[2], 2.0)

    def test_quat(self):
        q = [0.0, 0.0, np.sin(np.pi / 4), np.cos(np.pi / 4)]
        R = projection.quat_xyzw_to_R(q)
        np.testing.assert_allclose(R @ [1, 0, 0], [0, 1, 0], atol=1e-12)
        np.testing.assert_allclose(R.T @ R, np.eye(3), atol=1e-12)


class TestIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = ROOT / "output" / "cross_dataset" / "oxford_spires" / "identity_manifest.json"
        cls.m = identity.write_manifest(p)

    def test_counts_match_official_renders(self):
        cam0_in = [e for e in self.m["sets"]["in"] if e["camera"] == "cam0"]
        cam0_out = [e for e in self.m["sets"]["out"] if e["camera"] == "cam0"]
        self.assertEqual(len(cam0_in), 23)   # 69 official in panels / 3 cameras
        self.assertEqual(len(cam0_out), 105)  # 312 official out panels -> cam0 slice
        self.assertEqual(self.m["counts"]["all_cameras"], {"in": 69, "out": 312})

    def test_disjoint_in_out(self):
        a = {e["file_path"] for e in self.m["sets"]["in"]}
        b = {e["file_path"] for e in self.m["sets"]["out"]}
        self.assertFalse(a & b)
        # official in frames are train_*, out frames are eval_*
        self.assertTrue(all("train/" not in x and "/train_" in x for x in a))
        self.assertTrue(all("/eval_" in x for x in b))

    def test_panel_indices_contiguous(self):
        for s in ("in", "out"):
            idx = [e["panel_index"] for e in self.m["sets"][s] if e["camera"] == "cam0"]
            self.assertEqual(idx, list(range(len(idx))))

    def test_test_identities_are_not_training_identities(self):
        train_paths = {f["file_path"] for f in identity.official_split_indices()["train_frames"]}
        for s in ("in", "out"):
            for e in self.m["sets"][s]:
                if e["file_path"] in train_paths:
                    # in-set frames come from the official train split; they are the
                    # official held-out fraction and must be removed from our stream
                    self.assertEqual(s, "in")
                    self.assertIn(e["file_path"], self.m["all_test_identities"]["in"])
        # out (lawn) frames must never be part of the training transforms at all
        for x in self.m["all_test_identities"]["out"]:
            self.assertNotIn(x, train_paths)


class TestGeometryMath(unittest.TestCase):
    def test_precision_recall_f1(self):
        from cross_dataset.oxford_spires.geometry_eval import point_metrics
        recon = np.array([[0, 0, 0], [1, 0, 0], [10, 0, 0]], dtype=float)
        tls = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0]], dtype=float)
        m = point_metrics(recon, tls, thresholds=(0.05, 0.10))
        self.assertEqual(m["matched@0.05"], 2)
        self.assertEqual(m["matched@0.10"], 2)
        # accuracy = recon -> TLS mean nearest distance (mm-scale here)
        self.assertAlmostEqual(m["accuracy_m"], (0 + 0 + 8.0) / 3, places=9)
        self.assertAlmostEqual(m["completeness_m"], (0 + 0 + 1.0) / 3, places=9)
        self.assertAlmostEqual(m["chamfer_mean_m"], (m["accuracy_m"] + m["completeness_m"]) / 2, places=12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
