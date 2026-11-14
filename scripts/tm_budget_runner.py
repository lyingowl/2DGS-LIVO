#!/usr/bin/env python3
"""T-M1 budget-runner: Off/On seed-0 preparation, dry-run and launch entry.

This is the runnable entry for plan.md 12.8.24.24.  It does not itself start a
GPU.  ``prepare`` freezes the two arms from recorded facts (bag manifest,
per-record coverage, R3b sampling manifest, the last valid T-M4 control config)
and writes the exact commands; ``dry-run`` re-validates every artifact on CPU;
``run`` delegates to the real entrypoints (:mod:`scripts.pf1_handshake` and
:mod:`train_slam`) and is refused unless ``--execute`` is given.

Record-level boundary only: the fixed bag hash/run and the record index/progress
are declared before publishing; ROS headers/ATS are never rewritten and the
message-internal source composition deliberately stays unknown.

Rework (plan.md 12.8.24.24, M1-F1..F4): the arm configuration is turned into a
real ``train_slam.py`` argv (not just recorded), the 120/140 checkpoint schedule
reaches the R3 probe, the publisher reads the frozen PF1 manifest, ``run``
refuses to reuse a dirty run directory (or starts a fresh attempt) and fails
non-zero when either child process dies.
"""
import argparse
import csv
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

BAG = ROOT / 'output/s6_iso/derived_w1.bag'
BAG_SHA256 = 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'
PREFLIGHT = ROOT / 'output/s6/tmr_preflight'
PACKAGE = PREFLIGHT / 'm1_budget_runner'
PACKAGE_RUNS = PACKAGE / 'runs'
PACKAGE_ATTEMPTS = PACKAGE / 'attempts'
BASE_CONFIG = ROOT / 'output/s6/tm4_ctl_s0/slam_cfg.json'
SAMPLING = ROOT / 'output/s6/tmr_r3b_delivery/sampling_manifest.json'
MANIFEST = PREFLIGHT / 'pf1_current_bag' / 'manifest.json'
RECORD_COVERAGE = PREFLIGHT / 'pf1_current_bag' / 'record_coverage.csv'
DATASET = ROOT / 'data/m3dgr'  # placeholder dataset path; overridable

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from utils.tmr_handshake import select_published_count  # noqa: E402

TARGETS_SEC = (120.0, 140.0)
HARD_LIMIT_SEC = 150.0
RATE = 1.0
SEED = 0

# Interpreter used inside the generated commands.  Override with TMR_PYTHON;
# otherwise prefer the ROS/gs_env interpreter when present, since train_slam.py
# and pf1_handshake.py need rospy and CUDA torch.
_GS_ENV_PYTHON = '/home/zcyf/anaconda3/envs/gs_env/bin/python'
PYTHON = (os.environ.get('TMR_PYTHON')
          or (_GS_ENV_PYTHON if os.path.exists(_GS_ENV_PYTHON) else sys.executable))
# The rosbag reader/publisher needs the ROS system interpreter (rosbag pulls in
# Cryptodome, which the training env does not provide).  Training keeps PYTHON.
PUBLISHER_PYTHON = (os.environ.get('TMR_PUBLISHER_PYTHON')
                    or ('/usr/bin/python3' if os.path.exists('/usr/bin/python3') else sys.executable))

DOMAINS = ('train40', 'cal21', 'hist60', 'recent_holdout_10s', 'cumulative_holdout')

# Camera intrinsics are fixed by --calib_yaml (320x240, fx~=303.9).  They are
# compared against the resolved calibration record, not against the raw argparse
# defaults that the calibration load overrides later.
CALIBRATION_KEYS = ('calib_yaml', 'fx', 'fy', 'cx', 'cy', 'img_width', 'img_height')


def _read_json(path):
    with open(path) as stream:
        return json.load(stream)


def load_bag_facts(preflight=PREFLIGHT):
    manifest = _read_json(preflight / 'pf1_current_bag' / 'manifest.json')
    with open(preflight / 'pf1_current_bag' / 'record_coverage.csv') as stream:
        rows = list(csv.DictReader(stream))
    prefix_end = int(manifest['startup_prefix']['end_record_index'])
    first = rows[prefix_end + 1]
    return dict(
        bag=str(BAG if BAG.exists() else preflight.parent.parent / 's6_iso/derived_w1.bag'),
        bag_sha256=manifest.get('bag_sha256') or BAG_SHA256,
        origin_sec=float(manifest['publication_origin_sec']),
        record_count=int(manifest['record_count']),
        prefix_last_index=prefix_end,
        prefix_end_progress_sec=float(manifest['startup_prefix']['prefix_end_progress_sec']),
        first_remaining_index=prefix_end + 1,
        first_remaining_progress_sec=float(first['bag_progress_sec']),
        last_remaining_progress_sec=float(rows[-1]['bag_progress_sec']),
        targets_sec=list(manifest.get('targets_sec') or TARGETS_SEC),
        manifest_path=str(MANIFEST),
        record_coverage_path=str(RECORD_COVERAGE),
    )


def published_window(facts, target_progress_sec, record_coverage_path=None):
    """Expected published records for one target, using the publisher's rule.

    The per-record index is the same frozen ``record_coverage.csv`` the run
    facts were built from.  ``select_published_count`` is the shared
    implementation used by ``pf1_handshake`` at runtime, so the expected count
    cannot silently drift from the records actually released.
    """
    path = Path(record_coverage_path or facts.get('record_coverage_path')
                or RECORD_COVERAGE)
    with open(path) as stream:
        rows = list(csv.DictReader(stream))
    total = int(facts['record_count'])
    if len(rows) != total:
        raise ValueError('record coverage rows %d != bag record count %d'
                         % (len(rows), total))
    prefix_count = int(facts['prefix_last_index']) + 1
    remaining = rows[prefix_count:]
    expected = select_published_count(
        prefix_count, (float(row['bag_progress_sec']) for row in remaining),
        float(target_progress_sec))
    return dict(
        schema='tmr-pf1-published-window-v1',
        target_progress_sec=float(target_progress_sec),
        prefix_count=prefix_count,
        full_bag_record_count=total,
        expected_published_total=int(expected),
        excluded_after_target=total - int(expected),
        last_published_index=(int(expected) - 1 if expected else None),
        first_excluded_index=(int(expected) if expected < total else None),
        first_excluded_progress_sec=(float(rows[expected]['bag_progress_sec'])
                                     if expected < total else None),
    )


def validate_target_schedule(targets):
    """Strictly increasing finite positive progress targets; [120,140] is valid."""
    previous = None
    for target in targets:
        value = float(target)
        if not math.isfinite(value) or value <= 0:
            raise ValueError('target must be a finite positive progress time: %r' % (target,))
        if previous is not None and value <= previous:
            raise ValueError('targets must be strictly increasing: %r' % (targets,))
        previous = value
    if not targets:
        raise ValueError('at least one target is required')
    return [float(t) for t in targets]


def deadline_ns(ready_ns, first_remaining_progress_sec, target_progress_sec,
                rate=RATE):
    return int(ready_ns) + int(round((float(target_progress_sec)
                                      - float(first_remaining_progress_sec)) / float(rate) * 1e9))


def build_release_plan(facts, run_id, targets_sec=TARGETS_SEC, rate=RATE,
                       hard_limit_sec=HARD_LIMIT_SEC):
    targets = validate_target_schedule(targets_sec)
    target = targets[-1]
    if (target - facts['first_remaining_progress_sec']) / rate > hard_limit_sec + 1e-9:
        raise ValueError('hard limit %s is earlier than the common deadline' % hard_limit_sec)
    return dict(
        schema='tmr-pf1-release-plan-v1',
        run_id=str(run_id),
        bag_path=facts['bag'],
        bag_sha256=facts['bag_sha256'],
        publication_origin_sec=facts['origin_sec'],
        rate=float(rate),
        target_progress_sec=float(target),
        hard_limit_sec=float(hard_limit_sec),
        prefix_last_index=facts['prefix_last_index'],
        prefix_end_progress_sec=facts['prefix_end_progress_sec'],
        first_remaining_index=facts['first_remaining_index'],
        first_remaining_progress_sec=facts['first_remaining_progress_sec'],
        last_remaining_progress_sec=facts['last_remaining_progress_sec'],
        deadline_definition='ready + (target_progress_sec - first_remaining_progress_sec)/rate',
        provenance_semantics='record-level bag boundary; message-internal source composition unknown',
    )


def build_r3_manifest(facts, run_id, targets_sec=TARGETS_SEC):
    sampling = _read_json(SAMPLING)
    train40 = sampling['train40']
    cal21 = [e['image_md5'] for e in sampling['cal21']]
    hist60 = sampling['hist60']
    holdout = sampling.get('frozen_holdout_md5s', [])
    targets = validate_target_schedule(targets_sec)
    return dict(
        schema='tmr-r3b-manifest-v1',
        target_progress_sec=float(targets[-1]),
        targets_sec=targets,
        # R3Probe reads this key to schedule the snapshot checkpoints.  Without
        # it the probe only fires at target_progress_sec, so the 120 snapshot
        # would never be captured.
        checkpoint_targets_sec=targets,
        wall_budget_sec=HARD_LIMIT_SEC,
        frozen_train_md5s=train40,
        cal21_md5s=cal21,
        hist60_md5s=hist60,
        frozen_holdout_md5s=holdout,
        mapping=dict(
            scope='bag_record',
            publication_origin_sec=facts['origin_sec'],
            topic_offsets_sec={'rgb': 0.0, 'odom': 0.0, 'cloud': 0.0},
            bag_run_id=str(run_id),
            bag_sha256=facts['bag_sha256'],
        ),
        evidence_kind='record-level bag boundary; message-internal source composition unknown',
        support_domain_sources=dict(
            train40='output/s6/tmr_r3b_delivery/sampling_manifest.json:train40',
            cal21='output/s6/tmr_r3b_delivery/sampling_manifest.json:cal21',
            hist60='output/s6/tmr_r3b_delivery/sampling_manifest.json:hist60',
            recent_holdout_10s='actual arrived test-split RGB within [target-10,target]',
            cumulative_holdout='actual arrived test-split RGB with progress<=target',
        ),
    )


def support_domains(facts, targets_sec=TARGETS_SEC):
    targets = validate_target_schedule(targets_sec)
    target = float(targets[-1])
    return dict(schema='tmr-m1-support-domains-v1', target_progress_sec=target,
                targets_sec=targets,
                domains=[
                    dict(name='train40', denominator=40,
                         source='frozen sampling_manifest',
                         coverage='ON actual already-left-window frames that hit a frozen train40 identity; '
                                  'numerator = those with a valid first/exit triple'),
                    dict(name='cal21', denominator=21, source='frozen sampling_manifest',
                         coverage='same rule as train40 on the frozen cal21 identities'),
                    dict(name='hist60', denominator=60, source='frozen sampling_manifest',
                         coverage='same rule as train40 on the frozen hist60 identities'),
                    dict(name='recent_holdout_10s', denominator=None,
                         source='actual test-split RGB arrived in [%.3f,%.3f]' % (target - 10., target),
                         empty_policy='record empty; never substitute an identity'),
                    dict(name='cumulative_holdout', denominator=None,
                         source='actual test-split RGB arrived with progress<=%.3f' % target,
                         empty_policy='record empty; never substitute an identity'),
                ])


def arm_overrides():
    """Declared, explicit overrides of the frozen T-M4 control config.

    Every key is a real ``train_slam.py`` argparse dest (the parity test proves
    it).  The old quality-eval paths are explicitly switched OFF; the baseline
    point-cloud/depth/dedup/dynamic-mask/publishing settings are preserved; both
    arms share FrameLifecycle and the frame-identity probe.
    """
    return dict(
        seed=SEED,
        window_size=32,
        opacity_reset_value=0.1,
        size_prune_from_iter=3000,
        # old per-iteration quality eval off
        test_iterations=[999999999],
        # old prequential quality eval off (and its run label)
        prequential_eval=False,
        prequential_run_id='',
        # old wall-clock quality eval off
        eval_wall_sec=None,
        # GS-S4 baseline: use the reviewed element-wise-equivalent exact
        # vectorized dedup (69/69 evidence in GS-S3), no --loop_dedup.
        use_exact_vectorized_dedup=True,
        # baseline dynamic mask + publishing preserved
        dynamic_mask_from_depth=True,
        dynamic_mask_from_residual=True,
        publish_dynamic_voxels=True,
        dynamic_voxel_frame_id='camera_init',
        # budget diagnostic does not record a replay tree (declared override)
        record_replay_dir='',
        # shared across both arms
        frame_lifecycle_csv=True,
        frame_identity_probe_path='frame_identity_probe.jsonl',
        final_reeval=True,
        eval_frames_csv=True,
        eval_full_window=True,
        eval_skip_lpips=True,
    )


def arm_configs(base=None):
    base = _read_json(BASE_CONFIG) if base is None else dict(base)
    base.update(arm_overrides())
    return base


def _arm_paths(run_id, runs_root=PACKAGE_RUNS):
    run_dir = Path(runs_root) / run_id
    return dict(
        run_dir=run_dir,
        model_dir=run_dir / 'model',
        out_dir=run_dir,
        ready_dir=run_dir / 'ready',
        r4_dir=run_dir / 'r4',
        r3_manifest=run_dir / 'r3_manifest.json',
        bag_provenance=run_dir / 'bag_provenance.jsonl',
        release_plan=run_dir / 'release_plan.json',
        config=run_dir / 'slam_cfg.json',
        log=run_dir / 'runner.log',
    )


def _arm_cfg(paths, run_id, cfg, dataset):
    arm_cfg = dict(cfg)
    arm_cfg.update(
        model_path=str(paths['model_dir']),
        source_path=str(dataset),
        tmr_r4_dir=str(paths['r4_dir']),
        tmr_handshake_dir=str(paths['ready_dir']),
        tmr_handshake_run_id=run_id,
        bag_provenance_file=str(paths['bag_provenance']),
        tmr_release_plan=str(paths['release_plan']),
        frame_lifecycle_run_id=run_id,
        frame_identity_probe_run_id=run_id,
    )
    return arm_cfg


def write_armed_runs(run_ids, cfg, facts, dataset, targets, runs_root):
    written = {}
    for run_id in run_ids:
        paths = _arm_paths(run_id, runs_root)
        for key in ('model_dir', 'out_dir', 'ready_dir', 'r4_dir'):
            paths[key].mkdir(parents=True, exist_ok=True)
        plan = build_release_plan(facts, run_id, targets)
        paths['release_plan'].write_text(json.dumps(plan, indent=2, sort_keys=True) + '\n')
        arm_cfg = _arm_cfg(paths, run_id, cfg, dataset)
        if run_id.startswith('on'):
            manifest = build_r3_manifest(facts, run_id, targets)
            paths['r3_manifest'].write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
            arm_cfg['tmr_r3_manifest'] = str(paths['r3_manifest'])
        paths['config'].write_text(json.dumps(arm_cfg, indent=2, sort_keys=True) + '\n')
        written[run_id] = {k: str(v) for k, v in paths.items() if k != 'log'}
    return written


def prepare(run_ids=('off_s0', 'on_s0'), dataset=DATASET, targets_sec=TARGETS_SEC,
            package=None):
    package = Path(package or PACKAGE)
    facts = load_bag_facts()
    targets = validate_target_schedule(targets_sec)
    package.mkdir(parents=True, exist_ok=True)
    cfg = arm_configs()
    written = write_armed_runs(run_ids, cfg, facts, dataset, targets, package / 'runs')
    (package / 'support_domains.json').write_text(
        json.dumps(support_domains(facts, targets), indent=2, sort_keys=True) + '\n')
    (package / 'bag_facts.json').write_text(json.dumps(facts, indent=2, sort_keys=True) + '\n')
    commands = build_commands(written, facts, dataset)
    (package / 'commands.json').write_text(json.dumps(commands, indent=2, sort_keys=True) + '\n')
    prepare_report = dict(schema='tmr-m1-budget-runner-prepare-v1',
                          run_ids=list(run_ids), facts=facts, commands=commands,
                          support_domains=support_domains(facts, targets))
    (package / 'prepare.json').write_text(json.dumps(prepare_report, indent=2, sort_keys=True) + '\n')
    return prepare_report


def _train_command(dataset, paths, cfg, run_id):
    """Explicit argv derived from the arm configuration (not just recorded).

    Only keys the parity test can prove identical to the declared arm config are
    emitted; argparse defaults that already match the frozen T-M4 base are left
    alone.  Boolean flags are always explicit so a stored config cannot silently
    diverge from what the process actually sees.
    """
    cmd = [PYTHON, str(ROOT / 'train_slam.py'),
           '-s', str(dataset), '-m', str(paths['model_dir']),
           '--calib_yaml', str(cfg.get('calib_yaml') or 'config/pinhole_m3dgr.yaml'),
           '--seed', str(cfg['seed']),
           '--window_size', str(cfg['window_size']),
           '--opacity_reset_value', str(cfg['opacity_reset_value']),
           '--size_prune_from_iter', str(cfg['size_prune_from_iter'])]
    cmd += ['--test_iterations'] + [str(v) for v in cfg['test_iterations']]
    if not cfg['use_exact_vectorized_dedup']:
        cmd += ['--loop_dedup']
    for flag, key in (('--dynamic_mask_from_depth', 'dynamic_mask_from_depth'),
                      ('--dynamic_mask_from_residual', 'dynamic_mask_from_residual'),
                      ('--publish_dynamic_voxels', 'publish_dynamic_voxels')):
        if cfg[key]:
            cmd += [flag]
    if cfg['dynamic_voxel_frame_id']:
        cmd += ['--dynamic_voxel_frame_id', str(cfg['dynamic_voxel_frame_id'])]
    if cfg['frame_lifecycle_csv']:
        cmd += ['--frame_lifecycle_csv']
    if cfg['frame_lifecycle_run_id']:
        cmd += ['--frame_lifecycle_run_id', str(cfg['frame_lifecycle_run_id'])]
    if cfg['frame_identity_probe_path']:
        cmd += ['--frame_identity_probe_path', str(cfg['frame_identity_probe_path'])]
    if cfg['frame_identity_probe_run_id']:
        cmd += ['--frame_identity_probe_run_id', str(cfg['frame_identity_probe_run_id'])]
    if cfg['prequential_run_id']:
        cmd += ['--prequential_run_id', str(cfg['prequential_run_id'])]
    if cfg['record_replay_dir']:
        cmd += ['--record_replay_dir', str(cfg['record_replay_dir'])]
    if cfg['eval_wall_sec']:
        cmd += ['--eval_wall_sec'] + [str(v) for v in cfg['eval_wall_sec']]
    for flag in ('final_reeval', 'eval_frames_csv', 'eval_full_window', 'eval_skip_lpips'):
        if cfg[flag]:
            cmd += ['--' + flag]
    cmd += ['--tmr_r4_dir', str(paths['r4_dir']),
            '--tmr_handshake_dir', str(paths['ready_dir']),
            '--tmr_handshake_run_id', run_id,
            '--bag_provenance_file', str(paths['bag_provenance']),
            '--tmr_release_plan', str(paths['release_plan'])]
    if cfg.get('tmr_r3_manifest'):
        cmd += ['--tmr_r3_manifest', str(cfg['tmr_r3_manifest'])]
    return cmd


def build_commands(written, facts, dataset):
    commands = {'schema': 'tmr-m1-budget-runner-commands-v1',
                'dataset': str(dataset),
                'publisher': {}, 'train': {}, 'paths': {}}
    for run_id, paths in written.items():
        cfg = _read_json(Path(paths['config']))
        pub = [PUBLISHER_PYTHON, str(ROOT / 'scripts/pf1_handshake.py'),
               '--bag', facts['bag'],
               '--manifest', facts.get('manifest_path') or str(MANIFEST),
               '--bag-sha256', facts['bag_sha256'],
               '--run-id', run_id,
               '--out-dir', paths['out_dir'],
               '--ready-dir', paths['ready_dir'],
               '--provenance-file', paths['bag_provenance'],
               '--rate', str(RATE),
               '--target-progress', str(TARGETS_SEC[-1]),
               '--hard-limit', str(HARD_LIMIT_SEC)]
        train = _train_command(dataset, {k: Path(v) for k, v in paths.items()}, cfg, run_id)
        commands['publisher'][run_id] = pub
        commands['train'][run_id] = train
        commands['paths'][run_id] = dict(paths)
    return commands


def dry_run(package=PACKAGE):
    facts = _read_json(package / 'bag_facts.json')
    checks = []
    for run_id in ('off_s0', 'on_s0'):
        paths = _arm_paths(run_id, Path(package) / 'runs')
        plan = _read_json(paths['release_plan'])
        target = float(plan['target_progress_sec'])
        first = float(plan['first_remaining_progress_sec'])
        assert math.isclose(first, facts['first_remaining_progress_sec'], rel_tol=0, abs_tol=1e-9)
        assert target == max(TARGETS_SEC)
        ready = 1_000_000_000
        expected = ready + int(round((target - first) / RATE * 1e9))
        assert deadline_ns(ready, first, target, RATE) == expected
        assert plan['first_remaining_index'] == facts['first_remaining_index']
        checks.append(dict(run_id=run_id, target=target, first_remaining=first,
                           deadline_offset_sec=(target - first) / RATE,
                           r3=bool(paths['r3_manifest'].exists())))
    on = _read_json(Path(package) / 'runs/on_s0/r3_manifest.json')
    assert on['mapping']['scope'] == 'bag_record'
    assert on['mapping']['bag_sha256'] == facts['bag_sha256']
    assert on['wall_budget_sec'] == HARD_LIMIT_SEC
    assert list(on['checkpoint_targets_sec']) == [120.0, 140.0]
    validate_target_schedule(on['targets_sec'])
    commands = _read_json(Path(package) / 'commands.json')
    for run_id, pub in commands['publisher'].items():
        assert '--manifest' in pub, 'publisher must read the frozen PF1 manifest'
        assert pub[pub.index('--manifest') + 1] == (facts.get('manifest_path') or str(MANIFEST))
    domains = {d['name'] for d in _read_json(package / 'support_domains.json')['domains']}
    assert domains == set(DOMAINS)
    result = dict(schema='tmr-m1-budget-runner-dryrun-v1', ok=True, checks=checks,
                  checkpoint_targets_sec=[120.0, 140.0],
                  publisher_manifest=(facts.get('manifest_path') or str(MANIFEST)))
    (Path(package) / 'dry_run.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def residual_artifacts(paths):
    """Run artifacts that must never be silently reused by a second attempt."""
    found = []
    ready = Path(paths['ready_dir'])
    if (ready / 'ready.json').exists():
        found.append(str(ready / 'ready.json'))
    if ready.exists():
        found.extend(str(p) for p in sorted(ready.glob('*')) if p.name != 'ready.json')
    prov = Path(paths['bag_provenance'])
    if prov.exists() and prov.stat().st_size > 0:
        found.append(str(prov))
    for key in ('r4_dir', 'model_dir'):
        directory = Path(paths[key])
        if directory.exists() and any(directory.iterdir()):
            found.append(str(directory))
    return found


def handshake_report_status(paths, expected_published_total):
    """Validate the publisher report; rc==0 alone is not a successful release.

    Missing reports, an incomplete/failed phase, an unreleased input or a
    published count that differs from the frozen bag record count all fail.
    """
    report_path = Path(paths['out_dir']) / 'handshake_report.json'
    expected = int(expected_published_total)
    if not report_path.exists():
        return dict(ok=False, report_path=str(report_path),
                    reason='missing handshake_report.json', expected_published_total=expected)
    try:
        report = _read_json(report_path)
    except Exception as exc:
        return dict(ok=False, report_path=str(report_path),
                    reason='unreadable handshake_report.json: %s' % exc,
                    expected_published_total=expected)
    checks = dict(
        phase_complete=report.get('phase') == 'complete',
        failure_clear=report.get('failure') in (None, ''),
        released=report.get('released') is True,
        published_total_matches=report.get('published_total') == expected,
    )
    reason = None if all(checks.values()) else '; '.join(
        key for key, passed in checks.items() if not passed)
    return dict(ok=all(checks.values()), report_path=str(report_path),
                checks=checks, phase=report.get('phase'), failure=report.get('failure'),
                released=report.get('released'), published_total=report.get('published_total'),
                expected_published_total=expected, reason=reason)


def materialize_attempt(package, run_ids, facts, dataset, nonce=None):
    nonce = nonce or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    runs_root = Path(package) / 'attempts' / ('attempt_' + nonce)
    written = write_armed_runs(run_ids, arm_configs(), facts, dataset,
                               validate_target_schedule(TARGETS_SEC), runs_root)
    commands = build_commands(written, facts, dataset)
    commands['attempt_root'] = str(runs_root)
    commands['nonce'] = nonce
    return commands


def _default_launch(command, cwd):
    return subprocess.Popen(command, cwd=cwd)


def _stop(process, wait_timeout=10.0):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=wait_timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def supervise(publisher, train, *, poll_interval=0.05, sleep=time.sleep,
              max_polls=None):
    """Watch both children; a non-zero exit stops the other and fails the arm.

    Publisher rc==0 means it finished releasing the frozen input; the backend may
    legitimately keep finishing, so that is not itself a failure.  Any non-zero
    return code on either side is a failure and the other process is stopped.
    """
    polls = 0
    while True:
        polls += 1
        pub_rc = publisher.poll()
        trn_rc = train.poll()
        if pub_rc is not None and pub_rc != 0:
            _stop(train)
            return dict(publisher_rc=pub_rc, train_rc=train.returncode,
                        status='publisher_failed', polls=polls)
        if trn_rc is not None:
            _stop(publisher)
            status = 'ok' if trn_rc == 0 else 'train_failed'
            if pub_rc not in (0, None):
                status = 'publisher_failed'
            return dict(publisher_rc=publisher.returncode, train_rc=trn_rc,
                        status=status, polls=polls)
        if max_polls is not None and polls >= max_polls:
            _stop(publisher)
            _stop(train)
            return dict(publisher_rc=publisher.returncode, train_rc=train.returncode,
                        status='timeout', polls=polls)
        sleep(poll_interval)


def run(package=PACKAGE, execute=False, arm=None, new_attempt=False,
        _launch=None, _sleep=time.sleep, _max_polls=None):
    if not execute:
        raise SystemExit('refusing to start a GPU run without --execute')
    package = Path(package)
    commands = _read_json(package / 'commands.json')
    run_ids = [arm] if arm else list(commands['publisher'])
    for run_id in run_ids:
        if run_id not in commands['publisher']:
            raise SystemExit('unknown arm %r' % run_id)
    if new_attempt:
        commands = materialize_attempt(package, run_ids, load_bag_facts(),
                                       commands.get('dataset') or str(DATASET))
    paths_by_run = commands['paths']
    if not new_attempt:
        for run_id in run_ids:
            residual = residual_artifacts(paths_by_run[run_id])
            if residual:
                raise SystemExit(
                    'refusing to reuse dirty run dir %s; residual artifacts: %s. '
                    'Preserve them and start a fresh attempt with --new-attempt.'
                    % (paths_by_run[run_id]['run_dir'], residual))
    launch = _launch or _default_launch
    facts = load_bag_facts()
    expected_published_total = int(facts['record_count'])
    results = {}
    failed = False
    for run_id in run_ids:
        publisher = launch(commands['publisher'][run_id], str(ROOT))
        train = launch(commands['train'][run_id], str(ROOT))
        outcome = supervise(publisher, train, sleep=_sleep, max_polls=_max_polls)
        handshake = handshake_report_status(paths_by_run[run_id], expected_published_total)
        outcome['run_id'] = run_id
        outcome['handshake'] = handshake
        if outcome['status'] == 'ok' and not handshake['ok']:
            outcome['status'] = 'handshake_invalid'
        results[run_id] = outcome
        if outcome['status'] != 'ok':
            failed = True
        # Always keep a per-arm record so a later single-arm invocation cannot
        # silently erase the other arm's result.
        (package / ('run_result_%s.json' % run_id)).write_text(json.dumps(
            dict(schema='tmr-m1-budget-run-result-v1', execute=True,
                 new_attempt=bool(new_attempt), arms={run_id: outcome},
                 ok=outcome['status'] == 'ok'), indent=2, sort_keys=True) + '\n')
    root_path = package / 'run_result.json'
    previous = {}
    if root_path.exists():
        try:
            previous = _read_json(root_path).get('arms') or {}
        except Exception:
            previous = {}
    aggregate = dict(previous)
    aggregate.update(results)
    result = dict(schema='tmr-m1-budget-run-result-v1', execute=True,
                  new_attempt=bool(new_attempt), arms=aggregate,
                  ok=all(arm.get('status') == 'ok' for arm in aggregate.values()),
                  aggregate=True)
    root_path.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('mode', choices=('prepare', 'dry-run', 'run'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--dataset', default=str(DATASET))
    parser.add_argument('--arm', default='')
    parser.add_argument('--new-attempt', action='store_true',
                        help='run: preserve a dirty run dir and write a fresh '
                             'attempt under attempts/ instead of refusing.')
    parser.add_argument('--execute', action='store_true',
                        help='Allow the run mode to actually start ROS/CUDA processes.')
    args = parser.parse_args(argv)
    exit_code = 0
    if args.mode == 'prepare':
        report = prepare(dataset=args.dataset, package=Path(args.package))
    elif args.mode == 'dry-run':
        report = dry_run(Path(args.package))
    else:
        report = run(Path(args.package), execute=args.execute, arm=args.arm or None,
                     new_attempt=args.new_attempt)
        exit_code = 0 if report['ok'] else 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
