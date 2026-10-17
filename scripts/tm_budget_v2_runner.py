#!/usr/bin/env python3
"""M2V budget runner (v2): fixed source split, terminal endpoint, OFF/ON seed 0.

``prepare`` reads the one-pass identity index and freezes both arms with the same
``--tmr_identity_split`` manifest.  The only quality difference is the ON R3
manifest, which carries the v2 probe40 list and ``terminal_snapshot=true``.
``dry-run`` re-parses the generated real argv and checks parity.  ``run`` still
refuses to start without ``--execute``; nothing here starts a GPU/ROS process.
"""
import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402

PREFLIGHT = ROOT / 'output/s6/tmr_preflight'
PACKAGE = PREFLIGHT / 'm2v'
IDENTITY_DIR = PACKAGE / 'identity'
SCHEMA_PREPARE = 'tmr-m2v-budget-runner-prepare-v1'
TARGETS_SEC = (120.0, 140.0)
DATASET = ROOT  # existing repository directory used as the v2 live label
IGNORED_PARITY_KEYS = {'model_path', 'source_path', 'tmr_r3_manifest', 'tmr_r4_dir',
                       'tmr_handshake_dir', 'tmr_handshake_run_id', 'bag_provenance_file',
                       'tmr_release_plan', 'tmr_identity_split', 'fx', 'fy', 'cx', 'cy',
                       'img_width', 'img_height'}


def _read_json(path):
    with open(path) as stream:
        return json.load(stream)


def _sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path):
    return _sha256_bytes(Path(path).read_bytes())


def validate_frozen_identity(identity, probe, facts, identity_path):
    """Fail closed when identity provenance or the probe list drifted."""
    if identity.get('bag_sha256') != facts.get('bag_sha256'):
        raise ValueError('identity bag_sha256 does not match bag_facts')
    try:
        identity_origin = float(identity['publication_origin_sec'])
        facts_origin = float(facts['origin_sec'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('identity/facts publication origin is missing')
    if not math.isclose(identity_origin, facts_origin, rel_tol=0., abs_tol=1e-9):
        raise ValueError('identity publication_origin_sec does not match bag_facts')
    if not Path(identity_path).is_file():
        raise ValueError('identity manifest file does not exist: %s' % identity_path)
    records = {}
    for row in identity.get('records') or []:
        records[int(row['record_index'])] = row
    selected = probe.get('selected') or []
    if int(probe.get('selected_count', -1)) != len(selected):
        raise ValueError('probe selected_count does not match selected list')
    for entry in selected:
        index = int(entry['record_index'])
        row = records.get(index)
        if row is None:
            raise ValueError('probe record %d is not in the identity manifest' % index)
        if row.get('image_md5') != entry.get('image_md5'):
            raise ValueError('probe record %d image_md5 mismatch' % index)
        if row.get('split') != 'train' or row.get('ambiguous') or not row.get('eligible'):
            raise ValueError('probe record %d is not an eligible train identity' % index)
    selected_hash = _sha256_bytes(json.dumps(
        [(entry['image_md5'], int(entry['record_index'])) for entry in selected],
        separators=(',', ':')).encode('utf-8'))
    if probe.get('selected_sha256') != selected_hash:
        raise ValueError('probe selected_sha256 does not match the selected list')
    return dict(identity_split_sha256=_sha256_file(identity_path),
                probe_selected_sha256=selected_hash)


def _train_effective_args(flags):
    """Parse the real train_slam argparse block to verify generated argv."""
    from argparse import ArgumentParser
    from arguments import ModelParams, OptimizationParams, PipelineParams
    import os
    src = (ROOT / 'train_slam.py').read_text().splitlines()
    start = next(i for i, line in enumerate(src)
                 if line.strip().startswith('parser = ArgumentParser'))
    end = next(i for i, line in enumerate(src) if 'args = parser.parse_args' in line)
    region = '\n'.join((line[4:] if line.startswith('    ') else line)
                       for line in src[start:end + 1])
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


def load_frozen_inputs(package=PACKAGE):
    identity_dir = Path(package) / 'identity'
    identity = _read_json(identity_dir / 'identity_split.json')
    probe = _read_json(identity_dir / 'probe40.json')
    if identity.get('schema') != 'tmr-v2-identity-split-v1':
        raise ValueError('unsupported identity manifest schema')
    if probe.get('schema') != 'tmr-v2-probe40-v1':
        raise ValueError('unsupported probe schema')
    return identity, probe


def _arm_paths(run_id, runs_root):
    run_dir = Path(runs_root) / run_id
    return dict(run_dir=run_dir, model_dir=run_dir / 'model', out_dir=run_dir,
                ready_dir=run_dir / 'ready', r4_dir=run_dir / 'r4',
                r3_manifest=run_dir / 'r3_manifest.json',
                bag_provenance=run_dir / 'bag_provenance.jsonl',
                release_plan=run_dir / 'release_plan.json',
                config=run_dir / 'slam_cfg.json', log=run_dir / 'runner.log')


def build_r3_manifest(facts, run_id, probe, identity, targets_sec=TARGETS_SEC):
    sampling = _read_json(ROOT / 'output/s6/tmr_r3b_delivery/sampling_manifest.json')
    selected = probe['selected']
    train_ids = [entry['image_md5'] for entry in selected]
    if len(train_ids) != len(set(train_ids)):
        raise ValueError('probe40 contains duplicate image_md5 identities')
    cal21 = [entry['image_md5'] for entry in sampling.get('cal21', [])]
    hist60 = list(sampling.get('hist60', []))
    counts = identity.get('counts', {})
    hist60_applicability = dict(train=counts.get('hist60_train'),
                                test=counts.get('hist60_test'))
    holdout = list(sampling.get('frozen_holdout_md5s', []))
    targets = base.validate_target_schedule(targets_sec)
    identity_path = Path(identity.get('_manifest_path')
                         or (PREFLIGHT / 'm2v/identity/identity_split.json'))
    return dict(
        schema='tmr-r3b-manifest-v2',
        target_progress_sec=float(targets[-1]),
        targets_sec=targets,
        checkpoint_targets_sec=targets,
        wall_budget_sec=base.HARD_LIMIT_SEC,
        terminal_snapshot=True,
        terminal_watermark='actual consumed progress at capture; never target 140',
        frozen_train_md5s=train_ids,
        train40_source='identity/probe40.json selected (quality-blind, segment hash)',
        train40_selected_count=len(train_ids),
        expected_train40=len(train_ids),
        cal21_md5s=cal21,
        hist60_md5s=hist60,
        hist60_split_applicability=hist60_applicability,
        frozen_holdout_md5s=holdout,
        identity_split_manifest=str(identity_path),
        identity_split_sha256=_sha256_file(identity_path),
        probe_selected_sha256=probe.get('selected_sha256'),
        mapping=dict(
            scope='bag_record',
            publication_origin_sec=facts['origin_sec'],
            topic_offsets_sec={'rgb': 0.0, 'odom': 0.0, 'cloud': 0.0},
            bag_run_id=str(run_id),
            bag_sha256=facts['bag_sha256']),
        evidence_kind='record-level bag boundary; message-internal source composition unknown',
        support_domain_sources=dict(
            train40='identity/probe40.json selected list; denominator=selected_count',
            cal21='old frozen CAL21 identities; new split applicability reported',
            hist60='old frozen HIST60 identities; new split applicability reported',
            recent_holdout_10s='actual test-split RGB in [actual terminal watermark-10, watermark]',
            cumulative_holdout='actual test-split RGB with progress<=actual terminal watermark',
            terminal='actual admitted watermark, independent of 120/140 barriers'),
    )


def support_domains(facts, probe, identity=None, targets_sec=TARGETS_SEC):
    targets = base.validate_target_schedule(targets_sec)
    selected_count = len(probe['selected'])
    counts = (identity or {}).get('counts', {})
    hist60_train = counts.get('hist60_train')
    hist60_test = counts.get('hist60_test')
    return dict(
        schema='tmr-m2v-support-domains-v1',
        target_progress_sec=float(targets[-1]),
        targets_sec=targets,
        terminal_endpoint=dict(
            kind='terminal', watermark='actual consumed progress at capture',
            not_target_140=True, strict_quality_adopt='false when overrun_contaminated'),
        domains=[
            dict(name='train40', denominator=selected_count,
                 source='identity/probe40.json selected list',
                 coverage='ON actual left-window frozen train identities with valid first/exit/terminal'),
            dict(name='cal21', denominator=21, source='old frozen sampling_manifest',
                 coverage='old identity retained; new split applicability reported, never forced train'),
            dict(name='hist60', denominator=60, source='old frozen sampling_manifest',
                 split_applicability=dict(train=hist60_train, test=hist60_test),
                 coverage='old identity retained; ordinal split applicability reported '
                          '(train identities measurable; test identities are holdout only), '
                          'never forced to test'),
            dict(name='recent_holdout_10s', denominator=None,
                 source='actual test-split RGB in [actual terminal watermark-10, watermark]',
                 empty_policy='record empty; never substitute'),
            dict(name='cumulative_holdout', denominator=None,
                 source='actual test-split RGB with progress<=actual terminal watermark',
                 empty_policy='record empty; never substitute'),
        ])


def _arm_cfg(paths, run_id, cfg, dataset, identity_manifest):
    arm_cfg = dict(cfg)
    arm_cfg.update(
        model_path=str(paths['model_dir']), source_path=str(dataset),
        tmr_r4_dir=str(paths['r4_dir']), tmr_handshake_dir=str(paths['ready_dir']),
        tmr_handshake_run_id=run_id, bag_provenance_file=str(paths['bag_provenance']),
        tmr_release_plan=str(paths['release_plan']),
        tmr_identity_split=str(identity_manifest),
        tmr_time_alignment_mode='recv',
        frame_lifecycle_run_id=run_id, frame_identity_probe_run_id=run_id)
    return arm_cfg


def write_armed_runs(run_ids, cfg, facts, dataset, targets, runs_root, probe, identity):
    written = {}
    for run_id in run_ids:
        paths = _arm_paths(run_id, runs_root)
        for key in ('model_dir', 'out_dir', 'ready_dir', 'r4_dir'):
            paths[key].mkdir(parents=True, exist_ok=True)
        plan = base.build_release_plan(facts, run_id, targets)
        paths['release_plan'].write_text(json.dumps(plan, indent=2, sort_keys=True) + '\n')
        arm_cfg = _arm_cfg(paths, run_id, cfg, dataset, identity['_manifest_path'])
        if run_id.startswith('on'):
            manifest = build_r3_manifest(facts, run_id, probe, identity, targets)
            paths['r3_manifest'].write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
            arm_cfg['tmr_r3_manifest'] = str(paths['r3_manifest'])
        paths['config'].write_text(json.dumps(arm_cfg, indent=2, sort_keys=True) + '\n')
        written[run_id] = {k: str(v) for k, v in paths.items() if k != 'log'}
    return written


def _train_command(dataset, paths, cfg, run_id):
    cmd = base._train_command(dataset, paths, cfg, run_id)
    cmd += ['--tmr_identity_split', str(cfg['tmr_identity_split'])]
    if cfg.get('tmr_time_alignment_mode'):
        cmd += ['--tmr_time_alignment_mode', str(cfg['tmr_time_alignment_mode'])]
    return cmd


def build_commands(written, facts, dataset):
    commands = {'schema': 'tmr-m2v-budget-runner-commands-v1',
                'dataset': str(dataset), 'publisher': {}, 'train': {}, 'paths': {}}
    for run_id, paths in written.items():
        cfg = _read_json(Path(paths['config']))
        pub = [base.PUBLISHER_PYTHON, str(ROOT / 'scripts/pf1_handshake.py'),
               '--bag', facts['bag'],
               '--manifest', facts.get('manifest_path') or str(base.MANIFEST),
               '--bag-sha256', facts['bag_sha256'], '--run-id', run_id,
               '--out-dir', paths['out_dir'], '--ready-dir', paths['ready_dir'],
               '--provenance-file', paths['bag_provenance'],
               '--rate', str(base.RATE), '--target-progress', str(TARGETS_SEC[-1]),
               '--hard-limit', str(base.HARD_LIMIT_SEC)]
        commands['publisher'][run_id] = pub
        commands['train'][run_id] = _train_command(
            dataset, {k: Path(v) for k, v in paths.items()}, cfg, run_id)
        commands['paths'][run_id] = dict(paths)
    return commands


def prepare(run_ids=('off_s0', 'on_s0'), dataset=DATASET,
            targets_sec=TARGETS_SEC, package=PACKAGE):
    package = Path(package)
    facts = base.load_bag_facts()
    targets = base.validate_target_schedule(targets_sec)
    identity, probe = load_frozen_inputs(package)
    identity_path = package / 'identity/identity_split.json'
    hashes = validate_frozen_identity(identity, probe, facts, identity_path)
    identity['_manifest_path'] = str(identity_path)
    package.mkdir(parents=True, exist_ok=True)
    cfg = base.arm_configs()
    written = write_armed_runs(run_ids, cfg, facts, dataset, targets,
                               package / 'runs', probe, identity)
    support = support_domains(facts, probe, identity, targets)
    (package / 'support_domains.json').write_text(
        json.dumps(support, indent=2, sort_keys=True) + '\n')
    (package / 'bag_facts.json').write_text(json.dumps(facts, indent=2, sort_keys=True) + '\n')
    commands = build_commands(written, facts, dataset)
    (package / 'commands.json').write_text(json.dumps(commands, indent=2, sort_keys=True) + '\n')
    report = dict(schema=SCHEMA_PREPARE, run_ids=list(run_ids), facts=facts,
                  commands=commands, support_domains=support,
                  identity_manifest=str(identity_path),
                  probe_manifest=str(package / 'identity/probe40.json'),
                  identity_split_sha256=hashes['identity_split_sha256'],
                  probe_selected_sha256=hashes['probe_selected_sha256'],
                  probe_selected_count=len(probe['selected']),
                  deadline_offset_sec=(float(targets[-1])
                                       - float(facts['first_remaining_progress_sec']))
                                      / float(base.RATE))
    (package / 'prepare.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    return report


def dry_run(package=PACKAGE):
    package = Path(package)
    facts = _read_json(package / 'bag_facts.json')
    commands = _read_json(package / 'commands.json')
    identity, probe = load_frozen_inputs(package)
    hashes = validate_frozen_identity(identity, probe, facts,
                                      package / 'identity/identity_split.json')
    checks = []
    for run_id in ('off_s0', 'on_s0'):
        paths = _arm_paths(run_id, package / 'runs')
        plan = _read_json(paths['release_plan'])
        self_ok = math.isclose(float(plan['first_remaining_progress_sec']),
                               float(facts['first_remaining_progress_sec']),
                               rel_tol=0, abs_tol=1e-9)
        if not self_ok:
            raise AssertionError('release plan first progress mismatch')
        effective = _train_effective_args(commands['train'][run_id][2:])
        arm_cfg = _read_json(paths['config'])
        if effective['tmr_identity_split'] != arm_cfg['tmr_identity_split']:
            raise AssertionError('%s identity split argv mismatch' % run_id)
        if effective.get('tmr_time_alignment_mode') != 'recv':
            raise AssertionError('%s explicit recv argv not effective: %r'
                                 % (run_id, effective.get('tmr_time_alignment_mode')))
        mismatch = {key: {'arm': arm_cfg[key], 'effective': effective[key]}
                    for key in arm_cfg if key in effective
                    and key not in IGNORED_PARITY_KEYS
                    and effective[key] != arm_cfg[key]}
        if mismatch:
            raise AssertionError('%s config parity mismatch: %s' % (run_id, mismatch))
        checks.append(dict(run_id=run_id, deadline_offset_sec=(
            float(plan['target_progress_sec']) - float(plan['first_remaining_progress_sec']))
            / float(plan['rate']), identity_split=arm_cfg['tmr_identity_split'],
            time_alignment_mode=effective['tmr_time_alignment_mode'],
            r3=bool(paths['r3_manifest'].exists())))
    on_cfg = _read_json(package / 'runs/on_s0/slam_cfg.json')
    off_cfg = _read_json(package / 'runs/off_s0/slam_cfg.json')
    on_r3 = _read_json(package / 'runs/on_s0/r3_manifest.json')
    if on_cfg['tmr_identity_split'] != off_cfg['tmr_identity_split']:
        raise AssertionError('arms use different identity manifests')
    if on_r3.get('identity_split_manifest') != on_cfg['tmr_identity_split']:
        raise AssertionError('ON R3 manifest identity path differs from the arm config')
    if on_r3.get('identity_split_sha256') != hashes['identity_split_sha256']:
        raise AssertionError('ON R3 identity_split_sha256 does not match the real file')
    if on_r3.get('probe_selected_sha256') != hashes['probe_selected_sha256']:
        raise AssertionError('ON R3 probe_selected_sha256 does not match the probe list')
    differing = {key for key in set(on_cfg) | set(off_cfg)
                 if on_cfg.get(key) != off_cfg.get(key)}
    if differing != {'tmr_r3_manifest', 'model_path', 'frame_lifecycle_run_id',
                     'frame_identity_probe_run_id', 'tmr_handshake_run_id',
                     'tmr_handshake_dir', 'tmr_r4_dir', 'tmr_release_plan',
                     'bag_provenance_file'}:
        raise AssertionError('arm configs differ beyond declared fields: %s' % differing)
    if on_r3.get('terminal_snapshot') is not True:
        raise AssertionError('ON manifest must enable terminal_snapshot')
    if [float(x) for x in on_r3['checkpoint_targets_sec']] != [120.0, 140.0]:
        raise AssertionError('120/140 must stay additional targets')
    if len(on_r3['frozen_train_md5s']) != len(probe['selected']):
        raise AssertionError('R3 train list must be the frozen probe list')
    result = dict(schema='tmr-m2v-budget-runner-dryrun-v1', ok=True, checks=checks,
                  checkpoint_targets_sec=[120.0, 140.0],
                  identity_split_sha256=hashes['identity_split_sha256'],
                  probe_selected_sha256=hashes['probe_selected_sha256'],
                  identity_parity=True,
                  time_alignment_mode='recv',
                  time_offset_sec=0.0,
                  probe_selected_count=len(probe['selected']),
                  max_first_exit_renders=probe['max_first_exit_renders'],
                  terminal_render='one terminal batch',
                  resource_sampling=dict(shared=True, hz=1,
                                          peak_semantics='sampled lower bound'),
                  declared_arm_differences=sorted(differing))
    (package / 'dry_run.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def materialize_attempt(package, run_ids, facts, dataset, probe, identity, nonce=None):
    nonce = nonce or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    runs_root = Path(package) / 'attempts' / ('attempt_' + nonce)
    identity['_manifest_path'] = str(Path(package) / 'identity/identity_split.json')
    written = write_armed_runs(run_ids, base.arm_configs(), facts, dataset,
                               base.validate_target_schedule(TARGETS_SEC),
                               runs_root, probe, identity)
    commands = build_commands(written, facts, dataset)
    commands['attempt_root'] = str(runs_root)
    commands['nonce'] = nonce
    return commands


def run(package=PACKAGE, execute=False, arm=None, new_attempt=False,
        _launch=None, _sleep=None, _max_polls=None):
    import time
    if not execute:
        raise SystemExit('refusing to start a GPU run without --execute')
    package = Path(package)
    commands = _read_json(package / 'commands.json')
    run_ids = [arm] if arm else list(commands['publisher'])
    if any(run_id not in commands['publisher'] for run_id in run_ids):
        raise SystemExit('unknown arm %r' % arm)
    facts = base.load_bag_facts()
    identity, probe = load_frozen_inputs(package)
    validate_frozen_identity(identity, probe, facts,
                             package / 'identity/identity_split.json')
    if new_attempt:
        commands = materialize_attempt(package, run_ids, facts,
                                       commands.get('dataset') or str(DATASET),
                                       probe, identity)
    paths_by_run = commands['paths']
    if not new_attempt:
        for run_id in run_ids:
            residual = base.residual_artifacts(paths_by_run[run_id])
            if residual:
                raise SystemExit('refusing to reuse dirty run dir %s; residual: %s'
                                 % (paths_by_run[run_id]['run_dir'], residual))
    launch = _launch or base._default_launch
    results = {}
    for run_id in run_ids:
        publisher = launch(commands['publisher'][run_id], str(ROOT))
        train = launch(commands['train'][run_id], str(ROOT))
        outcome = base.supervise(publisher, train,
                                 sleep=_sleep or time.sleep, max_polls=_max_polls)
        handshake = base.handshake_report_status(paths_by_run[run_id],
                                                 int(facts['record_count']))
        outcome['run_id'] = run_id
        outcome['handshake'] = handshake
        if outcome['status'] == 'ok' and not handshake['ok']:
            outcome['status'] = 'handshake_invalid'
        results[run_id] = outcome
        (package / ('run_result_%s.json' % run_id)).write_text(json.dumps(
            dict(schema='tmr-m2v-budget-run-result-v1', execute=True,
                 arms={run_id: outcome}, ok=outcome['status'] == 'ok'),
            indent=2, sort_keys=True) + '\n')
    root_path = package / 'run_result.json'
    previous = {}
    if root_path.exists():
        try:
            previous = _read_json(root_path).get('arms') or {}
        except Exception:
            previous = {}
    aggregate = dict(previous)
    aggregate.update(results)
    result = dict(schema='tmr-m2v-budget-run-result-v1', execute=True,
                  arms=aggregate,
                  ok=all(arm.get('status') == 'ok' for arm in aggregate.values()),
                  aggregate=True)
    root_path.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('mode', choices=('prepare', 'dry-run', 'run'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--dataset', default=str(DATASET),
                        help='Existing live/source label directory (default: repository root)')
    parser.add_argument('--arm', default='')
    parser.add_argument('--new-attempt', action='store_true')
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        report = prepare(dataset=args.dataset, package=Path(args.package))
    elif args.mode == 'dry-run':
        report = dry_run(Path(args.package))
    else:
        report = run(Path(args.package), execute=args.execute,
                     arm=args.arm or None, new_attempt=args.new_attempt)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if (report.get('ok', True) if args.mode == 'run' else True) else 1


if __name__ == '__main__':
    raise SystemExit(main())
