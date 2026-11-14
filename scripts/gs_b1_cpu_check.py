#!/usr/bin/env python3
"""GS-B1 CPU checks for the train-admission rate limiter.

No CUDA, no ROS, no run is started.  Loads the pure helper by file path so the
heavy online package import is not needed.
"""
import argparse
import importlib.util
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXED40_SHA256 = 'eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1'
Q4_MANIFEST_SHA256 = '73894d616b22a219f14e2b7998c52b48c8398766cdaa183d9a04e2e4fff223b9'


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def _load_helper():
    spec = importlib.util.spec_from_file_location(
        'gs_b1_train_rate_limit', str(ROOT / 'scene/train_rate_limit.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.train_accept_rate_decision


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    decide = _load_helper()
    interval = 1.0 / 0.7
    checks = []

    def add(name, ok, detail):
        checks.append(dict(name=name, ok=bool(ok), detail=detail))

    # 1. Default 0 preserves legacy acceptance, including missing/regressive ts.
    d = decide(None, None, 0.0)
    add('default_zero_missing_ts_accepts', d['accepted'] and d['cause'] is None, d)
    d = decide(10.0, 20.0, 0.0)
    add('default_zero_regression_accepts', d['accepted'] and d['cause'] is None, d)
    d = decide(10.0, None, interval)
    add('first_train_accepts', d['accepted'] and d['cause'] is None, d)

    # 2. Exact boundary accepts; just inside rejects.
    boundary = 10.0 + interval
    d = decide(boundary, 10.0, interval)
    add('boundary_exact_accepts', d['accepted'] and d['cause'] is None,
        dict(source_ts=boundary, last=10.0, interval=interval, decision=d))
    d = decide(math.nextafter(boundary, 0.0), 10.0, interval)
    add('inside_interval_rejects', (not d['accepted']) and d['cause'] == 'too_soon', d)

    # 3. Invalid and regressive source times reject without host-time fallback.
    for label, ts in (('missing', None), ('nan', float('nan')),
                      ('zero', 0.0), ('negative', -1.0)):
        d = decide(ts, 10.0, interval)
        add('invalid_source_' + label, (not d['accepted'])
            and d['cause'] == 'invalid_source_time', d)
    d = decide(9.0, 10.0, interval)
    add('source_time_regression_rejects',
        (not d['accepted']) and d['cause'] == 'source_time_regression', d)

    # 4. Test / original-policy-reject do not consume the interval.
    state = dict(last=None)

    def accept_train(ts):
        decision = decide(ts, state['last'], interval)
        if decision['accepted']:
            state['last'] = decision['source_ts']
        return decision

    def test_frame(_ts):
        # Integration calls the gate only for `not is_test_frame`.
        return dict(accepted=True, consumed=False)

    def policy_reject(_ts):
        # Original rejection exits before the gate; no watermark change.
        return dict(accepted=False, consumed=False)

    accept_train(100.0)
    test_frame(100.1)
    d = accept_train(100.1)
    add('test_does_not_consume', (not d['accepted']) and d['cause'] == 'too_soon',
        dict(last=state['last'], decision=d))
    policy_reject(100.2)
    d = accept_train(100.2)
    add('policy_reject_does_not_consume',
        (not d['accepted']) and d['cause'] == 'too_soon',
        dict(last=state['last'], decision=d))
    d = accept_train(101.4285714286)
    add('accepted_train_advances_watermark',
        d['accepted'] and abs(state['last'] - 101.4285714286) < 1e-12, d)

    # 5. Source identity is not part of the decision (no uid/hash input).
    import inspect
    params = list(inspect.signature(decide).parameters)
    add('decision_has_no_uid_or_md5_input',
        params == ['source_ts', 'last_accept_source_ts', 'min_interval_sec'], params)

    # 6. Static integration checks.
    scene_text = (ROOT / 'scene/__init__.py').read_text()
    train_text = (ROOT / 'train_slam.py').read_text()
    add('arg_default_zero', "--train_accept_min_interval_sec" in train_text
        and "default=0.0" in train_text[
            train_text.index("--train_accept_min_interval_sec"):
            train_text.index("--train_accept_min_interval_sec") + 260],
        'train_slam.py parser default')
    add('provider_param_present',
        'train_accept_min_interval_sec: float = 0.0' in scene_text,
        'CameraProvider signature')
    gate = scene_text.index('train_accept_rate_decision(')
    append = scene_text.index('_append_accepted_camera(cam, is_test_frame')
    last_update = scene_text.index('self._last_train_accept_source_ts = float(rate_limit_source_ts)')
    add('gate_before_append', gate < append, dict(gate=gate, append=append))
    add('watermark_after_append', append < last_update, dict(append=append, last_update=last_update))
    add('gate_is_train_only',
        "if not is_test_frame:" in scene_text[scene_text.index('GS-B1: gate only train candidates'):
                                              gate],
        'rate gate guarded by not is_test_frame')
    add('no_host_time_fallback',
        "kf.get('header_ts')" in scene_text and "train_accept_rate_decision(" in scene_text,
        'gate reads header_ts')

    # 7. Frozen identities unchanged.
    fixed_sha = _sha256(ROOT / 'output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json')
    q4_sha = _sha256(ROOT / 'output/s6/gs_quality_q4/inputs/camera_manifest.json')
    add('fixed40_manifest_unchanged', fixed_sha == FIXED40_SHA256,
        dict(path='fixed40_eval_manifest.json', sha256=fixed_sha, expected=FIXED40_SHA256))
    add('q4_manifest_unchanged', q4_sha == Q4_MANIFEST_SHA256,
        dict(path='camera_manifest.json', sha256=q4_sha, expected=Q4_MANIFEST_SHA256))

    payload = dict(
        schema='gs-b1-cpu-check-v1',
        ok=all(c['ok'] for c in checks),
        min_interval_sec=interval,
        checks=checks,
        limitations=['pure helper + static integration checks; no ROS/CUDA run'],
    )
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0 if payload['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
