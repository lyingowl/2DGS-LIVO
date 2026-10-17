#!/usr/bin/env python3
"""KF-STOP-2 one-arm prepare/dry-run/run/analyze entry.

Only ``ctl_s0`` is prepared or run.  ``run`` requires explicit ``--execute`` and
reuses the reviewed KF-E runner supervision.  The stop gate is enabled only in
this package's train argv; the production default remains OFF.
"""
import argparse
import hashlib
import json
import math
import sys
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_budget_v2_runner as v2  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_kf_submit_pilot as pilot  # noqa: E402
import tm_n5_runner as n5  # noqa: E402
from utils import terminal_eval as te  # noqa: E402

PACKAGE = ROOT / 'output/s6/tmr_preflight/kf_stop_gate'
ARM = 'ctl_s0'
INDEX = ROOT / 'output/s6/tmr_preflight/kf_submit_pilot/inputs/bag_index_normalized.json'
TERMINAL = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
            'fixed40_eval_manifest.json')
ALTERNATIVES = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
                'fixed40_pose_alternatives.json')
MARGIN_SEC = 0.5
TARGET_OFFSET_SEC = 139.869257
FROZEN40 = runner.FROZEN40
SCHEMA_PREPARE = 'tmr-kf-stop-gate-prepare-v1'
SCHEMA_DRYRUN = 'tmr-kf-stop-gate-dryrun-v1'


def _read(path):
    return json.loads(Path(path).read_text())


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _source_paths():
    return dict(
        stop_gate=ROOT / 'utils/stop_gate.py',
        pilot=Path(pilot.__file__),
        runner=Path(runner.__file__),
        train_slam=ROOT / 'train_slam.py',
        scene_init=ROOT / 'scene/__init__.py',
        gaussian_model=ROOT / 'scene/gaussian_model.py',
        terminal_eval=ROOT / 'utils/terminal_eval.py',
        submit_ledger=ROOT / 'utils/submit_ledger.py',
        tmr_boundary=ROOT / 'utils/tmr_boundary.py',
        tmr_flow=ROOT / 'utils/tmr_flow.py',
        tm_pair_live=ROOT / 'utils/tm_pair_live.py',
        tm_n5_runner=ROOT / 'scripts/tm_n5_runner.py',
        tm_budget_runner=ROOT / 'scripts/tm_budget_runner.py',
        tm_budget_v2_runner=ROOT / 'scripts/tm_budget_v2_runner.py',
        bag_index_builder=ROOT / 'scripts/tm_pair_live_bag_index.py',
        entry=Path(__file__),
    )


@contextmanager
def _stop_patches(index):
    old_index = runner.PAIR_BAG_INDEX
    old_train = runner._train_command
    old_cfg = runner.n5.arm_configs

    def train_command(dataset, paths, cfg, run_id):
        cmd = old_train(dataset, paths, cfg, run_id)
        cmd += ['--tmr_submit_ledger', '--tmr_stop_gate',
                '--tmr_stop_margin_sec', '%.9f' % MARGIN_SEC]
        return cmd

    def arm_configs():
        cfg = old_cfg()
        cfg['tmr_submit_ledger'] = True
        cfg['tmr_stop_gate'] = True
        cfg['tmr_stop_margin_sec'] = MARGIN_SEC
        return cfg

    runner.PAIR_BAG_INDEX = Path(index)
    runner._train_command = train_command
    runner.n5.arm_configs = arm_configs
    try:
        yield
    finally:
        runner.PAIR_BAG_INDEX = old_index
        runner._train_command = old_train
        runner.n5.arm_configs = old_cfg


def _check_index(index):
    return pilot._check_index(index)


def _check_release_plan(path):
    plan = _read(path)
    offset = ((float(plan['target_progress_sec'])
               - float(plan['first_remaining_progress_sec']))
              / float(plan['rate']))
    if not math.isclose(offset, TARGET_OFFSET_SEC, rel_tol=0.0, abs_tol=1e-6):
        raise SystemExit('release plan deadline offset drift: %.9f' % offset)
    if not math.isclose(float(plan['target_progress_sec']), 140.0,
                        rel_tol=0.0, abs_tol=1e-12):
        raise SystemExit('release plan target must remain 140.0 s')
    return plan, offset


def _check_frozen40(prepare_payload):
    frozen = prepare_payload.get('frozen40') or {}
    path = frozen.get('manifest')
    expected = frozen.get('manifest_sha256')
    if not path or not Path(path).is_file():
        raise SystemExit('stop-gate preflight: frozen-40 manifest missing')
    if _sha(path) != expected:
        raise SystemExit('stop-gate preflight: frozen-40 manifest hash drift')
    if Path(path).resolve() != Path(FROZEN40).resolve():
        raise SystemExit('stop-gate preflight: frozen-40 path drift')
    return dict(path=str(Path(path).resolve()), sha256=expected)


def _check_critical_argv(commands, index, prepare_payload):
    argv = commands['train'][ARM]
    paths = commands['paths'][ARM]
    expected = {
        '--tmr_release_plan': paths['release_plan'],
        '--tmr_r3_manifest': paths['r3_manifest'],
        '--tmr_r4_dir': paths['r4_dir'],
        '--tmr_terminal_eval_manifest': paths.get('terminal_eval_manifest'),
        '--tmr_terminal_eval_alternatives': paths.get('pose_alternatives'),
        '--tmr_terminal_eval_dir': paths['terminal_eval_dir'],
        '--pair_live_record_path': str(Path(paths['run_dir']) / 'pair_live.jsonl'),
        '--pair_live_bag_index': str(index),
    }
    for flag, expected_path in expected.items():
        if flag not in argv:
            raise SystemExit('stop-gate preflight: argv lacks %s' % flag)
        value = argv[argv.index(flag) + 1]
        if not expected_path or Path(value).resolve() != Path(expected_path).resolve():
            raise SystemExit('stop-gate preflight: argv %s path drift' % flag)
    for flag in ('--tmr_submit_ledger', '--tmr_stop_gate'):
        if flag not in argv:
            raise SystemExit('stop-gate preflight: argv lacks %s' % flag)
    try:
        margin = float(argv[argv.index('--tmr_stop_margin_sec') + 1])
    except (ValueError, IndexError):
        raise SystemExit('stop-gate preflight: argv has no numeric margin')
    if not math.isclose(margin, MARGIN_SEC, rel_tol=0.0, abs_tol=1e-12):
        raise SystemExit('stop-gate preflight: margin drift')
    return dict(flags=sorted(expected), margin=margin)


def _check_manifest_files(package):
    """Check document hashes recorded by the manifest, including docs.sha256."""
    package = Path(package)
    manifest = _read(package / 'manifest.json')
    for key in ('report', 'prereg', 'delivery'):
        item = manifest.get(key) or {}
        path, expected = item.get('path'), item.get('sha256')
        target = ROOT / path if path and not Path(path).is_absolute() else Path(path or '')
        if not path or not expected or not target.is_file() or _sha(target) != expected:
            raise SystemExit('stop-gate preflight: manifest %s hash stale' % key)
    docs = manifest.get('docs') or {}
    docs_path = package / 'docs.sha256'
    if not docs_path.is_file() or _sha(docs_path) != docs.get('sha256'):
        raise SystemExit('stop-gate preflight: manifest docs list hash stale')
    for line in docs_path.read_text().splitlines():
        if not line.strip():
            continue
        expected, rel = line.split(None, 1)
        target = ROOT / rel.strip() if not Path(rel.strip()).is_absolute() else Path(rel.strip())
        if not target.is_file() or _sha(target) != expected:
            raise SystemExit('stop-gate preflight: docs list entry stale: %s' % rel.strip())
    return True


def _check_anchor(package, external_sha=None):
    anchor_path = Path(package) / 'freeze_anchor.json'
    if not anchor_path.is_file():
        raise SystemExit('stop-gate preflight: freeze_anchor.json missing')
    anchor = _read(anchor_path)
    if anchor.get('schema') != 'tmr-kf-stop-freeze-anchor-v1':
        raise SystemExit('stop-gate preflight: unsupported freeze anchor schema')
    if not external_sha:
        raise SystemExit('stop-gate preflight: external --freeze-anchor-sha is required')
    if _sha(anchor_path) != str(external_sha).lower():
        raise SystemExit('stop-gate preflight: freeze anchor differs from external SHA')
    checks = {
        'prepare': (Path(package) / 'prepare.json', anchor.get('prepare_sha256')),
        'manifest': (Path(package) / 'manifest.json', anchor.get('manifest_sha256')),
        'task_patch': (Path(package) / 'task_increment.patch',
                       anchor.get('task_patch_sha256')),
    }
    for key, (path, expected) in checks.items():
        if not path.is_file() or not expected or _sha(path) != expected:
            raise SystemExit('stop-gate preflight: frozen anchor drift: %s' % key)
    _check_manifest_files(package)
    return dict(path=str(anchor_path), sha256=_sha(anchor_path),
                external_sha_verified=True, checks={k: True for k in checks})


def _preflight_run(package, index, commands=None, prepare_payload=None,
                   freeze_anchor_sha=None):
    package = Path(package).resolve()
    index = Path(index).resolve()
    commands = commands if commands is not None else _read(package / 'commands.json')
    prepare_payload = prepare_payload if prepare_payload is not None else _read(
        package / 'prepare.json')
    if set(commands.get('train', {})) != {ARM} or set(commands.get('publisher', {})) != {ARM}:
        raise SystemExit('stop-gate preflight: package must contain ctl_s0 only')
    for key, path in _source_paths().items():
        frozen = prepare_payload.get('source_sha256', {})
        if key not in frozen:
            raise SystemExit('stop-gate preflight: prepare lacks source hash %s' % key)
        if _sha(path) != frozen[key]:
            raise SystemExit('stop-gate preflight: source changed: %s' % path)
    for key, expected in (
            ('terminal_eval', prepare_payload.get('terminal_eval', {}).get('sha256')),
            ('pose_alternatives', prepare_payload.get('pose_alternatives', {}).get('sha256')),
            ('normalized_index', prepare_payload.get('normalized_index', {}).get('sha256')),
            ('bag', prepare_payload.get('inputs', {}).get('bag', {}).get('sha256')),
            ('identity_split', prepare_payload.get('inputs', {}).get('identity_split', {}).get('sha256'))):
        item = {
            'terminal_eval': prepare_payload.get('terminal_eval', {}).get('manifest'),
            'pose_alternatives': prepare_payload.get('pose_alternatives', {}).get('manifest'),
            'normalized_index': prepare_payload.get('normalized_index', {}).get('path'),
            'bag': prepare_payload.get('inputs', {}).get('bag', {}).get('path'),
            'identity_split': prepare_payload.get('inputs', {}).get('identity_split', {}).get('path'),
        }[key]
        if not item or not Path(item).is_file() or _sha(item) != expected:
            raise SystemExit('stop-gate preflight: frozen input missing/changed: %s' % key)
    _check_index(index)
    if prepare_payload.get('normalized_index', {}).get('sha256') != _sha(index):
        raise SystemExit('stop-gate preflight: index hash differs from prepare')
    frozen40 = _check_frozen40(prepare_payload)
    argv_check = _check_critical_argv(commands, index, prepare_payload)
    anchor = _check_anchor(package, freeze_anchor_sha)
    cfg = _read(package / 'runs' / ARM / 'slam_cfg.json')
    if cfg.get('tmr_stop_gate') is not True:
        raise SystemExit('stop-gate preflight: slam_cfg lacks tmr_stop_gate=true')
    if not math.isclose(float(cfg.get('tmr_stop_margin_sec', -1)), MARGIN_SEC,
                        rel_tol=0.0, abs_tol=1e-12):
        raise SystemExit('stop-gate preflight: slam_cfg margin drift')
    if cfg.get('tmr_submit_ledger') is not True:
        raise SystemExit('stop-gate preflight: slam_cfg lacks submit ledger')
    _check_release_plan(commands['paths'][ARM]['release_plan'])
    generated = prepare_payload.get('generated_files', {})
    for rel, expected in generated.items():
        path = package / rel
        if not path.is_file() or _sha(path) != expected:
            raise SystemExit('stop-gate preflight: generated file missing/changed: %s' % rel)
    return dict(package=str(package), index=str(index), arm=ARM,
                source_count=len(prepare_payload.get('source_sha256', {})),
                generated_count=len(generated), frozen40=frozen40,
                argv=argv_check, anchor=anchor)


def prepare(package=PACKAGE, dataset=ROOT, index=INDEX,
            terminal=TERMINAL, alternatives=ALTERNATIVES):
    package = Path(package).resolve()
    index = Path(index).resolve()
    _check_index(index)
    terminal_payload = te.load_manifest(terminal, frozen_manifest=runner.FROZEN40,
                                        verify_images=True)
    te.load_alternatives(alternatives, terminal_payload,
                         frozen_manifest=runner.FROZEN40)
    facts = base.load_bag_facts()
    identity = n5.load_identity(facts)
    cfg = n5.arm_configs()
    cfg.update(aux_depth_unknown_policy='skip',
               tmr_terminal_eval_manifest=str(Path(terminal).resolve()),
               tmr_terminal_eval_alternatives=str(Path(alternatives).resolve()),
               tmr_submit_ledger=True, tmr_stop_gate=True,
               tmr_stop_margin_sec=MARGIN_SEC)
    package.mkdir(parents=True, exist_ok=True)
    with _stop_patches(index):
        written = runner.write_armed_runs((ARM,), cfg, facts, dataset,
                                          package / 'runs', identity)
        written[ARM]['terminal_eval_manifest'] = str(Path(terminal).resolve())
        written[ARM]['pose_alternatives'] = str(Path(alternatives).resolve())
        commands = runner.build_commands(written, facts, dataset)
    if set(commands['train']) != {ARM} or set(commands['publisher']) != {ARM}:
        raise SystemExit('stop-gate package must contain ctl_s0 only')
    argv = commands['train'][ARM]
    for flag in ('--tmr_stop_gate', '--tmr_stop_margin_sec', '--tmr_submit_ledger'):
        if flag not in argv:
            raise SystemExit('stop-gate train argv lacks %s' % flag)
    if not math.isclose(float(argv[argv.index('--tmr_stop_margin_sec') + 1]),
                        MARGIN_SEC, rel_tol=0.0, abs_tol=1e-12):
        raise SystemExit('stop-gate train margin drift')
    source_sha = {k: _sha(v) for k, v in _source_paths().items()}
    report = dict(
        schema=SCHEMA_PREPARE, arm=ARM, run_ids=[ARM],
        facts=facts, commands=commands,
        identity_split_sha256=_sha(runner.IDENTITY),
        frozen40=dict(manifest=str(runner.FROZEN40),
                      identity_list_sha256=te.EXPECTED_IDENTITY_SHA256,
                      manifest_sha256=_sha(runner.FROZEN40)),
        terminal_eval=dict(manifest=str(Path(terminal).resolve()),
                           sha256=_sha(terminal)),
        pose_alternatives=dict(manifest=str(Path(alternatives).resolve()),
                               sha256=_sha(alternatives)),
        normalized_index=dict(path=str(index), sha256=_sha(index),
                              normalized_version=_check_index(index)['normalized_version']),
        inputs=dict(
            bag=dict(path=str(base.BAG), sha256=_sha(base.BAG)),
            identity_split=dict(path=str(runner.IDENTITY), sha256=_sha(runner.IDENTITY)),
            terminal_eval=dict(path=str(Path(terminal).resolve()), sha256=_sha(terminal)),
            pose_alternatives=dict(path=str(Path(alternatives).resolve()),
                                   sha256=_sha(alternatives)),
            normalized_index=dict(path=str(index), sha256=_sha(index)),
            frozen40=dict(path=str(runner.FROZEN40), sha256=_sha(runner.FROZEN40)),
        ),
        source_sha256=source_sha,
        policy=dict(N=0, window=32, opacity_reset=0.1,
                    aux_depth_unknown_policy='skip',
                    time_alignment_mode='recv', deadline_offset_sec=TARGET_OFFSET_SEC,
                    stop_gate=True, stop_margin_sec=MARGIN_SEC,
                    publisher_rate=1.0, hard_limit_sec=150.0,
                    publisher_grace_sec=10.0, submit_ledger=True,
                    r3_present=True, r4_present=True,
                    pre_ready_bootstrap_domain='allowed; gate unbound'),
        execution=dict(mode='single_arm', arm=ARM, requires_execute=True,
                       no_fallback_to_four_arms=True),
    )
    (package / 'commands.json').write_text(json.dumps(commands, indent=2, sort_keys=True) + '\n')
    (package / 'bag_facts.json').write_text(json.dumps(facts, indent=2, sort_keys=True) + '\n')
    generated = {}
    for rel in ('commands.json', 'bag_facts.json', 'runs/ctl_s0/slam_cfg.json',
                'runs/ctl_s0/r3_manifest.json', 'runs/ctl_s0/release_plan.json'):
        generated[rel] = _sha(package / rel)
    report['generated_files'] = generated
    (package / 'prepare.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    return report


def dry_run(package=PACKAGE):
    package = Path(package).resolve()
    commands = _read(package / 'commands.json')
    if set(commands['train']) != {ARM} or set(commands['publisher']) != {ARM}:
        raise AssertionError('stop-gate commands are not single-arm ctl_s0')
    effective = v2._train_effective_args(commands['train'][ARM][2:])
    plan, offset = _check_release_plan(commands['paths'][ARM]['release_plan'])
    try:
        _require_execute(False)
    except SystemExit:
        execute_guard = True
    else:
        execute_guard = False
    checks = dict(
        single_arm=set(commands['train']) == {ARM},
        explicit_execute=execute_guard,
        stop_gate=bool(effective.get('tmr_stop_gate')),
        stop_margin=math.isclose(float(effective.get('tmr_stop_margin_sec', -1)),
                                 MARGIN_SEC, rel_tol=0.0, abs_tol=1e-12),
        submit_ledger=bool(effective.get('tmr_submit_ledger')),
        r3_manifest=bool(effective.get('tmr_r3_manifest')),
        r4_dir=bool(effective.get('tmr_r4_dir')),
        release_plan=bool(effective.get('tmr_release_plan')),
        policy_skip=effective.get('aux_depth_unknown_policy') == 'skip',
        n0=effective.get('provider_new_frame_priority_n') == 0,
        window=effective.get('window_size') == 32,
        reset=abs(float(effective.get('opacity_reset_value', -1)) - 0.1) < 1e-12,
        recv=effective.get('tmr_time_alignment_mode') == 'recv',
        lidar_dt=abs(float(effective.get('lidar_depth_max_dt', -1)) - 0.1) < 1e-12,
        terminal_manifest=Path(effective.get('tmr_terminal_eval_manifest', '')).resolve() == TERMINAL.resolve(),
        alternatives=Path(effective.get('tmr_terminal_eval_alternatives', '')).resolve() == ALTERNATIVES.resolve(),
        bag_index=Path(effective.get('pair_live_bag_index', '')).resolve() == INDEX.resolve(),
        isolated=str(Path(commands['paths'][ARM]['run_dir'])).startswith(str(package)),
        deadline_offset=math.isclose(offset, TARGET_OFFSET_SEC, rel_tol=0.0, abs_tol=1e-6),
        target_140=math.isclose(float(plan['target_progress_sec']), 140.0,
                                rel_tol=0.0, abs_tol=1e-12),
    )
    if not all(checks.values()):
        raise AssertionError('stop-gate dry-run failed: %r' % (checks,))
    cfg = _read(package / 'runs' / ARM / 'slam_cfg.json')
    checks['config_gate'] = cfg.get('tmr_stop_gate') is True
    checks['config_margin'] = math.isclose(
        float(cfg.get('tmr_stop_margin_sec', -1)), MARGIN_SEC,
        rel_tol=0.0, abs_tol=1e-12)
    if not (checks['config_gate'] and checks['config_margin']):
        raise AssertionError('stop-gate config mismatch')
    idx = _check_index(INDEX)
    result = dict(schema=SCHEMA_DRYRUN, ok=True, arm=ARM, checks=checks,
                  effective_argv=commands['train'][ARM],
                  deadline_offset_sec=offset,
                  cutoff_semantics='C = D - %.6f s; gate computes from bound D' % MARGIN_SEC,
                  normalized_index=dict(path=str(INDEX), sha256=_sha(INDEX),
                                        normalized_version=idx['normalized_version'],
                                        lookup_normalized=len(idx['lookup_normalized'])),
                  execution=dict(requires_execute=True, single_arm=True,
                                 no_fallback_to_four_arms=True))
    (package / 'dry_run.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def _require_execute(execute):
    if not execute:
        raise SystemExit('refusing to start stop-gate run without --execute')


def run(package=PACKAGE, execute=False, freeze_anchor_sha=None, _launch=None,
        _master_factory=None, index=INDEX):
    _require_execute(execute)
    if not freeze_anchor_sha:
        raise SystemExit('stop-gate run requires external --freeze-anchor-sha')
    package = Path(package).resolve()
    commands = _read(package / 'commands.json')
    _preflight_run(package, index, commands=commands,
                   freeze_anchor_sha=freeze_anchor_sha)
    with _stop_patches(index):
        return runner.run(package=package, execute=True, arm=ARM,
                          _launch=_launch, _master_factory=_master_factory)


def _gate_events(path):
    rows = []
    path = Path(path)
    if not path.is_file():
        return rows
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def analyze(attempt, out=None):
    attempt = Path(attempt).resolve()
    if out is None:
        out = attempt.parent.parent / 'analysis/stop_gate.json'
    base_result = pilot.analyze(attempt, out)
    gate_dir = attempt / 'ctl_s0/model/stop_gate'
    gate_path = gate_dir / 'stop_gate.json'
    gate = _read(gate_path) if gate_path.is_file() else None
    events = _gate_events(gate_dir / 'stop_gate.jsonl')
    terminal_path = attempt / 'ctl_s0/model/tmr_r3/terminal/manifest.json'
    terminal = _read(terminal_path) if terminal_path.is_file() else None
    cutoff = None if gate is None else gate.get('cutoff_ns')
    deadline = None if gate is None else gate.get('deadline_ns')
    started = [e for e in events if e.get('stage') == 'started']
    failed = [e for e in events if e.get('stage') == 'failed']
    rejected = [e for e in events if e.get('stage') == 'rejected']
    completed = [e for e in events if e.get('stage') == 'completed']
    new_after_c = [e for e in started
                   if cutoff is not None and int(e.get('start_ns', e.get('monotonic_ns', 0))) >= int(cutoff)]
    new_after_d = [e for e in started
                   if deadline is not None and int(e.get('start_ns', e.get('monotonic_ns', 0))) >= int(deadline)]
    after_d = [e for e in completed
               if deadline is not None and int(e.get('monotonic_ns', 0)) >= int(deadline)]
    anchor = (base_result.get('anchor') or {})
    anchor_deadline = anchor.get('deadline_ns')
    anchor_ready = anchor.get('ready_ns')
    gate_valid = bool(
        gate is not None
        and gate.get('enabled') is True
        and gate.get('bound') is True
        and gate.get('closed') is True
        and gate.get('state') == 'CLOSED'
        and gate.get('active_count') == 0
        and cutoff is not None and deadline is not None
        and anchor_deadline is not None and int(deadline) == int(anchor_deadline)
        and anchor_ready is not None and int(gate.get('ready_ns')) == int(anchor_ready)
        and gate.get('margin_ns') == int(round(MARGIN_SEC * 1e9))
        and int(cutoff) == int(deadline) - int(gate.get('margin_ns'))
        and (gate.get('counts') or {}).get('failed', 0) == 0
        and (gate.get('counts') or {}).get('completion_after_d', 0) == 0
        and not new_after_c and not new_after_d and not after_d and not failed
    )
    quality = dict(base_result.get('quality_endpoint') or {})
    reasons = list(quality.get('reasons') or [])
    if terminal is not None and terminal.get('map_mutation_failed'):
        reasons.append('terminal_map_mutation_failed')
    if (terminal is not None and terminal.get('stop_gate_enabled') is True
            and terminal.get('stop_gate_valid') is not True):
        reasons.append('terminal_stop_gate_invalid')
    if gate is None:
        reasons.append('missing_stop_gate_summary')
    if gate is not None and not gate_valid:
        reasons.append('stop_gate_incomplete_or_leaked')
    if new_after_c:
        reasons.append('new_operations_after_c')
    if new_after_d:
        reasons.append('new_operations_after_d')
    if after_d:
        reasons.append('completion_after_d')
    if failed:
        reasons.append('operation_failed')
    quality['legal'] = not reasons
    quality['reasons'] = reasons
    result = dict(base_result)
    result['stop_gate'] = dict(
        summary=gate,
        event_count=len(events),
        new_starts_after_c=len(new_after_c),
        new_starts_after_d=len(new_after_d),
        completions_after_d=len(after_d),
        failed_operations=len(failed),
        rejected_events=len(rejected),
        gate_valid=gate_valid,
        cutoff_semantics='C = D - margin; no deadline movement',
    )
    result['quality_endpoint'] = quality
    result['quality_endpoint_semantics'] = (
        'legal only if R3 terminal/overrun/fixed-40 and the KF-STOP gate '
        'complete without new starts after C or completions after D')
    result['observation_valid'] = bool(base_result.get('observation_valid'))
    result['gate_observation_valid'] = gate_valid
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    result['output'] = str(out)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'dry-run', 'run', 'analyze'))
    parser.add_argument('--package', default=str(PACKAGE))
    parser.add_argument('--dataset', default=str(ROOT))
    parser.add_argument('--bag-index', default=str(INDEX))
    parser.add_argument('--terminal-eval-manifest', default=str(TERMINAL))
    parser.add_argument('--pose-alternatives', default=str(ALTERNATIVES))
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--freeze-anchor-sha', default='',
                        help='External SHA256 of the frozen freeze_anchor.json')
    parser.add_argument('--attempt', default='')
    parser.add_argument('--out', default='')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        report = prepare(Path(args.package), args.dataset, Path(args.bag_index),
                         Path(args.terminal_eval_manifest), Path(args.pose_alternatives))
    elif args.mode == 'dry-run':
        report = dry_run(Path(args.package))
    elif args.mode == 'analyze':
        attempt = Path(args.attempt) if args.attempt else None
        if attempt is None:
            result = json.loads((Path(args.package) / 'run_result.json').read_text())
            attempt = Path(result['latest_attempt_root'])
        report = analyze(attempt, Path(args.out) if args.out else None)
    else:
        report = run(Path(args.package), execute=args.execute,
                     freeze_anchor_sha=args.freeze_anchor_sha)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
