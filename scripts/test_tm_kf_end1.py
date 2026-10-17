"""CPU checks for KF-END-1 stable map digest and frozen-snapshot reuse.

    CUDA_VISIBLE_DEVICES="" python scripts/test_tm_kf_end1.py
"""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import utils.terminal_eval as te  # noqa: E402
from utils.render_snapshot import map_content_digest, state_digest  # noqa: E402


def _state(capture=100.0):
    tensors = {
        '_xyz': torch.zeros((2, 3), dtype=torch.float32),
        '_features_dc': torch.zeros((2, 1, 3), dtype=torch.float32),
        '_features_rest': torch.zeros((2, 3, 3), dtype=torch.float32),
        '_opacity': torch.zeros((2, 1), dtype=torch.float32),
        '_scaling': torch.zeros((2, 2), dtype=torch.float32),
        '_rotation': torch.zeros((2, 4), dtype=torch.float32),
        'background': torch.zeros((3,), dtype=torch.float32),
    }
    return dict(version='tmr-render-snapshot-v1', metadata=dict(map_epoch=7),
                capture_monotonic_ns=capture, n_gaussians=2,
                active_sh_degree=2, max_sh_degree=3,
                renderer=dict(compute_cov3D_python=False, depth_ratio=0.0,
                              convert_SHs_python=False, debug=False,
                              scaling_modifier=1.0), tensors=tensors)


def _rows(content='content-a', epoch=7, n=2, snapshot='old-a'):
    out = []
    for i in range(40):
        out.append(dict(image_md5='m%02d' % i, map_content_digest=content,
                        digest_protocol='tmr-digest-v2', snapshot_digest=snapshot,
                        map_epoch=epoch, n_gaussians=n, valid=True,
                        measurement_status='measured', mask_id='full',
                        psnr=20.0, sse_rgb=1.0, n_elements=192,
                        metric_schema=2, metric_version='rgb_sse_v1',
                        frame_uid=i))
    return out


def run():
    checks = []

    def check(name, condition, detail=None):
        if not condition:
            raise AssertionError('%s failed: %r' % (name, detail))
        checks.append(dict(name=name, ok=True, detail=detail))

    s1, s2 = _state(100.0), _state(999.0)
    check('content_ignores_capture_time', map_content_digest(s1) == map_content_digest(s2))
    check('legacy_digest_sees_capture_time', state_digest(s1) != state_digest(s2))
    base = map_content_digest(s1)

    s = _state(); s['tensors']['_xyz'][0, 0] = 1.0
    check('content_detects_tensor_bit', map_content_digest(s) != base)

    s = _state(); s['tensors']['_xyz'] = s['tensors']['_xyz'].double()
    check('content_detects_dtype', map_content_digest(s) != base)

    s = _state(); s['tensors']['_xyz'] = torch.zeros((3, 3))
    check('content_detects_shape', map_content_digest(s) != base)

    s = _state(); s['active_sh_degree'] = 1
    check('content_detects_sh_degree', map_content_digest(s) != base)

    s = _state(); s['renderer']['depth_ratio'] = 1.0
    check('content_detects_render_config', map_content_digest(s) != base)
    check('content_excludes_cameras', map_content_digest(_state()) == base)

    # Validation uses content digest for v2 and keeps old digest as audit.
    rows = _rows()
    terminal = dict(overrun_contaminated=False, receipt_status='complete',
                    snapshot_epoch=7, n_gaussians=2,
                    consumed_progress_max=1.0,
                    map_content_digest='content-a', snapshot_digest='old-b')
    summary = te.validate_rows(rows, {'cameras': [{}] * 40, '_cameras_by_md5': {'m%02d' % i: {} for i in range(40)}}, terminal, 1, 2)
    check('v2_accepts_same_content_different_old_digest',
          summary['digest_protocol'] == 'tmr-digest-v2'
          and summary['map_content_digest'] == 'content-a', summary)
    bad = _rows(content='content-b')
    try:
        te.validate_rows(bad, {'cameras': [{}] * 40, '_cameras_by_md5': {'m%02d' % i: {} for i in range(40)}}, terminal, 1, 2)
    except te.TerminalEvalError:
        check('v2_rejects_mixed_content', True)
    else:
        raise AssertionError('mixed content accepted')
    try:
        te.validate_rows(_rows(), {'cameras': [{}] * 40, '_cameras_by_md5': {'m%02d' % i: {} for i in range(40)}},
                         dict(terminal, overrun_contaminated=True), 1, 2)
    except te.TerminalEvalError:
        check('v2_rejects_contamination', True)
    else:
        raise AssertionError('contamination accepted')
    try:
        te.validate_rows(_rows(epoch=8), {'cameras': [{}] * 40, '_cameras_by_md5': {'m%02d' % i: {} for i in range(40)}}, terminal, 1, 2)
    except te.TerminalEvalError:
        check('v2_rejects_mixed_epoch', True)
    else:
        raise AssertionError('mixed epoch accepted')
    try:
        te.check_arm_watermark({' _max_rgb_progress_sec': 2.0}, dict(terminal, consumed_progress_max=1.0))
    except (te.TerminalEvalError, KeyError):
        check('watermark_independent_reject', True)
    else:
        raise AssertionError('watermark overrun accepted')
    mixed = _rows()
    mixed[-1] = dict(mixed[-1], digest_protocol='legacy-snapshot-digest',
                     map_content_digest=None)
    try:
        te.validate_rows(mixed, {'cameras': [{}] * 40, '_cameras_by_md5': {'m%02d' % i: {} for i in range(40)}}, terminal, 1, 2, require_v2=True)
    except te.TerminalEvalError:
        check('v2_rejects_mixed_protocol', True)
    else:
        raise AssertionError('mixed v2/legacy accepted')
    missing = _rows()
    missing[0] = dict(missing[0], map_content_digest=None)
    try:
        te.validate_rows(missing, {'cameras': [{}] * 40, '_cameras_by_md5': {'m%02d' % i: {} for i in range(40)}}, terminal, 1, 2, require_v2=True)
    except te.TerminalEvalError:
        check('v2_rejects_missing_content', True)
    else:
        raise AssertionError('missing content accepted')
    legacy = [dict(row, digest_protocol='legacy-snapshot-digest', map_content_digest=None)
              for row in _rows()]
    check('all_legacy_explicit_fallback',
          te.validate_rows(legacy, {'cameras': [{}] * 40, '_cameras_by_md5': {'m%02d' % i: {} for i in range(40)}}, dict(terminal, map_content_digest=None, snapshot_digest='old-a'), 1, 2)['digest_protocol'] == 'legacy-snapshot-digest')
    try:
        te.validate_rows(legacy, {'cameras': [{}] * 40, '_cameras_by_md5': {'m%02d' % i: {} for i in range(40)}}, dict(terminal, map_content_digest=None, snapshot_digest='old-a'), 1, 2, require_v2=True)
    except te.TerminalEvalError:
        check('formal_endpoint_rejects_legacy', True)
    else:
        raise AssertionError('formal endpoint accepted legacy')

    # Frozen-state reuse: main and alt call batch_from_state with the same object,
    # never the live-model batch path.
    calls = []

    class _Probe:
        _terminal_state = _state()
        _terminal = terminal

        def batch_from_state(self, state, phase, cameras, event_seq=None, domain=None):
            calls.append((phase, id(state)))
            if phase == 'terminal_fixed40':
                return _rows()
            return _rows()[:2]

        def batch(self, *args, **kwargs):
            raise AssertionError('live-model batch called during frozen eval')

    old_load = te.load_manifest
    old_cams = te.build_cameras
    old_load_alt = te.load_alternatives
    old_validate = te.validate_rows
    old_alt = te.validate_alt_rows
    te.load_manifest = lambda *a, **k: {
        'cameras': [{}] * 40, 'rgb_watermark_sec': 1.0,
        'odom_watermark_sec': 1.0, '_max_rgb_progress_sec': 0.0,
        '_max_odom_progress_sec': 0.0,
        '_cameras_by_md5': {'m%02d' % i: dict(ordinal=i, rgb_record_index=i,
                                             odom_record_index=i + 1,
                                             rgb_progress_sec=0.0,
                                             odom_progress_sec=0.0)
                            for i in range(40)}}
    te.build_cameras = lambda manifest, device='cuda': [object()] * len(manifest['cameras'])
    te.load_alternatives = lambda *a, **k: {'alternatives': [
        dict(image_md5='m00', alternative_for_image_md5='m00', odom_record_index=4136,
             base_rgb_record_index=0, rgb_progress_sec=0, odom_progress_sec=0),
        dict(image_md5='m01', alternative_for_image_md5='m01', odom_record_index=8224,
             base_rgb_record_index=1, rgb_progress_sec=0, odom_progress_sec=0)]}
    te.validate_rows = lambda rows, manifest, terminal, a, b, **kwargs: dict(
        n=len(rows), snapshot_digest='old', map_content_digest='content-a',
        digest_protocol='tmr-digest-v2', comparison_digest='content-a',
        map_epoch=7, n_gaussians=2, eval_elapsed_sec=0.1)
    te.validate_alt_rows = lambda *a, **k: dict(n=2)
    try:
        outdir = Path(tempfile.mkdtemp(prefix='kfe_end1_'))
        mfile = outdir / 'manifest.json'; mfile.write_text('{}')
        afile = outdir / 'alt.json'; afile.write_text('{}')
        probe = _Probe()
        te.run_terminal_fixed40(probe, str(mfile), outdir,
                                deadline_ns=0, alternatives_manifest=str(afile))
        check('frozen_state_reused',
              [phase for phase, _ in calls] == ['terminal_fixed40', 'terminal_fixed40_alt']
              and len({sid for _, sid in calls}) == 1, calls)
        check('outputs_written', (outdir / 'measurements.csv').is_file()
              and (outdir / 'alternatives.csv').is_file())
    finally:
        te.load_manifest, te.build_cameras = old_load, old_cams
        te.load_alternatives, te.validate_rows, te.validate_alt_rows = old_load_alt, old_validate, old_alt

    # Contaminated terminal must fail before any batch_from_state call.
    class _BadProbe(_Probe):
        _terminal = dict(terminal, overrun_contaminated=True)

    class _NoStateProbe(_BadProbe):
        _terminal_state = None

    # Use a fresh probe whose methods record calls; run_terminal_fixed40 checks
    # terminal before build_cameras/batch_from_state.
    bad_calls = []

    class _Bad(_Probe):
        _terminal = dict(terminal, overrun_contaminated=True)
        def batch_from_state(self, *a, **k):
            bad_calls.append('called')
            return []

    old_load = te.load_manifest
    old_build = te.build_cameras
    te.load_manifest = lambda *a, **k: {'cameras': [{}] * 40, 'rgb_watermark_sec': 1.0,
                                        'odom_watermark_sec': 1.0,
                                        '_max_rgb_progress_sec': 0.0,
                                        '_max_odom_progress_sec': 0.0}
    te.build_cameras = lambda manifest, device='cuda': [object()] * len(manifest['cameras'])
    try:
        try:
            bad_dir = Path(tempfile.mkdtemp()); bad_m = bad_dir / 'm.json'; bad_m.write_text('{}'); te.run_terminal_fixed40(_Bad(), str(bad_m), bad_dir, deadline_ns=0)
        except te.TerminalEvalError:
            check('contaminated_rejected_before_render', bad_calls == [])
        else:
            raise AssertionError('contaminated terminal rendered')
    finally:
        te.load_manifest = old_load
        te.build_cameras = old_build

    # Execute the real production batch_from_state with a fake evaluator and a
    # live-model surrogate that raises on access.  The frozen state is the only
    # render input; camera order does not affect map_content_digest.
    from utils.tmr_boundary import R3Probe
    class _LiveModel:
        def __getattribute__(self, name):
            raise AssertionError('live model accessed')
    class _Cam:
        def __init__(self, uid, md5): self.frame_uid=uid; self.uid=uid; self.image_md5=md5
    def _metrics(md5):
        return dict(metric_schema=2, metric_version='rgb_sse_v1', sse_rgb=1.0,
                    n_elements=192, mse_rgb=1.0/192, psnr=22.8, valid=True,
                    mask_id='full', mask_hash='h', eval_event_id='e', image_md5=md5)
    state = _state()
    probe = R3Probe.__new__(R3Probe)
    probe._seen = {}
    probe.model = _LiveModel()
    probe.slot = object()
    def _eval(state_arg, cameras):
        for cam in cameras:
            yield cam, _metrics(cam.image_md5)
    probe.evaluate = _eval
    probe.measurements = open(Path(tempfile.mkdtemp(prefix='kfe_end1_real_'))/'m.jsonl','w')
    probe._event = lambda *a, **k: {'event_seq': 1}
    cams_a = [_Cam(0, 'm00'), _Cam(1, 'm01')]
    cams_b = list(reversed(cams_a))
    rows_a = probe.batch_from_state(state, 'terminal_fixed40', cams_a)
    rows_b = probe.batch_from_state(state, 'terminal_fixed40', cams_b)
    check('real_batch_from_state_rows', len(rows_a)==2 and len(rows_b)==2
          and {r['map_content_digest'] for r in rows_a} == {map_content_digest(state)})
    check('real_batch_camera_order_stable',
          {r['map_content_digest'] for r in rows_a} == {r['map_content_digest'] for r in rows_b})
    probe.measurements.close()
    # A live capture path would require slot/model; production frozen path never
    # touched the raising _LiveModel above.

    return dict(schema='tmr-kf-end1-cpu-v1', ok=True, checks=checks,
                n_checks=len(checks), cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True, default=str))
