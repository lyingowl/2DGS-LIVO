"""CPU-only checks for KF-E fixed-40 terminal evaluation preparation.

    CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
        scripts/test_tm_kf_e_execution.py

No camera is constructed and no rasterizer is called: a fake probe returns the
same row schema as R3Probe.batch.  The real 38-image asset package is used to
prove that the frozen 40 cannot be silently reduced to 38.
"""
import hashlib
import json
import math
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import scene  # noqa: E402,F401  (initialise scene package before camera_utils)
from utils import terminal_eval as te  # noqa: E402
from utils.image_identity import image_md5_uint8  # noqa: E402


def _canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _synthetic_package(tmp, n=40):
    tmp = Path(tmp)
    frozen = json.loads(te.FROZEN_MANIFEST.read_text())
    selected = []
    cameras = []
    for index in range(n):
        pixels = np.zeros((8, 8, 3), dtype=np.uint8)
        pixels[:, :] = (index, index + 1, index + 2)
        md5 = image_md5_uint8(pixels)
        path = tmp / ('%02d.png' % index)
        from PIL import Image
        Image.fromarray(pixels).save(path)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        selected.append(dict(image_md5=md5, payload_md5='p%02d' % index,
                             record_index=index, rgb_source_ordinal=index,
                             header_time_sec=float(index), bag_progress_sec=float(index)))
        cameras.append(dict(image_md5=md5, split='test', rgb_record_index=index,
                            odom_record_index=index + 1000,
                            image_path=path.name, image_sha256=sha,
                            header_time_sec=float(index),
                            odom_header_time_sec=float(index) + 0.01,
                            rgb_progress_sec=float(index),
                            odom_progress_sec=float(index) + 0.01,
                            w2c=[[1.0, 0.0, 0.0, 0.0],
                                 [0.0, 1.0, 0.0, 0.0],
                                 [0.0, 0.0, 1.0, 0.0],
                                 [0.0, 0.0, 0.0, 1.0]],
                            fx=100.0, fy=100.0, cx=4.0, cy=4.0,
                            width=8, height=8))
    identity = _canonical(selected)
    frozen_payload = dict(schema=frozen['schema'], identity_list_sha256=identity,
                          selected=selected)
    manifest = dict(schema=te.SCHEMA, identity_list_sha256=identity,
                    frozen_manifest_sha256='synthetic',
                    reference_run_id='synthetic_reference',
                    bag_sha256=frozen.get('bag_sha256'),
                    rgb_watermark_sec=float(n),
                    odom_watermark_sec=float(n) + 0.01,
                    cameras=cameras)
    manifest_path = tmp / 'terminal_eval_manifest.json'
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    return frozen_payload, manifest_path, manifest


def _rows(manifest, *, digest='d' * 64, epoch=7, n=1000):
    rows = []
    for entry in manifest['cameras']:
        rows.append(dict(image_md5=entry['image_md5'], snapshot_digest=digest,
                         map_content_digest='c' * 64,
                         digest_protocol='tmr-digest-v2',
                         map_epoch=epoch, n_gaussians=n, valid=True,
                         measurement_status='measured', mask_id='full',
                         psnr=20.0, sse_rgb=1.0, n_elements=192,
                         metric_schema=2, metric_version='rgb_sse_v1',
                         frame_uid=len(rows)))
    return rows


class _FakeProbe:
    _terminal_state = object()
    def __init__(self, rows, terminal, alt_rows=None):
        self._rows = rows
        self._alt_rows = alt_rows or []
        self._terminal = terminal
        self.phases = []

    def batch(self, phase, cameras, domain=None):
        raise AssertionError('live-model batch called by frozen terminal eval')

    def batch_from_state(self, state, phase, cameras, event_seq=None, domain=None):
        self.phases.append((phase, len(cameras), domain))
        if phase == 'terminal_fixed40_alt':
            return [dict(row) for row in self._alt_rows]
        return list(self._rows)


def run():
    checks = []

    def check(name, condition, detail=None):
        if not condition:
            raise AssertionError('%s failed: %r' % (name, detail))
        checks.append(dict(name=name, ok=True, detail=detail))

    frozen, selected = te._load_frozen(te.FROZEN_MANIFEST)
    check('frozen_40', len(selected) == 40 and frozen['frozen_count'] == 40)
    check('frozen_identity_hash', frozen['identity_list_sha256'] ==
          'be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5')

    tmp = tempfile.mkdtemp(prefix='kf_e_terminal_')
    frozen_payload, manifest_path, manifest = _synthetic_package(tmp)
    real_frozen = te._load_frozen
    real_hash = te.EXPECTED_IDENTITY_SHA256
    try:
        te._load_frozen = lambda path: (frozen_payload, frozen_payload['selected'])
        te.EXPECTED_IDENTITY_SHA256 = frozen_payload['identity_list_sha256']
        loaded = te.load_manifest(manifest_path, verify_images=True)
        check('synthetic_load_40', len(loaded['cameras']) == 40)
        check('synthetic_max_watermark',
              loaded['_max_rgb_progress_sec'] == 39.0
              and abs(loaded['_max_odom_progress_sec'] - 39.01) < 1e-9)

        # 38/40-like packages must fail, never silently shrink the denominator.
        short = json.loads(manifest_path.read_text())
        short['cameras'] = short['cameras'][:-2]
        short_path = Path(tmp) / 'short.json'
        short_path.write_text(json.dumps(short))
        try:
            te.load_manifest(short_path)
        except te.TerminalEvalError as error:
            check('short_package_rejected', '40' in str(error))
        else:
            raise AssertionError('39-camera package accepted')

        # Duplicate identity is rejected.
        dup = json.loads(manifest_path.read_text())
        dup['cameras'][1]['image_md5'] = dup['cameras'][0]['image_md5']
        dup_path = Path(tmp) / 'dup.json'
        dup_path.write_text(json.dumps(dup))
        try:
            te.load_manifest(dup_path)
        except te.TerminalEvalError:
            check('duplicate_identity_rejected', True)
        else:
            raise AssertionError('duplicate identity accepted')

        # Declared watermark below selected-odom progress is rejected.
        short_wm = json.loads(manifest_path.read_text())
        short_wm['odom_watermark_sec'] = 1.0
        short_wm_path = Path(tmp) / 'short_wm.json'
        short_wm_path.write_text(json.dumps(short_wm))
        try:
            te.load_manifest(short_wm_path)
        except te.TerminalEvalError as error:
            check('reference_watermark_rejected', 'watermark' in str(error))
        else:
            raise AssertionError('short reference watermark accepted')

        # Non-finite pose is rejected.
        bad_pose = json.loads(manifest_path.read_text())
        bad_pose['cameras'][0]['w2c'][0][3] = float('nan')
        bad_pose_path = Path(tmp) / 'bad_pose.json'
        bad_pose_path.write_text(json.dumps(bad_pose))
        try:
            te.load_manifest(bad_pose_path)
        except te.TerminalEvalError:
            check('nonfinite_pose_rejected', True)
        else:
            raise AssertionError('non-finite pose accepted')

        terminal = dict(event_seq=9, receipt_status='complete',
                        overrun_contaminated=False, consumed_progress_max=39.5,
                        snapshot_digest='d' * 64, map_content_digest='c' * 64,
                        snapshot_epoch=7, n_gaussians=1000)
        check('arm_watermark_ok',
              te.check_arm_watermark(loaded, terminal) == 39.5)
        low = dict(terminal, consumed_progress_max=39.005)
        try:
            te.check_arm_watermark(loaded, low)
        except te.TerminalEvalError as error:
            check('odom_arm_watermark_rejected', 'odom' in str(error))
        else:
            raise AssertionError('short arm odom watermark accepted')
        low2 = dict(terminal, consumed_progress_max=38.9)
        try:
            te.check_arm_watermark(loaded, low2)
        except te.TerminalEvalError as error:
            check('rgb_arm_watermark_rejected', 'RGB' in str(error))
        else:
            raise AssertionError('short arm RGB watermark accepted')

        rows = _rows(manifest)
        started = time.monotonic_ns()
        summary = te.validate_rows(rows, loaded, terminal, started, started + 10**9)
        check('rows_40_same_snapshot', summary['n'] == 40
              and summary['snapshot_digest'] == 'd' * 64
              and summary['eval_elapsed_sec'] == 1.0, summary)
        for label, mutant in (
                ('missing_row', rows[:-1]),
                ('mixed_content', rows[:-1] + [dict(rows[-1], map_content_digest='e' * 64)]),
                ('mixed_epoch', rows[:-1] + [dict(rows[-1], map_epoch=8)]),
                ('invalid_metric', rows[:-1] + [dict(rows[-1], valid=False)]),
                ('mask_not_full', rows[:-1] + [dict(rows[-1], mask_id='static')])):
            try:
                te.validate_rows(mutant, loaded, terminal, started, started + 1)
            except te.TerminalEvalError:
                check('reject_' + label, True)
            else:
                raise AssertionError(label + ' accepted')
        for label, bad_terminal in (
                ('overrun', dict(terminal, overrun_contaminated=True)),
                ('receipt', dict(terminal, receipt_status='incomplete')),
                ('missing_content', dict(terminal, map_content_digest=None)),
                ('missing_epoch', dict(terminal, snapshot_epoch=None))):
            try:
                te.validate_rows(rows, loaded, bad_terminal, started, started + 1)
            except te.TerminalEvalError:
                check('reject_terminal_' + label, True)
            else:
                raise AssertionError('bad terminal accepted')

        # Orchestration: one batch, all 40 rows, post-deadline timing separate.
        probe = _FakeProbe(rows, terminal)
        real_build = te.build_cameras
        te.build_cameras = lambda package, device='cuda': [object()] * 40
        try:
            out = Path(tmp) / 'out'
            result = te.run_terminal_fixed40(
                probe, manifest_path, out,
                frozen_manifest=te.FROZEN_MANIFEST,
                deadline_ns=time.monotonic_ns() - 10**9)
        finally:
            te.build_cameras = real_build
        check('orchestration_one_batch', probe.phases == [('terminal_fixed40', 40, 'kf_e_fixed40')])
        check('orchestration_result', result['n'] == 40 and result['status'] == 'valid'
              and (out / 'measurements.csv').is_file()
              and (out / 'manifest.json').is_file(), result)
        with open(out / 'measurements.csv') as stream:
            check('csv_40_rows', len(stream.read().splitlines()) == 41)
        recorded = json.loads((out / 'manifest.json').read_text())
        check('timing_separate', recorded['eval_elapsed_sec'] >= 0.0
              and 'excluded from the 139.869257' in recorded['timing_semantics'])
        check('denominator_fixed', recorded['denominator'].startswith('fixed 40'))

        # Alternative-odom evaluation: same snapshot, 2 rows, separate CSV.
        alt_payload = dict(alternatives=[
            dict(image_md5=manifest['cameras'][0]['image_md5'],
                 alternative_for_image_md5=manifest['cameras'][0]['image_md5'],
                 odom_record_index=4136, base_rgb_record_index=0,
                 rgb_progress_sec=0.0, odom_progress_sec=0.01),
            dict(image_md5=manifest['cameras'][1]['image_md5'],
                 alternative_for_image_md5=manifest['cameras'][1]['image_md5'],
                 odom_record_index=8224, base_rgb_record_index=1,
                 rgb_progress_sec=1.0, odom_progress_sec=1.01)])
        alt_rows = []
        for entry in alt_payload['alternatives']:
            alt_rows.append(dict(image_md5=entry['image_md5'],
                                 snapshot_digest='d' * 64,
                                 map_content_digest='c' * 64,
                                 digest_protocol='tmr-digest-v2', map_epoch=7,
                                 n_gaussians=1000, valid=True,
                                 measurement_status='measured', mask_id='full',
                                 psnr=20.0, sse_rgb=1.0, n_elements=192,
                                 metric_schema=2, metric_version='rgb_sse_v1',
                                 frame_uid=len(alt_rows)))
        alt_path = Path(tmp) / 'synthetic_alternatives.json'
        alt_path.write_text(json.dumps(alt_payload))
        probe_alt = _FakeProbe(rows, terminal, alt_rows=alt_rows)
        real_load_alt = te.load_alternatives
        real_build_alt = te.build_cameras
        te.load_alternatives = lambda path, main, frozen_manifest=None: alt_payload
        te.build_cameras = lambda package, device='cuda': [object()] * len(package['cameras'])
        try:
            out_alt = Path(tmp) / 'out_alt'
            result_alt = te.run_terminal_fixed40(
                probe_alt, manifest_path, out_alt,
                frozen_manifest=te.FROZEN_MANIFEST,
                deadline_ns=time.monotonic_ns() - 10**9,
                alternatives_manifest=str(alt_path))
        finally:
            te.load_alternatives = real_load_alt
            te.build_cameras = real_build_alt
        check('alt_orchestration_two_batches',
              probe_alt.phases == [('terminal_fixed40', 40, 'kf_e_fixed40'),
                                   ('terminal_fixed40_alt', 2, 'kf_e_fixed40_alt')],
              probe_alt.phases)
        check('alt_orchestration_result',
              result_alt['alternatives']['n'] == 2
              and (out_alt / 'alternatives.csv').is_file()
              and result_alt['n'] == 40, result_alt.get('alternatives'))
    finally:
        te._load_frozen = real_frozen
        te.EXPECTED_IDENTITY_SHA256 = real_hash

    # Real Camera CPU contract (device shim only; no CUDA/rasterizer).
    import torch
    real_cuda = torch.Tensor.cuda
    torch.Tensor.cuda = lambda self, *a, **k: self
    try:
        real_manifest = te.load_manifest(te.FROZEN_MANIFEST.parent.parent.parent /
                                         'kf_e_execution_prepare/reference/fixed40_eval_manifest.json')
        cams = te.build_cameras(real_manifest)
        cam = cams[0]
        entry = real_manifest['cameras'][0]
        w2c = np.asarray(entry['w2c'], dtype=np.float64)
        expected_center = -w2c[:3, :3].T @ w2c[:3, 3]
        center = cam.camera_center.detach().cpu().numpy()
        check('camera_cpu_r_contract',
              np.allclose(cam.R, w2c[:3, :3].T.astype(np.float32), atol=1e-6))
        check('camera_cpu_t_contract',
              np.allclose(cam.T, w2c[:3, 3].astype(np.float32), atol=1e-6))
        check('camera_cpu_center_contract',
              np.allclose(center, expected_center, atol=1e-5),
              dict(center=center.tolist(), expected=expected_center.tolist()))
        check('camera_cpu_intrinsics',
              abs(cam.FoVx - 2 * np.arctan(entry['width'] / (2 * entry['fx']))) < 1e-6
              and cam.image_width == entry['width'] and cam.image_height == entry['height'])
        del cams, cam
        alt_payload = te.load_alternatives(
            te.FROZEN_MANIFEST.parent.parent.parent /
            'kf_e_execution_prepare/reference/fixed40_pose_alternatives.json',
            real_manifest)
        alt_cams = te.build_cameras({'cameras': alt_payload['alternatives']})
        alt = alt_payload['alternatives'][0]
        alt_w2c = np.asarray(alt['w2c'], dtype=np.float64)
        check('alternative_camera_cpu_contract',
              len(alt_cams) == 2
              and np.allclose(alt_cams[0].R, alt_w2c[:3, :3].T.astype(np.float32), atol=1e-6)
              and np.allclose(alt_cams[0].T, alt_w2c[:3, 3].astype(np.float32), atol=1e-6)
              and not np.allclose(alt_w2c[:3, 3], w2c[:3, 3]))
        del alt_cams
    finally:
        torch.Tensor.cuda = real_cuda

    # Pose sensitivity: one alternative pose flips the seed median threshold.
    def _main_rows(gains):
        rows = []
        for index, gain in enumerate(gains):
            md5 = 'm%02d' % index
            rows.append(dict(image_md5=md5, psnr=10.0 + gain))
        return rows
    gains = [0.3] * 20 + [0.1] * 20
    ctl_main = [dict(row, psnr=10.0) for row in _main_rows(gains)]
    cand_main = _main_rows(gains)
    ctl_alt = [dict(alternative_for_image_md5='m00', odom_record_index=4136, psnr=10.0),
               dict(alternative_for_image_md5='m01', odom_record_index=8224, psnr=10.0)]
    cand_alt = [dict(alternative_for_image_md5='m00', odom_record_index=4136, psnr=-90.0),
                dict(alternative_for_image_md5='m01', odom_record_index=8224, psnr=10.2)]
    sensitivity = te.pose_sensitivity(ctl_main, cand_main, ctl_alt, cand_alt)
    check('pose_sensitivity_flip',
          sensitivity['main_pass'] is True
          and sensitivity['pose_sensitive'] is True
          and sensitivity['decision'] == 'pose_sensitive_reject', sensitivity)
    ctl_alt_ok = [dict(alternative_for_image_md5='m00', odom_record_index=4136, psnr=10.0),
                  dict(alternative_for_image_md5='m01', odom_record_index=8224, psnr=10.0)]
    cand_alt_ok = [dict(alternative_for_image_md5='m00', odom_record_index=4136, psnr=10.3),
                   dict(alternative_for_image_md5='m01', odom_record_index=8224, psnr=10.3)]
    sensitivity_ok = te.pose_sensitivity(ctl_main, cand_main, ctl_alt_ok, cand_alt_ok)
    check('pose_sensitivity_no_flip',
          sensitivity_ok['pose_sensitive'] is False
          and sensitivity_ok['decision'] == 'main_pass', sensitivity_ok)

    # Evaluation cameras are constructed locally and never registered with the
    # training Provider (no CameraProvider/get_train_cameras in this module).
    eval_source = (ROOT / 'utils/terminal_eval.py').read_text()
    check('no_training_provider', 'CameraProvider' not in eval_source
          and 'get_train_cameras' not in eval_source
          and 'get_test_cameras' not in eval_source)

    # The production frozen manifest still cannot be satisfied by the old 38
    # offline asset package: this is a stop condition, not a reason to shrink.
    old_assets = ROOT / 'output/s6/tmr_preflight/kf_e_prepare/usable_assets_manifest.json'
    if old_assets.is_file():
        old = json.loads(old_assets.read_text())
        check('old_assets_are_38', len(old.get('records', [])) == 38)

    return dict(schema='tmr-kf-e-terminal-eval-cpu-v1', ok=True,
                checks=checks, n_checks=len(checks),
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, sort_keys=True, default=str))
