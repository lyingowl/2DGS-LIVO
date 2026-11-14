#!/usr/bin/env python3
"""N5 Provider-priority runner: ctl/N5 x seed0/1 with a terminal-only endpoint.

``prepare`` freezes four arms on the same bag, prefix, frozen identity split and
common 139.869257s optimization deadline.  The only scheduling difference is
``--provider_new_frame_priority_n`` (0 for ctl, 5 for N5).  Both arms carry the
same R3 manifest with an empty frozen train/cal21/hist60/holdout list, so there
are no in-window first/exit snapshots: the R3 probe records one target-
independent terminal snapshot and, because the frozen lists are empty, the only
cameras it can render at that terminal are the actually accepted fixed-split
test views.  Existing R4 service/update/resource counters stay enabled.

``dry-run`` re-parses the generated ``train_slam.py`` argv and proves the
declared arm differences.  ``run`` is refused unless ``--execute`` is given;
nothing in this file starts a GPU/ROS process by itself.  ``analyze`` reads the
two terminal measurement files per seed and reports paired whole-image PSNR.
"""
import argparse
import csv
import hashlib
import json
import math
import sqlite3
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_budget_v2_runner as v2  # noqa: E402

PREFLIGHT = ROOT / 'output/s6/tmr_preflight'
PACKAGE = PREFLIGHT / 'n5_prepare'
IDENTITY = PREFLIGHT / 'm2v/identity/identity_split.json'
TARGETS_SEC = (140.0,)
DEADLINE_OFFSET_SEC = 139.869257
MIN_COMMON_TEST = 8
MIN_MEDIAN_GAIN_DB = 0.2
ARM_RUN_IDS = ('ctl_s0', 'n5_s0', 'ctl_s1', 'n5_s1')
SEED_BY_ARM = {'ctl_s0': 0, 'n5_s0': 0, 'ctl_s1': 1, 'n5_s1': 1}
N_BY_ARM = {'ctl_s0': 0, 'n5_s0': 5, 'ctl_s1': 0, 'n5_s1': 5}
SCHEMA_PREPARE = 'tmr-n5-runner-prepare-v1'
SCHEMA_DRYRUN = 'tmr-n5-runner-dryrun-v1'
SCHEMA_RESULT = 'tmr-n5-runner-result-v1'
SCHEMA_ANALYSIS = 'tmr-n5-paired-analysis-v2'
PUBLISHER_GRACE_SEC = 10.0
SERVICE_WARMUP_NS = 5 * 10**9
SERVICE_MARGIN = 0.95

# Sharing the v2 ignored set keeps the parity rule identical; the N5 arm flag is
# checked separately because it is the declared independent variable.
IGNORED_PARITY_KEYS = set(v2.IGNORED_PARITY_KEYS) | {'seed'}
SHARED_FLAGS = (
    'window_size', 'opacity_reset_value', 'size_prune_from_iter',
    'new_frame_priority_n', 'history_replay_every',
    'prequential_eval', 'final_reeval', 'eval_full_window',
    'use_lidar_depth_loss', 'depth_ratio', 'lambda_normal', 'lambda_dist',
    'lambda_dssim', 'lidar_depth_max_dt', 'dynamic_mask_from_depth',
    'dynamic_mask_from_residual', 'dynamic_mask_fuse', 'publish_dynamic_voxels',
    'use_masked_adam', 'lockfree_dedup', 'window_evict_by_updates',
    'frame_lifecycle_csv',
)


def _read_json(path):
    with open(path) as stream:
        return json.load(stream)


def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_identity(facts):
    """Frozen v2 identity split reused unchanged; fail closed on drift."""
    identity = _read_json(IDENTITY)
    if identity.get('schema') != 'tmr-v2-identity-split-v1':
        raise ValueError('unsupported identity manifest schema')
    if identity.get('bag_sha256') != facts.get('bag_sha256'):
        raise ValueError('identity bag_sha256 does not match bag_facts')
    if not math.isclose(float(identity['publication_origin_sec']),
                        float(facts['origin_sec']), rel_tol=0., abs_tol=1e-9):
        raise ValueError('identity publication origin does not match bag_facts')
    if not IDENTITY.is_file():
        raise ValueError('identity manifest file does not exist')
    return identity


def arm_configs():
    """Frozen T-M4 base plus declared shared overrides (both arms identical)."""
    cfg = base.arm_configs()
    cfg.update(
        # New protocol: the terminal snapshot is the only quality endpoint.
        final_reeval=False,
        eval_frames_csv=False,
        eval_full_window=False,
        eval_skip_lpips=True,
        prequential_eval=False,
        prequential_run_id='',
        eval_wall_sec=None,
        test_iterations=[999999999],
        # Legacy stack-only candidate stays off; N5 is the independent variable.
        new_frame_priority_n=0,
        history_replay_every=0,
        # Shared geometry/depth/publishing baseline (explicit, so a stored base
        # config cannot silently differ between arms).
        use_lidar_depth_loss=True,
        depth_ratio=0.0,
        dynamic_mask_from_depth=True,
        dynamic_mask_from_residual=True,
        publish_dynamic_voxels=True,
        dynamic_voxel_frame_id='camera_init',
    )
    return cfg


def _arm_paths(run_id, runs_root):
    run_dir = Path(runs_root) / run_id
    return dict(run_dir=run_dir, model_dir=run_dir / 'model', out_dir=run_dir,
                ready_dir=run_dir / 'ready', r4_dir=run_dir / 'r4',
                r3_manifest=run_dir / 'r3_manifest.json',
                bag_provenance=run_dir / 'bag_provenance.jsonl',
                release_plan=run_dir / 'release_plan.json',
                config=run_dir / 'slam_cfg.json', log=run_dir / 'runner.log')


def build_r3_manifest(facts, run_id, identity, deadline_offset_sec=None):
    """Terminal-only R3 manifest: no frozen quality probes at all."""
    targets = base.validate_target_schedule(TARGETS_SEC)
    explicit_offset = None
    if deadline_offset_sec is None:
        offset = (targets[-1] - facts['first_remaining_progress_sec']) / base.RATE
        if not math.isclose(offset, DEADLINE_OFFSET_SEC, rel_tol=0., abs_tol=1e-9):
            raise ValueError('common deadline offset drift: %.9f' % offset)
    else:
        explicit_offset = float(deadline_offset_sec)
        if not math.isfinite(explicit_offset) or explicit_offset <= 0:
            raise ValueError('deadline_offset_sec must be finite and positive')
        if not math.isclose(explicit_offset, DEADLINE_OFFSET_SEC,
                            rel_tol=0., abs_tol=1e-9):
            raise ValueError('explicit deadline offset drift: %.9f'
                             % explicit_offset)
    # Explicit GS-Q1-R deadline: the R3 wall budget must match the same ready
    # offset as the release plan, otherwise R4 stops at ready+150 before D.
    # Legacy path (no explicit field) keeps the existing hard-limit contract.
    wall_budget_sec = (explicit_offset if explicit_offset is not None
                       else base.HARD_LIMIT_SEC)
    if not math.isfinite(float(wall_budget_sec)) or float(wall_budget_sec) <= 0:
        raise ValueError('wall_budget_sec must be finite and positive')
    manifest = dict(
        schema='tmr-r3b-manifest-v2',
        target_progress_sec=float(targets[-1]),
        targets_sec=targets,
        checkpoint_targets_sec=targets,
        wall_budget_sec=float(wall_budget_sec),
        terminal_snapshot=True,
        terminal_watermark='actual consumed progress at capture; never target 140',
        # Empty probe lists deliberately disable in-window first/exit renders and
        # every frozen-domain bulk checkpoint.  Terminal test rows remain because
        # every accepted test split identity is stored independently of these lists.
        frozen_train_md5s=[],
        train40_source='disabled: terminal-only protocol (no in-window probes)',
        train40_selected_count=0,
        expected_train40=0,
        cal21_md5s=[],
        hist60_md5s=[],
        hist60_split_applicability=dict(train=None, test=None),
        frozen_holdout_md5s=[],
        identity_split_manifest=str(IDENTITY),
        identity_split_sha256=_sha256_file(IDENTITY),
        probe_selected_sha256=None,
        probe_protocol='disabled; no first/exit probe list in this version',
        terminal_post_eval=dict(
            source='terminal/measurements.csv rows with split=test',
            identities='all actually admitted fixed-split test views at the terminal watermark',
            primary_metric='R0 whole-image PSNR (mask_id=full)',
            pairing='per-seed common image_md5 across ctl/N5'),
        mapping=dict(
            scope='bag_record',
            publication_origin_sec=facts['origin_sec'],
            topic_offsets_sec={'rgb': 0.0, 'odom': 0.0, 'cloud': 0.0},
            bag_run_id=str(run_id),
            bag_sha256=facts['bag_sha256']),
        evidence_kind='record-level bag boundary; message-internal source composition unknown',
        support_domain_sources=dict(
            terminal='actual admitted watermark; independent of 120/140 barriers',
            terminal_test='terminal/measurements.csv split=test; denominator = accepted test identities',
            service='R4 flow ledger service/update/resource events; shared by both arms'),
    )
    if explicit_offset is not None:
        manifest['deadline_offset_sec'] = explicit_offset
    return manifest


def _arm_cfg(paths, run_id, cfg, dataset):
    arm_cfg = dict(cfg)
    arm_cfg.update(
        seed=SEED_BY_ARM[run_id],
        provider_new_frame_priority_n=N_BY_ARM[run_id],
        model_path=str(paths['model_dir']), source_path=str(dataset),
        tmr_r4_dir=str(paths['r4_dir']),
        tmr_handshake_dir=str(paths['ready_dir']),
        tmr_handshake_run_id=run_id,
        bag_provenance_file=str(paths['bag_provenance']),
        tmr_release_plan=str(paths['release_plan']),
        tmr_identity_split=str(IDENTITY),
        tmr_time_alignment_mode='recv',
        tmr_r3_manifest=str(paths['r3_manifest']),
        frame_lifecycle_run_id=run_id, frame_identity_probe_run_id=run_id)
    return arm_cfg


def write_armed_runs(run_ids, cfg, facts, dataset, runs_root, identity):
    written = {}
    for run_id in run_ids:
        paths = _arm_paths(run_id, runs_root)
        for key in ('model_dir', 'out_dir', 'ready_dir', 'r4_dir'):
            paths[key].mkdir(parents=True, exist_ok=True)
        plan = base.build_release_plan(facts, run_id, TARGETS_SEC)
        paths['release_plan'].write_text(json.dumps(plan, indent=2, sort_keys=True) + '\n')
        paths['r3_manifest'].write_text(json.dumps(
            build_r3_manifest(facts, run_id, identity), indent=2, sort_keys=True) + '\n')
        arm_cfg = _arm_cfg(paths, run_id, cfg, dataset)
        paths['config'].write_text(json.dumps(arm_cfg, indent=2, sort_keys=True) + '\n')
        written[run_id] = {k: str(v) for k, v in paths.items() if k != 'log'}
    return written


def _train_command(dataset, paths, cfg, run_id):
    cmd = base._train_command(dataset, paths, cfg, run_id)
    cmd += ['--tmr_identity_split', str(cfg['tmr_identity_split']),
            '--tmr_time_alignment_mode', str(cfg['tmr_time_alignment_mode']),
            '--provider_new_frame_priority_n', str(cfg['provider_new_frame_priority_n'])]
    return cmd


def build_commands(written, facts, dataset):
    commands = {'schema': 'tmr-n5-runner-commands-v1', 'dataset': str(dataset),
                'publisher': {}, 'train': {}, 'paths': {}}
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


def prepare(run_ids=ARM_RUN_IDS, dataset=ROOT, package=PACKAGE):
    package = Path(package)
    facts = base.load_bag_facts()
    identity = load_identity(facts)
    package.mkdir(parents=True, exist_ok=True)
    cfg = arm_configs()
    written = write_armed_runs(run_ids, cfg, facts, dataset, package / 'runs', identity)
    commands = build_commands(written, facts, dataset)
    report = dict(
        schema=SCHEMA_PREPARE, run_ids=list(run_ids), facts=facts,
        commands=commands, identity_manifest=str(IDENTITY),
        identity_split_sha256=_sha256_file(IDENTITY),
        seed_by_arm=SEED_BY_ARM, provider_priority_n_by_arm=N_BY_ARM,
        targets_sec=list(TARGETS_SEC),
        deadline_offset_sec=DEADLINE_OFFSET_SEC,
        code_sha256=dict(
            train_slam_py=_sha256_file(ROOT / 'train_slam.py'),
            scene_init_py=_sha256_file(ROOT / 'scene/__init__.py'),
            runner=_sha256_file(Path(__file__)),
            cpu_test=_sha256_file(ROOT / 'scripts/test_tm_n5_provider_priority.py'),
            analysis_test=_sha256_file(ROOT / 'scripts/test_tm_n5_analysis.py'),
            run_control_test=_sha256_file(ROOT / 'scripts/test_tm_n5_run_control.py')),
        r3_protocol=dict(
            terminal_snapshot=True, in_window_first_exit=False,
            frozen_train=0, cal21=0, hist60=0, frozen_holdout=0,
            primary_domain='terminal test split',
            terminal_endpoint='test-only terminal manifest + R3 events + R4 ledger; '
                              'old D_terminal/strict_same_budget_quality_adopt not used'),
        comparison=dict(
            primary='per-seed paired whole-image PSNR on common test identities',
            min_common_test=MIN_COMMON_TEST, min_median_gain_db=MIN_MEDIAN_GAIN_DB,
            adoption='quality_pass AND protocol_pass AND service_pass; mechanism '
                     'counts alone never adopt',
            service_window='[ready+5s, deadline)',
            service_thresholds='accept_train and completion rate N5 >= 95% of ctl'),
        run_control=dict(publisher_grace_sec=PUBLISHER_GRACE_SEC,
                         first_arm_failure_stops=True),
    )
    (package / 'prepare.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    (package / 'bag_facts.json').write_text(json.dumps(facts, indent=2, sort_keys=True) + '\n')
    (package / 'commands.json').write_text(json.dumps(commands, indent=2, sort_keys=True) + '\n')
    return report


def _effective(run_id, commands):
    return v2._train_effective_args(commands['train'][run_id][2:])


def dry_run(package=PACKAGE):
    package = Path(package)
    facts = _read_json(package / 'bag_facts.json')
    commands = _read_json(package / 'commands.json')
    identity = load_identity(facts)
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
        if not math.isclose(float(plan['first_remaining_progress_sec']),
                            float(facts['first_remaining_progress_sec']),
                            rel_tol=0., abs_tol=1e-9):
            raise AssertionError('%s release plan first progress mismatch' % run_id)
        effective = _effective(run_id, commands)
        effective_by_arm[run_id] = effective
        expected_n = N_BY_ARM[run_id]
        if effective['provider_new_frame_priority_n'] != expected_n:
            raise AssertionError('%s N5 argv %r != %d'
                                 % (run_id, effective['provider_new_frame_priority_n'], expected_n))
        if effective['seed'] != SEED_BY_ARM[run_id]:
            raise AssertionError('%s seed argv mismatch' % run_id)
        if effective['new_frame_priority_n'] != 0:
            raise AssertionError('%s legacy priority knob must stay 0' % run_id)
        if not effective.get('tmr_r4_dir'):
            raise AssertionError('%s missing shared R4 ledger' % run_id)
        if not effective.get('tmr_r3_manifest'):
            raise AssertionError('%s missing terminal R3 manifest' % run_id)
        if effective.get('tmr_identity_split') != str(IDENTITY):
            raise AssertionError('%s identity split argv mismatch' % run_id)
        if effective.get('tmr_time_alignment_mode') != 'recv':
            raise AssertionError('%s recv alignment not effective' % run_id)
        if effective.get('final_reeval') is not False:
            raise AssertionError('%s final_reeval must be off (terminal endpoint only)' % run_id)
        if effective.get('prequential_eval') is not False:
            raise AssertionError('%s prequential eval must be off' % run_id)
        if list(effective.get('test_iterations') or []) != [999999999]:
            raise AssertionError('%s legacy test eval must be off' % run_id)
        mismatch = {key: {'arm': cfg[key], 'effective': effective[key]}
                    for key in cfg if key in effective
                    and key not in IGNORED_PARITY_KEYS
                    and effective[key] != cfg[key]}
        if mismatch:
            raise AssertionError('%s config parity mismatch: %s' % (run_id, mismatch))
        r3 = _read_json(paths['r3_manifest'])
        if r3.get('terminal_snapshot') is not True:
            raise AssertionError('%s terminal snapshot not enabled' % run_id)
        if [float(x) for x in r3['targets_sec']] != [140.0]:
            raise AssertionError('%s R3 targets must be terminal-only 140' % run_id)
        for key in ('frozen_train_md5s', 'cal21_md5s', 'hist60_md5s',
                    'frozen_holdout_md5s'):
            if r3.get(key) != []:
                raise AssertionError('%s R3 %s must be empty' % (run_id, key))
        if r3.get('expected_train40') != 0:
            raise AssertionError('%s expected_train40 must be 0' % run_id)
        if r3.get('identity_split_sha256') != _sha256_file(IDENTITY):
            raise AssertionError('%s R3 identity hash mismatch' % run_id)
        checks.append(dict(run_id=run_id, seed=effective['seed'],
                           provider_new_frame_priority_n=expected_n,
                           deadline_offset_sec=offset,
                           identity_split=str(IDENTITY),
                           time_alignment_mode=effective['tmr_time_alignment_mode'],
                           terminal_snapshot=True, r3_train=0))

    # Shared baseline identical across all four arms for the declared flags.
    for flag in SHARED_FLAGS:
        values = {run_id: effective_by_arm[run_id].get(flag) for run_id in ARM_RUN_IDS}
        if len({json.dumps(value, sort_keys=True) for value in values.values()}) != 1:
            raise AssertionError('shared flag %r drifted across arms: %s' % (flag, values))

    # Same-seed arms differ only in the declared scheduling/path fields.
    declared = {'model_path', 'tmr_r4_dir', 'tmr_handshake_dir', 'tmr_handshake_run_id',
                'bag_provenance_file', 'tmr_release_plan', 'tmr_r3_manifest',
                'frame_lifecycle_run_id', 'frame_identity_probe_run_id',
                'provider_new_frame_priority_n'}
    for seed in (0, 1):
        ctl, n5 = 'ctl_s%d' % seed, 'n5_s%d' % seed
        differing = {key for key in set(effective_by_arm[ctl]) | set(effective_by_arm[n5])
                     if effective_by_arm[ctl].get(key) != effective_by_arm[n5].get(key)}
        if not differing <= declared:
            raise AssertionError('seed%d arms differ beyond declared fields: %s'
                                 % (seed, differing - declared))
        if 'provider_new_frame_priority_n' not in differing:
            raise AssertionError('seed%d arms do not differ in the N5 arm flag' % seed)
    result = dict(schema=SCHEMA_DRYRUN, ok=True, checks=checks,
                  targets_sec=[140.0], deadline_offset_sec=DEADLINE_OFFSET_SEC,
                  identity_split_sha256=_sha256_file(IDENTITY),
                  declared_arm_differences=sorted(declared),
                  shared_flags=sorted(SHARED_FLAGS),
                  r3_protocol=dict(terminal_snapshot=True, in_window_first_exit=False,
                                   frozen_train=0, cal21=0, hist60=0, holdout=0,
                                   terminal_endpoint='test-only; no old D/strict reuse'),
                  comparison=dict(min_common_test=MIN_COMMON_TEST,
                                  min_median_gain_db=MIN_MEDIAN_GAIN_DB,
                                  components='quality_pass AND protocol_pass AND service_pass'),
                  service=dict(window='[ready+5s, deadline)',
                               threshold=SERVICE_MARGIN),
                  run_control=dict(publisher_grace_sec=PUBLISHER_GRACE_SEC,
                                   first_arm_failure_stops=True))
    (package / 'dry_run.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def _supervise_with_grace(publisher, train, *, poll_interval=0.05,
                          sleep=None, max_polls=None, grace_sec=PUBLISHER_GRACE_SEC,
                          _clock=None):
    """N5-only process supervision with a bounded post-train publisher grace.

    The shared PF1 publisher releases to ``last_remaining_progress_sec`` about
    6.5 s after the common optimization deadline.  ``base.supervise`` stops it as
    soon as train exits, which can truncate the handshake report.  This wrapper
    keeps the N5 protocol local: a successful train gets at most ``grace_sec``
    for the publisher to finish; a failed train stops it immediately.  The
    optimization window itself is never extended.
    """
    import time as _time
    sleep = sleep or _time.sleep
    clock = _clock or _time.monotonic
    polls = 0
    train_exit_ns = None
    while True:
        polls += 1
        pub_rc = publisher.poll()
        trn_rc = train.poll()
        if pub_rc is not None and pub_rc != 0:
            base._stop(train)
            return dict(publisher_rc=pub_rc, train_rc=train.returncode,
                        status='publisher_failed', polls=polls)
        if trn_rc is not None:
            if trn_rc != 0:
                base._stop(publisher)
                return dict(publisher_rc=publisher.returncode, train_rc=trn_rc,
                            status='train_failed', polls=polls)
            if pub_rc == 0:
                return dict(publisher_rc=0, train_rc=0, status='ok', polls=polls)
            now = clock()
            if train_exit_ns is None:
                train_exit_ns = now
            if now - train_exit_ns >= float(grace_sec):
                base._stop(publisher)
                return dict(publisher_rc=publisher.returncode, train_rc=0,
                            status='publisher_incomplete', polls=polls,
                            grace_sec=float(grace_sec))
            if max_polls is not None and polls >= max_polls:
                base._stop(publisher)
                return dict(publisher_rc=publisher.returncode, train_rc=0,
                            status='timeout', polls=polls,
                            grace_sec=float(grace_sec))
            sleep(poll_interval)
            continue
        if max_polls is not None and polls >= max_polls:
            base._stop(publisher)
            base._stop(train)
            return dict(publisher_rc=publisher.returncode, train_rc=train.returncode,
                        status='timeout', polls=polls)
        sleep(poll_interval)


def _write_result(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def run(package=PACKAGE, execute=False, arm=None, new_attempt=False,
        _launch=None, _sleep=None, _max_polls=None):
    import time
    if not execute:
        raise SystemExit('refusing to start a GPU run without --execute')
    package = Path(package)
    commands = _read_json(package / 'commands.json')
    run_ids = [arm] if arm else list(ARM_RUN_IDS)
    if any(run_id not in commands['publisher'] for run_id in run_ids):
        raise SystemExit('unknown arm %r' % arm)
    facts = base.load_bag_facts()
    load_identity(facts)
    attempt_root = None
    if new_attempt:
        nonce = __import__('datetime').datetime.now(
            __import__('datetime').timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        runs_root = package / 'attempts' / ('attempt_' + nonce)
        attempt_root = runs_root
        written = write_armed_runs(run_ids, arm_configs(), facts,
                                   commands.get('dataset') or str(ROOT),
                                   runs_root, load_identity(facts))
        commands = build_commands(written, facts, commands.get('dataset') or str(ROOT))
        commands['attempt_root'] = str(runs_root)
        commands['nonce'] = nonce
    paths_by_run = commands['paths']
    if not new_attempt:
        for run_id in run_ids:
            residual = base.residual_artifacts(paths_by_run[run_id])
            if residual:
                raise SystemExit('refusing to reuse dirty run dir %s; residual: %s'
                                 % (paths_by_run[run_id]['run_dir'], residual))
    launch = _launch or base._default_launch
    result_dir = Path(attempt_root) if attempt_root is not None else package
    results = {}
    not_started = []
    for position, run_id in enumerate(run_ids):
        publisher = launch(commands['publisher'][run_id], str(ROOT))
        train = launch(commands['train'][run_id], str(ROOT))
        outcome = _supervise_with_grace(publisher, train, sleep=_sleep or time.sleep,
                                        max_polls=_max_polls)
        handshake = base.handshake_report_status(paths_by_run[run_id],
                                                 int(facts['record_count']))
        outcome['run_id'] = run_id
        outcome['handshake'] = handshake
        outcome['publisher_grace_sec'] = PUBLISHER_GRACE_SEC
        if outcome['status'] == 'ok' and not handshake['ok']:
            outcome['status'] = 'handshake_invalid'
        if outcome['status'] == 'ok':
            # A terminal endpoint that is missing/invalid is a failed arm: stop
            # before launching the remaining arms.  Prefer the fresh attempt
            # root when --new-attempt is active; otherwise derive the runs root
            # from the arm path that was actually launched.
            arm_root = (Path(attempt_root) if attempt_root is not None
                        else Path(paths_by_run[run_id]['run_dir']).parent)
            arm = _arm_side(run_id, arm_root)
            outcome['terminal'] = arm['terminal']
            if not arm['terminal']['ok']:
                outcome['status'] = 'terminal_invalid'
                outcome['terminal_reasons'] = arm['terminal']['reasons']
        results[run_id] = outcome
        _write_result(result_dir / ('run_result_%s.json' % run_id),
                      dict(schema=SCHEMA_RESULT, execute=True, arms={run_id: outcome},
                           attempt_root=(None if attempt_root is None else str(attempt_root)),
                           ok=outcome['status'] == 'ok'))
        if outcome['status'] != 'ok':
            not_started = list(run_ids[position + 1:])
            break
    if attempt_root is not None:
        # A fresh attempt never merges arms from an older attempt or from runs/.
        aggregate = dict(results)
    else:
        root_path = package / 'run_result.json'
        previous = {}
        if root_path.exists():
            try:
                previous = _read_json(root_path).get('arms') or {}
            except Exception:
                previous = {}
        aggregate = dict(previous)
        aggregate.update(results)
    result = dict(schema=SCHEMA_RESULT, execute=True, arms=aggregate,
                  ok=bool(aggregate) and all(entry.get('status') == 'ok'
                                             for entry in aggregate.values()),
                  aggregate=True, not_started=not_started,
                  attempt_root=(None if attempt_root is None else str(attempt_root)))
    _write_result(result_dir / 'run_result.json', result)
    if attempt_root is not None and result_dir != package:
        # Keep the package-level pointer explicit; analyze() resolves the attempt
        # root from this record instead of silently reading stale runs/.
        _write_result(package / 'run_result.json',
                      dict(result, latest_attempt_root=str(attempt_root)))
    return result



def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_float(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _read_jsonl(path):
    path = Path(path)
    if not path.is_file():
        return None, 'missing_file:%s' % path.name
    rows = []
    try:
        with open(path) as stream:
            for line in stream:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    except (OSError, ValueError) as exc:
        return None, 'unreadable_file:%s:%s' % (path.name, exc)
    return rows, None


def _terminal_rows(run_model, domain='terminal'):
    """Terminal rows, attempted denominator and fail-closed errors.

    Missing or unreadable files are returned as errors, never raised: discovery
    failure means "not adjudicable", not a crashed analyzer.
    """
    r3 = Path(run_model) / 'tmr_r3'
    measurements = r3 / 'terminal' / 'measurements.csv'
    attempts = r3 / 'measurement_attempts.jsonl'
    valid, test_rows, attempted = {}, [], {}
    skipped = dict(non_test_rows=0, duplicate_md5=0, missing_md5=0,
                   duplicate_attempt_md5=0)
    errors = []
    if not measurements.is_file():
        errors.append('missing_terminal_measurements')
    else:
        try:
            with open(measurements, newline='') as stream:
                for row in csv.DictReader(stream):
                    if row.get('phase') != 'terminal' or row.get('domain') != domain:
                        continue
                    if row.get('split') != 'test':
                        # The new protocol only renders accepted fixed-split test views.
                        skipped['non_test_rows'] += 1
                        continue
                    md5 = row.get('image_md5')
                    if not md5:
                        skipped['missing_md5'] += 1
                        continue
                    test_rows.append(row)
                    if md5 in valid:
                        skipped['duplicate_md5'] += 1
                        valid[md5]['_duplicate'] = True
                        continue
                    valid[md5] = row
        except (OSError, csv.Error, ValueError) as exc:
            errors.append('unreadable_terminal_measurements:%s' % exc)
    if not attempts.is_file():
        errors.append('missing_measurement_attempts')
    else:
        try:
            with open(attempts) as stream:
                for line in stream:
                    line = line.strip()
                    if not line:
                        continue
                    row = json.loads(line)
                    if row.get('phase') != 'terminal':
                        continue
                    metric = row.get('metric') or {}
                    split = metric.get('split', row.get('split'))
                    if split not in (None, 'test'):
                        continue
                    md5 = metric.get('image_md5') or row.get('image_md5')
                    if md5:
                        if md5 in attempted:
                            skipped['duplicate_attempt_md5'] += 1
                        attempted[md5] = row
        except (OSError, ValueError) as exc:
            errors.append('unreadable_measurement_attempts:%s' % exc)
    return valid, test_rows, attempted, skipped, errors


def _psnr(row):
    """R0 whole-image validity gate; never substitutes or clamps.

    Mirrors ``utils.rgb_metrics``: schema 2, version ``rgb_sse_v1``, full-image
    mask, a positive multiple-of-three element count and finite PSNR.  The R3
    writer always emits ``mask_id=full``; other values are rejected.
    """
    reasons = []
    if str(row.get('valid')).lower() not in ('true', '1'):
        reasons.append('valid_not_true')
    if str(row.get('metric_schema')) != '2':
        reasons.append('unsupported_metric_schema')
    if str(row.get('metric_version')) != 'rgb_sse_v1':
        reasons.append('unsupported_metric_version')
    if row.get('mask_id') != 'full':
        reasons.append('not_whole_image')
    try:
        n_elements = int(row['n_elements'])
        if n_elements <= 0 or n_elements % 3:
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        reasons.append('invalid_n_elements')
    try:
        value = float(row['psnr'])
        if not math.isfinite(value):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        reasons.append('nonfinite_psnr')
        value = None
    return value, reasons


def _terminal_eval(run_model):
    """Terminal snapshot cost/failure events; never a substitute for PSNR."""
    events, error = _read_jsonl(Path(run_model) / 'tmr_r3/events.jsonl')
    completed, missing = [], []
    if events:
        for row in events:
            if row.get('phase') != 'terminal':
                continue
            if row.get('event') == 'snapshot_completed':
                completed.append(dict(total_ms=row.get('total_ms'),
                                      costs=row.get('costs')))
            elif row.get('event') == 'snapshot_missing':
                missing.append(dict(reason=row.get('reason'),
                                    total_ms=row.get('total_ms')))
    return dict(completed=completed, missing=missing, error=error)


def _read_r4_rows(path):
    path = Path(path)
    if not path.is_file():
        return None, 'missing_r4_ledger'
    try:
        uri = 'file:%s?mode=ro' % path
        db = sqlite3.connect(uri, uri=True)
        try:
            rows = [json.loads(payload) for (payload,) in
                    db.execute('SELECT payload FROM events ORDER BY event_id')]
        finally:
            db.close()
    except (OSError, sqlite3.Error, ValueError) as exc:
        return None, 'unreadable_r4_ledger:%s' % exc
    if not rows:
        return None, 'empty_r4_ledger'
    return rows, None


def _preview_report(r4_dir):
    """2 Hz preview is a report item, never an adoption gate.

    Reuse the ledger's own close-time service summary (it validates capture
    binding); do not build a second ATS platform here.
    """
    path = Path(r4_dir) / 'integrity_service.json'
    if not path.is_file():
        return dict(status='unmeasured', reason='missing_r4_integrity_summary',
                    p10_hz=None, max_gap_sec=None,
                    note='2 Hz preview is a report item, not an adoption gate')
    try:
        data = _read_json(path)
    except (OSError, ValueError) as exc:
        return dict(status='unmeasured', reason='unreadable_r4_integrity_summary:%s' % exc,
                    p10_hz=None, max_gap_sec=None,
                    note='2 Hz preview is a report item, not an adoption gate')
    preview = data.get('preview') or {}
    checks = data.get('checks') or {}
    p10 = preview.get('p10_hz')
    gap = preview.get('max_gap_sec')
    return dict(status=('measured' if p10 is not None else 'insufficient'),
                reason=None if p10 is not None else 'no_complete_preview_window',
                p10_hz=p10, max_gap_sec=gap,
                preview_rate_check=checks.get('preview_rate'),
                preview_gap_check=checks.get('preview_gap'),
                note='2 Hz preview is a report item, not an adoption gate')


def _service_side(run_dir):
    """R4 service counts in the frozen W=[ready+5s, deadline) window.

    All gates are fail-closed: a missing ledger, missing ready/deadline/run_end,
    an early end, a cross-deadline completion or zero accepted/completed events
    makes ``service_ok`` false.  Ratios against the ctl arm are computed by
    ``analyze`` with the same definition for both arms.
    """
    run_dir = Path(run_dir)
    r4_dir = run_dir / 'r4'
    rows, error = _read_r4_rows(r4_dir / 'events.sqlite3')
    base_result = dict(available=False, reason=error, r4_dir=str(r4_dir),
                       service_ok=False, accept_train=0, completions=0,
                       completion_rate_hz=None, overrun_completed=[],
                       window_complete=False, accepted_test_uids=[],
                       first_update=dict(status='unmeasured', value=None),
                       preview=dict(status='unmeasured', p10_hz=None,
                                    max_gap_sec=None,
                                    note='2 Hz preview is a report item'))
    if rows is None:
        return base_result
    if any(not isinstance(row, dict) or _as_int(row.get('monotonic_ns')) is None
           for row in rows):
        base_result.update(available=True, reason='invalid_ledger_event')
        return base_result
    ready = [r for r in rows if r.get('stage') == 'ready']
    deadline_rows = [r for r in rows if r.get('stage') == 'deadline_bound']
    run_end = [r for r in rows if r.get('stage') == 'run_end']
    if len(ready) != 1:
        base_result.update(reason='missing_or_duplicate_ready', available=True)
        return base_result
    if len(deadline_rows) != 1:
        base_result.update(reason='missing_or_duplicate_deadline_bound', available=True)
        return base_result
    ready_ns = _as_int(ready[0].get('monotonic_ns'))
    deadline_ns = _as_int(deadline_rows[0].get('common_deadline_ns'))
    if ready_ns is None or deadline_ns is None:
        base_result.update(reason='invalid_ready_or_deadline', available=True)
        return base_result
    start_ns = ready_ns + SERVICE_WARMUP_NS
    finish_ns = deadline_ns
    if finish_ns <= start_ns:
        base_result.update(reason='invalid_service_window', available=True,
                           ready_ns=ready_ns, deadline_ns=deadline_ns)
        return base_result
    window_sec = (finish_ns - start_ns) / 1e9

    def _in_window(row):
        return start_ns <= int(row['monotonic_ns']) < finish_ns

    accepts = [r for r in rows if r.get('stage') == 'accept_train' and _in_window(r)]
    completions = [r for r in rows
                   if r.get('stage') == 'optimizer_completed' and _in_window(r)]
    overrun = [r.get('event_id') for r in rows
               if r.get('stage') == 'optimizer_completed'
               and int(r['monotonic_ns']) >= finish_ns]
    accepted_test = sorted({str(r.get('frame_uid')) for r in rows
                            if r.get('stage') == 'accept_test'
                            and r.get('frame_uid') is not None
                            and int(r['monotonic_ns']) < finish_ns})
    window_complete = bool(run_end) and max(int(r['monotonic_ns']) for r in run_end) >= finish_ns
    rate = (len(completions) / window_sec) if window_sec > 0 else None

    by = defaultdict(dict)
    for row in rows:
        occurrence = row.get('occurrence_id')
        stage = row.get('stage')
        if not occurrence or stage not in ('accept_train', 'rgb_received',
                                           'optimizer_completed'):
            continue
        by[occurrence].setdefault(stage, []).append(int(row['monotonic_ns']))
    mature = timely = censored = 0
    for stages in by.values():
        accepts_ns = [t for t in stages.get('accept_train', [])
                      if start_ns <= t < finish_ns]
        if not accepts_ns:
            continue
        received = stages.get('rgb_received') or []
        if not received:
            continue
        first_receive = min(received)
        if first_receive > finish_ns - 10**9:
            censored += 1
            continue
        mature += 1
        if any(0 <= t - first_receive <= 10**9
               for t in stages.get('optimizer_completed', []) if t < finish_ns):
            timely += 1
    if mature:
        first_update = dict(status='measured', value=timely / mature,
                            numerator=timely, denominator=mature,
                            threshold=0.95,
                            censored_last_second=censored,
                            note='first effective completion from rgb_received; '
                                 'report item, not an adoption gate')
    else:
        first_update = dict(status='insufficient', value=None,
                            reason='no_mature_accepted_train',
                            censored_last_second=censored,
                            note='report item, not an adoption gate')
    service_ok = (window_complete and not overrun and len(accepts) > 0
                  and len(completions) > 0 and rate is not None)
    return dict(available=True, reason=None, r4_dir=str(r4_dir),
                service_ok=service_ok,
                ready_ns=ready_ns, deadline_ns=deadline_ns,
                start_ns=start_ns, end_ns=finish_ns, window_sec=window_sec,
                window_complete=window_complete,
                accept_train=len(accepts), completions=len(completions),
                completion_rate_hz=rate, overrun_completed=overrun,
                accepted_test_uids=accepted_test,
                first_update=first_update, preview=_preview_report(r4_dir))


def _terminal_status(run_model, test_rows, attempted, service):
    """Independent test-only terminal validity; no R3 D/strict reuse."""
    manifest_path = Path(run_model) / 'tmr_r3/terminal/manifest.json'
    events_path = Path(run_model) / 'tmr_r3/events.jsonl'
    checks, reasons = {}, []
    manifest = None
    if not manifest_path.is_file():
        reasons.append('missing_terminal_manifest')
    else:
        try:
            manifest = _read_json(manifest_path)
        except (OSError, ValueError) as exc:
            reasons.append('unreadable_terminal_manifest:%s' % exc)
    events, events_error = _read_jsonl(events_path)
    snapshot_completed = bool(events) and any(
        r.get('phase') == 'terminal' and r.get('event') == 'snapshot_completed'
        for r in events)
    snapshot_missing = bool(events) and any(
        r.get('phase') == 'terminal' and r.get('event') == 'snapshot_missing'
        for r in events)
    checks['snapshot_completed'] = snapshot_completed
    checks['no_snapshot_missing'] = not snapshot_missing
    if events_error:
        reasons.append('terminal_events:' + events_error)

    deadline = None
    if manifest is not None:
        deadline = _as_int(manifest.get('common_deadline_monotonic_ns'))
        checks.update(
            deadline_known=manifest.get('deadline_known') is True,
            deadline_reached=manifest.get('deadline_reached') is True,
            not_overrun=manifest.get('overrun_contaminated') is False,
            receipt_complete=(manifest.get('receipt_status') == 'complete'
                              and (_as_int(manifest.get('receipt_count')) or 0) > 0
                              and manifest.get('receipt_invalid') == []),
            no_map_mutation_after_deadline=(
                manifest.get('map_mutation_after_deadline') is False),
            not_map_mutation_failed=(
                manifest.get('map_mutation_failed') is not True),
            not_stop_gate_invalid=not (
                manifest.get('stop_gate_enabled') is True
                and manifest.get('stop_gate_valid') is not True),
            terminal_measurements_nonempty=(
                manifest.get('terminal_measurements_nonempty') is True),
            n_supported_positive=(_as_int(manifest.get('n_supported')) or 0) > 0,
            no_manifest_out_of_bounds=(
                manifest.get('out_of_bounds_completions') == []),
        )
        digest = manifest.get('snapshot_digest')
        epoch = manifest.get('map_epoch')
        watermark = _as_float(manifest.get('target_progress_sec'))
        admitted = _as_float(manifest.get('admitted_progress_max'))
        consumed = _as_float(manifest.get('consumed_progress_max'))
        checks['support_watermark_actual'] = (
            watermark is not None and admitted is not None and consumed is not None
            and math.isclose(watermark, admitted, rel_tol=0., abs_tol=1e-9)
            and math.isclose(watermark, consumed, rel_tol=0., abs_tol=1e-9)
            and manifest.get('target_label')
            == 'actual_consumed_watermark_not_target_140')
        checks['snapshot_digest_matches'] = bool(digest) and bool(test_rows) and all(
            row.get('snapshot_digest') == digest for row in test_rows)
        checks['map_epoch_matches'] = epoch is not None and bool(test_rows) and all(
            str(row.get('map_epoch')) == str(epoch) for row in test_rows)
        checks['capture_after_deadline'] = deadline is not None and bool(test_rows) and all(
            _as_int(row.get('capture_monotonic_ns')) is not None
            and _as_int(row.get('capture_monotonic_ns')) >= deadline
            for row in test_rows)
    else:
        for name in ('deadline_known', 'deadline_reached', 'not_overrun',
                     'receipt_complete', 'no_map_mutation_after_deadline',
                     'not_map_mutation_failed', 'not_stop_gate_invalid',
                     'terminal_measurements_nonempty', 'n_supported_positive',
                     'no_manifest_out_of_bounds', 'support_watermark_actual',
                     'snapshot_digest_matches',
                     'map_epoch_matches', 'capture_after_deadline'):
            checks[name] = False

    if deadline is None:
        deadline = service.get('deadline_ns')
    accepted = set(service.get('accepted_test_uids') or [])
    needed = {str(row.get('frame_uid')) for row in test_rows
              if row.get('frame_uid') is not None}
    attempted_uids = set()
    for entry in attempted.values():
        metric = entry.get('metric') or {}
        uid = entry.get('frame_uid', metric.get('frame_uid'))
        if uid is not None:
            attempted_uids.add(str(uid))
    checks['all_rows_have_frame_uid'] = (
        bool(test_rows) and bool(attempted)
        and all(row.get('frame_uid') is not None for row in test_rows)
        and all((entry.get('frame_uid', (entry.get('metric') or {}).get('frame_uid'))
                 is not None) for entry in attempted.values()))
    checks['accepted_test_before_deadline'] = (
        bool(accepted) and bool(needed) and needed <= accepted
        and (not attempted_uids or attempted_uids <= accepted))
    checks['r4_available'] = bool(service.get('available'))
    checks['no_r4_completion_after_deadline'] = (
        bool(service.get('available')) and not (service.get('overrun_completed') or []))
    for name, value in checks.items():
        if not value:
            reasons.append(name)
    return dict(ok=all(checks.values()), checks=checks, reasons=reasons,
                manifest_path=str(manifest_path), events_path=str(events_path),
                deadline_ns=deadline,
                snapshot_digest=(None if manifest is None
                                 else manifest.get('snapshot_digest')),
                map_epoch=(None if manifest is None else manifest.get('map_epoch')),
                receipt_status=(None if manifest is None
                                else manifest.get('receipt_status')),
                receipt_count=(None if manifest is None
                               else manifest.get('receipt_count')),
                n_supported=(None if manifest is None else manifest.get('n_supported')),
                terminal_quality_status=(None if manifest is None
                                         else manifest.get('terminal_quality_status')))


def _arm_side(run_id, runs_root):
    run_dir = Path(runs_root) / run_id
    run_model = run_dir / 'model'
    valid, test_rows, attempted, skipped, errors = _terminal_rows(run_model)
    measured, rejected = {}, {}
    uid_to_md5, md5_to_uid = defaultdict(set), defaultdict(set)
    for row in test_rows:
        md5 = row.get('image_md5')
        uid = row.get('frame_uid')
        if uid is not None:
            uid_to_md5[str(uid)].add(md5)
            md5_to_uid[md5].add(str(uid))
    ambiguous_uids = sorted(uid for uid, md5s in uid_to_md5.items() if len(md5s) > 1)
    ambiguous_md5 = sorted(md5 for md5, uids in md5_to_uid.items() if len(uids) > 1)
    for md5, row in valid.items():
        if row.get('_duplicate'):
            rejected[md5] = ['duplicate_md5_occurrence']
            continue
        value, reasons = _psnr(row)
        if md5 in ambiguous_md5 or str(row.get('frame_uid')) in ambiguous_uids:
            reasons = list(reasons) + ['ambiguous_frame_uid_or_md5']
        if reasons:
            rejected[md5] = reasons
        else:
            measured[md5] = value
    service = _service_side(run_dir)
    terminal = _terminal_status(run_model, test_rows, attempted, service)
    return dict(measured=measured, rejected=rejected,
                attempted=sorted(attempted), skipped=skipped,
                attempts_available=(bool(attempted)
                                    and 'missing_measurement_attempts' not in errors),
                ambiguous_uids=ambiguous_uids, ambiguous_md5=ambiguous_md5,
                errors=errors + terminal['reasons'],
                terminal=terminal, service=service,
                terminal_eval=_terminal_eval(run_model),
                measurements_path=str(run_model / 'tmr_r3/terminal/measurements.csv'))


def _resolve_runs_root(package, runs_root=None):
    """Explicit attempt/stale-directory resolution; never guess silently."""
    if runs_root:
        return Path(runs_root), 'explicit'
    package = Path(package)
    result_path = package / 'run_result.json'
    if result_path.is_file():
        result = None
        try:
            result = _read_json(result_path)
        except (OSError, ValueError):
            result = None
        if isinstance(result, dict):
            for key in ('latest_attempt_root', 'attempt_root'):
                if result.get(key):
                    return Path(result[key]), 'run_result:%s' % key
            return package / 'runs', 'run_result:default'
    attempts = package / 'attempts'
    default = package / 'runs'
    attempt_dirs = sorted(attempts.glob('attempt_*')) if attempts.is_dir() else []
    if attempt_dirs and default.is_dir():
        raise ValueError('ambiguous analysis root: both runs/ and attempts/ exist; '
                         'pass --runs-root explicitly')
    return default, 'default'


def analyze(package=PACKAGE, runs_root=None):
    package = Path(package)
    runs_root, root_source = _resolve_runs_root(package, runs_root)
    per_seed = {}
    service_ok_all = True
    for seed in (0, 1):
        ctl = _arm_side('ctl_s%d' % seed, runs_root)
        n5 = _arm_side('n5_s%d' % seed, runs_root)
        common = sorted(set(ctl['measured']) & set(n5['measured']))
        deltas = {md5: n5['measured'][md5] - ctl['measured'][md5] for md5 in common}
        median = statistics.median(deltas.values()) if deltas else None
        attempted_common = sorted(set(ctl['attempted']) & set(n5['attempted']))
        ctl_service, n5_service = ctl['service'], n5['service']
        service_checks = dict(
            ctl_available=bool(ctl_service.get('available')),
            n5_available=bool(n5_service.get('available')),
            ctl_window_complete=bool(ctl_service.get('window_complete')),
            n5_window_complete=bool(n5_service.get('window_complete')),
            ctl_no_overrun=not (ctl_service.get('overrun_completed') or []),
            n5_no_overrun=not (n5_service.get('overrun_completed') or []),
            ctl_accept_train_positive=bool(ctl_service.get('accept_train')),
            n5_accept_train_positive=bool(n5_service.get('accept_train')),
            ctl_completions_positive=bool(ctl_service.get('completions')),
            n5_completions_positive=bool(n5_service.get('completions')),
            accept_train_n5_ge_ctl95=(
                ctl_service.get('accept_train', 0)
                and n5_service.get('accept_train', 0)
                >= SERVICE_MARGIN * ctl_service.get('accept_train', 0)),
            completion_rate_n5_ge_ctl95=(
                ctl_service.get('completion_rate_hz') is not None
                and n5_service.get('completion_rate_hz') is not None
                and n5_service['completion_rate_hz']
                >= SERVICE_MARGIN * ctl_service['completion_rate_hz']),
        )
        service_pass = all(service_checks.values())
        service_ok_all = service_ok_all and service_pass
        protocol_ok = (
            ctl['attempts_available'] and n5['attempts_available']
            and ctl['skipped']['non_test_rows'] == 0
            and n5['skipped']['non_test_rows'] == 0
            and ctl['skipped']['duplicate_md5'] == 0
            and n5['skipped']['duplicate_md5'] == 0
            and ctl['skipped']['missing_md5'] == 0
            and n5['skipped']['missing_md5'] == 0
            and ctl['skipped']['duplicate_attempt_md5'] == 0
            and n5['skipped']['duplicate_attempt_md5'] == 0
            and not ctl['ambiguous_uids'] and not ctl['ambiguous_md5']
            and not n5['ambiguous_uids'] and not n5['ambiguous_md5']
            and bool(ctl['terminal']['ok']) and bool(n5['terminal']['ok']))
        per_seed['seed%d' % seed] = dict(
            ctl=dict(n_measured=len(ctl['measured']), n_attempted=len(ctl['attempted']),
                     n_rejected=len(ctl['rejected']),
                     attempts_available=ctl['attempts_available'],
                     skipped=ctl['skipped'], errors=ctl['errors'],
                     terminal=ctl['terminal'], service=ctl_service),
            n5=dict(n_measured=len(n5['measured']), n_attempted=len(n5['attempted']),
                    n_rejected=len(n5['rejected']),
                    attempts_available=n5['attempts_available'],
                    skipped=n5['skipped'], errors=n5['errors'],
                    terminal=n5['terminal'], service=n5_service),
            n_common=len(common),
            n_attempted_common=len(attempted_common),
            median_gain_db=median,
            mean_gain_db=(statistics.fmean(deltas.values()) if deltas else None),
            per_image=[dict(image_md5=md5, ctl_psnr=ctl['measured'][md5],
                            n5_psnr=n5['measured'][md5], gain_db=deltas[md5])
                       for md5 in common],
            ctl_only=sorted(set(ctl['measured']) - set(n5['measured'])),
            n5_only=sorted(set(n5['measured']) - set(ctl['measured'])),
            ctl_missing=[md5 for md5 in ctl['attempted'] if md5 not in ctl['measured']],
            n5_missing=[md5 for md5 in n5['attempted'] if md5 not in n5['measured']],
            ctl_rejected=ctl['rejected'], n5_rejected=n5['rejected'],
            ctl_measurements_path=ctl['measurements_path'],
            n5_measurements_path=n5['measurements_path'],
            terminal_eval=dict(ctl=ctl['terminal_eval'], n5=n5['terminal_eval']),
            attempts_available=ctl['attempts_available'] and n5['attempts_available'],
            terminal_ok=bool(ctl['terminal']['ok']) and bool(n5['terminal']['ok']),
            protocol_ok=protocol_ok,
            service_ok=service_pass,
            service_checks=service_checks,
            service=dict(
                window_definition='[ready+5s, deadline) per arm',
                accept_train_ratio=(n5_service.get('accept_train', 0)
                                    / ctl_service['accept_train']
                                    if ctl_service.get('accept_train') else None),
                completion_rate_ratio=(
                    n5_service.get('completion_rate_hz')
                    / ctl_service['completion_rate_hz']
                    if (ctl_service.get('completion_rate_hz')
                        and n5_service.get('completion_rate_hz') is not None) else None),
                first_update=dict(ctl=ctl_service.get('first_update'),
                                  n5=n5_service.get('first_update')),
                preview=dict(ctl=ctl_service.get('preview'),
                             n5=n5_service.get('preview'))),
            has_min_common=len(common) >= MIN_COMMON_TEST,
            median_gain_ge_threshold=(median is not None
                                      and median >= MIN_MEDIAN_GAIN_DB))
    quality_pass = all(seed['has_min_common'] and seed['median_gain_ge_threshold']
                       for seed in per_seed.values())
    direction_consistent = all(
        seed['median_gain_db'] is not None and seed['median_gain_db'] > 0
        for seed in per_seed.values())
    protocol_pass = all(seed['protocol_ok'] for seed in per_seed.values())
    service_pass = service_ok_all and all(seed['service_ok']
                                          for seed in per_seed.values())
    quality_pass = quality_pass and direction_consistent
    adopt = quality_pass and protocol_pass and service_pass
    reasons = []
    if not quality_pass:
        reasons.append('quality_pass')
    if not protocol_pass:
        reasons.append('protocol_pass')
    if not service_pass:
        reasons.append('service_pass')
    result = dict(
        schema=SCHEMA_ANALYSIS, package=str(package), runs_root=str(runs_root),
        runs_root_source=root_source,
        protocol=dict(primary='whole-image PSNR on common test identities',
                      min_common_test=MIN_COMMON_TEST,
                      min_median_gain_db=MIN_MEDIAN_GAIN_DB,
                      pairing='same image_md5 per seed; no score-based selection',
                      endpoint='test-only terminal snapshot; the old D_terminal/'
                               'strict_same_budget_quality_adopt field is not used',
                      service_window='[ready+5s, deadline)',
                      service_thresholds='accept_train and completion rate '
                                         'N5 >= 95% of same-seed ctl'),
        per_seed=per_seed,
        quality_pass=quality_pass,
        protocol_pass=protocol_pass,
        service_pass=service_pass,
        quality_adopt=adopt,
        quality_adopt_reasons=dict(
            quality_pass=quality_pass, protocol_pass=protocol_pass,
            service_pass=service_pass, failed=reasons,
            direction_consistent=direction_consistent,
            both_seeds_meet_min_common_and_median=all(
                seed['has_min_common'] and seed['median_gain_ge_threshold']
                for seed in per_seed.values()),
            all_seeds_protocol_ok=protocol_pass,
            all_seeds_service_ok=service_pass,
            note='terminal-only: R3 D_terminal and strict_same_budget_quality_adopt '
                 'are structurally not applicable and are not used as N5 adoption. '
                 'Missing terminal or service evidence makes this false.'),
        service=dict(threshold=SERVICE_MARGIN,
                     window='[ready+5s, deadline)',
                     first_update_95pct_1s='report item with measured/insufficient flag',
                     preview_2hz='report item with measured/insufficient flag'),
        note='mechanism counts are not a quality substitute; adoption is '
             'quality_pass AND protocol_pass AND service_pass')
    (package / 'analysis.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    lines = ['# N5 paired terminal analysis', '',
             'Analysis root: `%s` (%s)' % (runs_root, root_source),
             'Common test identities per seed, R0 whole-image PSNR.',
             'Minimum common identities: %d; adoption median threshold: %.1f dB.'
             % (MIN_COMMON_TEST, MIN_MEDIAN_GAIN_DB),
             'Terminal-only endpoint: old D_terminal/strict_same_budget fields are '
             'not applicable and are not used.', '']
    for name, seed in per_seed.items():
        lines.append('## %s' % name)
        lines.append('- ctl measured/attempted: %d/%d' % (
            seed['ctl']['n_measured'], seed['ctl']['n_attempted']))
        lines.append('- n5 measured/attempted: %d/%d' % (
            seed['n5']['n_measured'], seed['n5']['n_attempted']))
        lines.append('- common identities: %d' % seed['n_common'])
        lines.append('- median gain: %s dB' % (
            'n/a' if seed['median_gain_db'] is None else '%.4f' % seed['median_gain_db']))
        lines.append('- ctl-only/n5-only: %d/%d' % (
            len(seed['ctl_only']), len(seed['n5_only'])))
        lines.append('- ctl missing/n5 missing: %d/%d' % (
            len(seed['ctl_missing']), len(seed['n5_missing'])))
        lines.append('- terminal ok ctl/n5: %s/%s' % (
            seed['ctl']['terminal']['ok'], seed['n5']['terminal']['ok']))
        lines.append('- terminal checks ctl: %s' % seed['ctl']['terminal']['checks'])
        lines.append('- terminal checks n5: %s' % seed['n5']['terminal']['checks'])
        lines.append('- terminal issues ctl/n5: %s/%s' % (
            seed['ctl']['terminal']['reasons'], seed['n5']['terminal']['reasons']))
        lines.append('- service accept_train ctl/n5: %s/%s' % (
            seed['ctl']['service'].get('accept_train'),
            seed['n5']['service'].get('accept_train')))
        lines.append('- service completion rate Hz ctl/n5: %s/%s' % (
            seed['ctl']['service'].get('completion_rate_hz'),
            seed['n5']['service'].get('completion_rate_hz')))
        lines.append('- service window complete ctl/n5: %s/%s' % (
            seed['ctl']['service'].get('window_complete'),
            seed['n5']['service'].get('window_complete')))
        lines.append('- service checks: %s' % seed['service_checks'])
        lines.append('- first update (report) ctl/n5: %s/%s' % (
            seed['service']['first_update']['ctl'],
            seed['service']['first_update']['n5']))
        lines.append('- preview 2Hz (report) ctl/n5: %s/%s' % (
            seed['service']['preview']['ctl'],
            seed['service']['preview']['n5']))
        lines.append('- terminal snapshot cost ms ctl/n5: %s/%s' % (
            [x['total_ms'] for x in seed['terminal_eval']['ctl']['completed']],
            [x['total_ms'] for x in seed['terminal_eval']['n5']['completed']]))
        lines.append('- terminal snapshot failures ctl/n5: %d/%d' % (
            len(seed['terminal_eval']['ctl']['missing']),
            len(seed['terminal_eval']['n5']['missing'])))
        lines.append('- protocol ok: %s; service ok: %s' % (
            seed['protocol_ok'], seed['service_ok']))
        lines.append('')
    lines.append('Quality pass: %s; protocol pass: %s; service pass: %s'
                 % (quality_pass, protocol_pass, service_pass))
    lines.append('Quality adoption: %s' % ('yes' if adopt else 'no'))
    lines.append('Failed components: %s' % (', '.join(reasons) if reasons else 'none'))
    (package / 'analysis.md').write_text('\n'.join(lines) + '\n')
    return result



def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('mode', choices=('prepare', 'dry-run', 'run', 'analyze'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--dataset', default=str(ROOT))
    parser.add_argument('--arm', default='')
    parser.add_argument('--runs-root', default='')
    parser.add_argument('--new-attempt', action='store_true')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        report = prepare(dataset=args.dataset, package=Path(args.package))
        code = 0
    elif args.mode == 'dry-run':
        report = dry_run(Path(args.package))
        code = 0
    elif args.mode == 'analyze':
        report = analyze(Path(args.package), runs_root=args.runs_root or None)
        code = 0
    else:
        report = run(Path(args.package), execute=args.execute,
                     arm=args.arm or None, new_attempt=args.new_attempt)
        code = 0 if report['ok'] else 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
