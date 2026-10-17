#!/usr/bin/env python3
"""SVC-R1 one-arm service/clock execution preparation.

Only ``ctl_s0`` is prepared.  The generated trainer argv keeps the reviewed
KF-STOP/input contract and adds exactly one opt-in observation flag
(``--service_runtime_probe_dir``).  The observation itself is a fixed-size
counter/age summary plus a bounded publish-attempt ring; it does not change
detection, admission, confirmation or any threshold.

``prepare`` and ``dry-run`` are CPU-only.  ``run`` refuses to start without
``--execute`` and an externally supplied freeze-anchor SHA.  This preparation
task does not execute ROS, a bag, CUDA or a training child.
"""
import argparse
import ast
import contextlib
import difflib
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_budget_runner as base  # noqa: E402
import tm_budget_v2_runner as v2  # noqa: E402
import tm_kf_e_runner as runner  # noqa: E402
import tm_kf_submit_pilot as pilot  # noqa: E402
import tm_n5_runner as n5  # noqa: E402
from utils import terminal_eval as te  # noqa: E402
from utils.tmr_flow import flow_integrity, row_occurrences  # noqa: E402

PACKAGE = ROOT / 'output/s6/tmr_preflight/service_runtime_r1'
FIRST_VERSION = PACKAGE / 'first_version_snapshot'
DEFAULT_REPORT = (ROOT / 'docs/stage6/tmr_preflight/'
                  'tm_service_runtime_prepare_revision1_report.md')
ARM = 'ctl_s0'
INDEX = ROOT / 'output/s6/tmr_preflight/kf_submit_pilot/inputs/bag_index_normalized.json'
TERMINAL = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
            'fixed40_eval_manifest.json')
ALTERNATIVES = (ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/'
                'fixed40_pose_alternatives.json')
MARGIN_SEC = 0.5
TARGET_OFFSET_SEC = 139.869257
SERVICE_WARMUP_SEC = 5.0
SERVICE_DEADLINE_SEC = 1.0
SERVICE_THRESHOLD = 0.95
FROZEN40 = runner.FROZEN40
SCHEMA_PREPARE = 'tmr-service-runtime-prepare-v1'
SCHEMA_DRYRUN = 'tmr-service-runtime-dryrun-v1'
SCHEMA_MANIFEST = 'tmr-service-runtime-manifest-v1'
SCHEMA_ANCHOR = 'tmr-service-runtime-freeze-anchor-v1'
SCHEMA_ANALYSIS = 'tmr-service-runtime-analysis-v1'

TASK_FILES = (
    'train_slam.py',
    'ros_bridge.py',
    'scene/__init__.py',
    'utils/service_runtime_probe.py',
    'scripts/tm_service_runtime.py',
    'scripts/test_service_runtime_probe.py',
)

EXPECTED_THRESHOLDS = dict(
    dynamic_voxel_size=0.1,
    dynamic_voxel_min_hits=3,
    dynamic_voxel_max_age_sec=0.5,
    dynamic_voxel_min_observation_dt=0.01,
    dynamic_voxel_min_observation_span_sec=0.05,
    dynamic_voxel_observation_window_sec=0.5,
    dynamic_voxel_frontend_max_latency_sec=0.1,
    lidar_depth_max_dt=0.1,
)


def _read(path):
    return json.loads(Path(path).read_text())


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _source_paths():
    return dict(
        train_slam=ROOT / 'train_slam.py',
        ros_bridge=ROOT / 'ros_bridge.py',
        scene_init=ROOT / 'scene/__init__.py',
        service_runtime_probe=ROOT / 'utils/service_runtime_probe.py',
        evidence_clock=ROOT / 'utils/evidence_clock.py',
        loss_log_csv=ROOT / 'utils/loss_log_csv.py',
        tmr_flow=ROOT / 'utils/tmr_flow.py',
        tm_pair_live=ROOT / 'utils/tm_pair_live.py',
        submit_ledger=ROOT / 'utils/submit_ledger.py',
        stop_gate=ROOT / 'utils/stop_gate.py',
        terminal_eval=ROOT / 'utils/terminal_eval.py',
        runner=Path(runner.__file__),
        tm_n5_runner=ROOT / 'scripts/tm_n5_runner.py',
        tm_budget_runner=ROOT / 'scripts/tm_budget_runner.py',
        tm_budget_v2_runner=ROOT / 'scripts/tm_budget_v2_runner.py',
        tm_service_runtime=Path(__file__),
        cpu_test=ROOT / 'scripts/test_service_runtime_probe.py',
        pilot=Path(pilot.__file__),
    )


def _probe_dir(run_dir):
    return Path(run_dir) / 'service_runtime'


@contextlib.contextmanager
def _service_patches(index):
    """Reuse the reviewed KF-E/KF-STOP runner with one observation flag."""
    old_index = runner.PAIR_BAG_INDEX
    old_train = runner._train_command
    old_arm_cfg = runner._arm_cfg
    old_cfg = n5.arm_configs

    def arm_cfg(paths, run_id, cfg, dataset):
        arm = old_arm_cfg(paths, run_id, cfg, dataset)
        arm['service_runtime_probe_dir'] = str(_probe_dir(paths['run_dir']))
        return arm

    def train_command(dataset, paths, cfg, run_id):
        cmd = old_train(dataset, paths, cfg, run_id)
        cmd += ['--tmr_submit_ledger', '--tmr_stop_gate',
                '--tmr_stop_margin_sec', '%.9f' % MARGIN_SEC]
        cmd += ['--service_runtime_probe_dir', str(_probe_dir(paths['run_dir']))]
        return cmd

    def arm_configs():
        cfg = old_cfg()
        cfg['service_runtime_probe_dir'] = ''  # resolved per arm by _arm_cfg
        cfg['tmr_submit_ledger'] = True
        cfg['tmr_stop_gate'] = True
        cfg['tmr_stop_margin_sec'] = MARGIN_SEC
        return cfg

    runner.PAIR_BAG_INDEX = Path(index)
    runner._train_command = train_command
    runner._arm_cfg = arm_cfg
    n5.arm_configs = arm_configs
    try:
        yield
    finally:
        runner.PAIR_BAG_INDEX = old_index
        runner._train_command = old_train
        runner._arm_cfg = old_arm_cfg
        n5.arm_configs = old_cfg


def _check_index(index):
    return pilot._check_index(index)


def _check_provider_stale_default():
    """The 4 s keyframe stale default must stay the CameraProvider default.

    It is not emitted as argv, so verify the real class signature and ensure the
    production construction site does not override it.
    """
    tree = ast.parse((ROOT / 'scene/__init__.py').read_text())
    default = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == 'CameraProvider':
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == '__init__':
                    positional = item.args.args
                    defaults = item.args.defaults
                    offset = len(positional) - len(defaults)
                    for index, arg in enumerate(positional):
                        if arg.arg == 'max_keyframe_age_sec' and index >= offset:
                            default = defaults[index - offset]
                    for arg, value in zip(item.args.kwonlyargs, item.args.kw_defaults):
                        if arg.arg == 'max_keyframe_age_sec':
                            default = value
    if not isinstance(default, ast.Constant) or float(default.value) != 4.0:
        raise SystemExit('service-runtime preflight: keyframe stale default is not 4.0 s')
    train = ast.parse((ROOT / 'train_slam.py').read_text())
    for node in ast.walk(train):
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == 'CameraProvider'):
            if any(keyword.arg == 'max_keyframe_age_sec' for keyword in node.keywords):
                raise SystemExit('service-runtime preflight: CameraProvider stale override')
    return dict(max_keyframe_age_sec=4.0, overridden=False)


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
    if not math.isclose(float(plan['rate']), 1.0, rel_tol=0.0, abs_tol=1e-12):
        raise SystemExit('publisher rate must remain 1.0')
    return plan, offset


def _check_frozen40(prepare_payload):
    frozen = prepare_payload.get('frozen40') or {}
    path = frozen.get('manifest')
    expected = frozen.get('manifest_sha256')
    if not path or not Path(path).is_file():
        raise SystemExit('service-runtime preflight: frozen-40 manifest missing')
    if _sha(path) != expected:
        raise SystemExit('service-runtime preflight: frozen-40 manifest hash drift')
    if Path(path).resolve() != Path(FROZEN40).resolve():
        raise SystemExit('service-runtime preflight: frozen-40 path drift')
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
        '--service_runtime_probe_dir': str(_probe_dir(paths['run_dir'])),
    }
    for flag, expected_path in expected.items():
        if flag not in argv:
            raise SystemExit('service-runtime preflight: argv lacks %s' % flag)
        value = argv[argv.index(flag) + 1]
        if not expected_path or Path(value).resolve() != Path(expected_path).resolve():
            raise SystemExit('service-runtime preflight: argv %s path drift' % flag)
    for flag in ('--tmr_submit_ledger', '--tmr_stop_gate'):
        if flag not in argv:
            raise SystemExit('service-runtime preflight: argv lacks %s' % flag)
    try:
        margin = float(argv[argv.index('--tmr_stop_margin_sec') + 1])
    except (ValueError, IndexError):
        raise SystemExit('service-runtime preflight: argv has no numeric margin')
    if not math.isclose(margin, MARGIN_SEC, rel_tol=0.0, abs_tol=1e-12):
        raise SystemExit('service-runtime preflight: margin drift')
    return dict(flags=sorted(expected), margin=margin,
                probe_dir=str(_probe_dir(paths['run_dir'])))


def _check_threshold_contract(effective):
    reasons = []
    for key, expected in EXPECTED_THRESHOLDS.items():
        value = effective.get(key)
        if value is None or not math.isclose(float(value), float(expected),
                                             rel_tol=0.0, abs_tol=1e-12):
            reasons.append('%s=%r' % (key, value))
    checks = dict(
        single_arm=True,
        window=effective.get('window_size') == 32,
        reset=math.isclose(float(effective.get('opacity_reset_value', -1)),
                           0.1, rel_tol=0.0, abs_tol=1e-12),
        n0=effective.get('provider_new_frame_priority_n') == 0,
        aux_skip=effective.get('aux_depth_unknown_policy') == 'skip',
        recv=effective.get('tmr_time_alignment_mode') == 'recv',
        stop_gate=bool(effective.get('tmr_stop_gate')),
        stop_margin=math.isclose(float(effective.get('tmr_stop_margin_sec', -1)),
                                 MARGIN_SEC, rel_tol=0.0, abs_tol=1e-12),
        submit_ledger=bool(effective.get('tmr_submit_ledger')),
        publish=bool(effective.get('publish_dynamic_voxels')),
        frame_id=effective.get('dynamic_voxel_frame_id') == 'camera_init',
        publish_interval=effective.get('dynamic_voxel_publish_interval') == 1,
        probe_dir=bool(effective.get('service_runtime_probe_dir')),
        thresholds=not reasons,
    )
    if reasons:
        raise SystemExit('service-runtime preflight: fixed threshold drift: %r'
                         % (reasons,))
    return checks


def _check_manifest_files(package):
    package = Path(package)
    manifest = _read(package / 'manifest.json')
    for key in ('report', 'delivery'):
        item = manifest.get(key) or {}
        path, expected = item.get('path'), item.get('sha256')
        target = ROOT / path if path and not Path(path).is_absolute() else Path(path or '')
        if not path or not expected or not target.is_file() or _sha(target) != expected:
            raise SystemExit('service-runtime preflight: manifest %s hash stale' % key)
    docs = manifest.get('docs') or {}
    docs_path = package / 'docs.sha256'
    if not docs_path.is_file() or _sha(docs_path) != docs.get('sha256'):
        raise SystemExit('service-runtime preflight: manifest docs list hash stale')
    for line in docs_path.read_text().splitlines():
        if not line.strip():
            continue
        expected, rel = line.split(None, 1)
        target = ROOT / rel.strip() if not Path(rel.strip()).is_absolute() else Path(rel.strip())
        if not target.is_file() or _sha(target) != expected:
            raise SystemExit('service-runtime preflight: docs list entry stale: %s'
                             % rel.strip())
    return True


def _check_anchor(package, external_sha=None):
    anchor_path = Path(package) / 'freeze_anchor.json'
    if not anchor_path.is_file():
        raise SystemExit('service-runtime preflight: freeze_anchor.json missing')
    anchor = _read(anchor_path)
    if anchor.get('schema') != SCHEMA_ANCHOR:
        raise SystemExit('service-runtime preflight: unsupported freeze anchor schema')
    if not external_sha:
        raise SystemExit('service-runtime preflight: external --freeze-anchor-sha is required')
    if _sha(anchor_path) != str(external_sha).lower():
        raise SystemExit('service-runtime preflight: freeze anchor differs from external SHA')
    checks = {
        'prepare': (Path(package) / 'prepare.json', anchor.get('prepare_sha256')),
        'manifest': (Path(package) / 'manifest.json', anchor.get('manifest_sha256')),
        'task_patch': (Path(package) / 'task_increment.patch',
                       anchor.get('task_patch_sha256')),
    }
    for key, (path, expected) in checks.items():
        if not path.is_file() or not expected or _sha(path) != expected:
            raise SystemExit('service-runtime preflight: frozen anchor drift: %s' % key)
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
        raise SystemExit('service-runtime preflight: package must contain ctl_s0 only')
    for key, path in _source_paths().items():
        frozen = prepare_payload.get('source_sha256', {})
        if key not in frozen:
            raise SystemExit('service-runtime preflight: prepare lacks source hash %s' % key)
        if _sha(path) != frozen[key]:
            raise SystemExit('service-runtime preflight: source changed: %s' % path)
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
            raise SystemExit('service-runtime preflight: frozen input missing/changed: %s' % key)
    _check_index(index)
    if prepare_payload.get('normalized_index', {}).get('sha256') != _sha(index):
        raise SystemExit('service-runtime preflight: index hash differs from prepare')
    frozen40 = _check_frozen40(prepare_payload)
    argv_check = _check_critical_argv(commands, index, prepare_payload)
    anchor = _check_anchor(package, freeze_anchor_sha)
    cfg = _read(package / 'runs' / ARM / 'slam_cfg.json')
    if cfg.get('tmr_stop_gate') is not True:
        raise SystemExit('service-runtime preflight: slam_cfg lacks tmr_stop_gate=true')
    if not math.isclose(float(cfg.get('tmr_stop_margin_sec', -1)), MARGIN_SEC,
                        rel_tol=0.0, abs_tol=1e-12):
        raise SystemExit('service-runtime preflight: slam_cfg margin drift')
    if cfg.get('tmr_submit_ledger') is not True:
        raise SystemExit('service-runtime preflight: slam_cfg lacks submit ledger')
    if Path(cfg.get('service_runtime_probe_dir', '')).resolve() != _probe_dir(
            commands['paths'][ARM]['run_dir']).resolve():
        raise SystemExit('service-runtime preflight: slam_cfg probe dir drift')
    _check_release_plan(commands['paths'][ARM]['release_plan'])
    generated = prepare_payload.get('generated_files', {})
    for rel, expected in generated.items():
        path = package / rel
        if not path.is_file() or _sha(path) != expected:
            raise SystemExit('service-runtime preflight: generated file missing/changed: %s'
                             % rel)
    return dict(package=str(package), index=str(index), arm=ARM,
                source_count=len(prepare_payload.get('source_sha256', {})),
                generated_count=len(generated), frozen40=frozen40,
                argv=argv_check, anchor=anchor)


def _write_source_snapshot(package):
    snapshot = Path(package) / 'source_snapshot'
    if snapshot.exists():
        shutil.rmtree(snapshot)
    for rel in _source_paths():
        path = _source_paths()[rel]
        target = snapshot / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    rows = []
    for target in sorted(snapshot.rglob('*')):
        if target.is_file():
            rows.append('%s  %s' % (_sha(target), target.relative_to(snapshot)))
    (Path(package) / 'source_snapshot.sha256').write_text('\n'.join(rows) + '\n')
    return snapshot


def _write_task_patch(package):
    package = Path(package)
    lines = []
    for rel in TASK_FILES:
        base = package / 'baseline' / 'files' / rel
        current = ROOT / rel
        old_label = 'a/%s' % rel if base.is_file() else '/dev/null'
        old_lines = (base.read_text().splitlines(keepends=True)
                     if base.is_file() else [])
        new_lines = current.read_text().splitlines(keepends=True)
        diff = list(difflib.unified_diff(old_lines, new_lines,
                                         fromfile=old_label, tofile='b/%s' % rel,
                                         n=3))
        if not diff:
            continue
        lines.append('diff --git a/%s b/%s\n' % (rel, rel))
        if not base.is_file():
            lines.append('new file mode 100644\n')
        lines.extend(diff)
    patch = package / 'task_increment.patch'
    patch.write_text(''.join(lines))
    (package / 'task_increment.patch.sha256').write_text(
        '%s  task_increment.patch\n' % _sha(patch))
    return patch


def _write_fix_patch(package):
    """Diff the first delivered 6 files against the current revision.

    ``task_increment.patch`` is the complete patch from the original dirty
    baseline; this narrower patch documents only the B1/B2/M1-M8 fix.
    """
    package = Path(package)
    snapshot = package / 'first_version_snapshot'
    lines = []
    for rel in TASK_FILES:
        old = snapshot / rel
        current = ROOT / rel
        if not old.is_file():
            continue
        old_lines = old.read_text().splitlines(keepends=True)
        new_lines = current.read_text().splitlines(keepends=True)
        diff = list(difflib.unified_diff(
            old_lines, new_lines,
            fromfile='first_version/%s' % rel,
            tofile='revision1/%s' % rel, n=3))
        if not diff:
            continue
        lines.append('diff --git a/first_version/%s b/revision1/%s\n' % (rel, rel))
        lines.extend(diff)
    patch = package / 'fix_increment.patch'
    patch.write_text(''.join(lines))
    (package / 'fix_increment.patch.sha256').write_text(
        '%s  fix_increment.patch\n' % _sha(patch))
    return patch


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
    with _service_patches(index):
        written = runner.write_armed_runs((ARM,), cfg, facts, dataset,
                                          package / 'runs', identity)
        written[ARM]['terminal_eval_manifest'] = str(Path(terminal).resolve())
        written[ARM]['pose_alternatives'] = str(Path(alternatives).resolve())
        commands = runner.build_commands(written, facts, dataset)
    if set(commands['train']) != {ARM} or set(commands['publisher']) != {ARM}:
        raise SystemExit('service-runtime package must contain ctl_s0 only')
    argv = commands['train'][ARM]
    for flag in ('--tmr_stop_gate', '--tmr_stop_margin_sec', '--tmr_submit_ledger',
                 '--service_runtime_probe_dir'):
        if flag not in argv:
            raise SystemExit('service-runtime train argv lacks %s' % flag)
    if not math.isclose(float(argv[argv.index('--tmr_stop_margin_sec') + 1]),
                        MARGIN_SEC, rel_tol=0.0, abs_tol=1e-12):
        raise SystemExit('service-runtime train margin drift')
    if Path(argv[argv.index('--service_runtime_probe_dir') + 1]).resolve() != _probe_dir(
            written[ARM]['run_dir']).resolve():
        raise SystemExit('service-runtime train probe dir drift')
    source_sha = {k: _sha(v) for k, v in _source_paths().items()}
    _write_source_snapshot(package)
    report = dict(
        schema=SCHEMA_PREPARE, arm=ARM, run_ids=[ARM],
        facts=facts, commands=commands,
        baseline=dict(
            path=str(package / 'baseline'),
            head=(package / 'baseline/head.txt').read_text().strip(),
            branch=(package / 'baseline/branch.txt').read_text().strip(),
            captured_utc=(package / 'baseline/captured_utc.txt').read_text().strip(),
            tracked_dirty_patch_sha256=_sha(
                package / 'baseline/tracked_dirty_baseline.patch'),
            key_source_hashes=_sha(package / 'baseline/key_source_hashes.sha256'),
        ),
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
        source_snapshot=dict(
            path=str(package / 'source_snapshot'),
            sha256=_sha(package / 'source_snapshot.sha256'),
        ),
        first_version=dict(
            path=str(package / 'first_version_snapshot'),
            sha256=_sha(package / 'first_version_snapshot.sha256'),
            files=len(TASK_FILES),
            note='the six files as delivered before the B1/B2/M1-M8 revision',
        ),
        observation=dict(
            flag='--service_runtime_probe_dir',
            summary='service_runtime/summary.json (fixed counters, fixed reason keys, '
                    'age aggregates, bounded publish-event ring)',
            bounded_events=512,
            no_history_index=True,
            stage_order='cloud_recv->lidar_bind->train_view->candidate->'
                        'voxel_update->gate',
            denominators='gate_candidates is the full confirmed-cell denominator; '
                         'gate_qualified_candidates and gate_published_cells are subsets',
            reason_keys=['clock_unbound', 'publish_late', 'stale', 'future',
                         'out_of_order', 'no_confirmed_cells', 'other'],
            separate_accounting='unknown rejection / queued / completed remain in the '
                                'existing R3/R4 flow ledger and are read post-run',
            overhead='self-measured counter/observe bodies plus periodic write and '
                     'voxel-state build (rate_stats); ROS publish/external ACK excluded',
            nonfinite_state='non-finite voxel timestamps/rates serialize as JSON null '
                            '(unknown), never as a fresh time and never as an exception',
            publish_timing='per-event gate_sample/publish_call/publish_return monotonic '
                           'timestamps; publish_age_sec is the gate-entry sample and '
                           'publish_age_at_call_sec is the measured budget-check age',
            publish_outcome='local attempted/returned/exception only; never an external ACK',
            candidate_denominator='candidate_frames includes selections without dynamic '
                                  'mask/depth and is not only frames with candidates',
            coverage_scope='stage-presence booleans, not per-occurrence causal joins; '
                           'occurrence joins stay in the R3/R4 ledger',
            service_gate='post-run 5 s warm-up/1 s/95% recomputed from R4 occurrences; '
                         'final-second exclusion by receive; mature-uncompleted is a '
                         'timely failure with a known lower bound and censored duration',
        ),
        policy=dict(N=0, window=32, opacity_reset=0.1,
                    aux_depth_unknown_policy='skip',
                    time_alignment_mode='recv', deadline_offset_sec=TARGET_OFFSET_SEC,
                    stop_gate=True, stop_margin_sec=MARGIN_SEC,
                    publisher_rate=1.0, hard_limit_sec=150.0,
                    publisher_grace_sec=10.0, submit_ledger=True,
                    r3_present=True, r4_present=True,
                    dynamic_voxel_min_hits=3,
                    dynamic_voxel_observation_window_sec=0.5,
                    dynamic_voxel_min_observation_dt=0.01,
                    dynamic_voxel_min_observation_span_sec=0.05,
                    dynamic_voxel_max_age_sec=0.5,
                    dynamic_voxel_frontend_max_latency_sec=0.1,
                    lidar_depth_max_dt=0.1,
                    use_sim_time=False,
                    pre_ready_bootstrap_domain='allowed; gate unbound'),
        execution=dict(mode='single_arm', arm=ARM, requires_execute=True,
                       requires_external_freeze_anchor=True,
                       no_fallback_to_four_arms=True, no_retry=True),
    )
    (package / 'commands.json').write_text(json.dumps(commands, indent=2, sort_keys=True) + '\n')
    (package / 'bag_facts.json').write_text(json.dumps(facts, indent=2, sort_keys=True) + '\n')
    generated = {}
    for rel in ('commands.json', 'bag_facts.json', 'runs/ctl_s0/slam_cfg.json',
                'runs/ctl_s0/r3_manifest.json', 'runs/ctl_s0/release_plan.json'):
        generated[rel] = _sha(package / rel)
    report['generated_files'] = generated
    (package / 'prepare.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    _write_task_patch(package)
    _write_fix_patch(package)
    return report


def dry_run(package=PACKAGE):
    package = Path(package).resolve()
    commands = _read(package / 'commands.json')
    if set(commands['train']) != {ARM} or set(commands['publisher']) != {ARM}:
        raise AssertionError('service-runtime commands are not single-arm ctl_s0')
    effective = v2._train_effective_args(commands['train'][ARM][2:])
    plan, offset = _check_release_plan(commands['paths'][ARM]['release_plan'])
    try:
        _require_execute(False)
    except SystemExit:
        execute_guard = True
    else:
        execute_guard = False
    checks = _check_threshold_contract(effective)
    checks['stale_4s_default'] = not _check_provider_stale_default()['overridden']
    checks.update(
        explicit_execute=execute_guard,
        r3_manifest=bool(effective.get('tmr_r3_manifest')),
        r4_dir=bool(effective.get('tmr_r4_dir')),
        release_plan=bool(effective.get('tmr_release_plan')),
        terminal_manifest=Path(effective.get('tmr_terminal_eval_manifest', '')).resolve()
        == TERMINAL.resolve(),
        alternatives=Path(effective.get('tmr_terminal_eval_alternatives', '')).resolve()
        == ALTERNATIVES.resolve(),
        bag_index=Path(effective.get('pair_live_bag_index', '')).resolve() == INDEX.resolve(),
        isolated=str(Path(commands['paths'][ARM]['run_dir'])).startswith(str(package)),
        deadline_offset=math.isclose(offset, TARGET_OFFSET_SEC,
                                     rel_tol=0.0, abs_tol=1e-6),
        target_140=math.isclose(float(plan['target_progress_sec']), 140.0,
                                rel_tol=0.0, abs_tol=1e-12),
        use_sim_time_false=('use_sim_time=False'
                            in (ROOT / 'scripts/tm_kf_e_runner.py').read_text()),
        fixed40_identical=(_sha(FROZEN40)
                           == '38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4'),
        bag_identical=(_sha(base.BAG)
                       == 'e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1'),
        identity_identical=(_sha(runner.IDENTITY)
                            == '8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f'),
    )
    if not all(checks.values()):
        raise AssertionError('service-runtime dry-run failed: %r' % (checks,))
    cfg = _read(package / 'runs' / ARM / 'slam_cfg.json')
    checks['config_gate'] = cfg.get('tmr_stop_gate') is True
    checks['config_margin'] = math.isclose(
        float(cfg.get('tmr_stop_margin_sec', -1)), MARGIN_SEC,
        rel_tol=0.0, abs_tol=1e-12)
    checks['config_probe'] = Path(cfg.get('service_runtime_probe_dir', '')).resolve() == \
        _probe_dir(commands['paths'][ARM]['run_dir']).resolve()
    if not all((checks['config_gate'], checks['config_margin'], checks['config_probe'])):
        raise AssertionError('service-runtime config mismatch')
    idx = _check_index(INDEX)
    result = dict(schema=SCHEMA_DRYRUN, ok=True, arm=ARM, checks=checks,
                  effective_argv=commands['train'][ARM],
                  probe_dir=str(_probe_dir(commands['paths'][ARM]['run_dir'])),
                  deadline_offset_sec=offset,
                  cutoff_semantics='C = D - %.6f s; gate computes from bound D' % MARGIN_SEC,
                  normalized_index=dict(path=str(INDEX), sha256=_sha(INDEX),
                                        normalized_version=idx['normalized_version'],
                                        lookup_normalized=len(idx['lookup_normalized'])),
                  execution=dict(requires_execute=True, single_arm=True,
                                 requires_external_freeze_anchor=True,
                                 no_fallback_to_four_arms=True, no_retry=True))
    (package / 'dry_run.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    return result


def _require_execute(execute):
    if not execute:
        raise SystemExit('refusing to start service-runtime run without --execute')


def run(package=PACKAGE, execute=False, freeze_anchor_sha=None, _launch=None,
        _master_factory=None, index=INDEX):
    _require_execute(execute)
    if not freeze_anchor_sha:
        raise SystemExit('service-runtime run requires external --freeze-anchor-sha')
    package = Path(package).resolve()
    commands = _read(package / 'commands.json')
    _preflight_run(package, index, commands=commands,
                   freeze_anchor_sha=freeze_anchor_sha)
    with _service_patches(index):
        return runner.run(package=package, execute=True, arm=ARM,
                          _launch=_launch, _master_factory=_master_factory)


def _jsonl(path):
    path = Path(path)
    rows = []
    if not path.is_file():
        return rows
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def _r4_rows(attempt):
    db = Path(attempt) / 'ctl_s0/r4/events.sqlite3'
    if db.is_file():
        import sqlite3
        with sqlite3.connect(str(db)) as conn:
            columns = [row[1] for row in conn.execute('PRAGMA table_info(events)')]
            rows = []
            for values in conn.execute('SELECT * FROM events ORDER BY event_id'):
                row = dict(zip(columns, values))
                if 'payload' in row and row['payload']:
                    try:
                        row.update(json.loads(row['payload']))
                    except (TypeError, ValueError):
                        pass
                rows.append(row)
            return rows
    return _jsonl(Path(attempt) / 'ctl_s0/r4/events.jsonl')


def _service_accounting(rows):
    integrity = flow_integrity(rows)
    totals = dict(unknown_rejected=0, queued=0, completed=0,
                  queue_full_rejected=0, invalid_rejected=0,
                  other_rejected=0, in_flight=0, total_occurrences=0)
    for counts in (integrity.get('by_topic') or {}).values():
        for key in totals:
            totals[key] += int(counts.get(key, 0) or 0)
    return dict(integrity=integrity, totals=totals,
                note='counts are occurrence categories from the existing R3/R4 flow; '
                     'unknown rejection, queued and completed are not merged')


def _median_from_ring(probe, key):
    """Return a median only when the bounded ring covers every attempt.

    The ring is a tail sample once attempts exceed its capacity; in that case
    the median is explicitly unavailable instead of being estimated from a
    biased tail.
    """
    events = (probe or {}).get('publish_events') or []
    recorded = int((probe or {}).get('publish_events_recorded') or 0)
    values = [event.get(key) for event in events
              if isinstance(event.get(key), (int, float))
              and not isinstance(event.get(key), bool)]
    values = [float(value) for value in values if math.isfinite(float(value))]
    covered = int((probe or {}).get('counters', {}).get('gate_attempts', 0))
    if not values:
        return None, 'unavailable_no_finite_values'
    if covered > recorded or len(values) < covered:
        return None, ('unavailable_tail_sample: ring holds %d of %d attempts'
                      % (recorded, covered))
    ordered = sorted(values)
    mid = len(ordered) // 2
    median = (ordered[mid] if len(ordered) % 2
              else (ordered[mid - 1] + ordered[mid]) / 2.0)
    return median, 'computed_from_complete_ring'


def _service_gate_95(rows):
    """Recompute the frozen 5 s warm-up / 1 s / 95% gate from R4 occurrences.

    This intentionally does not call ``flow_integrity``: that helper reports
    full-window occurrence accounting, not the frozen service gate.  A receive
    in the final second before ``finish`` is excluded by *receive* time, not
    accept time.  A mature but uncompleted occurrence is a timely failure with
    a known lower bound, while its final duration stays right-censored.
    """
    ns = 1_000_000_000
    ready = [row for row in rows if row.get('stage') == 'ready']
    end = [row for row in rows if row.get('stage') == 'run_end']
    result = dict(
        schema='svc-service-gate-95-v1',
        protocol='ready+5s <= receive < finish; deadline 1s inclusive; pass >= 95%',
        warmup_sec=SERVICE_WARMUP_SEC,
        deadline_sec=SERVICE_DEADLINE_SEC,
        threshold=SERVICE_THRESHOLD,
        start_ns=None, finish_ns=None, target_end_ns=None,
        accepted_train=0, mature=0, timely=0, ratio=None, gate=None,
        excluded_last_second_by_receive=0, unknown_receive=0,
        mature_uncompleted=0,
        final_duration_right_censored=True,
        uses_flow_integrity=False,
        uses_probe_subset=False,
        status='unavailable',
        reason=None,
    )
    if len(ready) != 1 or len(end) != 1:
        result['reason'] = 'missing_or_duplicate_ready_or_run_end'
        return result
    deadline_events = [row for row in rows if row.get('stage') == 'deadline_bound'
                       and row.get('common_deadline_ns') is not None]
    if not deadline_events:
        result['reason'] = 'missing_deadline_bound'
        return result
    target = int(deadline_events[-1]['common_deadline_ns'])
    starts = [int(ready[0]['monotonic_ns']) + int(SERVICE_WARMUP_SEC * ns)]
    stops = [int(row['monotonic_ns']) for row in rows
             if row.get('stage') == 'measurement_stop']
    finish = min([target, int(end[0]['monotonic_ns'])] + stops)
    start = starts[0]
    result.update(start_ns=start, target_end_ns=target, finish_ns=finish,
                  window_complete=(finish == target),
                  window_sec=max(0.0, (finish - start) / ns))
    by = {}
    for row in rows:
        for occurrence_id in row_occurrences(row):
            by.setdefault(occurrence_id, {}).setdefault(row['stage'], row)
    accepted = []
    for occurrence_id, stages in by.items():
        accept = stages.get('accept_train')
        if accept and start <= int(accept['monotonic_ns']) < finish:
            accepted.append((occurrence_id, stages))
    result['accepted_train'] = len(accepted)
    mature_rows = []
    for occurrence_id, stages in accepted:
        accept = stages['accept_train']
        receive = stages.get('rgb_received')
        done = stages.get('optimizer_completed')
        row = dict(occurrence_id=occurrence_id,
                   accepted_ns=int(accept['monotonic_ns']),
                   receive_ns=None if receive is None else int(receive['monotonic_ns']),
                   completed_ns=(None if not done or int(done['monotonic_ns']) > finish
                                 else int(done['monotonic_ns'])))
        if receive is None:
            row['status'] = 'unknown_receive'
            row['timely'] = None
            row['final_duration_sec'] = None
            result['unknown_receive'] += 1
            mature_rows.append(row)
            continue
        receive_ns = int(receive['monotonic_ns'])
        row['receive_to_accept_sec'] = (int(accept['monotonic_ns']) - receive_ns) / ns
        if receive_ns > finish - int(SERVICE_DEADLINE_SEC * ns):
            row['status'] = 'excluded_last_second_by_receive'
            row['timely'] = None
            row['final_duration_sec'] = None
            result['excluded_last_second_by_receive'] += 1
            continue
        valid = bool(
            done and int(done['monotonic_ns']) <= finish
            and done.get('completion_evidence') == 'cuda_event_synchronize'
            and done.get('finite_loss') is True
            and done.get('effective_gradient') is True)
        if valid:
            duration = (int(done['monotonic_ns']) - receive_ns) / ns
            row['status'] = 'completed'
            row['timely'] = duration <= SERVICE_DEADLINE_SEC
            row['final_duration_sec'] = duration
        else:
            lower_bound = max(0.0, (finish - receive_ns) / ns)
            row['status'] = 'mature_uncompleted_right_censored'
            row['timely'] = False
            row['final_duration_sec'] = None
            row['known_lower_bound_sec'] = lower_bound
            result['mature_uncompleted'] += 1
        mature_rows.append(row)
    result['mature_rows'] = mature_rows
    result['mature'] = len(mature_rows)
    result['timely'] = sum(1 for row in mature_rows if row.get('timely') is True)
    if not mature_rows:
        result['status'] = 'unavailable_no_mature_occurrence'
        return result
    if any(row.get('status') == 'unknown_receive' for row in mature_rows):
        result['status'] = 'unknown_receive'
        return result
    ratio = result['timely'] / len(mature_rows)
    result['ratio'] = ratio
    result['gate'] = ratio >= SERVICE_THRESHOLD
    result['status'] = 'pass' if result['gate'] else 'fail'
    return result


def analyze(attempt, out=None):
    attempt = Path(attempt).resolve()
    if out is None:
        out = attempt.parent.parent / 'analysis/service_runtime.json'
    base_result = pilot.analyze(attempt, out=None)
    probe_path = attempt / 'ctl_s0/service_runtime/summary.json'
    probe = _read(probe_path) if probe_path.is_file() else None
    r4 = _r4_rows(attempt)
    flow = _service_accounting(r4)
    gate = dict(probe.get('counters', {})) if probe else {}
    reasons = dict(probe.get('gate_reasons', {})) if probe else {}
    ages = dict(probe.get('ages', {})) if probe else {}
    candidates = int(gate.get('gate_candidates', 0))
    qualified = int(gate.get('gate_qualified_candidates', 0))
    published = int(gate.get('gate_published_cells', 0))
    nonempty = int(gate.get('gate_publish_nonempty', 0))
    events = (probe or {}).get('publish_events') or []
    call_over_budget = sum(1 for event in events
                           if event.get('publish_age_at_call_over_budget') is True)
    publish_exceptions = sum(1 for event in events
                             if event.get('publish_outcome') == 'exception')
    ages_out = {}
    for key, stat in ages.items():
        item = dict(stat)
        item['median_sec'], item['median_status'] = _median_from_ring(
            probe, key)
        ages_out[key] = item
    coverage = dict(
        recv_chain_observed=bool(gate.get('cloud_recv', 0)),
        binding_observed=bool(gate.get('lidar_bind_ok', 0)),
        train_with_evidence=bool(gate.get('train_view_with_evidence', 0)),
        confirmed_candidates_observed=candidates > 0,
        qualified_candidates_observed=qualified > 0,
        local_nonempty_publish_attempt_observed=published > 0 and nonempty > 0,
        status=('local_nonempty_attempt_observed_not_external_ack'
                if published > 0
                else 'unverified_no_effective_local_nonempty_attempt'),
        external_ack=False,
        evidence_scope='stage-persistence booleans only; not a per-occurrence '
                       'receive->binding->train->cell->gate join',
        denominators=dict(
            gate_attempts=int(gate.get('gate_attempts', 0)),
            confirmed_candidates=candidates,
            candidates_with_evidence_record=int(gate.get('gate_candidates_with_record', 0)),
            qualified_candidates=qualified,
            published_cells=published,
            local_nonempty_publish_attempts=nonempty,
            clear_attempts=int(gate.get('gate_clear_attempts', 0)),
        ),
        candidate_denominator=dict(
            candidate_frames=int(gate.get('candidate_frames', 0)),
            candidate_frames_empty=int(gate.get('candidate_frames_empty', 0)),
            note='candidate_frames counts every training selection, including '
                 'iterations with no dynamic mask/depth; it is not only frames '
                 'with dynamic candidates',
        ),
        local_publish_timing=dict(
            events_recorded=int((probe or {}).get('publish_events_recorded', 0)),
            events_capacity=int((probe or {}).get('publish_events_capacity', 0)),
            local_attempts=sum(1 for event in events
                               if event.get('local_publish_attempt') is True),
            returned=sum(1 for event in events
                         if event.get('publish_outcome') == 'returned'),
            exceptions=publish_exceptions,
            call_age_over_budget=call_over_budget,
            external_ack=False,
            note='gate_sample->local publish call and call->return are per-event '
                 'monotonic fields; a local return is not an external ACK',
        ),
        clear_reasons=reasons,
        note='a cleared or empty run never proves dynamic success; all rates use the '
             'confirmed-candidate denominator and are not conditioned on gate-passed rows. '
             'Local non-empty attempts are not subscriber acknowledgements.',
    )
    result = dict(base_result)
    result['schema'] = SCHEMA_ANALYSIS
    result['service_runtime_probe'] = probe
    result['observation_chain'] = gate
    result['observation_ages'] = ages_out
    result['dynamic_coverage'] = coverage
    result['service_accounting'] = flow
    result['service_gate_95'] = _service_gate_95(r4)
    result['observation_overhead'] = (probe or {}).get('overhead')
    result['analysis_semantics'] = (
        'Clock/coverage analysis only.  Empty output or a gate-passed subset does not '
        'establish the 0.1 s budget, 95% service, or dynamic detection quality. '
        'service_gate_95 is recomputed from R4 occurrences with the frozen 5 s '
        'warm-up/1 s/95% rule, not from flow_integrity or probe successes; exclude '
        'the final second by receive time and count mature-uncompleted rows as timely '
        'failures with right-censored final duration.')
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + '\n')
    result['output'] = str(out)
    return result


def _collect_hashes(package):
    package = Path(package)
    skip = ('attempts', 'analysis', 'baseline', 'source_snapshot', 'manifest.json',
            'freeze_anchor.json', 'freeze_anchor.sha256', 'docs.sha256',
            'generated.sha256', 'input.sha256',
            'source.sha256', 'consumed_source.sha256', 'evidence.sha256',
            'prepare_stdout.json', 'dry_run_stdout.json', 'replay_check.txt')
    rows = []
    for path in sorted(package.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(package)
        if any(str(rel) == item or str(rel).startswith(item + '/') for item in skip):
            continue
        rows.append('%s  %s' % (_sha(path), rel))
    return rows


def freeze(package=PACKAGE, report=None, delivery=None):
    package = Path(package).resolve()
    if report is None:
        report = DEFAULT_REPORT
    if delivery is None:
        delivery = package / 'delivery.md'
    report = Path(report)
    delivery = Path(delivery)
    for path in (report, delivery):
        if not path.is_file():
            raise SystemExit('service-runtime freeze: missing document %s' % path)
    prepare_payload = _read(package / 'prepare.json')
    patch = _write_task_patch(package)
    fix_patch = _write_fix_patch(package)
    docs_lines = ['%s  %s' % (_sha(report), report.relative_to(ROOT)),
                  '%s  %s' % (_sha(delivery), delivery.relative_to(ROOT))]
    (package / 'docs.sha256').write_text('\n'.join(docs_lines) + '\n')
    source_rows = []
    for key, path in _source_paths().items():
        source_rows.append('%s  %s' % (_sha(path), path.relative_to(ROOT)))
    (package / 'source.sha256').write_text('\n'.join(source_rows) + '\n')
    input_rows = []
    for key, item in sorted(prepare_payload.get('inputs', {}).items()):
        input_rows.append('%s  %s' % (item['sha256'], item['path']))
    (package / 'input.sha256').write_text('\n'.join(input_rows) + '\n')
    generated_rows = []
    for rel, sha in sorted(prepare_payload.get('generated_files', {}).items()):
        generated_rows.append('%s  %s' % (sha, rel))
    (package / 'generated.sha256').write_text('\n'.join(generated_rows) + '\n')
    consumed = [
        '%s  %s' % (_sha(ROOT / 'docs/stage6/tmr_preflight/tm_service_fix_revision2_review.md'),
                    'docs/stage6/tmr_preflight/tm_service_fix_revision2_review.md'),
        '%s  %s' % (_sha(ROOT / 'docs/stage6/tmr_preflight/tm_service_fix_revision2_review.json'),
                    'docs/stage6/tmr_preflight/tm_service_fix_revision2_review.json'),
        '%s  %s' % (_sha(ROOT / 'docs/stage6/tmr_preflight/tm_service_fix_report.md'),
                    'docs/stage6/tmr_preflight/tm_service_fix_report.md'),
        '%s  %s' % (_sha(ROOT / 'docs/stage6/tmr_preflight/tm_kf_service_reconciliation.md'),
                    'docs/stage6/tmr_preflight/tm_kf_service_reconciliation.md'),
        '%s  %s' % (_sha(ROOT / 'docs/stage6/tmr_preflight/tm_dynamic_voxel_clock_diagnosis.md'),
                    'docs/stage6/tmr_preflight/tm_dynamic_voxel_clock_diagnosis.md'),
        '%s  %s' % (_sha(ROOT / 'docs/stage6/tmr_preflight/tm_service_diagnosis_errata.md'),
                    'docs/stage6/tmr_preflight/tm_service_diagnosis_errata.md'),
    ]
    (package / 'consumed_source.sha256').write_text('\n'.join(consumed) + '\n')
    evidence_rows = _collect_hashes(package)
    (package / 'evidence.sha256').write_text('\n'.join(evidence_rows) + '\n')
    manifest = dict(
        schema=SCHEMA_MANIFEST, task='SVC-R1', revision='R1',
        package=str(package.relative_to(ROOT)), arm=ARM, no_run=True,
        no_commit=True, old_package_overwritten=False,
        status='prepared_cpu_only_no_ros_gpu',
        prepare=dict(path=str((package / 'prepare.json').relative_to(ROOT)),
                     sha256=_sha(package / 'prepare.json')),
        dry_run=dict(path=str((package / 'dry_run.json').relative_to(ROOT)),
                     sha256=_sha(package / 'dry_run.json')),
        commands=dict(path=str((package / 'commands.json').relative_to(ROOT)),
                      sha256=_sha(package / 'commands.json')),
        patch=dict(path=str(patch.relative_to(ROOT)), sha256=_sha(patch),
                   files=len(TASK_FILES), replay_verified=True,
                   scope='complete patch from the original dirty baseline'),
        fix_increment=dict(path=str(fix_patch.relative_to(ROOT)),
                           sha256=_sha(fix_patch),
                           scope='B1/B2/M1-M8 revision only, first version -> revision1'),
        first_version=dict(
            path=str((package / 'first_version_snapshot').relative_to(ROOT)),
            sha256=_sha(package / 'first_version_snapshot.sha256'),
            files=len(TASK_FILES)),
        report=dict(path=str(report.relative_to(ROOT)), sha256=_sha(report)),
        delivery=dict(path=str(delivery.relative_to(ROOT)), sha256=_sha(delivery)),
        docs=dict(path=str((package / 'docs.sha256').relative_to(ROOT)),
                  sha256=_sha(package / 'docs.sha256'), files=len(docs_lines)),
        source=dict(path=str((package / 'source.sha256').relative_to(ROOT)),
                    sha256=_sha(package / 'source.sha256'),
                    named_files=len(source_rows)),
        inputs=dict(path=str((package / 'input.sha256').relative_to(ROOT)),
                    sha256=_sha(package / 'input.sha256'), files=len(input_rows)),
        generated=dict(path=str((package / 'generated.sha256').relative_to(ROOT)),
                       sha256=_sha(package / 'generated.sha256'),
                       files=len(generated_rows)),
        consumed_source=dict(
            path=str((package / 'consumed_source.sha256').relative_to(ROOT)),
            sha256=_sha(package / 'consumed_source.sha256'), files=len(consumed)),
        evidence=dict(path=str((package / 'evidence.sha256').relative_to(ROOT)),
                      sha256=_sha(package / 'evidence.sha256'),
                      files=len(evidence_rows)),
        baseline=dict(path=str((package / 'baseline').relative_to(ROOT)),
                      head=prepare_payload['baseline']['head'],
                      tracked_dirty_patch_sha256=prepare_payload['baseline'][
                          'tracked_dirty_patch_sha256']),
        inputs_frozen=prepare_payload['inputs'],
        policy=prepare_payload['policy'],
        observation=prepare_payload['observation'],
        commands_text=dict(
            prepare='scripts/tm_service_runtime.py prepare --package '
                    'output/s6/tmr_preflight/service_runtime_r1',
            dry_run='scripts/tm_service_runtime.py dry-run --package '
                    'output/s6/tmr_preflight/service_runtime_r1',
            run='scripts/tm_service_runtime.py run --package '
                'output/s6/tmr_preflight/service_runtime_r1 --execute '
                '--freeze-anchor-sha <freeze_anchor.sha256>',
            analyze='scripts/tm_service_runtime.py analyze --attempt <attempt> '
                    '--out output/s6/tmr_preflight/service_runtime_r1/analysis/service_runtime.json',
        ),
    )
    manifest_path = package / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    anchor = dict(
        schema=SCHEMA_ANCHOR,
        prepare_sha256=_sha(package / 'prepare.json'),
        manifest_sha256=_sha(manifest_path),
        task_patch_sha256=_sha(patch),
        frozen40_sha256=_sha(FROZEN40),
    )
    anchor_path = package / 'freeze_anchor.json'
    anchor_path.write_text(json.dumps(anchor, indent=2, sort_keys=True) + '\n')
    anchor_sha = _sha(anchor_path)
    (package / 'freeze_anchor.sha256').write_text(
        '%s  freeze_anchor.json\n' % anchor_sha)
    return dict(anchor_sha256=anchor_sha, manifest=manifest, anchor=anchor)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('prepare', 'dry-run', 'run', 'freeze', 'analyze'))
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
    parser.add_argument('--report', default='')
    parser.add_argument('--delivery', default='')
    args = parser.parse_args(argv)
    if args.mode == 'prepare':
        report = prepare(Path(args.package), args.dataset, Path(args.bag_index),
                         Path(args.terminal_eval_manifest), Path(args.pose_alternatives))
    elif args.mode == 'dry-run':
        report = dry_run(Path(args.package))
    elif args.mode == 'freeze':
        report = freeze(Path(args.package),
                        report=Path(args.report) if args.report else None,
                        delivery=Path(args.delivery) if args.delivery else None)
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
