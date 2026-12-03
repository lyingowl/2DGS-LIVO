"""Unit and Dynamic02 parity tests for FRONT-BASE-R1 evaluation scripts."""
from pathlib import Path
import tempfile
import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.front_base_r1.evaluate_base import (
    D02_R1_PARITY_CM,
    OUTPUT_ROOT,
    evaluate_sequence,
    fit_lever_arm,
    has_nondegenerate_rot,
    parse_diag_log,
    umeyama_ate_with_lever,
    unique_pose,
)


class TestFrontBaseR1(unittest.TestCase):
    def test_unique_pose_and_rtk_rot_detection(self):
        # Unsorted + duplicate row + constant identity quaternion (RTK position-only GT)
        rows = np.array(
            [
                [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0],
                [1.0, 0.1, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0],
                [0.5, -0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0],
            ]
        )
        u = unique_pose(rows)
        self.assertEqual(len(u), 2)
        self.assertEqual(u[0, 0], 0.5)
        self.assertFalse(has_nondegenerate_rot(u))

        r1 = Rotation.from_euler("z", 10.0, degrees=True).as_quat()
        u[1, 4:8] = r1
        self.assertTrue(has_nondegenerate_rot(u))

    def test_parse_diag_log_aggregates_lio_and_vio(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "diag.txt"
            p.write_text(
                "L 1.0 100 80 0.030 0.080 0.190 12 4 1\n"
                "L 1.1 100 20 0.040 0.120 0.250 8 6 2\n"
                "V 1.0 50 40 10 20.0 90.0 250.0 10 5 2 1\n"
            )
            res = parse_diag_log(p)
            self.assertAlmostEqual(res["lio_diag"]["frac_gt_10cm"], 10.0 / 100.0)
            self.assertAlmostEqual(res["lio_diag"]["frac_gt_20cm"], 3.0 / 100.0)
            self.assertAlmostEqual(res["vio_diag"]["frac_gt_150"], 5.0 / 50.0)
            self.assertAlmostEqual(res["vio_diag"]["frac_gt_1000"], 1.0 / 50.0)

    def test_evaluate_sequence_umeyama_world_rpe_and_na_rot(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            t = np.linspace(0.0, 2.0, 21)
            gt = np.zeros((21, 8))
            gt[:, 0] = t
            gt[:, 1] = t
            gt[:, 7] = 1.0
            gt_p = root / "gt.txt"
            np.savetxt(gt_p, gt)

            R_off = Rotation.from_euler("z", 35.0, degrees=True)
            a_dir = root / "A_raw"
            a_dir.mkdir()
            (a_dir / "exit_code.txt").write_text("0\n")
            st_lines = []
            for ti, x in zip(t, gt[:, 1:4]):
                p_rot = R_off.apply(x) + np.array([1.2, -0.4, 0.3])
                q_est = R_off.as_quat()
                st_lines.append(
                    f"{ti:.6f} {p_rot[0]:.6f} {p_rot[1]:.6f} {p_rot[2]:.6f} "
                    f"{q_est[0]:.6f} {q_est[1]:.6f} {q_est[2]:.6f} {q_est[3]:.6f} "
                    f"L 100 0 5.0 0.0 0\n"
                )
            (a_dir / "state.txt").write_text("".join(st_lines))
            res = evaluate_sequence("syn", gt_p, root, ("A_raw",))
            self.assertLess(res["arms"]["A_raw"]["ate_cm"], 1e-3)
            self.assertLess(res["arms"]["A_raw"]["rpe_world_1s_cm"], 1e-3)
            self.assertIsNone(res["arms"]["A_raw"]["rpe_1s_deg"])

    def test_dynamic02_parity_with_front_dyn_r1(self):
        d02_dir = OUTPUT_ROOT / "Dynamic02"
        if not (d02_dir / "A_raw/state.txt").exists():
            self.skipTest("Dynamic02 replay outputs not yet present")
        res = evaluate_sequence("Dynamic02", Path("/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic02.txt"), d02_dir, tuple(D02_R1_PARITY_CM.keys()))
        for arm, exp in D02_R1_PARITY_CM.items():
            self.assertAlmostEqual(res["arms"][arm]["ate_cm"], exp, delta=0.05)

    def test_fit_lever_arm_recovers_body_offset(self):
        t = np.linspace(0.0, 2.0, 30)
        eul = np.column_stack([60.0 * t, 20.0 * np.sin(3.0 * t), 15.0 * np.cos(2.0 * t)])
        r_est = Rotation.from_euler("zyx", eul, degrees=True)
        p_est = np.column_stack([np.cos(t), np.sin(t), 0.1 * t])
        l_true = np.array([-0.14, -0.12, -0.07])
        p_gt = p_est + np.einsum("nij,j->ni", r_est.as_matrix(), l_true)
        l_fit = fit_lever_arm(p_est, r_est, p_gt)
        self.assertTrue(np.allclose(l_fit, l_true, atol=1e-4))
        self.assertLess(umeyama_ate_with_lever(p_est, r_est, p_gt, l_fit), 1e-4)
        self.assertGreater(umeyama_ate_with_lever(p_est, r_est, p_gt, np.zeros(3)), 5.0)


if __name__ == "__main__":
    unittest.main()
