#!/usr/bin/env python3
"""R0 regressions through production metric/CSV/acceptance entry points.

CPU: real training_report, with only CUDA transfers redirected to CPU and a
deterministic render fixture. --gpu additionally runs the actual CUDA renderer
on four surfels and calls training_report without any device substitution.
No optimizer, replay, training suite or network connection is started.
"""
import argparse
import copy
import csv
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts/audit_geom_gate/rostub'))
os.environ.setdefault('MPLCONFIGDIR', '/tmp/tmr-r0-mpl')

import numpy as np
import torch
import train_slam as ts
from utils.image_utils import psnr
from utils.image_identity import camera_image_md5
from utils.prequential_eval import PrequentialEvaluator, evaluate_render_metrics, subset_psnr
from utils.rgb_metrics import METRIC_FIELDS, METRIC_VERSION, aggregate_records, metric_record
from scripts.s6_verify_tm1_acceptance import check_a3, validate_identity_rows
from scripts.s6_analyze_tm4_live import adoption_checks, frame_values, throughput, tri_verdict, condition

RESULTS = {}
GPU_ENABLED = False


def write_csv(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with Path(path).open(newline='') as stream:
        return list(csv.DictReader(stream))


def camera(uid=0):
    return SimpleNamespace(uid=uid, frame_uid=uid, replay_index=uid,
                           original_image=torch.zeros(3, 12, 12),
                           image_name='r0-fixture', header_ts=100.0,
                           ts=100.0, lidar_cloud_ts=100.0)


def report_to(directory, cam, image, gaussians=None, render_fn=None, cpu=True):
    """Execute the real production report and every existing CSV sink."""
    directory = Path(directory)
    provider = SimpleNamespace(get_train_cameras=lambda: [cam],
                               get_test_cameras=lambda: [cam],
                               get_cameras_by_uids=lambda _: [cam])
    gaussians = gaussians or SimpleNamespace(get_xyz=torch.zeros(4, 3), map_epoch=0)
    render_fn = render_fn or (lambda *_: {'render': image})
    tensor_to = torch.Tensor.to

    def cpu_to(tensor, *args, **kwargs):
        if args and str(args[0]).startswith('cuda'):
            args = ('cpu',) + args[1:]
        if str(kwargs.get('device', '')).startswith('cuda'):
            kwargs['device'] = 'cpu'
        return tensor_to(tensor, *args, **kwargs)

    def run():
        for phase in ('checkpoint', 'final', 'reload', 'exit'):
            ts.training_report(
                None, 10, torch.tensor(0.), torch.tensor(0.), ts.l1_loss,
                0., [10], gaussians, provider, render_fn, (), threading.Lock(),
                eval_log_path=str(directory / 'legacy.csv'),
                eval_log_full_path=str(directory / 'legacy_full.csv'),
                eval_frames_path=str(directory / 'frames.csv'),
                eval_window_path=str(directory / 'window.csv'),
                eval_full_window=True, eval_phase=phase, eval_skip_lpips=True,
                fixed_review_uids=[cam.uid],
                forgetting_strata_csv=str(directory / 'strata.csv'))
        ts.training_report(
            None, 10, torch.tensor(0.), torch.tensor(0.), ts.l1_loss,
            0., [10], gaussians, provider, render_fn, (), threading.Lock(),
            wall_eval_tag='wall30', wall_eval_fast=True,
            wall_eval_frames_path=str(directory / 'wall.csv'), eval_skip_lpips=True)
    if cpu:
        with mock.patch.object(torch.Tensor, 'to', cpu_to), mock.patch.object(torch.cuda, 'empty_cache'):
            run()
    else:
        run()
    return {name: read_csv(directory / (name + '.csv'))
            for name in ('legacy', 'legacy_full', 'frames', 'window', 'strata', 'wall')}


def acceptance_fixture():
    """Complete valid triples, with full independent engineering prerequisites."""
    frames = {f'{i:032x}': {'metric_valid': True, 'mask_hash': 'full-mask',
                           'D': 5., 'G': 10.} for i in range(20)}
    ctl = {'frames': frames, 'identity_errors': [],
           'run_integrity': {'pass': True, 'status': 'pass', 'audit_version': 'run_integrity_v1'},
           'throughput_p10': 3.,
           'vram_peak_mib': 1000.,
           'map_sizes': {str(t): {'n_gaussians': 100, 'information_watermark': 'frozen-' + str(t)}
                         for t in (120, 150)},
           'service_acceptance': {'threshold_version': 'planner_v1', 'r3_complete': True,
                                  'r4_complete': True, 'complete': True, 'pass': True}}
    candidate = copy.deepcopy(ctl)
    for row in candidate['frames'].values():
        row['D'] = 4.
    return {('ctl', seed): copy.deepcopy(ctl) for seed in (0, 1)} | {
        ('prio5', seed): copy.deepcopy(candidate) for seed in (0, 1)}


class R0Regression(unittest.TestCase):
    def test_rgb_formula_and_empty_domain(self):
        gt = torch.zeros(3, 12, 12, dtype=torch.float64)
        image = torch.tensor([.1, .2, .3], dtype=torch.float64)[:, None, None].expand_as(gt)
        expected = -10 * math.log10((.01 + .04 + .09) / 3)
        record = metric_record(image, gt)
        first = evaluate_render_metrics(image, gt)
        masked, _ = subset_psnr(image, gt, torch.ones(12, 12, dtype=torch.bool))
        for value in (record['psnr'], first['psnr_full'], masked, psnr(image, gt).item(),
                      psnr(image[None].repeat(2, 1, 1, 1), gt[None].repeat(2, 1, 1, 1))[0].item()):
            self.assertLessEqual(abs(value - expected), 1e-6)
        self.assertEqual(metric_record(gt, gt)['psnr'], 120.)
        empty = metric_record(image, gt, torch.zeros(12, 12, dtype=torch.bool))
        self.assertFalse(empty['valid'])
        self.assertTrue(math.isnan(empty['psnr']))
        bad = metric_record(torch.full_like(gt, float('nan')), gt)
        self.assertFalse(bad['valid'])
        pooled = aggregate_records([record, metric_record(gt + .5, gt)])
        self.assertNotAlmostEqual(pooled['psnr_mean'], pooled['psnr_pooled'])
        RESULTS['channel_counterexample'] = {'expected_db': expected, 'record': record,
                                              'empty_valid': empty['valid'], 'equal_prediction_db': 120.}

    def test_real_report_and_prequential_csv_cpu(self):
        cam = camera()
        image = torch.tensor([.1, .2, .3])[:, None, None].expand(3, 12, 12).contiguous()
        expected = metric_record(image, cam.original_image)['psnr']
        with tempfile.TemporaryDirectory(prefix='tmr-r0-entries-') as directory:
            outputs = report_to(directory, cam, image)
            evaluator = PrequentialEvaluator(
                lambda *_: evaluate_render_metrics(image, cam.original_image,
                                                    np.zeros((12, 12), dtype=np.uint8)),
                csv_path=directory + '/first.csv', window_csv_path=directory + '/first_window.csv',
                uid_map_path=directory + '/uids.csv', window_size=1, run_id='r0')
            evaluator.run(cam, 1)
            first = read_csv(directory + '/first.csv')[0]
            self.assertLessEqual(abs(float(first['psnr_full']) - expected), 1e-6)
            self.assertEqual(first['static_valid'], 'True')
            self.assertEqual(first['dynamic_valid'], 'False')
            self.assertTrue(math.isnan(float(first['psnr_dynamic'])))
            self.assertEqual(first['n_elements'], '432')
            checked = 0
            for name, rows in outputs.items():
                self.assertTrue(rows, name)
                for row in rows:
                    if row.get('partition', 'all') != 'all':
                        continue
                    self.assertEqual(row['metric_version'], METRIC_VERSION)
                    for key in METRIC_FIELDS:
                        self.assertIn(key, row, (name, key))
                    self.assertLessEqual(abs(float(row['psnr']) - expected), 1e-6, name)
                    self.assertTrue(row['eval_event_id'])
                    checked += 1
            self.assertEqual({r['phase'] for r in outputs['frames']}, {'checkpoint', 'final', 'reload', 'exit'})
            # A new schema cannot silently append to an existing old CSV.
            write_csv(Path(directory) / 'old.csv', [{'old_header': 1}])
            with self.assertRaises(ValueError):
                ts._append_wall_eval_frame_row(directory + '/old.csv', outputs['wall'][0])
            RESULTS['production_cpu'] = {'checked_full_domain_rows': checked,
                                        'max_abs_difference_db': max(abs(float(r['psnr']) - expected) for r in outputs['frames']),
                                        'prequential_first_db': float(first['psnr_full'])}

    def test_raw_identity_and_legal_phases(self):
        row = {'image_md5': 'a' * 32, 'frame_uid': '1', 'split': 'train',
               'phase': 'first', 'iteration': '1', 'psnr': '20'}
        later = dict(row, phase='final', iteration='10')
        self.assertFalse(validate_identity_rows([row, later], 'legal')['errors'])
        self.assertFalse(validate_identity_rows([dict(later, split='train_history')], 'legacy')['errors'])
        for rows in ([row, row], [row, dict(row, split='test')],
                     [dict(row, image_md5='')], [dict(row, psnr='nan')],
                     [row, dict(later, frame_uid='2')]):
            self.assertTrue(validate_identity_rows(rows, 'bad')['errors'])

    def test_offline_metrics_json_entry(self):
        import metrics as offline
        gt = torch.zeros(1, 3, 12, 12)
        images = [torch.tensor([.1, .2, .3])[None, :, None, None].expand_as(gt),
                  torch.full_like(gt, .5)]
        expected = [metric_record(image[0], gt[0])['psnr'] for image in images]
        with tempfile.TemporaryDirectory(prefix='tmr-r0-offline-') as directory:
            (Path(directory) / 'test/fixture').mkdir(parents=True)
            with mock.patch.object(offline, 'readImages', return_value=(images, [gt, gt], ['a.png', 'b.png'])), \
                    mock.patch.object(offline, 'lpips', return_value=torch.tensor(0.)):
                offline.evaluate([directory])
            summary = json.loads((Path(directory) / 'results.json').read_text())['fixture']
            views = json.loads((Path(directory) / 'per_view.json').read_text())['fixture']
            self.assertEqual(list(views['PSNR'].values()), expected)
            self.assertEqual(summary['PSNR'], sum(expected) / 2)
            self.assertNotEqual(summary['RGB_metric_summary']['psnr_pooled'], summary['PSNR'])
            for record in views['RGB_metric_records'].values():
                self.assertEqual(record['metric_version'], METRIC_VERSION)
                self.assertEqual(record['n_elements'], 432)
            RESULTS['production_offline'] = {'PSNR': summary['PSNR'],
                                              'psnr_pooled': summary['RGB_metric_summary']['psnr_pooled'],
                                              'per_view_psnr': views['PSNR']}

    def test_a3_actual_reviewer_injection(self):
        with tempfile.TemporaryDirectory(prefix='tmr-r0-a3-old-') as directory:
            directory = Path(directory)
            meas, reload = directory / 'meas', ROOT / 'output/s6/tm1_reload_s0'
            meas.mkdir()
            for name in ('frame_lifecycle.csv', 'eval_frames.csv'):
                shutil.copyfile(ROOT / 'output/s6/tm1_meas_s0' / name, meas / name)
            rows = read_csv(meas / 'frame_lifecycle.csv')
            injected = dict(rows[0], split='test', n_updates='0')
            write_csv(meas / 'frame_lifecycle.csv', rows + [injected])
            result = check_a3(str(meas), str(reload), str(ROOT / 'docs/stage6/s6_r3q1_replay_raw_results/human_s0/prequential_uid_map.csv'))
            self.assertFalse(result['pass'])
            self.assertEqual(result['status'], 'invalid')
            self.assertGreater(result['train_test_intersection'], 0)
            RESULTS['a3_reviewer_injection'] = result

    def test_a3_joins_actual_updates_and_missing(self):
        with tempfile.TemporaryDirectory(prefix='tmr-r0-a3-new-') as directory:
            directory = Path(directory)
            meas, reload = directory / 'meas', directory / 'reload'
            life = [{'image_md5': char * 32, 'frame_uid': str(uid), 'split': split,
                     'n_updates': str(updates)} for char, uid, split, updates in [('a', 1, 'train', 1), ('b', 2, 'test', 0)]]
            write_csv(meas / 'frame_lifecycle.csv', life)
            events = [dict(row, phase='final', iteration='10', psnr='20') for row in life]
            write_csv(meas / 'eval_frames.csv', events + [dict(events[0], phase='checkpoint', iteration='5')])
            write_csv(reload / 'eval_frames.csv', [dict(row, phase='reload') for row in events])
            write_csv(directory / 'uids.csv', life)
            updates = [{'uid': '1', 'iteration': '1', 'event': 'optimized'}]
            write_csv(meas / 'prequential_outcomes.csv', updates)
            call = lambda: check_a3(str(meas), str(reload), str(directory / 'uids.csv'))
            self.assertTrue(call()['pass'])
            write_csv(meas / 'prequential_outcomes.csv', updates + [{'uid': '2', 'iteration': '2', 'event': 'optimized'}])
            self.assertEqual(call()['status'], 'invalid')
            write_csv(meas / 'prequential_outcomes.csv', updates + updates)
            self.assertEqual(call()['status'], 'invalid')
            (meas / 'prequential_outcomes.csv').unlink()
            self.assertEqual(call()['status'], 'insufficient')
            write_csv(reload / 'eval_frames.csv', [dict(events[0], phase='reload')])
            self.assertFalse(call()['pass'])
            (meas / 'frame_lifecycle.csv').write_text('image_md5,frame_uid,split,n_updates\n')
            self.assertEqual(call()['status'], 'insufficient')

    def test_full_conjunction_gain_failure_and_unknown(self):
        data = acceptance_fixture()
        self.assertTrue(adoption_checks(data)['prio5']['adopt'])
        for seed in (0, 1):
            for frame in data[('prio5', seed)]['frames'].values():
                frame['G'] = 1.
        rejected = adoption_checks(data)['prio5']
        self.assertFalse(rejected['adopt'])
        self.assertIn('s0.gain_not_below_ctl', rejected['failed'])
        data[('prio5', 0)]['service_acceptance'] = {}
        # A known 9 dB loss still rejects when another condition is unknown.
        self.assertFalse(adoption_checks(data)['prio5']['adopt'])
        RESULTS['gain_minus_9db_counterexample'] = rejected
        data = acceptance_fixture()
        data[('prio5', 0)]['service_acceptance'] = {}
        self.assertIsNone(adoption_checks(data)['prio5']['adopt'])
        self.assertEqual(adoption_checks(data)['prio5']['status'], 'insufficient')
        self.assertEqual(tri_verdict({'bad': condition(False, 'known'), 'missing': condition(None, 'missing')})['status'], 'rejected')

    def test_strict_regression_both_seeds_size_and_invalid_batch(self):
        for mutation in ('equal_D', 'one_seed_only', 'expansion', 'missing_exit', 'missing_metric', 'invalid_batch'):
            data = acceptance_fixture()
            candidate = data[('prio5', 1)]
            if mutation in ('equal_D', 'one_seed_only'):
                for frame in candidate['frames'].values():
                    frame['D'] = 5.
            elif mutation == 'expansion':
                candidate['map_sizes']['120']['n_gaussians'] = 101
            elif mutation in ('missing_exit', 'missing_metric'):
                for frame in candidate['frames'].values():
                    frame['metric_valid'] = False
            else:
                candidate['identity_errors'] = ['invalid snapshot/identity batch']
                for frame in candidate['frames'].values():
                    frame['G'] = -100.
            verdict = adoption_checks(data)['prio5']
            self.assertIsNot(verdict['adopt'], True, mutation)
            if mutation in ('missing_exit', 'missing_metric', 'invalid_batch'):
                self.assertIsNone(verdict['adopt'], mutation)
            else:
                self.assertFalse(verdict['adopt'], mutation)

    def test_paired_median_is_not_difference_of_medians(self):
        data = acceptance_fixture()
        # median([candidate_i-control_i]) = +1 despite median(candidate)-median(control) = -1.
        for seed in (0, 1):
            for i, md5 in enumerate(data[('ctl', seed)]['frames']):
                data[('ctl', seed)]['frames'][md5]['G'] = [0., 100., 101.][i % 3]
                data[('prio5', seed)]['frames'][md5]['G'] = [99., 1., 102.][i % 3]
        verdict = adoption_checks(data)['prio5']
        self.assertTrue(verdict['per_seed']['0']['gain_not_below_ctl']['pass'])
        self.assertTrue(verdict['adopt'])
        self.assertEqual(verdict['per_seed']['0']['gain_not_below_ctl']['median_delta'], 1.)

    def test_new_schema_reader_and_wall_is_not_exit(self):
        with tempfile.TemporaryDirectory(prefix='tmr-r0-reader-') as directory:
            directory = Path(directory)
            cam = camera(1)
            md5 = camera_image_md5(cam)
            def scored(value, phase, seq):
                stats = metric_record(torch.full_like(cam.original_image, 10 ** (-value / 20)), cam.original_image, image_md5=md5)
                row = dict(stats, phase=phase, iteration=seq, split='train', frame_uid=1,
                           map_epoch=seq, snapshot_mode='frozen_copy', event_seq=seq)
                if phase == 'first':
                    row.update(first_eval=1, psnr_full=row.pop('psnr'))
                return row
            write_csv(directory / 'frame_lifecycle.csv', [dict(image_md5=md5, frame_uid=1, split='train', n_updates=2, entry_seq=1)])
            write_csv(directory / 'prequential_outcomes.csv', [dict(uid=1, iteration=i, event='optimized') for i in (2, 3)])
            write_csv(directory / 'prequential_eval.csv', [scored(10, 'first', 2)])
            write_csv(directory / 'eval_frames.csv', [scored(20, 'exit', 3), scored(15, 'final', 4)])
            values = frame_values(str(directory))
            self.assertTrue(values['frames'][md5]['metric_valid'])
            self.assertAlmostEqual(values['frames'][md5]['D'], 5., places=5)
            write_csv(directory / 'eval_frames.csv', [scored(20, 'wall30', 3), scored(15, 'final', 4)])
            self.assertFalse(frame_values(str(directory))['frames'][md5]['metric_valid'])

            write_csv(directory / 'eval_frames.csv', [scored(20, 'exit', 1), scored(15, 'final', 4)])
            self.assertFalse(frame_values(str(directory))['frames'][md5]['metric_valid'])

    def test_cli_twenty_frame_gain_counterexample(self):
        """Drive the actual CLI from complete raw CSVs, not precomputed medians."""
        with tempfile.TemporaryDirectory(prefix='tmr-r0-cli-') as directory:
            directory = Path(directory)
            for arm in ('ctl', 'prio5'):
                for seed in (0, 1):
                    name = f'tm4_{arm}_s{seed}'
                    run = directory / 'runs' / name
                    raw = directory / 'raw' / f's6_{name}_raw_results'
                    raw.mkdir(parents=True)
                    values = (10., 20., 15.) if arm == 'ctl' else (20., 21., 17.)
                    life, first, evaluated = [], [], []
                    for uid in range(20):
                        md5 = f'{uid:032x}'
                        life.append(dict(image_md5=md5, frame_uid=uid, split='train',
                                         n_updates=5, entry_seq=1))
                        for phase, seq, value in zip(('first', 'exit', 'final'), (2, 3, 4), values):
                            mse = 10 ** (-value / 10)
                            row = dict(metric_schema=2, metric_version=METRIC_VERSION,
                                       valid=True, sse_rgb=432 * mse, n_elements=432, mse_rgb=mse,
                                       psnr=value, mask_id='full', mask_hash='full-mask',
                                       eval_event_id=f'{name}:{uid}:{phase}', image_md5=md5,
                                       frame_uid=uid, split='train', phase=phase, iteration=seq,
                                       event_seq=seq, map_epoch=seq, snapshot_mode='frozen_copy')
                            if phase == 'first':
                                row.update(first_eval=1, psnr_full=row.pop('psnr'))
                                first.append(row)
                            else:
                                evaluated.append(row)
                    write_csv(run / 'frame_lifecycle.csv', life)
                    write_csv(run / 'prequential_outcomes.csv', [dict(uid=uid, iteration=i, event='optimized') for uid in range(20) for i in range(5)])
                    write_csv(run / 'prequential_eval.csv', first)
                    write_csv(run / 'eval_frames.csv', evaluated)
                    write_csv(run / 'fps_log.csv', [dict(sample_source='periodic', wall_time=t,
                                                        fps=25, points=100, kf_offered_total=count,
                                                        kf_dropped_total=0)
                                                    for t, count in [(101, 100), (241, 2900)]])
                    write_csv(raw / 'gpu_mem.csv', [{'memory.used [MiB]': '1000 MiB'}])
                    (raw / 's6_run_meta.json').write_text(json.dumps(dict(T1_epoch=100, measure_sec=145)))
                    base = acceptance_fixture()[('ctl', 0)]
                    (run / 'tmr_acceptance_inputs.json').write_text(json.dumps({
                        'map_sizes': base['map_sizes'], 'service_acceptance': base['service_acceptance']}))
            out = directory / 'result.json'
            completed = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/s6_analyze_tm4_live.py'),
                                        '--runs', str(directory / 'runs'), '--raw', str(directory / 'raw'),
                                        '--out', str(out)], capture_output=True, text=True)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(out.read_text())['verdicts']['prio5']
            self.assertFalse(result['adopt'])
            self.assertEqual(result['status'], 'rejected')
            self.assertEqual(result['unknown'], [])
            for seed in ('0', '1'):
                self.assertEqual(result['per_seed'][seed]['integrity']['n'], 20)
                self.assertAlmostEqual(result['per_seed'][seed]['gain_not_below_ctl']['median_delta'], -9.)
                self.assertTrue(result['per_seed'][seed]['regression_strictly_smaller']['pass'])
            RESULTS['cli_gain_minus_9db_counterexample'] = result

    def test_p10_linear_quantile(self):
        rows = [{'sample_source': 'periodic', 'wall_time': i, 'fps': i} for i in range(29)]
        actual = throughput(rows, 0, 29)[1]
        expected = float(np.quantile(np.arange(29), 0.10, method='linear'))
        self.assertAlmostEqual(actual, 2.8)
        self.assertEqual(actual, expected)
        self.assertEqual(throughput([dict(rows[0], fps=7)], 0, 29)[1], 7.)
        self.assertEqual(throughput([], 0, 29), (None, None, 0))
        RESULTS['p10_linear_counterexample'] = {'n': 29, 'sorted_samples': list(range(29)),
                                               'actual': actual, 'numpy_linear': expected,
                                               'third_smallest': 2., 'fourth_smallest': 3.}

    def test_production_gpu_same_prediction(self):
        if not GPU_ENABLED:
            self.skipTest('pass --gpu for minimal CUDA production render')
        from scene.cameras import Camera
        from scene.gaussian_model import GaussianModel
        from utils.graphics_utils import BasicPointCloud
        from gaussian_renderer import render
        points = np.array([[-.15, -.15, 2.], [.15, -.15, 2.], [-.15, .15, 2.], [.15, .15, 2.]], dtype=np.float32)
        model = GaussianModel(0)
        model.create_from_pcd(BasicPointCloud(points=points, colors=np.tile(np.array([.3, .6, .9], np.float32), (4, 1)),
                                              normals=np.tile([0., 0., 1.], (4, 1))), 1.)
        cam = Camera(0, np.eye(3), np.zeros(3), 1., 1., torch.zeros(3, 16, 16), None, 'r0-cuda', 0)
        cam.header_ts = 100.
        pipe = SimpleNamespace(compute_cov3D_python=False, convert_SHs_python=False, depth_ratio=0., debug=False)
        background = torch.zeros(3, device='cuda')
        with torch.no_grad():
            prediction = render(cam, model, pipe, background)['render'].clamp(0, 1)
        self.assertGreater(prediction.max().item(), 0.)
        first = evaluate_render_metrics(prediction, cam.original_image.cuda())
        cpu_record = metric_record(prediction.cpu(), cam.original_image)
        with tempfile.TemporaryDirectory(prefix='tmr-r0-gpu-') as directory:
            # Reuse precisely the same float32 rasterizer output at every entry.
            outputs = report_to(directory, cam, prediction, model,
                                lambda *_: {'render': prediction}, cpu=False)
            diffs = [abs(float(row['psnr']) - first['psnr_full']) for row in outputs['frames']]
            self.assertLessEqual(max(diffs), 1e-4)
            self.assertLessEqual(abs(cpu_record['psnr'] - first['psnr_full']), 1e-4)
            RESULTS['production_gpu'] = {'n_surfels': 4, 'resolution': [16, 16],
                                         'first_psnr': first['psnr_full'], 'max_abs_entry_difference_db': max(diffs),
                                         'cpu_cuda_abs_difference_db': abs(cpu_record['psnr'] - first['psnr_full']),
                                         'prediction_nonzero_elements': int((prediction != 0).sum().item()),
                                         'cuda_allocated_peak_bytes': torch.cuda.max_memory_allocated()}


def main():
    global GPU_ENABLED
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gpu', action='store_true')
    parser.add_argument('--out', default='output/s6/tmr_r0_delivery/test_results.json')
    args = parser.parse_args()
    GPU_ENABLED = args.gpu
    torch.set_num_threads(1)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(R0Regression)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    RESULTS.update(tests_run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                   skipped=len(result.skipped), gpu_requested=GPU_ENABLED, torch_version=torch.__version__)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(RESULTS, indent=2, sort_keys=True, allow_nan=False) + '\n')
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
