#!/usr/bin/env python3
"""CPU integration checks for the T-M1 budget runner and the shared boundary.

No CUDA/ROS/bag/network is touched.  The tests verify the frozen arithmetic
(deadline = ready + (140 - first_released_progress)), the record-level scope,
train/test isolation and the R4 short-window aggregation.
"""
import argparse
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

from utils.tmr_boundary import BoundaryLedger
from utils.tmr_flow import assess
from utils.tmr_handshake import BagRecordProvenanceReader, BagRecordProvenanceWriter
import tm_budget_runner as runner


def provenance(run_id, sha, index, progress):
    return dict(input_id='%s:%d' % (run_id, index), bag_run_id=run_id, bag_sha256=sha,
                bag_record_index=index, bag_progress_sec=progress, publication_time=progress,
                reason='record-level bag boundary only; message-internal source composition unknown')


def camera(uid, md5, prov):
    cam = SimpleNamespace(uid=uid, frame_uid=uid, image_md5=md5, input_provenance=prov)
    return cam


def ledger(root, run_id='run', sha='abc', target=140.0):
    mapping = dict(scope='bag_record', publication_origin_sec=1000.0,
                   topic_offsets_sec={'rgb': 0.0, 'odom': 0.0, 'cloud': 0.0},
                   bag_run_id=run_id, bag_sha256=sha)
    return BoundaryLedger(Path(root), mapping, target)


class RunnerFacts(unittest.TestCase):
    def setUp(self):
        self.facts = runner.load_bag_facts()

    def test_release_plan_deadline(self):
        plan = runner.build_release_plan(self.facts, 'off_s0')
        self.assertEqual(plan['first_remaining_index'], 8)
        self.assertAlmostEqual(plan['first_remaining_progress_sec'], 0.130743, places=6)
        offset = (plan['target_progress_sec'] - plan['first_remaining_progress_sec']) / plan['rate']
        self.assertAlmostEqual(offset, 139.869257, places=6)
        self.assertAlmostEqual((140.0 - offset), 0.130743, places=6)

    def test_target_schedule(self):
        self.assertEqual(runner.validate_target_schedule([120.0, 140.0]), [120.0, 140.0])
        self.assertEqual(runner.validate_target_schedule([140.0]), [140.0])
        with self.assertRaises(ValueError):
            runner.validate_target_schedule([140.0, 120.0])
        with self.assertRaises(ValueError):
            runner.validate_target_schedule([])

    def test_r3_manifest_domains(self):
        manifest = runner.build_r3_manifest(self.facts, 'on_s0')
        self.assertEqual(manifest['mapping']['scope'], 'bag_record')
        self.assertEqual(manifest['wall_budget_sec'], 150.0)
        self.assertEqual(manifest['checkpoint_targets_sec'], [120.0, 140.0])
        self.assertEqual(manifest['targets_sec'], [120.0, 140.0])
        self.assertEqual(len(manifest['frozen_train_md5s']), 40)
        self.assertEqual(len(manifest['cal21_md5s']), 21)
        self.assertEqual(len(manifest['hist60_md5s']), 60)
        self.assertEqual(len(manifest['frozen_holdout_md5s']), 21)

    def test_targets_are_120_140(self):
        self.assertEqual(tuple(runner.TARGETS_SEC), (120.0, 140.0))
        self.assertEqual(tuple(self.facts['targets_sec']), (120.0, 140.0))

    def test_support_domains(self):
        domains = {d['name']: d for d in runner.support_domains(self.facts)['domains']}
        self.assertEqual(set(domains), set(runner.DOMAINS))
        self.assertIsNone(domains['recent_holdout_10s']['denominator'])
        self.assertIsNone(domains['cumulative_holdout']['denominator'])


class PreparedPackage(unittest.TestCase):
    def test_prepare_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = runner.prepare(package=tmp)
            self.assertEqual(report['run_ids'], ['off_s0', 'on_s0'])
            package = Path(tmp)
            off_cfg = json.loads((package / 'runs/off_s0/slam_cfg.json').read_text())
            on_cfg = json.loads((package / 'runs/on_s0/slam_cfg.json').read_text())
            self.assertNotIn('tmr_r3_manifest', off_cfg)
            self.assertIn('tmr_r3_manifest', on_cfg)
            self.assertTrue((package / 'runs/on_s0/r3_manifest.json').exists())
            self.assertFalse((package / 'runs/off_s0/r3_manifest.json').exists())
            dry = runner.dry_run(package=package)
            self.assertTrue(dry['ok'])
            self.assertEqual(dry['checkpoint_targets_sec'], [120.0, 140.0])
            offsets = {c['run_id']: c['deadline_offset_sec'] for c in dry['checks']}
            self.assertAlmostEqual(offsets['off_s0'], 139.869257, places=6)
            self.assertAlmostEqual(offsets['on_s0'], 139.869257, places=6)

    def test_commands_wire_manifest_targets_and_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset = '/tmp/does-not-matter/m3dgr'
            runner.prepare(package=tmp, dataset=dataset)
            commands = json.loads((Path(tmp) / 'commands.json').read_text())
            manifest = runner.load_bag_facts()['manifest_path']
            for run_id, pub in commands['publisher'].items():
                self.assertIn('--manifest', pub)
                self.assertEqual(pub[pub.index('--manifest') + 1], manifest)
                self.assertEqual(pub[pub.index('--target-progress') + 1], '140.0')
            for run_id, train in commands['train'].items():
                self.assertEqual(train[train.index('-s') + 1], dataset)
                self.assertIn('--frame_lifecycle_csv', train)
                # GS-S4 T-M4 parity: exact vectorized dedup is the baseline,
                # so the pre-G4 --loop_dedup flag must not be emitted.
                self.assertNotIn('--loop_dedup', train)
                self.assertIn('--dynamic_mask_from_depth', train)
                self.assertIn('--dynamic_mask_from_residual', train)
                self.assertIn('--publish_dynamic_voxels', train)
                self.assertEqual(train[train.index('--test_iterations') + 1], '999999999')
                self.assertEqual(train[train.index('--frame_lifecycle_run_id') + 1], run_id)
            on_train = commands['train']['on_s0']
            off_train = commands['train']['off_s0']
            self.assertIn('--tmr_r3_manifest', on_train)
            self.assertNotIn('--tmr_r3_manifest', off_train)


class RecordScope(unittest.TestCase):
    def test_declared_record_admitted_and_mismatch_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            lg = ledger(tmp)
            ok = camera(1, 'm1', provenance('run', 'abc', 8, 0.130743))
            self.assertEqual(lg.admit('rgb', ok), True)
            self.assertTrue(ok.input_provenance and True)
            bad_run = camera(1, 'm2', provenance('other', 'abc', 9, 0.2))
            self.assertFalse(lg.admit('rgb', bad_run))
            bad_sha = camera(1, 'm3', provenance('run', 'deadbeef', 10, 0.3))
            self.assertFalse(lg.admit('rgb', bad_sha))

    def test_test_split_never_optimized(self):
        with tempfile.TemporaryDirectory() as tmp:
            lg = ledger(tmp)
            test_cam = camera(2, 'mtest', provenance('run', 'abc', 8, 0.13))
            lg.admit('rgb', test_cam)
            lg.note_identity((2, 'mtest'), 'test')
            with self.assertRaises(ValueError):
                lg.note_rgb_update(test_cam)
            train_cam = camera(3, 'mtrain', provenance('run', 'abc', 9, 0.2))
            lg.admit('rgb', train_cam)
            lg.note_identity((3, 'mtrain'), 'train')
            lg.note_rgb_update(train_cam)


class ShortWindow(unittest.TestCase):
    def _rows(self):
        rows = [dict(schema='tmr-r4-flow-v1', event_id=1, stage='ready', occurrence_id=None,
                     monotonic_ns=0, clock='host_monotonic_ns')]
        seq = 1
        for i in range(20):
            oid = 'rgb:%d' % i
            base = 6 + i * 0.2
            for stage, dt in (('rgb_received', 0.), ('synced', .01), ('accept_train', .04)):
                seq += 1
                rows.append(dict(schema='tmr-r4-flow-v1', event_id=seq, stage=stage,
                                 occurrence_id=oid, monotonic_ns=int((base + dt) * 1e9),
                                 clock='host_monotonic_ns'))
            seq += 1
            rows.append(dict(schema='tmr-r4-flow-v1', event_id=seq, stage='optimizer_completed',
                             occurrence_id=oid, monotonic_ns=int((base + .1) * 1e9),
                             clock='host_monotonic_ns', completion_evidence='cuda_event_synchronize',
                             finite_loss=True, effective_gradient=True, rgb_update_seq=i + 1))
        seq += 1
        rows.append(dict(schema='tmr-r4-flow-v1', event_id=seq, stage='run_end', occurrence_id=None,
                         monotonic_ns=int(140.0 * 1e9), clock='host_monotonic_ns'))
        return rows

    def test_short_window_no_extrapolation(self):
        rows = self._rows()
        window_end_ns = int(135.0 * 1e9)
        result = assess(rows, dict(evidence_kind='synthetic_controlled', window_end_ns=window_end_ns,
                                   first_remaining_progress_sec=0.130743))
        self.assertEqual(result['window']['protocol'], 'shared_optimization_window')
        self.assertEqual(result['window']['target_end_ns'], window_end_ns)
        self.assertEqual(result['preview']['rates_29_5s'], [])
        self.assertGreaterEqual(len(result['preview']['rates_full_5s']), 25)


class SidecarReaderGap(unittest.TestCase):
    """Header identity must detect a gap/duplicate instead of shifting records."""

    def _writer(self, path, run_id='r1', sha='abc'):
        return BagRecordProvenanceWriter(path, run_id=run_id, bag_sha256=sha, origin_sec=100.0)

    def _rec(self, index, header, bag_time=None, topic='rgb'):
        return SimpleNamespace(index=index, topic=topic,
                               bag_time_sec=100.0 + index if bag_time is None else bag_time,
                               header_time_sec=header)

    def test_header_matches_regardless_of_arrival_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sidecar.jsonl'
            w = self._writer(path)
            for index, header in ((0, 1.0), (1, 2.0), (2, 3.0)):
                w.record(self._rec(index, header))
            w.close()
            rdr = BagRecordProvenanceReader(path, run_id='r1', bag_sha256='abc')
            # The middle record's message is dropped: the third must not shift
            # onto record 1.
            self.assertEqual(rdr.next('rgb', 1.0)['bag_record_index'], 0)
            self.assertEqual(rdr.next('rgb', 3.0)['bag_record_index'], 2)
            # A not-yet-visible header fails closed without shifting.
            self.assertIsNone(rdr.next('rgb', 2.5))
            self.assertEqual(rdr.gap_count, 1)
            # The dropped record is still recoverable by its own header.
            self.assertEqual(rdr.next('rgb', 2.0)['bag_record_index'], 1)
            self.assertEqual(rdr.next('rgb', 3.0), None)   # already consumed

    def test_unknown_header_fails_closed_then_recovers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sidecar.jsonl'
            w = self._writer(path)
            w.record(self._rec(0, 1.0))
            w.close()
            rdr = BagRecordProvenanceReader(path, run_id='r1', bag_sha256='abc')
            self.assertIsNone(rdr.next('rgb', 9.9))          # not a declared record
            self.assertEqual(rdr.gap_count, 1)
            self.assertEqual(rdr.next('rgb', 1.0)['bag_record_index'], 0)

    def test_duplicate_header_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sidecar.jsonl'
            w = self._writer(path)
            w.record(self._rec(0, 5.0))
            w.record(self._rec(1, 5.0))                      # duplicate header
            w.record(self._rec(2, 6.0))
            w.close()
            rdr = BagRecordProvenanceReader(path, run_id='r1', bag_sha256='abc')
            self.assertIsNone(rdr.next('rgb', 5.0))          # cannot uniquely identify
            self.assertEqual(rdr.duplicate_header_count, 1)
            self.assertEqual(rdr.mismatch_count, 1)
            self.assertEqual(rdr.next('rgb', 6.0)['bag_record_index'], 2)

    def test_identity_mismatch_rejected_by_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sidecar.jsonl'
            w = self._writer(path)
            w.record(self._rec(0, 1.0))
            w.close()
            rdr = BagRecordProvenanceReader(path, run_id='other', bag_sha256='abc')
            self.assertIsNone(rdr.next('rgb', 1.0))
            self.assertEqual(rdr.mismatch_count, 1)

    def test_partial_trailing_line_not_consumed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sidecar.jsonl'
            w = self._writer(path)
            w.record(self._rec(0, 1.0))
            w.close()
            line = json.dumps(dict(schema='tmr-pf1-bag-record-provenance-v1', run_id='r1',
                                   bag_sha256='abc', bag_record_index=1, topic_key='rgb',
                                   ros_topic='/rgb_img', bag_time_sec=101.0,
                                   bag_progress_sec=1.0, header_time_sec=2.0), sort_keys=True)
            half = len(line) // 2
            with open(path, 'a') as stream:
                stream.write(line[:half])                    # no trailing newline
            rdr = BagRecordProvenanceReader(path, run_id='r1', bag_sha256='abc')
            self.assertEqual(rdr.next('rgb', 1.0)['bag_record_index'], 0)
            self.assertIsNone(rdr.next('rgb', 2.0))          # partial line invisible
            with open(path, 'a') as stream:
                stream.write(line[half:] + '\n')
            self.assertEqual(rdr.next('rgb', 2.0)['bag_record_index'], 1)


def _train_effective_args(flags):
    """Parse the real train_slam argparse block and apply post-parse normalisation."""
    from argparse import ArgumentParser
    from arguments import ModelParams, OptimizationParams, PipelineParams
    src = (ROOT / 'train_slam.py').read_text().splitlines()
    start = next(i for i, line in enumerate(src)
                 if line.strip().startswith('parser = ArgumentParser'))
    end = next(i for i, line in enumerate(src) if 'args = parser.parse_args' in line)
    region = '\n'.join((line[4:] if line.startswith('    ') else line) for line in src[start:end + 1])
    namespace = dict(ArgumentParser=ArgumentParser, sys=sys, os=os,
                     ModelParams=ModelParams, OptimizationParams=OptimizationParams,
                     PipelineParams=PipelineParams,
                     POSE_CHAIN_CHOICES=('lidar_legacy', 'imu_fastlivo'),
                     _DEFAULT_CALIB_YAML=str(ROOT / 'config/pinhole_m3dgr.yaml'))
    argv_backup = sys.argv
    sys.argv = ['train_slam.py'] + list(flags)
    try:
        exec(compile(region, '<train_slam__main__>', 'exec'), namespace)
    finally:
        sys.argv = argv_backup
    effective = vars(namespace['args'])
    if effective['use_vectorized_dedup']:
        effective['use_exact_vectorized_dedup'] = False
    effective['save_iterations'] = list(effective['save_iterations']) + [effective['iterations']]
    return effective


IGNORED_PARITY_KEYS = {'model_path', 'source_path', 'tmr_r3_manifest', 'tmr_r4_dir',
                       'tmr_handshake_dir', 'tmr_handshake_run_id', 'bag_provenance_file',
                       'tmr_release_plan', 'fx', 'fy', 'cx', 'cy', 'img_width', 'img_height'}


def config_parity(package):
    """Re-parse each arm's real argv and diff it against the written config.

    Camera intrinsics are excluded here because they are resolved later from
    --calib_yaml; the calibration record is checked separately.  Any other
    difference between the declared arm config and the process-visible config is
    an error.
    """
    commands = json.loads((Path(package) / 'commands.json').read_text())
    report = dict(schema='tmr-m1-config-parity-v1', ok=True, arms={})
    for run_id in commands['train']:
        arm_cfg = json.loads((Path(package) / 'runs' / run_id / 'slam_cfg.json').read_text())
        effective = _train_effective_args(commands['train'][run_id][2:])
        mismatch = {key: {'arm': arm_cfg[key], 'effective': effective[key]}
                    for key in arm_cfg
                    if key in effective and key not in IGNORED_PARITY_KEYS
                    and effective[key] != arm_cfg[key]}
        report['arms'][run_id] = dict(mismatch_count=len(mismatch), mismatch=mismatch)
        report['ok'] = report['ok'] and not mismatch
    return report


class ConfigParity(unittest.TestCase):
    """The generated argv must really reproduce the declared arm config."""

    def test_effective_config_matches_arm_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner.prepare(package=tmp)
            report = config_parity(tmp)
            self.assertTrue(report['ok'], json.dumps(report, indent=2))
            for run_id in ('off_s0', 'on_s0'):
                self.assertEqual(report['arms'][run_id]['mismatch_count'], 0)

    def test_overrides_are_real_parser_keys(self):
        effective = _train_effective_args(
            ['-s', '/tmp/d', '-m', '/tmp/m', '--calib_yaml', 'config/pinhole_m3dgr.yaml'])
        for key in runner.arm_overrides():
            self.assertIn(key, effective, 'override %r is a ghost key (no train arg)' % key)
        self.assertNotIn('disable_iter_eval', runner.arm_overrides())

    def test_camera_fixed_by_calibration_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner.prepare(package=tmp)
            base = json.loads(Path(runner.BASE_CONFIG).read_text())
            renderer = base['calibration']['renderer_intrinsics']
            self.assertEqual((renderer['img_width'], renderer['img_height']), (320, 240))
            self.assertAlmostEqual(renderer['fx'], 303.89886474609, places=3)
            commands = json.loads((Path(tmp) / 'commands.json').read_text())
            for train in commands['train'].values():
                self.assertEqual(train[train.index('--calib_yaml') + 1], base['calib_yaml'])

    def test_baseline_quality_evals_off_and_baseline_geometry_on(self):
        cfg = runner.arm_configs()
        self.assertFalse(cfg['prequential_eval'])
        self.assertEqual(cfg['eval_wall_sec'], None)
        self.assertEqual(cfg['test_iterations'], [999999999])
        self.assertTrue(cfg['dynamic_mask_from_depth'])
        self.assertTrue(cfg['dynamic_mask_from_residual'])
        self.assertTrue(cfg['publish_dynamic_voxels'])
        # GS-S4 T-M4 parity: the exact vectorized path is now the baseline.
        self.assertTrue(cfg['use_exact_vectorized_dedup'])


class Lifecycle(unittest.TestCase):
    class FakeProc:
        def __init__(self, polls, stop_rc=0):
            self._polls = list(polls)
            self.returncode = None
            self.terminated = False
            self.killed = False
            self._stop_rc = stop_rc

        def poll(self):
            if self._polls:
                rc = self._polls.pop(0)
                if rc is not None:
                    self.returncode = rc
            return self.returncode

        def terminate(self):
            self.terminated = True
            if self.returncode is None:
                self.returncode = self._stop_rc

        def kill(self):
            self.killed = True
            self.returncode = -9

        def wait(self, timeout=None):
            if self.returncode is None:
                self.returncode = self._stop_rc
            return self.returncode

    def _package(self, tmp, publisher_polls, train_polls, write_handshake=True):
        package = Path(tmp)
        runs = package / 'runs' / 'off_s0'
        for name in ('model', 'ready', 'r4'):
            (runs / name).mkdir(parents=True)
        commands = dict(schema='x', dataset='/tmp/d',
                        publisher={'off_s0': ['pub']}, train={'off_s0': ['train']},
                        paths={'off_s0': {k: str(v) for k, v in {
                            'run_dir': runs, 'model_dir': runs / 'model',
                            'out_dir': runs, 'ready_dir': runs / 'ready',
                            'r4_dir': runs / 'r4', 'r3_manifest': runs / 'r3_manifest.json',
                            'bag_provenance': runs / 'bag_provenance.jsonl',
                            'release_plan': runs / 'release_plan.json',
                            'config': runs / 'slam_cfg.json'}.items()}})
        (package / 'commands.json').write_text(json.dumps(commands))
        if write_handshake:
            self._write_handshake(package)
        self._procs = {'pub': self.FakeProc(publisher_polls),
                       'train': self.FakeProc(train_polls)}
        self._launch_order = [self._procs['pub'], self._procs['train']]
        return package

    def _write_handshake(self, package, run_id='off_s0', **overrides):
        report = dict(phase='complete', failure=None, released=True,
                      published_total=runner.load_bag_facts()['record_count'])
        report.update(overrides)
        path = Path(package) / 'runs' / run_id / 'handshake_report.json'
        path.write_text(json.dumps(report))
        return path

    def _launch(self, command, cwd):
        return self._launch_order.pop(0)

    def test_refuses_dirty_run_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [None], [0])
            (Path(tmp) / 'runs/off_s0/ready/ready.json').write_text('{}')
            with self.assertRaises(SystemExit):
                runner.run(package, execute=True, _launch=self._launch,
                           _sleep=lambda _s: None, _max_polls=10)

    def test_normal_completion_is_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [None, 0], [None, None, 0])
            result = runner.run(package, execute=True, _launch=self._launch,
                                _sleep=lambda _s: None, _max_polls=10)
            self.assertTrue(result['ok'])
            self.assertEqual(result['arms']['off_s0']['status'], 'ok')

    def test_rc0_with_failed_handshake_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [None, 0], [None, None, 0], write_handshake=False)
            self._write_handshake(package, phase='failed',
                                  failure='ready timeout after 30.0s',
                                  released=False, published_total=8)
            result = runner.run(package, execute=True, _launch=self._launch,
                                _sleep=lambda _s: None, _max_polls=10)
            self.assertFalse(result['ok'])
            arm = result['arms']['off_s0']
            self.assertEqual(arm['status'], 'handshake_invalid')
            self.assertEqual(arm['publisher_rc'], 0)
            self.assertFalse(arm['handshake']['checks']['phase_complete'])
            self.assertFalse(arm['handshake']['checks']['released'])
            self.assertFalse(arm['handshake']['checks']['published_total_matches'])

    def test_missing_handshake_report_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [None, 0], [None, None, 0], write_handshake=False)
            result = runner.run(package, execute=True, _launch=self._launch,
                                _sleep=lambda _s: None, _max_polls=10)
            self.assertFalse(result['ok'])
            self.assertEqual(result['arms']['off_s0']['status'], 'handshake_invalid')
            self.assertEqual(result['arms']['off_s0']['handshake']['reason'],
                             'missing handshake_report.json')

    def test_published_total_mismatch_is_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [None, 0], [None, None, 0], write_handshake=False)
            self._write_handshake(package, published_total=8)
            result = runner.run(package, execute=True, _launch=self._launch,
                                _sleep=lambda _s: None, _max_polls=10)
            self.assertFalse(result['ok'])
            arm = result['arms']['off_s0']
            self.assertEqual(arm['status'], 'handshake_invalid')
            self.assertTrue(arm['handshake']['checks']['phase_complete'])
            self.assertFalse(arm['handshake']['checks']['published_total_matches'])

    def test_arm_run_preserves_previous_arm_aggregate(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [None, 0], [None, None, 0])
            (package / 'run_result.json').write_text(json.dumps(
                dict(schema='x', arms={'on_s0': {'status': 'ok', 'run_id': 'on_s0'}}, ok=True)))
            result = runner.run(package, execute=True, arm='off_s0',
                                _launch=self._launch, _sleep=lambda _s: None, _max_polls=10)
            self.assertIn('on_s0', result['arms'])
            self.assertIn('off_s0', result['arms'])
            self.assertTrue(result['ok'])
            self.assertTrue((package / 'run_result_off_s0.json').exists())
            root = json.loads((package / 'run_result.json').read_text())
            self.assertEqual(set(root['arms']), {'off_s0', 'on_s0'})

    def test_publisher_early_exit_fails_and_stops_train(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [2], [None, None, None])
            result = runner.run(package, execute=True, _launch=self._launch,
                                _sleep=lambda _s: None, _max_polls=10)
            self.assertFalse(result['ok'])
            self.assertEqual(result['arms']['off_s0']['status'], 'publisher_failed')
            self.assertTrue(self._procs['train'].terminated)

    def test_train_failure_fails_and_stops_publisher(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [None, None, None], [None, 1])
            result = runner.run(package, execute=True, _launch=self._launch,
                                _sleep=lambda _s: None, _max_polls=10)
            self.assertFalse(result['ok'])
            self.assertEqual(result['arms']['off_s0']['status'], 'train_failed')
            self.assertTrue(self._procs['pub'].terminated)

    def test_new_attempt_preserves_dirty_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = self._package(tmp, [None, 0], [None, None, 0])
            dirty = Path(tmp) / 'runs/off_s0/ready/ready.json'
            dirty.write_text('keep-me')
            result = runner.run(package, execute=True, new_attempt=True,
                                _launch=self._launch, _sleep=lambda _s: None,
                                _max_polls=10)
            # The fake publisher writes no handshake report for the fresh
            # attempt, so the arm is not "ok"; the point here is that the
            # dirty directory is preserved and a new attempt was created.
            self.assertEqual(dirty.read_text(), 'keep-me')
            self.assertTrue(list((Path(tmp) / 'attempts').iterdir()))
            self.assertEqual(result['arms']['off_s0']['status'], 'handshake_invalid')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default='')
    args, _ = parser.parse_known_args()
    package = Path(args.out) if args.out else runner.PACKAGE
    if args.out:
        runner.PACKAGE = package
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, 'test_results.json'), 'w') as stream:
            json.dump(dict(testsRun=result.testsRun, failures=len(result.failures),
                           errors=len(result.errors), skipped=len(result.skipped)), stream, indent=2)
        # config-parity is read from the prepared package, not from --out.
        parity = config_parity(ROOT / 'output/s6/tmr_preflight/m1_budget_runner')
        with open(os.path.join(args.out, 'config_parity.json'), 'w') as stream:
            json.dump(parity, stream, indent=2, sort_keys=True)
            stream.write('\n')
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
