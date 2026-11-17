#!/usr/bin/env python3
"""Permanent CPU regressions for OXF-ENTRY (synthetic fixtures; no output/, Git HEAD, events, ROS, CUDA, network or absolute paths)."""
import importlib.util
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from utils.tmr_flow import flow_integrity  # noqa: E402

SCHEMA = 'tmr-r4-flow-v1'
CLOCK = 'host_monotonic_ns'
NS = 10 ** 9
def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PREPARE = load_module('oxford_eval_prepare_under_test',
                      'cross_dataset/oxford_spires/oxford_eval_prepare.py')
RUN = load_module('oxford_eval_run_under_test',
                  'cross_dataset/oxford_spires/oxford_eval_run.py')

def add(rows, stage, occurrence_id, at_ns, **details):
    row = dict(schema=SCHEMA, event_id=len(rows) + 1, stage=stage,
               occurrence_id=occurrence_id, monotonic_ns=at_ns,
               clock=CLOCK, **details)
    rows.append(row)
    return row

def completed_chain(oid, start_ns, step, replay=False):
    """One keyframe occurrence through the real receipt stages."""
    rows = []
    t = start_ns
    if replay:
        add(rows, 'rgb_replayed', oid, t, domain='replay', topic='rgb',
            source_uid='cam0:fixture-1', source_time=100.0,
            live_receive_observed=False, ats_sync_observed=False)
    else:
        add(rows, 'source_published', oid, t, evidence='fixture-source')
        add(rows, 'rgb_received', oid, t + 10)
        add(rows, 'synced', oid, t + 20)
    replay_details = {'domain': 'replay'} if replay else {}
    add(rows, 'enqueued', oid, t + 30, topic='rgb', **replay_details)
    add(rows, 'dequeued', oid, t + 40, topic='rgb', **replay_details)
    add(rows, 'accept_train', oid, t + 50, **replay_details)
    selected = add(rows, 'selected', oid, t + 60, iteration=1)
    verified = add(
        rows, 'optimizer_step_verified', None, t + 70,
        step_token=step, changed=True,
        before_digest='fixture-before', after_digest='fixture-after',
        participant_occurrence_ids=[oid],
        selection_event_ids=[selected['event_id']],
        completion_evidence='cuda_event_synchronize')
    add(rows, 'optimizer_completed', oid, t + 80, iteration=1,
        rgb_update_seq=1, step_token=step,
        optimizer_verification_event_id=verified['event_id'],
        participant_occurrence_ids=[oid],
        selection_event_ids=[selected['event_id']],
        completion_evidence='cuda_event_synchronize',
        finite_loss=True, effective_gradient=True)
    return rows

def replay_cloud_superseded(oid='run:cloud:3'):
    rows = []
    t = 3000 * NS
    add(rows, 'cloud_replayed', oid, t, domain='replay', topic='cloud',
        source_uid='cam0:fixture-2', source_time=101.0,
        live_receive_observed=False, ats_sync_observed=False)
    add(rows, 'enqueued', oid, t + 10, domain='replay', topic='cloud')
    add(rows, 'superseded_by_latest', oid, t + 20, domain='replay',
        topic='cloud', reason='latest_queue_capacity')
    return rows

def rotation(axis, angle):
    axis = np.asarray(axis, dtype=np.float64)
    axis = axis / np.linalg.norm(axis)
    cross = np.array([[0.0, -axis[2], axis[1]],
                      [axis[2], 0.0, -axis[0]],
                      [-axis[1], axis[0], 0.0]])
    return (np.eye(3) + np.sin(angle) * cross
            + (1.0 - np.cos(angle)) * cross @ cross)

class FlowAttributionTests(unittest.TestCase):
    def test_historical_none_participant_is_unknown_not_a_crash(self):
        rows = []
        t = 500 * NS
        selected = add(rows, 'selected', None, t)
        verified = add(
            rows, 'optimizer_step_verified', None, t + 10,
            step_token='fixture-step-null', changed=True,
            before_digest='fixture-before', after_digest='fixture-after',
            participant_occurrence_ids=[None],
            selection_event_ids=[selected['event_id']],
            completion_evidence='cuda_event_synchronize')
        add(rows, 'optimizer_completed', None, t + 20,
            iteration=1, rgb_update_seq=1, step_token='fixture-step-null',
            optimizer_verification_event_id=verified['event_id'],
            participant_occurrence_ids=[None],
            selection_event_ids=[selected['event_id']],
            completion_evidence='cuda_event_synchronize',
            finite_loss=True, effective_gradient=True)
        result = flow_integrity(rows)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['attribution']['missing_occurrence_id']
                         ['optimizer_completed']['count'], 1)
        self.assertEqual(result['attribution']['status'], 'unknown')
        self.assertEqual(result['attribution']['conservation_claim'],
                         'not_established_missing_participants')
        self.assertEqual(sum(r['stage'] == 'optimizer_completed'
                             for r in rows), 1)
        self.assertIn('missing occurrence_id:optimizer_completed',
                      result['unknown'])
    def test_valid_live_string_id_chain_is_complete(self):
        result = flow_integrity(completed_chain('run:rgb:1', 1000 * NS,
                                                'fixture-step-1'))
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['unknown'], [])
        self.assertEqual(result['attribution']['known_occurrences'], 1)
        entry = result['per_occurrence']['run:rgb:1']
        self.assertEqual(entry['disposition'], 'accept_train')
        self.assertEqual(entry['domain'], 'unspecified')
    def test_replay_release_never_claims_live_receive_or_ats(self):
        result = flow_integrity(completed_chain(
            'run:rgb:2', 2000 * NS, 'fixture-step-2', replay=True))
        self.assertEqual(result['errors'], [])
        entry = result['per_occurrence']['run:rgb:2']
        self.assertEqual(entry['domain'], 'replay')
        self.assertTrue(any('live ATS sync not observed (replay domain)'
                            in item for item in result['unknown']))
        self.assertFalse(any('missing receive' in item
                             for item in result['unknown']))
    def test_replay_superseded_is_terminal_for_replay_only(self):
        result = flow_integrity(replay_cloud_superseded())
        self.assertEqual(result['errors'], [])
        entry = result['per_occurrence']['run:cloud:3']
        self.assertEqual(entry['disposition'], 'superseded_by_latest')
        self.assertEqual(entry['service_category'], 'superseded')

class EvaluationRegressionTests(unittest.TestCase):
    SRC = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 2.0, 0.0],
                    [0.0, 0.0, 3.0], [-1.0, -1.0, -1.0], [2.0, 1.0, 0.5],
                    [0.5, 2.5, 1.0], [-1.5, 0.5, 2.0], [1.2, -0.7, 1.4],
                    [2.2, 2.0, -0.6], [-0.8, -1.8, 0.9], [0.3, 0.4, -1.2]],
                   dtype=np.float64)
    def test_degeneracy_units_and_numeric_extent(self):
        deg = PREPARE._degeneracy(self.SRC, units='native_gauge')
        self.assertEqual(deg['bbox_extent_units'], 'native_gauge')
        self.assertNotIn('bbox_extent_m', deg)
        self.assertTrue(np.allclose(deg['bbox_extent'], [3.7, 4.3, 4.2]))
        metric = PREPARE._degeneracy(self.SRC, units='metre')
        self.assertEqual(metric['bbox_extent_units'], 'metre')
        self.assertTrue(np.allclose(metric['bbox_extent'],
                                    deg['bbox_extent']))
    def test_sim3_and_rigid_fit_fixed_numbers(self):
        scale = 3.7
        R = rotation([0.3, -0.7, 0.5], 0.61)
        t = np.array([4.0, -2.0, 9.0])
        dst = scale * (self.SRC @ R.T) + t
        fit = PREPARE._fit_sim3(self.SRC, dst)
        self.assertAlmostEqual(fit['scale'], scale, places=9)
        self.assertLess(fit['rms_m'], 1e-9)
        self.assertTrue(np.allclose(fit['R'], R))
        self.assertTrue(np.allclose(fit['t'], t))
        rigid = PREPARE._fit_rigid(self.SRC, self.SRC @ R.T + t)
        self.assertAlmostEqual(rigid['scale'], 1.0, places=12)
        self.assertLess(rigid['rms_m'], 1e-9)
    def test_pose_w2c_keeps_rotation_rigid_and_scales_center_only(self):
        scale = 2.5
        R_gauge = rotation([0.2, 0.9, -0.4], 0.37)
        t_gauge = np.array([1.5, -0.75, 4.0])
        c2w = np.eye(4)
        c2w[:3, :3] = rotation([-0.6, 0.1, 0.8], 0.52)
        c2w[:3, 3] = np.array([7.0, -3.0, 2.0])
        refs = {'official_to_online': {'scale': scale, 'R': R_gauge,
                                       't': t_gauge}}
        online_c2w = np.linalg.inv(RUN._pose_w2c(c2w, refs))
        expected_R = R_gauge @ c2w[:3, :3]
        expected_t = scale * (R_gauge @ c2w[:3, 3]) + t_gauge
        self.assertTrue(np.allclose(online_c2w[:3, :3], expected_R))
        self.assertTrue(np.allclose(online_c2w[:3, 3], expected_t))
        self.assertTrue(np.allclose(expected_R @ expected_R.T, np.eye(3)))
        self.assertAlmostEqual(np.linalg.det(expected_R), 1.0, places=12)
        self.assertGreater(scale, 1.0)
        self.assertFalse(np.allclose(expected_t, R_gauge @ c2w[:3, 3]))
    def test_render_rgb_keeps_full_chw_and_rejects_wrong_shape(self):
        import torch
        self.assertFalse(torch.cuda.is_initialized())
        image = torch.arange(12, dtype=torch.float32).reshape(3, 2, 2) / 10.0
        out = RUN._render_rgb({'render': image})
        self.assertEqual(tuple(out.shape), (3, 2, 2))
        self.assertTrue(torch.equal(out, image.clamp(0.0, 1.0).float()))
        with self.assertRaises(RuntimeError):
            RUN._render_rgb({'render': torch.zeros(2, 2)})
        with self.assertRaises(RuntimeError):
            RUN._render_rgb({'render': torch.zeros(4, 2, 2)})
    def test_virtual320_rays_map_to_fixed_official_pixels(self):
        entry = dict(width=1000, height=534, fx=268.02164569777403,
                     fy=267.82853180414884, cx=496.018117564217,
                     cy=275.8936746214594)
        uo, vo, valid = RUN._virtual_to_official_pixels(entry)
        self.assertEqual(uo.shape, (240, 320))
        self.assertTrue(bool(valid.all()))
        for u, v in ((0, 0), (159, 119), (319, 239)):
            x = (u - 159.5) / 160.0
            y = (v - 119.5) / 160.0
            self.assertAlmostEqual(float(uo[v, u]),
                                   entry['fx'] * x + entry['cx'], places=9)
            self.assertAlmostEqual(float(vo[v, u]),
                                   entry['fy'] * y + entry['cy'], places=9)


if __name__ == '__main__':
    unittest.main(verbosity=2)
