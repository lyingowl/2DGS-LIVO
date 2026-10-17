#!/usr/bin/env python3
"""Synthetic CPU test for the N5 terminal post-evaluation analyzer.

Builds terminal CSV/attempts, the R3 terminal manifest/events and a real SQLite
R4 ledger shaped like production output.  Checks pairing, whole-image validity,
the test-only terminal endpoint, the two 95% service guards, missing-evidence
fail-closed behaviour and the pre-registered adoption rule.  No CUDA, ROS,
rasterizer or provider is used.
"""
import csv
import io
import json
import sqlite3
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

import tm_n5_runner as runner  # noqa: E402

FIELDS = ('schema', 'phase', 'domain', 'split', 'frame_uid', 'image_md5',
          'metric_schema', 'metric_version', 'mask_id', 'psnr', 'valid',
          'n_elements', 'sse_rgb', 'mse_rgb', 'snapshot_digest', 'map_epoch',
          'capture_monotonic_ns')
READY_NS = 1_000_000_000_000
DEADLINE_NS = READY_NS + int(round(runner.DEADLINE_OFFSET_SEC * 1e9))
DIGEST = 'synthetic-digest'
EPOCH = 7


def row(md5, psnr, uid, *, split='test', valid=True, metric_schema=2,
        mask_id='full', digest=DIGEST, epoch=EPOCH,
        capture_ns=DEADLINE_NS + 10**9):
    return dict(schema='tmr-r3b-v1', phase='terminal', domain='terminal',
                split=split, frame_uid=uid, image_md5=md5,
                metric_schema=metric_schema, metric_version='rgb_sse_v1',
                mask_id=mask_id, psnr=psnr, valid=str(valid).lower(), n_elements=3,
                sse_rgb=1.0, mse_rgb=1.0, snapshot_digest=digest,
                map_epoch=epoch, capture_monotonic_ns=capture_ns)


def _write_csv(path, rows):
    fields = sorted(set(FIELDS) | {key for entry in rows for key in entry})
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue())


def _write_r4(run_dir, *, accept_train=100, completions=100,
              accepted_test_uids=(), ready_ns=READY_NS, deadline_ns=DEADLINE_NS,
              run_end=True, overrun=0, accept_test_after_deadline=()):
    r4 = Path(run_dir) / 'r4'
    r4.mkdir(parents=True, exist_ok=True)
    start = ready_ns + runner.SERVICE_WARMUP_NS
    width = deadline_ns - start
    events = []

    def add(stage, at_ns, **extra):
        events.append(dict(schema='tmr-r4-flow-v1', event_id=len(events) + 1,
                           stage=stage, occurrence_id=extra.pop('occurrence_id', None),
                           monotonic_ns=int(at_ns), clock='host_monotonic_ns', **extra))

    add('ready', ready_ns)
    add('deadline_bound', ready_ns + 1, common_deadline_ns=deadline_ns)
    for index in range(int(accept_train)):
        add('accept_train', start + (index + 1) * width // (accept_train + 1),
            occurrence_id='train:%d' % index, frame_uid=10000 + index)
    for index in range(int(completions)):
        add('optimizer_completed', start + (index + 1) * width // (completions + 1),
            occurrence_id='train:%d' % index, frame_uid=10000 + index,
            completion_evidence='cuda_event_synchronize',
            finite_loss=True, effective_gradient=True)
    for index, uid in enumerate(accepted_test_uids):
        add('accept_test', deadline_ns - 10**9 - index,
            occurrence_id='test:%d' % index, frame_uid=int(uid))
    for index, uid in enumerate(accept_test_after_deadline):
        add('accept_test', deadline_ns + 10**9 + index,
            occurrence_id='late-test:%d' % index, frame_uid=int(uid))
    for index in range(int(overrun)):
        add('optimizer_completed', deadline_ns + 10**6 + index,
            occurrence_id='overrun:%d' % index, frame_uid=20000 + index,
            completion_evidence='cuda_event_synchronize',
            finite_loss=True, effective_gradient=True)
    add('run_end', (deadline_ns + 10**9) if run_end else (deadline_ns - 5 * 10**9))
    db = sqlite3.connect(str(r4 / 'events.sqlite3'))
    db.execute('CREATE TABLE events (event_id INTEGER PRIMARY KEY, stage TEXT, '
               'occurrence_id TEXT, monotonic_ns INTEGER, payload TEXT)')
    for event in events:
        db.execute('INSERT INTO events VALUES(?,?,?,?,?)',
                   (event['event_id'], event['stage'], event['occurrence_id'],
                    event['monotonic_ns'], json.dumps(event)))
    db.commit()
    db.close()
    (r4 / 'integrity_service.json').write_text(json.dumps(dict(
        preview=dict(p10_hz=2.4, max_gap_sec=0.6),
        checks=dict(preview_rate=dict(value=True),
                    preview_gap=dict(value=True)))))


def _write_terminal(run_dir, rows, attempts, *, digest=DIGEST, epoch=EPOCH,
                    deadline_ns=DEADLINE_NS, manifest_overrides=None,
                    snapshot_missing=False):
    r3 = Path(run_dir) / 'model/tmr_r3'
    terminal = r3 / 'terminal'
    terminal.mkdir(parents=True, exist_ok=True)
    _write_csv(terminal / 'measurements.csv', rows)
    with open(r3 / 'measurement_attempts.jsonl', 'w') as stream:
        for md5, uid in attempts:
            stream.write(json.dumps(dict(
                phase='terminal', status='valid', frame_uid=int(uid),
                metric=dict(image_md5=md5, split='test', frame_uid=int(uid)))) + '\n')
    events = [dict(phase='terminal', event='snapshot_completed', total_ms=123.0,
                   costs={'render_ms': 100.0})]
    if snapshot_missing:
        events.append(dict(phase='terminal', event='snapshot_missing',
                           reason='synthetic failure', total_ms=90.0))
    (r3 / 'events.jsonl').write_text(
        ''.join(json.dumps(event) + '\n' for event in events))
    manifest = dict(
        schema='tmr-terminal-v1', kind='terminal', phase='terminal',
        common_deadline_monotonic_ns=deadline_ns,
        deadline_known=True, deadline_reached=True,
        overrun_contaminated=False, receipt_status='complete', receipt_count=len(rows),
        receipt_invalid=[], map_mutation_after_deadline=False,
        terminal_measurements_nonempty=bool(rows),
        n_supported=len(rows), out_of_bounds_completions=[],
        target_progress_sec=137.5,
        target_label='actual_consumed_watermark_not_target_140',
        admitted_progress_max=137.5, consumed_progress_max=137.5,
        snapshot_digest=digest, map_epoch=epoch,
        strict_same_budget_quality_adopt=False,
        quality_adopt=False,
        terminal_quality_status='synthetic')
    manifest.update(manifest_overrides or {})
    (terminal / 'manifest.json').write_text(json.dumps(manifest, indent=2,
                                                       sort_keys=True))


def write_arm(root, run_id, rows, attempts, *, accept_train=100,
              completions=100, digest=DIGEST, epoch=EPOCH,
              manifest_overrides=None, snapshot_missing=False, run_end=True,
              overrun=0, accept_test_after_deadline=(),
              accepted_test_uids=None):
    run_dir = Path(root) / 'runs' / run_id
    _write_terminal(run_dir, rows, attempts, digest=digest, epoch=epoch,
                    manifest_overrides=manifest_overrides,
                    snapshot_missing=snapshot_missing)
    if accepted_test_uids is None:
        accepted_test_uids = sorted({uid for _, uid in attempts}
                                    | {entry['frame_uid'] for entry in rows})
    _write_r4(run_dir, accept_train=accept_train, completions=completions,
              accepted_test_uids=accepted_test_uids, run_end=run_end,
              overrun=overrun,
              accept_test_after_deadline=accept_test_after_deadline)
    return run_dir


def manifest(path):
    return json.loads(Path(path).read_text())


def seed_rows(seed, count, gain):
    common = ['s%d-id%02d' % (seed, i) for i in range(count)]
    ctl = [row(md5, 20.0 + i * 0.1, 1000 + i)
           for i, md5 in enumerate(common)]
    n5 = [row(md5, 20.0 + i * 0.1 + gain, 1000 + i)
          for i, md5 in enumerate(common)]
    return common, ctl, n5


def case_adopt(root):
    for seed, count, gain in ((0, 10, 0.3), (1, 8, 0.25)):
        common, ctl, n5 = seed_rows(seed, count, gain)
        ctl.append(row('ctl-only-%d' % seed, 18.0, 3000 + seed))
        n5.append(row('n5-only-%d' % seed, 18.0, 3000 + seed))
        ctl_attempts = [(md5, 1000 + i) for i, md5 in enumerate(common)]
        n5_attempts = [(md5, 1000 + i) for i, md5 in enumerate(common)]
        ctl_attempts.append(('ctl-only-%d' % seed, 3000 + seed))
        n5_attempts.append(('n5-only-%d' % seed, 3000 + seed))
        ctl_attempts.append(('missing-ctl-%d' % seed, 4000 + seed))
        n5_attempts.append(('missing-n5-%d' % seed, 4000 + seed))
        write_arm(root, 'ctl_s%d' % seed, ctl, ctl_attempts)
        write_arm(root, 'n5_s%d' % seed, n5, n5_attempts)
    result = runner.analyze(root)
    s0 = result['per_seed']['seed0']
    assert s0['n_common'] == 10 and abs(s0['median_gain_db'] - 0.3) < 1e-9
    assert s0['terminal_ok'] is True and s0['service_ok'] is True
    assert s0['ctl']['terminal']['checks']['receipt_complete'] is True
    assert s0['n5']['service']['preview']['p10_hz'] == 2.4
    assert result['per_seed']['seed1']['n_common'] == 8
    assert s0['n_attempted_common'] == 10
    assert s0['ctl_missing'] == ['missing-ctl-0']
    assert s0['n5_missing'] == ['missing-n5-0']
    assert s0['ctl_only'] == ['ctl-only-0']
    assert s0['n5_only'] == ['n5-only-0']
    assert s0['protocol_ok'] and s0['has_min_common']
    assert result['quality_pass'] and result['protocol_pass'] and result['service_pass']
    assert result['quality_adopt'] is True
    assert len(s0['per_image']) == 10
    assert (root / 'analysis.md').is_file()
    assert (root / 'analysis.json').is_file()


def case_small_and_negative(root):
    for seed in (0, 1):
        count = 5 if seed == 0 else 10
        gain = 1.0 if seed == 0 else -0.1
        common, ctl, n5 = seed_rows(seed, count, gain)
        attempts = [(md5, 1000 + i) for i, md5 in enumerate(common)]
        write_arm(root, 'ctl_s%d' % seed, ctl, attempts)
        write_arm(root, 'n5_s%d' % seed, n5, attempts)
    result = runner.analyze(root)
    assert result['per_seed']['seed0']['has_min_common'] is False
    assert abs(result['per_seed']['seed0']['median_gain_db'] - 1.0) < 1e-9
    assert abs(result['per_seed']['seed1']['median_gain_db'] - (-0.1)) < 1e-9
    assert result['quality_adopt'] is False
    assert result['quality_pass'] is False
    assert 'quality_pass' in result['quality_adopt_reasons']['failed']


def case_invalid_and_protocol(root):
    common, ctl, n5 = seed_rows(0, 9, 0.4)
    ctl += [
        row('invalid-schema', 99.0, 2001, metric_schema=1),
        row('invalid-mask', 99.0, 2002, mask_id='dynamic'),
        row('invalid-valid', 99.0, 2003, valid=False),
        row('invalid-nomask', 99.0, 2004, mask_id=''),
        row('duplicate', 20.0, 2005),
        row('duplicate', 30.0, 2006),
        row('train-row', 99.0, 2007, split='train'),
    ]
    bad_version = row('invalid-version', 99.0, 2008)
    bad_version['metric_version'] = 'rgb_sse_v0'
    ctl.append(bad_version)
    bad_elements = row('invalid-elements', 99.0, 2009)
    bad_elements['n_elements'] = 4
    ctl.append(bad_elements)
    ctl_attempts = [(md5, 1000 + i) for i, md5 in enumerate(common)]
    ctl_attempts += [('invalid-schema', 2001), ('duplicate', 2005),
                     ('train-row', 2007)]
    n5_attempts = [(md5, 1000 + i) for i, md5 in enumerate(common)]
    write_arm(root, 'ctl_s0', ctl, ctl_attempts)
    write_arm(root, 'n5_s0', n5, n5_attempts)
    for run_id in ('ctl_s1', 'n5_s1'):
        _, ctl1, n51 = seed_rows(1, 9, 0.2)
        attempts = [(md5, 1000 + i) for i, md5 in enumerate(common)]
        write_arm(root, run_id, ctl1 if run_id.startswith('ctl') else n51,
                  attempts)
    result = runner.analyze(root)
    s0 = result['per_seed']['seed0']
    assert s0['protocol_ok'] is False, 'non-test terminal rows must fail the protocol gate'
    assert s0['ctl']['skipped']['non_test_rows'] == 1
    assert 'invalid-schema' in s0['ctl_rejected']
    assert 'invalid-mask' in s0['ctl_rejected']
    assert 'invalid-valid' in s0['ctl_rejected']
    assert 'invalid-nomask' in s0['ctl_rejected']
    assert 'invalid-version' in s0['ctl_rejected']
    assert 'invalid-elements' in s0['ctl_rejected']
    assert 'duplicate' in s0['ctl_rejected']
    assert s0['n_common'] == 9
    assert result['quality_adopt'] is False


def _quality_package(root):
    for seed, count, gain in ((0, 10, 0.3), (1, 10, 0.3)):
        common, ctl, n5 = seed_rows(seed, count, gain)
        attempts = [(md5, 1000 + i) for i, md5 in enumerate(common)]
        write_arm(root, 'ctl_s%d' % seed, ctl, attempts)
        write_arm(root, 'n5_s%d' % seed, n5, attempts)


def case_terminal_contamination(root):
    """Overrun, missing receipt, digest mismatch and early capture are all false."""
    _quality_package(root)
    target = root / 'runs/n5_s0/model/tmr_r3/terminal/manifest.json'
    bad = manifest(target)
    bad.update(overrun_contaminated=True, receipt_status='missing', receipt_count=0,
               map_mutation_after_deadline=True,
               strict_same_budget_quality_adopt=False, quality_adopt=False)
    target.write_text(json.dumps(bad, indent=2, sort_keys=True))
    result = runner.analyze(root)
    n5 = result['per_seed']['seed0']['n5']['terminal']
    assert n5['ok'] is False
    assert n5['checks']['not_overrun'] is False
    assert n5['checks']['receipt_complete'] is False
    assert result['quality_adopt'] is False
    assert 'terminal_ok' in ' '.join(n5['reasons']) or 'not_overrun' in ' '.join(n5['reasons'])

    # The old strict/D field being false is not itself used, but the independent
    # snapshot checks must still reject a wrong digest, epoch and early capture.
    with tempfile.TemporaryDirectory(prefix='n5-bad-digest-') as directory:
        root2 = Path(directory)
        _quality_package(root2)
        rows = []
        path = root2 / 'runs/n5_s0/model/tmr_r3/terminal/measurements.csv'
        with open(path, newline='') as stream:
            rows = list(csv.DictReader(stream))
        rows[0]['snapshot_digest'] = 'other-digest'
        _write_csv(path, rows)
        result = runner.analyze(root2)
        assert result['per_seed']['seed0']['n5']['terminal']['ok'] is False
        assert 'snapshot_digest_matches' in result['per_seed']['seed0']['n5']['terminal']['reasons']
        assert result['quality_adopt'] is False

    with tempfile.TemporaryDirectory(prefix='n5-early-capture-') as directory:
        root3 = Path(directory)
        _quality_package(root3)
        path = root3 / 'runs/n5_s0/model/tmr_r3/terminal/measurements.csv'
        with open(path, newline='') as stream:
            rows = list(csv.DictReader(stream))
        rows[0]['capture_monotonic_ns'] = str(DEADLINE_NS - 1)
        _write_csv(path, rows)
        result = runner.analyze(root3)
        assert 'capture_after_deadline' in result['per_seed']['seed0']['n5']['terminal']['reasons']
        assert result['quality_adopt'] is False

    with tempfile.TemporaryDirectory(prefix='n5-late-accept-') as directory:
        root4 = Path(directory)
        _quality_package(root4)
        run_dir = root4 / 'runs/n5_s0'
        (run_dir / 'r4/events.sqlite3').unlink()
        _write_r4(run_dir, accepted_test_uids=[],
                  accept_test_after_deadline=[1000])
        result = runner.analyze(root4)
        assert result['per_seed']['seed0']['n5']['terminal']['ok'] is False
        assert 'accepted_test_before_deadline' in \
            result['per_seed']['seed0']['n5']['terminal']['reasons']
        assert result['quality_adopt'] is False


def case_service_failures(root):
    _quality_package(root)
    # N5 accepts only 90% of ctl's train frames.
    run_dir = root / 'runs/n5_s0'
    (run_dir / 'r4/events.sqlite3').unlink()
    _write_r4(run_dir, accept_train=90, completions=100,
              accepted_test_uids=list(range(1000, 1010)))
    result = runner.analyze(root)
    s0 = result['per_seed']['seed0']
    assert s0['service_ok'] is False
    assert s0['service_checks']['accept_train_n5_ge_ctl95'] is False
    assert result['service_pass'] is False and result['quality_adopt'] is False
    assert 'service_pass' in result['quality_adopt_reasons']['failed']

    with tempfile.TemporaryDirectory(prefix='n5-rate-') as directory:
        root2 = Path(directory)
        _quality_package(root2)
        run_dir = root2 / 'runs/n5_s0'
        (run_dir / 'r4/events.sqlite3').unlink()
        _write_r4(run_dir, accept_train=100, completions=90,
                  accepted_test_uids=list(range(1000, 1010)))
        result = runner.analyze(root2)
        assert result['per_seed']['seed0']['service_checks'][
            'completion_rate_n5_ge_ctl95'] is False
        assert result['quality_adopt'] is False

    with tempfile.TemporaryDirectory(prefix='n5-noledger-') as directory:
        root3 = Path(directory)
        _quality_package(root3)
        (root3 / 'runs/n5_s0/r4/events.sqlite3').unlink()
        result = runner.analyze(root3)
        n5 = result['per_seed']['seed0']['n5']
        assert n5['service']['available'] is False
        assert n5['service']['service_ok'] is False
        assert result['quality_adopt'] is False
        assert result['service_pass'] is False


def case_missing_terminal_and_attempts(root):
    _quality_package(root)
    (root / 'runs/n5_s0/model/tmr_r3/terminal/measurements.csv').unlink()
    result = runner.analyze(root)
    n5 = result['per_seed']['seed0']['n5']
    assert n5['attempts_available'] is True
    assert 'missing_terminal_measurements' in n5['errors']
    assert n5['terminal']['ok'] is False
    assert result['quality_adopt'] is False
    assert (root / 'analysis.json').is_file(), 'analyzer must not crash on missing terminal'

    with tempfile.TemporaryDirectory(prefix='n5-noattempts-') as directory:
        root2 = Path(directory)
        _quality_package(root2)
        (root2 / 'runs/n5_s0/model/tmr_r3/measurement_attempts.jsonl').unlink()
        result = runner.analyze(root2)
        n5 = result['per_seed']['seed0']['n5']
        assert n5['attempts_available'] is False
        assert result['per_seed']['seed0']['protocol_ok'] is False
        assert result['quality_adopt'] is False


def case_ambiguous_identity(root):
    _quality_package(root)
    run_dir = root / 'runs/n5_s0'
    path = run_dir / 'model/tmr_r3/terminal/measurements.csv'
    with open(path, newline='') as stream:
        rows = list(csv.DictReader(stream))
    rows.append(row('another-md5', 22.0, int(rows[0]['frame_uid'])))
    _write_csv(path, rows)
    result = runner.analyze(root)
    n5 = result['per_seed']['seed0']['n5']
    assert n5['attempts_available'] is True
    assert result['per_seed']['seed0']['protocol_ok'] is False
    assert result['quality_adopt'] is False


def case_attempt_root_resolution(root):
    """A run_result attempt_root wins over stale runs/; no silent fallback."""
    _quality_package(root)  # stale but valid-looking runs/
    attempt_root = root / 'attempts/attempt_20260101T000000Z'
    for run_id in ('ctl_s0', 'n5_s0', 'ctl_s1', 'n5_s1'):
        (attempt_root / run_id).mkdir(parents=True)
    # The fresh attempt has no terminal files: analysis must be false.
    (root / 'run_result.json').write_text(json.dumps(dict(
        schema='tmr-n5-runner-result-v1', attempt_root=str(attempt_root),
        latest_attempt_root=str(attempt_root), arms={}, ok=False)))
    result = runner.analyze(root)
    assert result['runs_root_source'] == 'run_result:latest_attempt_root'
    assert result['per_seed']['seed0']['ctl']['terminal']['ok'] is False
    assert result['quality_adopt'] is False
    assert 'missing_terminal_measurements' in \
        result['per_seed']['seed0']['ctl']['errors']

    with tempfile.TemporaryDirectory(prefix='n5-ambiguous-') as directory:
        root2 = Path(directory)
        _quality_package(root2)
        (root2 / 'attempts/attempt_x').mkdir(parents=True)
        try:
            runner.analyze(root2)
        except ValueError as exc:
            assert 'ambiguous analysis root' in str(exc)
        else:
            raise AssertionError('ambiguous runs/ + attempts/ was not refused')


def main():
    cases = (
        ('adopt', case_adopt),
        ('small/negative', case_small_and_negative),
        ('invalid/protocol', case_invalid_and_protocol),
        ('terminal contamination', case_terminal_contamination),
        ('service failures', case_service_failures),
        ('missing terminal/attempts', case_missing_terminal_and_attempts),
        ('ambiguous identity', case_ambiguous_identity),
        ('attempt root resolution', case_attempt_root_resolution),
    )
    for name, fn in cases:
        with tempfile.TemporaryDirectory(prefix='n5-analysis-') as directory:
            fn(Path(directory))
        print('N5 ANALYSIS CHECK PASS: %s' % name)
    print('N5 ANALYSIS CHECKS PASSED: %d' % len(cases))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
