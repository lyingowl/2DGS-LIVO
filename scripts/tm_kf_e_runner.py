#!/usr/bin/env python3
"""KF-E prepare/dry-run for ctl/cand x seed0/1 with AUX-UNK as the only arm flag.

``prepare`` freezes four serial arms on the existing bag, prefix, identity split
and 139.869257 s optimization deadline.  Every arm carries:
  * the same reviewed RUN-END / DEPTH-D / loss / reset / window configuration;
  * N5 provider priority N=0 (this is not an N5 comparison);
  * the same normalized fixed-40 reference camera manifest for in-process
    post-deadline evaluation.

The only ctl/cand difference is ``--aux_depth_unknown_policy``:
  * ctl  = ``skip`` (default, unchanged);
  * cand = ``drop_depth_continue_rgb`` (unknown provenance drops depth only).

``dry-run`` proves argv parity, the single declared difference, the unchanged
clock contract, and that all 40 fixed identities are present.  It never starts
ROS or CUDA.  ``run`` exists only as an explicit ``--execute`` passthrough; it
is not used by this preparation task.
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_budget_v2_runner as v2  # noqa: E402
import tm_n5_runner as n5  # noqa: E402
from utils import terminal_eval as te  # noqa: E402

PACKAGE = ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare'
IDENTITY = ROOT / 'output/s6/tmr_preflight/m2v/identity/identity_split.json'
FROZEN40 = ROOT / 'output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json'
PAIR_BAG_INDEX = ROOT / 'output/s6/tmr_preflight/pair_live_prepare/bag_index.json'
ARM_RUN_IDS = ('ctl_s0', 'cand_s0', 'ctl_s1', 'cand_s1')
SEED_BY_ARM = {'ctl_s0': 0, 'cand_s0': 0, 'ctl_s1': 1, 'cand_s1': 1}
POLICY_BY_ARM = {'ctl_s0': 'skip', 'cand_s0': 'drop_depth_continue_rgb',
                 'ctl_s1': 'skip', 'cand_s1': 'drop_depth_continue_rgb'}
TARGETS_SEC = (140.0,)
DEADLINE_OFFSET_SEC = 139.869257
SCHEMA_PREPARE = 'tmr-kf-e-runner-prepare-v1'
SCHEMA_DRYRUN = 'tmr-kf-e-runner-dryrun-v1'
PUBLISHER_GRACE_SEC = 10.0
EXPECTED_IDENTITY_SHA256 = te.EXPECTED_IDENTITY_SHA256


def _read_json(path):
    with open(path) as stream:
        return json.load(stream)


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _arm_paths(run_id, runs_root):
    run_dir = Path(runs_root) / run_id
    return dict(run_dir=run_dir, model_dir=run_dir / 'model', out_dir=run_dir,
                ready_dir=run_dir / 'ready', r4_dir=run_dir / 'r4',
                r3_manifest=run_dir / 'r3_manifest.json',
                bag_provenance=run_dir / 'bag_provenance.jsonl',
                release_plan=run_dir / 'release_plan.json',
                config=run_dir / 'slam_cfg.json', log=run_dir / 'runner.log',
                terminal_eval_dir=run_dir / 'terminal_fixed40')


def build_r3_manifest(facts, run_id, identity, deadline_offset_sec=None):
    manifest = n5.build_r3_manifest(facts, run_id, identity,
                                    deadline_offset_sec=deadline_offset_sec)
    manifest['terminal_post_eval'] = dict(
        source='in-process terminal_fixed40/measurements.csv',
        identities='fixed 40 from the real ROS reference run; independent of training Provider',
        primary_metric='R0 whole-image PSNR (mask_id=full)',
        pairing='per-seed paired cand-ctl on the frozen 40 identities',
        denominator='fixed 40; missing/over-watermark frames invalidate the endpoint',
        timing='post-deadline evaluation elapsed is reported separately',
    )
    manifest['fixed40_manifest'] = FROZEN40.name
    manifest['reference_camera_package'] = 'required; no frame deletion'
    return manifest


def _arm_cfg(paths, run_id, cfg, dataset):
    arm = dict(cfg)
    arm.update(
        seed=SEED_BY_ARM[run_id],
        provider_new_frame_priority_n=0,
        aux_depth_unknown_policy=POLICY_BY_ARM[run_id],
        model_path=str(paths['model_dir']), source_path=str(dataset),
        tmr_r4_dir=str(paths['r4_dir']),
        tmr_handshake_dir=str(paths['ready_dir']),
        tmr_handshake_run_id=run_id,
        bag_provenance_file=str(paths['bag_provenance']),
        tmr_release_plan=str(paths['release_plan']),
        tmr_identity_split=str(IDENTITY),
        tmr_time_alignment_mode='recv',
        tmr_r3_manifest=str(paths['r3_manifest']),
        tmr_terminal_eval_manifest=str(cfg['tmr_terminal_eval_manifest']),
        tmr_terminal_eval_alternatives=str(cfg.get('tmr_terminal_eval_alternatives', '') or ''),
        tmr_terminal_eval_dir=str(paths['terminal_eval_dir']),
        pair_live_record_path=str(paths['run_dir'] / 'pair_live.jsonl'),
        pair_live_bag_index=str(PAIR_BAG_INDEX),
        pair_live_run_id=run_id,
        pair_live_cache_per_channel=4096,
        frame_lifecycle_run_id=run_id, frame_identity_probe_run_id=run_id)
    return arm


def write_armed_runs(run_ids, cfg, facts, dataset, runs_root, identity):
    written = {}
    for run_id in run_ids:
        paths = _arm_paths(run_id, runs_root)
        for key in ('model_dir', 'out_dir', 'ready_dir', 'r4_dir'):
            paths[key].mkdir(parents=True, exist_ok=True)
        plan = base.build_release_plan(facts, run_id, TARGETS_SEC)
        paths['release_plan'].write_text(json.dumps(plan, indent=2, sort_keys=True) + '\n')
        paths['r3_manifest'].write_text(json.dumps(
            build_r3_manifest(facts, run_id, identity,
                              deadline_offset_sec=plan.get('deadline_offset_sec')),
            indent=2, sort_keys=True) + '\n')
        arm_cfg = _arm_cfg(paths, run_id, cfg, dataset)
        paths['config'].write_text(json.dumps(arm_cfg, indent=2, sort_keys=True) + '\n')
        written[run_id] = {k: str(v) for k, v in paths.items() if k != 'log'}
    return written


def _train_command(dataset, paths, cfg, run_id):
    cmd = n5._train_command(dataset, paths, cfg, run_id)
    cmd += ['--aux_depth_unknown_policy', str(cfg['aux_depth_unknown_policy']),
            '--tmr_terminal_eval_manifest', str(cfg['tmr_terminal_eval_manifest']),
            '--tmr_terminal_eval_alternatives',
            str(cfg.get('tmr_terminal_eval_alternatives', '') or ''),
            '--tmr_terminal_eval_dir', str(cfg['tmr_terminal_eval_dir']),
            '--pair_live_record_path', str(cfg['pair_live_record_path']),
            '--pair_live_bag_index', str(cfg['pair_live_bag_index']),
            '--pair_live_run_id', str(cfg['pair_live_run_id']),
            '--pair_live_cache_per_channel', str(cfg['pair_live_cache_per_channel'])]
    return cmd


def build_commands(written, facts, dataset):
    commands = dict(schema='tmr-kf-e-runner-commands-v1', dataset=str(dataset),
                    publisher={}, train={}, paths={})
    for run_id, paths in written.items():
        cfg = _read_json(Path(paths['config']))
        commands['publisher'][run_id] = [
            base.PUBLISHER_PYTHON, str(ROOT / 'scripts/pf1_handshake.py'),
            '--bag', facts['bag'],
            '--manifest', facts.get('manifest_path') or str(base.MANIFEST),
            '--bag-sha256', facts['bag_sha256'], '--run-id', run_id,
            '--out-dir', paths['out_dir'], '--ready-dir', paths['ready_dir'],
            '--provenance-file', paths['bag_provenance'],
            '--rate', str(base.RATE), '--target-progress', str(TARGETS_SEC[-1]),
            '--hard-limit', str(base.HARD_LIMIT_SEC)]
        commands['train'][run_id] = _train_command(
            dataset, {k: Path(v) for k, v in paths.items()}, cfg, run_id)
        commands['paths'][run_id] = dict(paths)
    return commands


def prepare(package=PACKAGE, terminal_eval_manifest=None, dataset=ROOT,
            run_ids=ARM_RUN_IDS, pose_alternatives=None):
    package = Path(package).resolve()
    if not terminal_eval_manifest:
        raise SystemExit('prepare requires --terminal-eval-manifest '
                         '(the real reference camera package; no path is invented)')
    manifest_path = Path(terminal_eval_manifest).resolve()
    manifest = te.load_manifest(manifest_path, frozen_manifest=FROZEN40,
                                verify_images=True)
    frozen = _read_json(FROZEN40)
    if frozen.get('identity_list_sha256') != EXPECTED_IDENTITY_SHA256:
        raise SystemExit('frozen 40 identity hash drift')
    facts = base.load_bag_facts()
    identity = n5.load_identity(facts)
    package.mkdir(parents=True, exist_ok=True)
    cfg = n5.arm_configs()
    alt_path = (Path(pose_alternatives).resolve() if pose_alternatives else None)
    if alt_path is not None:
        te.load_alternatives(alt_path, manifest, frozen_manifest=FROZEN40)
    cfg.update(aux_depth_unknown_policy='skip',
               tmr_terminal_eval_manifest=str(manifest_path),
               tmr_terminal_eval_alternatives=(str(alt_path) if alt_path else ''))
    written = write_armed_runs(run_ids, cfg, facts, dataset,
                               package / 'runs', identity)
    for run_id in run_ids:
        written[run_id]['terminal_eval_manifest'] = str(manifest_path)
        if alt_path is not None:
            written[run_id]['pose_alternatives'] = str(alt_path)
        # Persist the resolved reference path in each arm config too.
        cfg_path = package / 'runs' / run_id / 'slam_cfg.json'
        arm_cfg = _read_json(cfg_path)
        arm_cfg['tmr_terminal_eval_manifest'] = str(manifest_path)
        cfg_path.write_text(json.dumps(arm_cfg, indent=2, sort_keys=True) + '\n')
    commands = build_commands(written, facts, dataset)
    report = dict(
        schema=SCHEMA_PREPARE, run_ids=list(run_ids), facts=facts,
        commands=commands, identity_manifest=str(IDENTITY),
        identity_split_sha256=_sha256_file(IDENTITY),
        seed_by_arm=SEED_BY_ARM, policy_by_arm=POLICY_BY_ARM,
        targets_sec=list(TARGETS_SEC), deadline_offset_sec=DEADLINE_OFFSET_SEC,
        fixed40=dict(manifest=str(FROZEN40), manifest_sha256=_sha256_file(FROZEN40),
                     identity_list_sha256=frozen['identity_list_sha256'],
                     frozen_count=frozen['frozen_count'],
                     reference_manifest=str(manifest_path),
                     reference_manifest_sha256=_sha256_file(manifest_path),
                     reference_bundle_sha256=manifest.get('reference_package_bundle_sha256'),
                     pose_alternatives=(None if alt_path is None else str(alt_path)),
                     pose_alternatives_sha256=(None if alt_path is None else _sha256_file(alt_path)),
                     n_cameras=len(manifest['cameras']),
                     max_rgb_progress_sec=manifest['_max_rgb_progress_sec'],
                     max_odom_progress_sec=manifest['_max_odom_progress_sec']),
        code_sha256=dict(
            train_slam_py=_sha256_file(ROOT / 'train_slam.py'),
            terminal_eval_py=_sha256_file(ROOT / 'utils/terminal_eval.py'),
            terminal_manifest_builder=_sha256_file(ROOT / 'scripts/tm_kf_e_terminal_manifest.py'),
            runner=_sha256_file(Path(__file__)),
            aux_cpu_test=_sha256_file(ROOT / 'scripts/test_aux_unknown_policy.py'),
            terminal_cpu_test=_sha256_file(ROOT / 'scripts/test_tm_kf_e_execution.py')),
        r3_protocol=dict(terminal_snapshot=True, in_window_first_exit=False,
                         fixed40_eval='in-process same terminal snapshot',
                         no_persisted_map_dependency=True),
        comparison=dict(
            primary='per-seed paired whole-image PSNR on the frozen 40 (cand-ctl)',
            min_median_gain_db=0.2,
            seeds_required=tuple(sorted({SEED_BY_ARM[r] for r in run_ids})),
            service='accept_train and effective completion >= 95% of ctl',
            denominator='fixed 40; no frame deletion; missing/over-watermark => invalid'),
        input_window=base.published_window(facts, TARGETS_SEC[-1]),
        run_control=dict(publisher_grace_sec=PUBLISHER_GRACE_SEC,
                         first_failure_stops=True, no_retry=True,
                         optimization_sec_per_arm=DEADLINE_OFFSET_SEC,
                         total_optimization_sec=DEADLINE_OFFSET_SEC * len(run_ids)),
    )
    (package / 'prepare.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    (package / 'bag_facts.json').write_text(json.dumps(facts, indent=2, sort_keys=True) + '\n')
    (package / 'commands.json').write_text(json.dumps(commands, indent=2, sort_keys=True) + '\n')
    return report


def dry_run(package=PACKAGE):
    package = Path(package).resolve()
    facts = _read_json(package / 'bag_facts.json')
    commands = _read_json(package / 'commands.json')
    identity = n5.load_identity(facts)
    frozen = _read_json(FROZEN40)
    if frozen.get('identity_list_sha256') != EXPECTED_IDENTITY_SHA256:
        raise AssertionError('frozen 40 identity hash drift')
    ref_path = Path(commands['paths'][ARM_RUN_IDS[0]]['terminal_eval_manifest'])
    if not ref_path.is_file():
        raise AssertionError('reference camera manifest missing: %s' % ref_path)
    manifest = te.load_manifest(ref_path, frozen_manifest=FROZEN40,
                                verify_images=True)
    alt_path = Path(commands['paths'][ARM_RUN_IDS[0]].get('pose_alternatives') or '')
    alt_payload = (te.load_alternatives(alt_path, manifest, frozen_manifest=FROZEN40)
                   if str(alt_path) else None)
    checks = []
    effective_by_arm = {}
    for run_id in ARM_RUN_IDS:
        paths = _arm_paths(run_id, package / 'runs')
        cfg = _read_json(paths['config'])
        plan = _read_json(paths['release_plan'])
        offset = (float(plan['target_progress_sec'])
                  - float(plan['first_remaining_progress_sec'])) / float(plan['rate'])
        if not math.isclose(offset, DEADLINE_OFFSET_SEC, rel_tol=0., abs_tol=1e-9):
            raise AssertionError('%s deadline offset %.9f != %.9f'
                                 % (run_id, offset, DEADLINE_OFFSET_SEC))
        if float(plan['rate']) != 1.0 or float(plan['hard_limit_sec']) != 150.0:
            raise AssertionError('%s clock contract changed (rate/hard limit)' % run_id)
        effective = v2._train_effective_args(commands['train'][run_id][2:])
        effective_by_arm[run_id] = effective
        if effective.get('aux_depth_unknown_policy') != POLICY_BY_ARM[run_id]:
            raise AssertionError('%s policy argv mismatch' % run_id)
        if effective.get('provider_new_frame_priority_n') != 0:
            raise AssertionError('%s N5 priority must stay 0' % run_id)
        if effective.get('seed') != SEED_BY_ARM[run_id]:
            raise AssertionError('%s seed mismatch' % run_id)
        if effective.get('tmr_time_alignment_mode') != 'recv':
            raise AssertionError('%s time alignment contract changed' % run_id)
        if float(effective.get('lidar_depth_max_dt', -1)) != 0.1:
            raise AssertionError('%s LiDAR dt gate changed' % run_id)
        if not effective.get('tmr_terminal_eval_manifest'):
            raise AssertionError('%s missing fixed-40 manifest' % run_id)
        if Path(effective['tmr_terminal_eval_manifest']).resolve() != ref_path.resolve():
            raise AssertionError('%s reference manifest differs across arms' % run_id)
        if effective.get('tmr_terminal_eval_dir') != str(paths['terminal_eval_dir']):
            raise AssertionError('%s terminal eval dir mismatch' % run_id)
        if effective.get('tmr_terminal_eval_alternatives') != str(
                cfg.get('tmr_terminal_eval_alternatives', '') or ''):
            raise AssertionError('%s pose-alternative argv mismatch' % run_id)
        if effective.get('tmr_identity_split') != str(IDENTITY):
            raise AssertionError('%s identity split mismatch' % run_id)
        if Path(effective.get('pair_live_bag_index', '')).resolve() != PAIR_BAG_INDEX.resolve():
            raise AssertionError('%s pair-live bag index mismatch' % run_id)
        if effective.get('pair_live_run_id') != run_id:
            raise AssertionError('%s pair-live run id mismatch' % run_id)
        if int(effective.get('pair_live_cache_per_channel', -1)) != 4096:
            raise AssertionError('%s pair-live cache changed' % run_id)
        if effective.get('pair_live_record_path') != str(paths['run_dir'] / 'pair_live.jsonl'):
            raise AssertionError('%s pair-live record path mismatch' % run_id)
        if effective.get('final_reeval') is not False:
            raise AssertionError('%s legacy final_reeval must stay off' % run_id)
        if effective.get('prequential_eval') is not False:
            raise AssertionError('%s prequential eval must stay off' % run_id)
        mismatch = {key: {'arm': cfg[key], 'effective': effective[key]}
                    for key in cfg if key in effective
                    and key not in n5.IGNORED_PARITY_KEYS
                    and effective[key] != cfg[key]}
        if mismatch:
            raise AssertionError('%s config parity mismatch: %s' % (run_id, mismatch))
        r3 = _read_json(paths['r3_manifest'])
        if r3.get('terminal_snapshot') is not True:
            raise AssertionError('%s terminal snapshot not enabled' % run_id)
        if [float(x) for x in r3['targets_sec']] != [140.0]:
            raise AssertionError('%s R3 targets must be terminal-only 140' % run_id)
        if r3.get('identity_split_sha256') != _sha256_file(IDENTITY):
            raise AssertionError('%s R3 identity hash mismatch' % run_id)
        checks.append(dict(run_id=run_id, seed=effective['seed'],
                           policy=effective['aux_depth_unknown_policy'],
                           provider_new_frame_priority_n=0,
                           deadline_offset_sec=offset,
                           time_alignment_mode=effective['tmr_time_alignment_mode'],
                           lidar_depth_max_dt=effective.get('lidar_depth_max_dt'),
                           terminal_eval_manifest=str(ref_path),
                           terminal_eval_dir=str(paths['terminal_eval_dir'])))

    # Shared baseline across all four arms.
    for flag in ('window_size', 'opacity_reset_value', 'size_prune_from_iter',
                 'use_lidar_depth_loss', 'lidar_depth_max_dt', 'dynamic_mask_from_depth',
                 'dynamic_mask_from_residual', 'dynamic_mask_fuse',
                 'publish_dynamic_voxels', 'dynamic_voxel_frame_id',
                 'tmr_terminal_eval_manifest', 'tmr_terminal_eval_alternatives',
                 'pair_live_bag_index',
                 'pair_live_cache_per_channel'):
        values = {run_id: effective_by_arm[run_id].get(flag) for run_id in ARM_RUN_IDS}
        if len({json.dumps(value, sort_keys=True) for value in values.values()}) != 1:
            raise AssertionError('shared flag %r drifted: %s' % (flag, values))

    # Same-seed arms differ only in declared path fields + the AUX policy.
    declared = {'model_path', 'tmr_r4_dir', 'tmr_handshake_dir', 'tmr_handshake_run_id',
                'bag_provenance_file', 'tmr_release_plan', 'tmr_r3_manifest',
                'tmr_terminal_eval_dir', 'pair_live_record_path', 'pair_live_run_id',
                'frame_lifecycle_run_id', 'frame_identity_probe_run_id',
                'aux_depth_unknown_policy'}
    for seed in (0, 1):
        ctl, cand = 'ctl_s%d' % seed, 'cand_s%d' % seed
        differing = {key for key in set(effective_by_arm[ctl]) | set(effective_by_arm[cand])
                     if effective_by_arm[ctl].get(key) != effective_by_arm[cand].get(key)}
        if not differing <= declared:
            raise AssertionError('seed%d arms differ beyond declared fields: %s'
                                 % (seed, differing - declared))
        if 'aux_depth_unknown_policy' not in differing:
            raise AssertionError('seed%d arms do not differ in AUX-UNK policy' % seed)

    result = dict(
        schema=SCHEMA_DRYRUN, ok=True, checks=checks,
        fixed40=dict(identity_list_sha256=EXPECTED_IDENTITY_SHA256,
                     frozen_manifest=str(FROZEN40),
                     reference_manifest=str(ref_path),
                     n_cameras=len(manifest['cameras']),
                     max_rgb_progress_sec=manifest['_max_rgb_progress_sec'],
                     max_odom_progress_sec=manifest['_max_odom_progress_sec'],
                     pose_alternatives=(None if alt_payload is None else dict(
                         path=str(alt_path), sha256=_sha256_file(alt_path),
                         n=len(alt_payload['alternatives']),
                         records=[row['odom_record_index']
                                  for row in alt_payload['alternatives']]))),
        targets_sec=[140.0], deadline_offset_sec=DEADLINE_OFFSET_SEC,
        clock_contract=dict(rate=1.0, hard_limit_sec=150.0,
                            time_alignment_mode='recv',
                            lidar_depth_max_dt=0.1,
                            semantics='unchanged source/wall/monotonic contract; CPU '
                                      'reference Provider stale decisions do not relax it'),
        declared_arm_differences=sorted(declared),
        comparison=dict(min_median_gain_db=0.2, seeds=(0, 1),
                        denominator='fixed 40', no_frame_deletion=True),
        service=dict(accept_train='>=95% of ctl', completion_rate='>=95% of ctl'),
        run_control=dict(publisher_grace_sec=PUBLISHER_GRACE_SEC,
                         first_failure_stops=True, no_retry=True),
    )
    (package / 'dry_run.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


class _TaskMaster:
    def __init__(self, process, uri, log_path):
        self.process = process
        self.uri = uri
        self.log_path = str(log_path)

    def stop(self):
        if self.process is None or self.process.poll() is not None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()


def _free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def _pin_master_param(master_uri, master=None):
    """Pin /use_sim_time=false on the task master, never an ambient one.

    ``rosgraph.Master`` is constructed with the explicit task URI and the same
    object performs set/get.  The ambient ``ROS_MASTER_URI`` is irrelevant.
    """
    if master is None:
        import rosgraph
        master = rosgraph.Master('/kf_e_master_probe', master_uri)
    master.setParam('/use_sim_time', False)
    pinned = master.getParam('/use_sim_time')
    if not (pinned is False or pinned == 0):
        raise RuntimeError('/use_sim_time was not pinned false: %r' % (pinned,))
    return master


def _start_task_master(attempt_root):
    """Start an isolated master and pin /use_sim_time=false before any node."""
    roscore = shutil.which('roscore') or '/opt/ros/noetic/bin/roscore'
    if not Path(roscore).exists():
        raise RuntimeError('roscore not found; cannot establish task-local master')
    attempt_root = Path(attempt_root)
    attempt_root.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    uri = 'http://127.0.0.1:%d' % port
    env = os.environ.copy()
    env['ROS_MASTER_URI'] = uri
    env['ROS_HOME'] = str(attempt_root / 'ros_home')
    env['ROS_LOG_DIR'] = str(attempt_root / 'ros_log')
    env.pop('ROS_HOSTNAME', None)  # N5 incident: localhost breaks netifaces on this host
    log_path = attempt_root / 'roscore.log'
    log = open(log_path, 'w')
    process = subprocess.Popen([roscore, '-p', str(port)], cwd=str(ROOT),
                               env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        # Set the ambient URI only for child inheritance; the pin itself uses
        # the explicit task URI below.
        os.environ['ROS_MASTER_URI'] = uri
        import rosgraph
        master = rosgraph.Master('/kf_e_master_probe', uri)
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            try:
                master.getPid()
                break
            except Exception:
                if process.poll() is not None:
                    raise RuntimeError('roscore exited during startup')
                time.sleep(0.1)
        else:
            raise RuntimeError('roscore did not become ready within 30 s')
        _pin_master_param(uri, master)
        os.environ.update({'ROS_MASTER_URI': uri,
                           'ROS_HOME': env['ROS_HOME'],
                           'ROS_LOG_DIR': env['ROS_LOG_DIR']})
        os.environ.pop('ROS_HOSTNAME', None)
        return _TaskMaster(process, uri, log_path)
    except Exception:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
        raise


def _fixed40_side(run_dir, terminal):
    """Validate the in-process fixed-40 result for one arm."""
    manifest_path = Path(run_dir) / 'terminal_fixed40' / 'manifest.json'
    checks, reasons = {}, []
    manifest = None
    if not manifest_path.is_file():
        reasons.append('missing_terminal_fixed40_manifest')
    else:
        try:
            manifest = _read_json(manifest_path)
        except (OSError, ValueError) as exc:
            reasons.append('unreadable_terminal_fixed40:%s' % exc)
    if manifest is not None:
        checks.update(
            status_valid=(manifest.get('status') == 'valid'),
            n_40=(int(manifest.get('n', -1)) == 40
                  and int(manifest.get('expected', -1)) == 40),
            identity_ok=(manifest.get('identity_list_sha256')
                         == EXPECTED_IDENTITY_SHA256),
            digest_present=bool(manifest.get('snapshot_digest')),
            epoch_present=(manifest.get('map_epoch') is not None),
            denominator_fixed=str(manifest.get('denominator', '')).startswith('fixed 40'),
        )
        if terminal is not None:
            checks['terminal_digest_match'] = (
                manifest.get('terminal_digest') is not None
                and manifest.get('terminal_digest') == manifest.get('snapshot_digest'))
            checks['terminal_epoch_match'] = (
                manifest.get('terminal_epoch') is not None
                and str(manifest.get('terminal_epoch')) == str(manifest.get('map_epoch')))
            checks['arm_watermark_ok'] = (
                manifest.get('arm_consumed_progress_max') is not None
                and float(manifest['max_rgb_progress_sec'])
                <= float(manifest['arm_consumed_progress_max']) + 1e-6
                and float(manifest['max_odom_progress_sec'])
                <= float(manifest['arm_consumed_progress_max']) + 1e-6)
    else:
        for name in ('status_valid', 'n_40', 'identity_ok', 'digest_present',
                     'epoch_present', 'denominator_fixed', 'terminal_digest_match',
                     'terminal_epoch_match', 'arm_watermark_ok'):
            checks[name] = False
    for name, value in checks.items():
        if not value:
            reasons.append(name)
    return dict(ok=all(checks.values()), checks=checks, reasons=reasons,
                manifest_path=str(manifest_path), manifest=manifest)


def _write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def run(package=PACKAGE, execute=False, arm=None, _launch=None, _sleep=None,
        _max_polls=None, _master_factory=None, expected_published_total=None):
    """Serial four-arm execution with one fresh attempt and fail-closed stops.

    ``expected_published_total`` overrides the legacy full-bag handshake
    expectation with the target-window count computed by the caller; the
    default keeps the original ``facts['record_count']`` behavior.
    """
    if not execute:
        raise SystemExit('refusing to start a GPU run without --execute')
    package = Path(package).resolve()
    facts = base.load_bag_facts()
    identity = n5.load_identity(facts)
    base_commands = _read_json(package / 'commands.json')
    ref_path = Path(base_commands['paths'][ARM_RUN_IDS[0]]['terminal_eval_manifest'])
    manifest = te.load_manifest(ref_path, frozen_manifest=FROZEN40, verify_images=True)
    alt_path = base_commands['paths'][ARM_RUN_IDS[0]].get('pose_alternatives') or ''
    if alt_path:
        te.load_alternatives(Path(alt_path), manifest, frozen_manifest=FROZEN40)
    run_ids = [arm] if arm else list(ARM_RUN_IDS)
    if any(run_id not in ARM_RUN_IDS for run_id in run_ids):
        raise SystemExit('unknown arm %r' % arm)
    nonce = __import__('datetime').datetime.now(
        __import__('datetime').timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    attempt_root = package / 'attempts' / ('attempt_' + nonce)
    cfg = n5.arm_configs()
    cfg.update(aux_depth_unknown_policy='skip',
               tmr_terminal_eval_manifest=str(ref_path),
               tmr_terminal_eval_alternatives=base_commands['paths'][ARM_RUN_IDS[0]].get(
                   'pose_alternatives', ''))
    written = write_armed_runs(run_ids, cfg, facts,
                               base_commands.get('dataset') or str(ROOT),
                               attempt_root, identity)
    commands = build_commands(written, facts,
                              base_commands.get('dataset') or str(ROOT))
    commands['attempt_root'] = str(attempt_root)
    commands['nonce'] = nonce
    _write_json(attempt_root / 'commands.json', commands)
    master = (_master_factory(attempt_root) if _master_factory is not None
              else _start_task_master(attempt_root))
    _write_json(attempt_root / 'ros_master.json', dict(
        uri=master.uri, use_sim_time=False,
        pinned_before_node_init=True,
        semantics='task-local master; /use_sim_time explicitly false before train init'))
    launch = _launch or base._default_launch
    results, not_started = {}, []
    try:
        for position, run_id in enumerate(run_ids):
            publisher = launch(commands['publisher'][run_id], str(ROOT))
            train = launch(commands['train'][run_id], str(ROOT))
            outcome = n5._supervise_with_grace(
                publisher, train, sleep=_sleep or __import__('time').sleep,
                max_polls=_max_polls)
            outcome['run_id'] = run_id
            handshake = base.handshake_report_status(
                commands['paths'][run_id],
                (int(expected_published_total) if expected_published_total is not None
                 else int(facts['record_count'])))
            outcome['handshake'] = handshake
            outcome['publisher_grace_sec'] = PUBLISHER_GRACE_SEC
            if outcome['status'] == 'ok' and not handshake['ok']:
                outcome['status'] = 'handshake_invalid'
            if outcome['status'] == 'ok':
                arm_state = n5._arm_side(run_id, attempt_root)
                outcome['terminal'] = arm_state['terminal']
                fixed40 = _fixed40_side(Path(commands['paths'][run_id]['run_dir']),
                                        arm_state['terminal'])
                outcome['terminal_fixed40'] = fixed40
                if not arm_state['terminal']['ok']:
                    outcome['status'] = 'terminal_invalid'
                    outcome['terminal_reasons'] = arm_state['terminal']['reasons']
                elif not fixed40['ok']:
                    outcome['status'] = 'fixed40_invalid'
                    outcome['fixed40_reasons'] = fixed40['reasons']
            results[run_id] = outcome
            _write_json(attempt_root / ('run_result_%s.json' % run_id),
                        dict(schema='tmr-kf-e-runner-result-v1', execute=True,
                             arms={run_id: outcome}, attempt_root=str(attempt_root),
                             ok=outcome['status'] == 'ok'))
            if outcome['status'] != 'ok':
                not_started = list(run_ids[position + 1:])
                break
    finally:
        master.stop()
    result = dict(schema='tmr-kf-e-runner-result-v1', execute=True, arms=results,
                  ok=bool(results) and all(entry.get('status') == 'ok'
                                           for entry in results.values()),
                  not_started=not_started, attempt_root=str(attempt_root),
                  optimization_sec_per_arm=DEADLINE_OFFSET_SEC,
                  publisher_grace_sec=PUBLISHER_GRACE_SEC,
                  first_failure_stops=True, no_retry=True)
    _write_json(attempt_root / 'run_result.json', result)
    _write_json(package / 'run_result.json',
                dict(result, latest_attempt_root=str(attempt_root)))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'dry-run', 'run'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--terminal-eval-manifest', default='')
    parser.add_argument('--pose-alternatives', default='')
    parser.add_argument('--dataset', default=str(ROOT))
    parser.add_argument('--execute', action='store_true',
                        help='Required for run: starts the serial four-arm ROS/GPU execution.')
    parser.add_argument('--arm', default='', help='Optional single arm for diagnosis; four-arm default.')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        report = prepare(Path(args.package), args.terminal_eval_manifest,
                         args.dataset, pose_alternatives=args.pose_alternatives)
    elif args.mode == 'dry-run':
        report = dry_run(Path(args.package))
    else:
        report = run(Path(args.package), execute=args.execute,
                     arm=(args.arm or None))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
