"""In-process fixed-40 terminal evaluation for KF-E.

The reference camera package is produced by a real ROS reference run and is
independent of the training Provider.  This module only *reads* that package
after the optimization deadline, renders all 40 cameras from one terminal map
snapshot, and writes per-image records.  It never feeds RGB/depth back into
training and never deletes a frame to make the denominator pass.

CPU preflight validates identities, payloads, poses and intrinsics without
constructing CUDA cameras.  ``run_terminal_fixed40`` is the production path and
uses the existing R3 snapshot slot (the same freeze/digest contract as terminal
measurements).
"""
import csv
import hashlib
import json
import math
import os
import time
from pathlib import Path

import numpy as np

SCHEMA = 'tmr-kf-e-terminal-eval-v1'
RESULT_SCHEMA = 'tmr-kf-e-terminal-eval-result-v1'
ALT_SCHEMA = 'tmr-kf-e-pose-alternatives-v1'
EXPECTED_COUNT = 40
EXPECTED_IDENTITY_SHA256 = (
    'be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5')
ROOT = Path(__file__).resolve().parents[1]
FROZEN_MANIFEST = (ROOT / 'output/s6/tmr_preflight/post_n5/kf_e/'
                   'frozen_test40.json')


class TerminalEvalError(RuntimeError):
    """Preparation or evaluation evidence is not admissible."""


def canonical_sha256(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(',', ':'),
                   allow_nan=False).encode()).hexdigest()


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _finite_matrix(value, shape):
    array = np.asarray(value, dtype=np.float64)
    if array.shape != shape or not np.isfinite(array).all():
        raise TerminalEvalError('expected finite matrix %r, got %r'
                                % (shape, array.shape))
    return array


def _load_frozen(frozen_manifest):
    path = Path(frozen_manifest)
    if not path.is_file():
        raise TerminalEvalError('frozen manifest missing: %s' % path)
    payload = json.loads(path.read_text())
    identity_sha = payload.get('identity_list_sha256')
    if identity_sha != EXPECTED_IDENTITY_SHA256:
        raise TerminalEvalError('frozen identity hash drift: %r' % (identity_sha,))
    selected = payload.get('selected') or []
    if len(selected) != EXPECTED_COUNT:
        raise TerminalEvalError('frozen manifest is not 40: %d' % len(selected))
    identities = [{key: row[key] for key in
                   ('image_md5', 'payload_md5', 'record_index',
                    'rgb_source_ordinal', 'header_time_sec',
                    'bag_progress_sec')} for row in selected]
    if canonical_sha256(identities) != EXPECTED_IDENTITY_SHA256:
        raise TerminalEvalError('frozen identities do not reproduce identity hash')
    return payload, selected


def load_manifest(path, *, frozen_manifest=FROZEN_MANIFEST,
                  verify_images=True):
    """Load and fail-closed validate the normalized reference camera package."""
    payload = json.loads(Path(path).read_text())
    if payload.get('schema') != SCHEMA:
        raise TerminalEvalError('unsupported terminal eval schema: %r'
                                % (payload.get('schema'),))
    frozen, selected = _load_frozen(frozen_manifest)
    if payload.get('identity_list_sha256') != EXPECTED_IDENTITY_SHA256:
        raise TerminalEvalError('manifest identity hash does not match frozen 40')
    expected = {row['image_md5']: row for row in selected}
    cameras = payload.get('cameras') or []
    if len(cameras) != EXPECTED_COUNT:
        raise TerminalEvalError('reference camera package must contain exactly 40 '
                                '(no frame deletion); got %d' % len(cameras))
    seen = set()
    max_rgb = max_odom = -math.inf
    base = Path(path).resolve().parent
    for ordinal, entry in enumerate(cameras):
        md5 = str(entry.get('image_md5') or '')
        if md5 not in expected or md5 in seen:
            raise TerminalEvalError('camera %d identity missing/duplicate: %r'
                                    % (ordinal, md5))
        seen.add(md5)
        if entry.get('split') != 'test':
            raise TerminalEvalError('camera %s is not a fixed test identity' % md5)
        if int(entry.get('rgb_record_index', -1)) != int(expected[md5]['record_index']):
            raise TerminalEvalError('camera %s rgb record_index mismatch' % md5)
        w2c = _finite_matrix(entry.get('w2c'), (4, 4))
        rotation = w2c[:3, :3]
        if not 0.99 <= abs(float(np.linalg.det(rotation))) <= 1.01:
            raise TerminalEvalError('camera %s rotation is not a finite SE(3) rotation'
                                    % md5)
        if not np.allclose(w2c[3], [0.0, 0.0, 0.0, 1.0], atol=1e-9):
            raise TerminalEvalError('camera %s w2c last row is not [0,0,0,1]' % md5)
        for key in ('fx', 'fy', 'cx', 'cy'):
            value = float(entry.get(key, float('nan')))
            if not math.isfinite(value) or value <= 0.0:
                raise TerminalEvalError('camera %s has invalid %s' % (md5, key))
        width, height = int(entry.get('width', 0)), int(entry.get('height', 0))
        if width <= 0 or height <= 0:
            raise TerminalEvalError('camera %s has invalid image size' % md5)
        rgb_progress = float(entry.get('rgb_progress_sec', float('nan')))
        odom_progress = float(entry.get('odom_progress_sec', float('nan')))
        if not (math.isfinite(rgb_progress) and math.isfinite(odom_progress)):
            raise TerminalEvalError('camera %s source watermarks are missing' % md5)
        max_rgb = max(max_rgb, rgb_progress)
        max_odom = max(max_odom, odom_progress)
        image_path = Path(entry.get('image_path') or '')
        if not image_path.is_absolute():
            image_path = base / image_path
        if not image_path.is_file():
            raise TerminalEvalError('camera %s image missing: %s' % (md5, image_path))
        entry['_image_path'] = str(image_path)
        if verify_images:
            from PIL import Image
            raw = image_path.read_bytes()
            if entry.get('image_sha256') and \
                    hashlib.sha256(raw).hexdigest() != entry['image_sha256']:
                raise TerminalEvalError('camera %s image_sha256 mismatch' % md5)
            with Image.open(image_path) as image:
                decoded = np.asarray(image.convert('RGB'), dtype=np.uint8)
            if tuple(decoded.shape[:2]) != (height, width):
                raise TerminalEvalError('camera %s decoded size mismatch' % md5)
            from utils.image_identity import image_md5_uint8
            if image_md5_uint8(decoded) != md5:
                raise TerminalEvalError('camera %s decoded image_md5 mismatch' % md5)
    if seen != set(expected):
        raise TerminalEvalError('reference package does not cover frozen 40 exactly')
    declared_rgb = float(payload.get('rgb_watermark_sec', float('nan')))
    declared_odom = float(payload.get('odom_watermark_sec', float('nan')))
    if not (math.isfinite(declared_rgb) and math.isfinite(declared_odom)):
        raise TerminalEvalError('reference package declared RGB/odom watermark missing')
    if max_rgb > declared_rgb + 1e-6 or max_odom > declared_odom + 1e-6:
        raise TerminalEvalError(
            'reference package watermark shortfall: rgb %.6f/%.6f odom %.6f/%.6f'
            % (max_rgb, declared_rgb, max_odom, declared_odom))
    payload['_max_rgb_progress_sec'] = max_rgb
    payload['_max_odom_progress_sec'] = max_odom
    payload['_cameras_by_md5'] = {row['image_md5']: row for row in cameras}
    return payload


def load_alternatives(path, manifest, *, frozen_manifest=FROZEN_MANIFEST):
    """Load the two plan-specified alternative odom poses (sensitivity only)."""
    payload = json.loads(Path(path).read_text())
    if payload.get('schema') != ALT_SCHEMA:
        raise TerminalEvalError('unsupported pose-alternative schema')
    if payload.get('identity_list_sha256') != EXPECTED_IDENTITY_SHA256:
        raise TerminalEvalError('pose-alternative identity hash mismatch')
    main = {row['image_md5']: row for row in manifest['cameras']}
    rows = payload.get('alternatives') or []
    if len(rows) != 2:
        raise TerminalEvalError('pose-alternative package must contain exactly 2 cameras')
    seen = set()
    for entry in rows:
        md5 = entry.get('alternative_for_image_md5')
        if md5 not in main or md5 in seen:
            raise TerminalEvalError('pose alternative base image missing/duplicate')
        seen.add(md5)
        base = main[md5]
        entry['_image_path'] = base['_image_path']
        if entry.get('image_md5') != md5 or entry.get('split') != 'test':
            raise TerminalEvalError('pose alternative is not the same fixed test image')
        if int(entry.get('rgb_record_index', -1)) != int(base['rgb_record_index']):
            raise TerminalEvalError('pose alternative RGB record mismatch')
        if int(entry.get('odom_record_index', -1)) == int(base['odom_record_index']):
            raise TerminalEvalError('pose alternative reuses the main odom record')
        w2c = _finite_matrix(entry.get('w2c'), (4, 4))
        rotation = w2c[:3, :3]
        if not 0.99 <= abs(float(np.linalg.det(rotation))) <= 1.01:
            raise TerminalEvalError('pose alternative is not SE(3)')
        for key in ('fx', 'fy', 'cx', 'cy'):
            if not math.isfinite(float(entry[key])) or float(entry[key]) <= 0:
                raise TerminalEvalError('pose alternative has invalid %s' % key)
        if float(entry['rgb_progress_sec']) > float(manifest['rgb_watermark_sec']) + 1e-6:
            raise TerminalEvalError('pose alternative RGB progress exceeds watermark')
        if float(entry['odom_progress_sec']) > float(manifest['odom_watermark_sec']) + 1e-6:
            raise TerminalEvalError('pose alternative odom progress exceeds watermark')
    if seen != {row['alternative_for_image_md5'] for row in rows}:
        raise TerminalEvalError('pose alternatives do not cover both base images')
    return payload


def validate_alt_rows(rows, alternatives, main_summary):
    """Alternative poses must come from the same frozen snapshot as the main 40."""
    expected = {row['image_md5'] for row in alternatives['alternatives']}
    seen = set()
    for row in rows:
        md5 = row.get('image_md5')
        if md5 not in expected or md5 in seen:
            raise TerminalEvalError('pose-alternative row identity missing/duplicate')
        seen.add(md5)
        if not row.get('valid') or row.get('measurement_status') != 'measured':
            raise TerminalEvalError('pose-alternative row is not a valid measurement')
        if row.get('mask_id') != 'full':
            raise TerminalEvalError('pose-alternative row is not whole image')
        if main_summary.get('digest_protocol') == 'tmr-digest-v2':
            if row.get('map_content_digest') != main_summary.get('map_content_digest'):
                raise TerminalEvalError('pose alternative uses a different content digest')
        elif row.get('snapshot_digest') != main_summary['snapshot_digest']:
            raise TerminalEvalError('pose alternative uses a different snapshot digest')
        if int(row.get('map_epoch')) != int(main_summary['map_epoch']):
            raise TerminalEvalError('pose alternative uses a different map epoch')
        if int(row.get('n_gaussians')) != int(main_summary['n_gaussians']):
            raise TerminalEvalError('pose alternative uses a different map size')
    if seen != expected:
        raise TerminalEvalError('pose-alternative denominator is not 2')
    return dict(n=len(rows), snapshot_digest=main_summary['snapshot_digest'],
                map_epoch=main_summary['map_epoch'])


def pose_sensitivity(ctl_main, cand_main, ctl_alt, cand_alt, *, threshold_db=0.2):
    """Adoption flip check for the two alternative odom poses.

    ``*_main`` are 40 row dicts; ``*_alt`` are 2 row dicts with
    ``alternative_for_image_md5`` and ``odom_record_index``.  Returns one
    record per replacement and a symmetric flip flag; the main 40 denominator
    is never changed.
    """
    def values(rows):
        return {row['image_md5']: float(row['psnr']) for row in rows}
    cmain, dmain = values(ctl_main), values(cand_main)
    if set(cmain) != set(dmain) or len(cmain) != EXPECTED_COUNT:
        raise TerminalEvalError('pose sensitivity requires paired fixed 40')

    def alt_value(rows, md5, odom):
        for row in rows:
            if (row.get('alternative_for_image_md5') == md5
                    and int(row.get('odom_record_index', -1)) == int(odom)):
                return float(row['psnr'])
        raise TerminalEvalError('pose alternative missing for %s/%s' % (md5, odom))

    def median_gain(replacements):
        gains = []
        for md5 in cmain:
            c, d = replacements.get(md5, (cmain[md5], dmain[md5]))
            gains.append(d - c)
        return float(np.median(gains))

    main_median = median_gain({})
    main_pass = main_median >= threshold_db
    results = []
    for alt_odom in (4136, 8224):
        bases = {row['alternative_for_image_md5'] for row in ctl_alt
                 if int(row.get('odom_record_index', -1)) == int(alt_odom)}
        if len(bases) != 1:
            raise TerminalEvalError('pose alternative %s does not identify one image'
                                    % alt_odom)
        md5 = next(iter(bases))
        if md5 not in cmain:
            raise TerminalEvalError('pose alternative base not in main 40')
        c = alt_value(ctl_alt, md5, alt_odom)
        d = alt_value(cand_alt, md5, alt_odom)
        gains = {md5: (c, d)}
        value = median_gain(gains)
        results.append(dict(alternative_odom=int(alt_odom), base_image_md5=md5,
                            median_gain_db=value,
                            delta_vs_main_db=value - main_median,
                            pass_threshold=value >= threshold_db,
                            flips_adoption=(value >= threshold_db) != main_pass))
    both = {}
    for row in results:
        both[row['base_image_md5']] = (
            alt_value(ctl_alt, row['base_image_md5'], row['alternative_odom']),
            alt_value(cand_alt, row['base_image_md5'], row['alternative_odom']))
    both_value = median_gain(both)
    results.append(dict(alternative_odom=0, base_image_md5='both',
                        median_gain_db=both_value,
                        delta_vs_main_db=both_value - main_median,
                        pass_threshold=both_value >= threshold_db,
                        flips_adoption=(both_value >= threshold_db) != main_pass))
    sensitive = any(row['flips_adoption'] for row in results)
    return dict(main_median_gain_db=main_median, main_pass=main_pass,
                alternatives=results, pose_sensitive=sensitive,
                decision=('pose_sensitive_reject' if sensitive
                          else ('main_pass' if main_pass else 'main_fail')))


def check_arm_watermark(manifest, terminal):
    """Both RGB and selected-odom progress must fit the arm's actual watermark."""
    if terminal is None:
        raise TerminalEvalError('terminal snapshot missing; fixed-40 endpoint invalid')
    watermark = terminal.get('consumed_progress_max')
    if watermark is None:
        raise TerminalEvalError('terminal consumed_progress_max missing')
    watermark = float(watermark)
    if manifest['_max_rgb_progress_sec'] > watermark + 1e-6:
        raise TerminalEvalError(
            'fixed-40 RGB watermark %.6f > arm %.6f (no frame deletion allowed)'
            % (manifest['_max_rgb_progress_sec'], watermark))
    if manifest['_max_odom_progress_sec'] > watermark + 1e-6:
        raise TerminalEvalError(
            'fixed-40 selected-odom watermark %.6f > arm %.6f '
            '(no frame deletion allowed)'
            % (manifest['_max_odom_progress_sec'], watermark))
    return watermark


def build_cameras(manifest, device='cuda'):
    """Build evaluation-only Cameras; never registered with the train Provider."""
    import torch
    from PIL import Image
    from utils.camera_utils import Camera

    cameras = []
    for ordinal, entry in enumerate(manifest['cameras']):
        with Image.open(entry['_image_path']) as image:
            rgb = np.asarray(image.convert('RGB'), dtype=np.float32) / 255.0
        image_tensor = torch.from_numpy(rgb).permute(2, 0, 1).contiguous()
        height, width = int(entry['height']), int(entry['width'])
        fx, fy = float(entry['fx']), float(entry['fy'])
        cx, cy = float(entry['cx']), float(entry['cy'])
        cam = Camera(
            colmap_id=ordinal, R=np.asarray(entry['w2c'], dtype=np.float32)[:3, :3].T,
            T=np.asarray(entry['w2c'], dtype=np.float32)[:3, 3],
            FoVx=2.0 * math.atan(width / (2.0 * fx)),
            FoVy=2.0 * math.atan(height / (2.0 * fy)),
            image=image_tensor, gt_alpha_mask=None,
            image_name='fixed40_%02d_%s.png' % (ordinal, entry['image_md5'][:8]),
            uid=ordinal, data_device=device,
            intrinsics={'fx': fx, 'fy': fy, 'cx': cx, 'cy': cy,
                        'width': width, 'height': height})
        cam.frame_uid = ordinal
        cam.image_md5 = entry['image_md5']
        cam.ts = float(entry.get('header_time_sec', 0.0))
        cam.header_ts = cam.ts
        cam.odom_header_ts = float(entry.get('odom_header_time_sec', 0.0))
        cam.rgb_record_index = int(entry['rgb_record_index'])
        cam.odom_record_index = int(entry['odom_record_index'])
        cam.image_width_input = width
        cam.image_height_input = height
        cameras.append(cam)
    return cameras


def validate_rows(rows, manifest, terminal, started_ns, finished_ns, *, require_v2=False):
    """Fail closed on missing frames, mixed snapshots, or terminal divergence."""
    by_md5 = {}
    for row in rows:
        md5 = row.get('image_md5')
        if md5 in by_md5:
            raise TerminalEvalError('duplicate fixed-40 measurement row: %r' % md5)
        by_md5[md5] = row
    expected = set(manifest['_cameras_by_md5'])
    if set(by_md5) != expected:
        missing = sorted(expected - set(by_md5))
        extra = sorted(set(by_md5) - expected)
        raise TerminalEvalError('fixed-40 denominator changed: missing=%d extra=%d'
                                % (len(missing), len(extra)))
    digests = {row.get('snapshot_digest') for row in rows}
    contents = {row.get('map_content_digest') for row in rows}
    protocols = {row.get('digest_protocol') for row in rows}
    epochs = {row.get('map_epoch') for row in rows}
    counts = {row.get('n_gaussians') for row in rows}
    has_v2 = 'tmr-digest-v2' in protocols
    has_legacy = any(protocol != 'tmr-digest-v2' for protocol in protocols)
    if has_v2 and has_legacy:
        raise TerminalEvalError('mixed v2 and legacy digest rows are not accepted')
    if has_v2:
        if None in contents:
            raise TerminalEvalError('v2 rows are missing map_content_digest')
        if len(contents) != 1:
            raise TerminalEvalError('fixed-40 rows do not share one map content digest')
        use_content = True
    else:
        if require_v2:
            raise TerminalEvalError('formal endpoint requires tmr-digest-v2 rows')
        if len(digests) != 1 or None in digests:
            raise TerminalEvalError('fixed-40 rows do not share one snapshot digest')
        use_content = False
    if len(epochs) != 1 or None in epochs:
        raise TerminalEvalError('fixed-40 rows do not share one map epoch')
    if len(counts) != 1:
        raise TerminalEvalError('fixed-40 rows do not share one map size')
    for row in rows:
        if not row.get('valid') or row.get('measurement_status') != 'measured':
            raise TerminalEvalError('invalid fixed-40 measurement for %s'
                                    % row.get('image_md5'))
        if row.get('mask_id') != 'full':
            raise TerminalEvalError('fixed-40 primary metric must be whole image')
    if terminal is not None:
        if terminal.get('overrun_contaminated'):
            raise TerminalEvalError('terminal map is overrun contaminated')
        if terminal.get('map_mutation_failed'):
            raise TerminalEvalError('terminal map mutation failed')
        if (terminal.get('stop_gate_enabled') is True
                and terminal.get('stop_gate_valid') is not True):
            raise TerminalEvalError('terminal stop gate invalid')
        if terminal.get('receipt_status') != 'complete':
            raise TerminalEvalError('terminal receipt incomplete: %r'
                                    % (terminal.get('receipt_status'),))
        terminal_digest = terminal.get('snapshot_digest')
        terminal_content = terminal.get('map_content_digest')
        terminal_epoch = terminal.get('snapshot_epoch')
        terminal_n = terminal.get('n_gaussians')
        if terminal_epoch is None:
            raise TerminalEvalError('terminal epoch missing; fixed-40 is not provably the same map')
        if use_content:
            if terminal_content is None or terminal_content not in contents:
                raise TerminalEvalError('fixed-40 content digest differs from terminal content digest')
        else:
            if terminal_digest is None:
                raise TerminalEvalError('terminal snapshot digest missing; fixed-40 is not provably the same map')
            if terminal_digest not in digests:
                raise TerminalEvalError('fixed-40 snapshot differs from terminal snapshot')
        if int(terminal_epoch) not in epochs:
            raise TerminalEvalError('fixed-40 epoch differs from terminal epoch')
        if terminal_n is not None and int(terminal_n) not in counts:
            raise TerminalEvalError('fixed-40 map size differs from terminal map')
    if int(finished_ns) < int(started_ns):
        raise TerminalEvalError('invalid evaluation clock')
    chosen_digest = next(iter(contents)) if use_content else next(iter(digests))
    return dict(n=len(rows), snapshot_digest=next(iter(digests)),
                map_content_digest=(next(iter(contents)) if use_content else None),
                digest_protocol=('tmr-digest-v2' if use_content else 'legacy-snapshot-digest'),
                comparison_digest=chosen_digest,
                map_epoch=int(next(iter(epochs))), n_gaussians=int(next(iter(counts))),
                eval_elapsed_sec=(int(finished_ns) - int(started_ns)) / 1e9)


def _write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = sorted({key for row in rows for key in row})
    with open(path, 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def run_terminal_fixed40(probe, manifest_path, output_dir, *,
                         frozen_manifest=FROZEN_MANIFEST, deadline_ns=None,
                         alternatives_manifest=None):
    """Render the fixed 40 from one frozen terminal map; timing is reported only."""
    if probe is None:
        raise TerminalEvalError('R3 probe missing; no in-process snapshot')
    manifest = load_manifest(manifest_path, frozen_manifest=frozen_manifest)
    terminal = getattr(probe, '_terminal', None)
    check_arm_watermark(manifest, terminal)
    # Fail before any rendering: contaminated/overrun terminal must not be
    # rendered as a main-40 result.
    if terminal is None:
        raise TerminalEvalError('terminal snapshot missing; fixed-40 endpoint invalid')
    if terminal.get('overrun_contaminated'):
        raise TerminalEvalError('terminal map is overrun contaminated')
    if terminal.get('map_mutation_failed'):
        raise TerminalEvalError('terminal map mutation failed')
    if (terminal.get('stop_gate_enabled') is True
            and terminal.get('stop_gate_valid') is not True):
        raise TerminalEvalError('terminal stop gate invalid')
    if terminal.get('receipt_status') != 'complete':
        raise TerminalEvalError('terminal receipt incomplete: %r'
                                % (terminal.get('receipt_status'),))
    state = getattr(probe, '_terminal_state', None)
    if state is None:
        raise TerminalEvalError('terminal frozen snapshot state missing; refusing a new capture')
    if deadline_ns is not None:
        started = time.monotonic_ns()
        if started < int(deadline_ns):
            raise TerminalEvalError('fixed-40 evaluation started before the deadline')
    else:
        started = time.monotonic_ns()
    cameras = build_cameras(manifest)
    try:
        rows = probe.batch_from_state(state, 'terminal_fixed40', cameras, domain='kf_e_fixed40')
    finally:
        del cameras
    summary = validate_rows(rows, manifest, terminal, started, time.monotonic_ns(), require_v2=True)
    alt_rows = []
    alt_payload = None
    alt_elapsed_sec = None
    if alternatives_manifest:
        alt_payload = load_alternatives(alternatives_manifest, manifest,
                                        frozen_manifest=frozen_manifest)
        alt_started = time.monotonic_ns()
        alt_cameras = build_cameras({'cameras': alt_payload['alternatives']})
        try:
            alt_rows = probe.batch_from_state(state, 'terminal_fixed40_alt', alt_cameras,
                                              domain='kf_e_fixed40_alt')
        finally:
            del alt_cameras
        alt_elapsed_sec = (time.monotonic_ns() - alt_started) / 1e9
        validate_alt_rows(alt_rows, alt_payload, summary)
    finished = time.monotonic_ns()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    for row in rows:
        entry = manifest['_cameras_by_md5'][row['image_md5']]
        row.update(dict(
            ordinal=int(entry.get('ordinal', 0)),
            split='test', rgb_record_index=int(entry['rgb_record_index']),
            odom_record_index=int(entry['odom_record_index']),
            rgb_progress_sec=float(entry['rgb_progress_sec']),
            odom_progress_sec=float(entry['odom_progress_sec']),
            rgb_watermark_sec=float(manifest['rgb_watermark_sec']),
            odom_watermark_sec=float(manifest['odom_watermark_sec']),
            arm_consumed_progress_max=float(terminal['consumed_progress_max']),
        ))
    _write_csv(output_dir / 'measurements.csv', rows)
    if alt_payload is not None:
        md5_to_base = {row['image_md5']: row for row in alt_payload['alternatives']}
        for row in alt_rows:
            alt = md5_to_base[row['image_md5']]
            row.update(dict(
                alternative_for_image_md5=alt['alternative_for_image_md5'],
                odom_record_index=int(alt['odom_record_index']),
                base_rgb_record_index=int(alt['base_rgb_record_index']),
                rgb_progress_sec=float(alt['rgb_progress_sec']),
                odom_progress_sec=float(alt['odom_progress_sec']),
                arm_consumed_progress_max=float(terminal['consumed_progress_max']),
            ))
        _write_csv(output_dir / 'alternatives.csv', alt_rows)
    result = dict(
        schema=RESULT_SCHEMA, status='valid', manifest=str(Path(manifest_path)),
        manifest_sha256=sha256_file(manifest_path),
        frozen_manifest=str(Path(frozen_manifest)),
        identity_list_sha256=EXPECTED_IDENTITY_SHA256,
        reference_run_id=manifest.get('reference_run_id'),
        bag_sha256=manifest.get('bag_sha256'),
        n=summary['n'], expected=EXPECTED_COUNT,
        snapshot_digest=summary['snapshot_digest'],
        map_content_digest=summary.get('map_content_digest'),
        digest_protocol=summary.get('digest_protocol'),
        comparison_digest=summary.get('comparison_digest'),
        map_epoch=summary['map_epoch'], n_gaussians=summary['n_gaussians'],
        terminal_event_seq=terminal.get('event_seq'),
        terminal_digest=terminal.get('snapshot_digest'),
        terminal_epoch=terminal.get('snapshot_epoch'),
        rgb_watermark_sec=manifest['rgb_watermark_sec'],
        odom_watermark_sec=manifest['odom_watermark_sec'],
        max_rgb_progress_sec=manifest['_max_rgb_progress_sec'],
        max_odom_progress_sec=manifest['_max_odom_progress_sec'],
        arm_consumed_progress_max=float(terminal['consumed_progress_max']),
        deadline_monotonic_ns=(None if deadline_ns is None else int(deadline_ns)),
        eval_started_monotonic_ns=started, eval_finished_monotonic_ns=finished,
        eval_elapsed_sec=summary['eval_elapsed_sec'],
        timing_semantics='post-deadline evaluation time; excluded from the 139.869257 s budget',
        denominator='fixed 40 frozen identities; never reduced for missing/score',
        alternatives=(None if alt_payload is None else dict(
            manifest=str(Path(alternatives_manifest)),
            manifest_sha256=sha256_file(alternatives_manifest),
            n=len(alt_rows),
            elapsed_sec=alt_elapsed_sec,
            snapshot_digest=summary['snapshot_digest'],
            records=[row['odom_record_index'] for row in alt_rows],
            semantics='pose sensitivity only; never substitutes the main 40 or main pose')) ,
    )
    (output_dir / 'manifest.json').write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + '\n')
    return result
