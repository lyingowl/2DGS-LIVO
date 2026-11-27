#!/usr/bin/env python3
"""Standalone CPU analysis for OXF-FULL-B0-R1 (and frozen global8 regression check).

Performs four read-only analyses on a completed or partial Oxford replay run
without touching ROS, CUDA, GPU, or frozen source files:
  1. Derivation & endpoint audit: verifies controller/bridge completion, stream
     health, continuity, and coverage from first_kf to last_out.
  2. Isolation audit (partial-replay metadata scope + counterexample fixture):
     maps Cam0SplitIndex.classify() 'test' returns into exact official in_set
     vs out subtypes, checks manifest/NPZ consistency and image_md5, verifies
     cloud color_source_uid matching against replay keyframes, reconciles the
     manifest vs bridge_status shutdown-window +1 count difference, separates
     independent denominators, and leaves training-cache / full-window
     isolation as not_measured.
  3. Same-trace two-arm comparison (legacy vs OXF-GATE): replays the exact
     provider decision logic over the same trace & cutoff, logging every
     frame's reject reason, true adjacent source jumps > 2 m, and last admissions.
  4. Exploratory out105 appendix: reports frame-independent header_ns timestamp
     reachability separately, keeps historical global8 own-gauge self-check
     metrics strictly scoped to global8's own run, and marks all cross-run
     R1-to-global8 geometric support metrics as not_measured (no validated
     common frame; no new registration performed).
"""
import argparse
import csv
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
OX = os.path.join(ROOT, 'output', 'cross_dataset', 'oxford_spires')
A6_REPO = os.path.join(OX, 'integration', 'source', 'repo')
GATE_DIR = os.path.join(ROOT, 'cross_dataset', 'oxford_spires', 'oxf_gate')

DEFAULT_RUN_DIR = os.path.join(OX, 'runs', '20261118T_oxf_full_b0_r1')
GLOBAL8_DIR = os.path.join(OX, 'runs', '20261113T_oxford_user_entry_global8')
GLOBAL8_PREP = os.path.join(GLOBAL8_DIR, 'attempts', '20261117T_oxf_entry_compensation1', 'eval_prep')
DEFAULT_SPLIT = os.path.join(OX, 'integration', 'inputs', 'official_cam0_split.json')
DEFAULT_MANIFEST = os.path.join(GLOBAL8_PREP, 'manifest_official_cam0_128.json')
DEFAULT_REFERENCES = os.path.join(GLOBAL8_PREP, 'references.json')
DEFAULT_GLOBAL8_ADMITTED = os.path.join(GLOBAL8_PREP, 'admitted_train.json')

# Fixed global8 / preregistered admission thresholds (never tuned).
MAX_STEP_M = 2.0
MAX_ROT_DEG = 45.0
MIN_STEP_M = 0.1
MIN_ROT_DEG = 5.0
RATE_INTERVAL_SEC = 1.4285714286

# Fixed official Oxford cam0 endpoints (exact integer nanoseconds).
FIRST_KF_UID = 'cam0:1710256665.328850535'
FIRST_KF_NS = 1710256665328850535
LAST_OUT_UID = 'cam0:1710257019.724817184'
LAST_OUT_NS = 1710257019724817184

# Exploratory support thresholds.
JOINT_DIST_M = 10.0
JOINT_ANGLE_DEG = 30.0
DIST_BINS = (2.0, 5.0, 10.0)
ANGLE_BINS = (15.0, 30.0, 60.0)


def _load_gate_and_helpers():
    """Load OxfGateContinuity, rotation_geodesic_deg, and Cam0SplitIndex without ROS."""
    pose_utils_path = os.path.join(A6_REPO, 'scene', 'pose_filter_utils.py')
    spec_pu = importlib.util.spec_from_file_location('scene.pose_filter_utils', pose_utils_path)
    mod_pu = importlib.util.module_from_spec(spec_pu)

    pkg_scene = types.ModuleType('scene')
    pkg_scene.__path__ = [os.path.join(A6_REPO, 'scene')]
    pkg_scene.pose_filter_utils = mod_pu
    sys.modules['scene'] = pkg_scene
    sys.modules['scene.pose_filter_utils'] = mod_pu
    spec_pu.loader.exec_module(mod_pu)

    gate_path = os.path.join(GATE_DIR, 'oxf_gate_pose_continuity.py')
    spec_g = importlib.util.spec_from_file_location('oxf_gate_pose_continuity', gate_path)
    mod_g = importlib.util.module_from_spec(spec_g)
    spec_g.loader.exec_module(mod_g)

    ox_src_path = os.path.join(A6_REPO, 'utils', 'oxford_source.py')
    spec_os = importlib.util.spec_from_file_location('oxford_source', ox_src_path)
    mod_os = importlib.util.module_from_spec(spec_os)
    spec_os.loader.exec_module(mod_os)

    return mod_g.OxfGateContinuity, mod_pu.rotation_geodesic_deg, mod_os.Cam0SplitIndex


def _uid_to_ns(uid):
    if not uid or ':' not in uid or '.' not in uid:
        return None
    try:
        sec_str, nsec_str = uid.split(':', 1)[1].split('.', 1)
        return int(sec_str) * 10**9 + int(nsec_str)
    except ValueError:
        return None


def _camera_center_and_axis(w2c):
    m = np.asarray(w2c, dtype=np.float64)
    R_w2c = m[:3, :3]
    t_w2c = m[:3, 3]
    center = -R_w2c.T @ t_w2c
    axis = R_w2c.T @ np.array([0.0, 0.0, 1.0], dtype=np.float64)
    norm = float(np.linalg.norm(axis))
    if norm > 0.0:
        axis = axis / norm
    return center, axis


def _angle_between_axes_deg(a, b):
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na <= 0.0 or nb <= 0.0:
        return float('nan')
    c = float((a / na) @ (b / nb))
    return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))


def _bin_counts(values, edges):
    arr = np.asarray(values, dtype=np.float64)
    out = []
    lo = 0.0
    for edge in edges:
        out.append({
            'range': '[%g,%g)' % (lo, edge),
            'n': int(np.sum((arr >= lo) & (arr < edge))),
        })
        lo = edge
    out.append({
        'range': '[%g,inf)' % edges[-1],
        'n': int(np.sum(arr >= edges[-1])),
    })
    return out


def _summary_stats(values):
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return None
    return {
        'n': int(arr.size),
        'min': float(np.min(arr)),
        'median': float(np.median(arr)),
        'p90': float(np.percentile(arr, 90)),
        'max': float(np.max(arr)),
    }


def _apply_official_to_online_sim3(centers_off, axes_off, sim3):
    """Map official-NVS centres and optical axes into the online metric gauge.

    official_to_online maps p_online = scale * (R @ p_official) + t.
    Optical axes are unit directions and use R ONLY (no scale, no translation).
    """
    scale = float(sim3['scale'])
    R = np.asarray(sim3['R'], dtype=np.float64)
    t = np.asarray(sim3['t'], dtype=np.float64)
    if not (0.0 < scale < 1e6) or not np.isfinite(scale):
        raise ValueError('invalid official_to_online scale: %r' % scale)
    ortho_err = float(np.max(np.abs(R @ R.T - np.eye(3))))
    det = float(np.linalg.det(R))
    if ortho_err > 1e-5 or abs(det - 1.0) > 1e-5:
        raise ValueError('official_to_online R is not orthonormal: ortho_err=%.3e det=%.9f'
                         % (ortho_err, det))
    centers_on = scale * (np.asarray(centers_off, dtype=np.float64) @ R.T) + t
    axes_on = np.asarray(axes_off, dtype=np.float64) @ R.T
    norms = np.linalg.norm(axes_on, axis=1, keepdims=True)
    axes_on = axes_on / np.maximum(norms, 1e-12)
    return centers_on, axes_on, {'ortho_err': ortho_err, 'det': det, 'scale': scale}


def legacy_decide(prev_center, prev_R, last_train_ts, frame, rotation_geodesic_deg):
    """Exact legacy CameraProvider admission order (outlier -> low_motion -> rate)."""
    if prev_center is not None:
        step = float(np.linalg.norm(frame['center'] - prev_center))
        rot = rotation_geodesic_deg(prev_R, frame['R'])
        if ((MAX_STEP_M > 0 and step > MAX_STEP_M) or
                (MAX_ROT_DEG > 0 and rot > MAX_ROT_DEG)):
            return False, 'outlier', step, rot
        if ((MIN_STEP_M > 0 and step < MIN_STEP_M) and
                (MIN_ROT_DEG > 0 and rot < MIN_ROT_DEG)):
            return False, 'low_motion', step, rot
    else:
        step = rot = None
    if last_train_ts is not None:
        dt = frame['header_ts'] - last_train_ts
        if dt < RATE_INTERVAL_SEC:
            return False, 'rate_limit', step, rot
    return True, None, step, rot


def gate_decide(state, frame, last_train_ts):
    """Exact OXF-GATE CameraProvider admission order."""
    rec = state.decide(frame['center'], frame['R'], frame['header_ts'])
    if not rec['keep']:
        return rec, rec['reason']
    if last_train_ts is not None:
        dt = frame['header_ts'] - last_train_ts
        if dt < RATE_INTERVAL_SEC:
            rec['reason'] = 'rate_limit'
            rec['keep'] = False
            return rec, 'rate_limit'
    return rec, None


def classify_split_detail(split_index, source_uid):
    """Return (derived_split, subtype, reason) resolving 'test' into exact in/out sets.

    Cam0SplitIndex.classify() returns 'train', 'test', or 'unknown', carrying
    official_in_test / official_out_test in the reason.  This helper maps
    'test' back to the authoritative split_index.in_set and split_index.out.
    """
    derived_split, reason = split_index.classify(source_uid)
    uid = '' if source_uid is None else str(source_uid)
    if derived_split == 'train':
        return 'train', 'train', reason
    if derived_split == 'test':
        in_hit = uid in split_index.in_set
        out_hit = uid in split_index.out
        if in_hit and not out_hit:
            return 'test', 'in', reason
        if out_hit and not in_hit:
            return 'test', 'out', reason
        if in_hit and out_hit:
            return 'test', 'in_and_out_conflict', reason
        # Tolerance match when tolerance_ns > 0 and no exact UID match:
        target_ns = _uid_to_ns(uid)
        tol = int(getattr(split_index, 'tolerance_ns', 0) or 0)
        if target_ns is not None and tol > 0:
            best_sub = None
            best_dt = None
            for sub, pool in (('in', split_index.in_set), ('out', split_index.out)):
                for known in pool:
                    k_ns = _uid_to_ns(known)
                    if k_ns is None:
                        continue
                    dt = abs(k_ns - target_ns)
                    if dt <= tol and (best_dt is None or dt < best_dt):
                        best_dt = dt
                        best_sub = sub
            if best_sub is not None:
                return 'test', best_sub, reason
        return 'test', 'test_other', reason
    return 'unknown', 'unknown', reason


def _tally_split_labels(uids, split_index):
    counts = {
        'total': 0,
        'train': 0,
        'test_total': 0,
        'test_in': 0,
        'test_out': 0,
        'test_other': 0,
        'unknown': 0,
    }
    for uid in uids:
        counts['total'] += 1
        derived_split, subtype, _ = classify_split_detail(split_index, uid)
        if derived_split == 'train':
            counts['train'] += 1
        elif derived_split == 'test':
            counts['test_total'] += 1
            if subtype == 'in':
                counts['test_in'] += 1
            elif subtype == 'out':
                counts['test_out'] += 1
            else:
                counts['test_other'] += 1
        else:
            counts['unknown'] += 1
    return counts


def load_replay_and_audit(run_dir, split_index):
    """Load replay keyframes & audit recorded replay metadata and cloud->keyframe matching."""
    replay_dir = os.path.join(run_dir, 'replay')
    manifest_path = os.path.join(replay_dir, 'manifest.jsonl')
    if not os.path.isfile(manifest_path):
        raise SystemExit('replay manifest not found: %s' % manifest_path)

    keyframes = []
    kf_uid_to_meta = {}
    cloud_records = []
    seen_cloud_uids = set()
    isolation = {
        'keyframes_total': 0,
        'keyframes_train': 0,
        'keyframes_test_total': 0,
        'keyframes_test_in': 0,
        'keyframes_test_out': 0,
        'keyframes_test_other': 0,
        'keyframes_unknown': 0,
        'keyframes_unique_uids': 0,
        'keyframes_duplicate_uids': 0,
        'keyframes_header_ns_mismatches': 0,
        'keyframes_image_md5_mismatches': 0,
        'clouds_total': 0,
        'clouds_train': 0,
        'clouds_test_total': 0,
        'clouds_test_in': 0,
        'clouds_test_out': 0,
        'clouds_test_other': 0,
        'clouds_unknown': 0,
        'clouds_unique_uids': 0,
        'clouds_duplicate_uids': 0,
        'clouds_unique_color_uids': 0,
        'clouds_color_uid_matched_to_replay_kf': 0,
        'clouds_color_uid_matched_to_train_kf': 0,
        'clouds_color_uid_matched_to_non_train_kf': 0,
        'clouds_color_uid_missing_from_replay_kf': 0,
        'clouds_color_uid_missing_examples': [],
        'clouds_max_abs_color_uid_ns_minus_ref_ns': None,
        'manifest_parse_errors': 0,
        'manifest_lines_nonempty': 0,
        'missing_npz_files': 0,
        'manifest_uid_mismatches': 0,
        'manifest_split_mismatches': 0,
        'bad_split_metadata': 0,
        'violating_records': [],
        'disk_stats': {
            'manifest_bytes': int(os.path.getsize(manifest_path)),
            'npz_bytes': 0,
            'keyframe_npz_bytes': 0,
            'pointcloud_npz_bytes': 0,
        },
    }

    with open(manifest_path, 'r', encoding='utf-8') as fh:
        lines = fh.read().splitlines()

    max_ref_diff_ns = None
    for line_no, line in enumerate(lines):
        if not line.strip():
            continue
        isolation['manifest_lines_nonempty'] += 1
        try:
            row = json.loads(line)
        except ValueError:
            isolation['manifest_parse_errors'] += 1
            continue
        rel_path = row.get('path', '')
        npz_path = os.path.join(replay_dir, rel_path)
        if not os.path.isfile(npz_path):
            isolation['missing_npz_files'] += 1
            continue
        fsize = int(os.path.getsize(npz_path))
        isolation['disk_stats']['npz_bytes'] += fsize

        rtype = row.get('type')
        with np.load(npz_path, allow_pickle=False) as d:
            if rtype == 'keyframe':
                isolation['disk_stats']['keyframe_npz_bytes'] += fsize
                isolation['keyframes_total'] += 1
                uid = str(d['oxford_source_uid']) if 'oxford_source_uid' in d.files else ''
                meta_split = str(d['oxford_split']) if 'oxford_split' in d.files else ''
                derived_split, subtype, reason = classify_split_detail(split_index, uid)
                if derived_split == 'train':
                    isolation['keyframes_train'] += 1
                elif derived_split == 'test':
                    isolation['keyframes_test_total'] += 1
                    if subtype == 'in':
                        isolation['keyframes_test_in'] += 1
                    elif subtype == 'out':
                        isolation['keyframes_test_out'] += 1
                    else:
                        isolation['keyframes_test_other'] += 1
                    isolation['violating_records'].append({
                        'type': 'keyframe',
                        'uid': uid,
                        'derived_split': 'test',
                        'subtype': subtype,
                        'reason': reason,
                        'path': rel_path,
                    })
                else:
                    isolation['keyframes_unknown'] += 1
                    isolation['violating_records'].append({
                        'type': 'keyframe',
                        'uid': uid,
                        'derived_split': derived_split,
                        'subtype': subtype,
                        'reason': reason,
                        'path': rel_path,
                    })

                if uid in kf_uid_to_meta:
                    isolation['keyframes_duplicate_uids'] += 1
                else:
                    kf_uid_to_meta[uid] = {
                        'derived_split': derived_split,
                        'subtype': subtype,
                        'path': rel_path,
                    }

                row_uid = row.get('source_uid')
                if (not row_uid) or (row_uid != uid):
                    isolation['manifest_uid_mismatches'] += 1
                row_split = row.get('split')
                if (not row_split) or (row_split != derived_split):
                    isolation['manifest_split_mismatches'] += 1
                if meta_split != derived_split:
                    isolation['bad_split_metadata'] += 1

                hdr_ns = int(d['oxford_source_header_ns']) if 'oxford_source_header_ns' in d.files else 0
                uid_ns = _uid_to_ns(uid)
                if hdr_ns > 0 and uid_ns is not None and hdr_ns != uid_ns:
                    isolation['keyframes_header_ns_mismatches'] += 1
                if hdr_ns <= 0:
                    hdr_ns = uid_ns or 0

                if 'image' in d.files and 'image_md5' in d.files:
                    expected_md5 = hashlib.md5(np.asarray(d['image'], dtype=np.uint8).tobytes()).hexdigest()
                    if str(d['image_md5']) != expected_md5:
                        isolation['keyframes_image_md5_mismatches'] += 1

                pose = np.asarray(d['pose'], dtype=np.float64)
                center, axis = _camera_center_and_axis(pose)
                keyframes.append({
                    'replay_idx': int(row.get('idx', line_no)),
                    'uid': uid,
                    'derived_split': derived_split,
                    'subtype': subtype,
                    'header_ts': float(d['header_ts']),
                    'header_ns': hdr_ns,
                    'pose': pose,
                    'center': center,
                    'axis': axis,
                    'R': pose[:3, :3].T.copy(),
                })
            elif rtype == 'pointcloud':
                isolation['disk_stats']['pointcloud_npz_bytes'] += fsize
                isolation['clouds_total'] += 1
                puid = str(d['oxford_source_uid']) if 'oxford_source_uid' in d.files else ''
                cuid = str(d['oxford_color_source_uid']) if 'oxford_color_source_uid' in d.files else ''
                csplit = str(d['oxford_color_source_split']) if 'oxford_color_source_split' in d.files else ''
                derived_split, subtype, reason = classify_split_detail(split_index, cuid)
                if derived_split == 'train':
                    isolation['clouds_train'] += 1
                elif derived_split == 'test':
                    isolation['clouds_test_total'] += 1
                    if subtype == 'in':
                        isolation['clouds_test_in'] += 1
                    elif subtype == 'out':
                        isolation['clouds_test_out'] += 1
                    else:
                        isolation['clouds_test_other'] += 1
                    isolation['violating_records'].append({
                        'type': 'pointcloud',
                        'source_uid': puid,
                        'color_uid': cuid,
                        'derived_split': 'test',
                        'subtype': subtype,
                        'reason': reason,
                        'path': rel_path,
                    })
                else:
                    isolation['clouds_unknown'] += 1
                    isolation['violating_records'].append({
                        'type': 'pointcloud',
                        'source_uid': puid,
                        'color_uid': cuid,
                        'derived_split': derived_split,
                        'subtype': subtype,
                        'reason': reason,
                        'path': rel_path,
                    })

                if puid in seen_cloud_uids:
                    isolation['clouds_duplicate_uids'] += 1
                else:
                    seen_cloud_uids.add(puid)

                row_puid = row.get('source_uid')
                row_cuid = row.get('color_source_uid')
                if (not row_puid) or (row_puid != puid) or (not row_cuid) or (row_cuid != cuid):
                    isolation['manifest_uid_mismatches'] += 1
                row_split = row.get('split')
                if (not row_split) or (row_split != derived_split):
                    isolation['manifest_split_mismatches'] += 1
                if csplit != derived_split:
                    isolation['bad_split_metadata'] += 1

                ref_ns = int(d['oxford_reference_ns']) if 'oxford_reference_ns' in d.files else 0
                cuid_ns = _uid_to_ns(cuid)
                if ref_ns > 0 and cuid_ns is not None:
                    diff_ns = abs(cuid_ns - ref_ns)
                    if max_ref_diff_ns is None or diff_ns > max_ref_diff_ns:
                        max_ref_diff_ns = int(diff_ns)

                cloud_records.append({
                    'source_uid': puid,
                    'color_source_uid': cuid,
                    'path': rel_path,
                })

    isolation['keyframes_unique_uids'] = len(kf_uid_to_meta)
    isolation['clouds_unique_uids'] = len(seen_cloud_uids)
    isolation['clouds_unique_color_uids'] = len({c['color_source_uid'] for c in cloud_records if c['color_source_uid']})
    isolation['clouds_max_abs_color_uid_ns_minus_ref_ns'] = max_ref_diff_ns

    for crec in cloud_records:
        cuid = crec['color_source_uid']
        kf_meta = kf_uid_to_meta.get(cuid)
        if kf_meta is None:
            isolation['clouds_color_uid_missing_from_replay_kf'] += 1
            if len(isolation['clouds_color_uid_missing_examples']) < 5:
                isolation['clouds_color_uid_missing_examples'].append(crec)
        else:
            isolation['clouds_color_uid_matched_to_replay_kf'] += 1
            if kf_meta['derived_split'] == 'train':
                isolation['clouds_color_uid_matched_to_train_kf'] += 1
            else:
                isolation['clouds_color_uid_matched_to_non_train_kf'] += 1

    isolation['zero_test_in_replay_metadata'] = (
        isolation['keyframes_test_total'] == 0
        and isolation['keyframes_test_in'] == 0
        and isolation['keyframes_test_out'] == 0
        and isolation['keyframes_test_other'] == 0
        and isolation['keyframes_unknown'] == 0
        and isolation['clouds_test_total'] == 0
        and isolation['clouds_test_in'] == 0
        and isolation['clouds_test_out'] == 0
        and isolation['clouds_test_other'] == 0
        and isolation['clouds_unknown'] == 0
        and isolation['manifest_parse_errors'] == 0
        and isolation['missing_npz_files'] == 0
        and isolation['manifest_uid_mismatches'] == 0
        and isolation['manifest_split_mismatches'] == 0
        and isolation['bad_split_metadata'] == 0
        and isolation['keyframes_duplicate_uids'] == 0
        and isolation['keyframes_header_ns_mismatches'] == 0
        and isolation['keyframes_image_md5_mismatches'] == 0
        and isolation['clouds_duplicate_uids'] == 0
        and isolation['clouds_color_uid_missing_from_replay_kf'] == 0
        and isolation['clouds_color_uid_matched_to_non_train_kf'] == 0
    )
    return keyframes, isolation


def run_isolation_counterexample_fixture(split_index):
    """Verify via synthetic counterexample fixture that test_in, test_out, unknown,
    manifest mismatches, and unmatched cloud color_uids are caught accurately.
    """
    in_uid = sorted(split_index.in_set)[0]
    out_uid = sorted(split_index.out)[0]
    train_uid = 'cam0:1710256665.128852735'
    train_unmatched_uid = 'cam0:1710256665.178852135'
    unknown_uid = 'cam0:not_a_timestamp'
    if train_uid in split_index.test_set or train_unmatched_uid in split_index.test_set:
        raise RuntimeError('fixture train UID collided with split test_set')

    with tempfile.TemporaryDirectory(prefix='oxf_b0_r1_iso_fixture_') as tmp_dir:
        replay_dir = os.path.join(tmp_dir, 'replay')
        kf_dir = os.path.join(replay_dir, 'keyframes')
        pc_dir = os.path.join(replay_dir, 'pointclouds')
        os.makedirs(kf_dir, exist_ok=True)
        os.makedirs(pc_dir, exist_ok=True)

        manifest_rows = []
        img = np.zeros((4, 4, 3), dtype=np.uint8)
        img_md5 = hashlib.md5(img.tobytes()).hexdigest()
        pose = np.eye(4, dtype=np.float32)

        kf_specs = [
            (0, train_uid, 'train', 'train'),
            (1, in_uid, 'test', 'test'),
            (2, out_uid, 'test', 'test'),
            (3, unknown_uid, 'unknown', 'unknown'),
        ]
        for idx, uid, meta_split, row_split in kf_specs:
            rel = 'keyframes/%06d.npz' % idx
            uid_ns = _uid_to_ns(uid) or 0
            hdr_ts = (uid_ns / 1e9) if uid_ns > 0 else float(idx)
            np.savez_compressed(
                os.path.join(replay_dir, rel),
                image=img,
                pose=pose,
                header_ts=np.float64(hdr_ts),
                image_md5=np.str_(img_md5),
                oxford_source_uid=np.str_(uid),
                oxford_split=np.str_(meta_split),
                oxford_source_header_ns=np.int64(uid_ns),
            )
            manifest_rows.append({
                'type': 'keyframe',
                'idx': idx,
                'path': rel,
                'source_uid': uid,
                'split': row_split,
            })

        pc_specs = [
            (0, 'cloud:1:cam:10x1', train_uid, 'train', 'train'),
            (1, 'cloud:2:cam:10x1', in_uid, 'test', 'test'),
            (2, 'cloud:3:cam:10x1', out_uid, 'test', 'test'),
            (3, 'cloud:4:cam:10x1', unknown_uid, 'unknown', 'unknown'),
            (4, 'cloud:5:cam:10x1', train_unmatched_uid, 'train', 'train'),
        ]
        for idx, puid, cuid, meta_split, row_split in pc_specs:
            rel = 'pointclouds/%06d.npz' % idx
            cuid_ns = _uid_to_ns(cuid) or 0
            np.savez_compressed(
                os.path.join(replay_dir, rel),
                xyz=np.zeros((2, 3), dtype=np.float32),
                rgb=np.zeros((2, 3), dtype=np.float32),
                normals=np.zeros((2, 3), dtype=np.float32),
                oxford_source_uid=np.str_(puid),
                oxford_color_source_uid=np.str_(cuid),
                oxford_color_source_split=np.str_(meta_split),
                oxford_reference_ns=np.int64(cuid_ns),
            )
            manifest_rows.append({
                'type': 'pointcloud',
                'idx': idx,
                'path': rel,
                'source_uid': puid,
                'color_source_uid': cuid,
                'split': row_split,
            })

        with open(os.path.join(replay_dir, 'manifest.jsonl'), 'w', encoding='utf-8') as fh:
            for row in manifest_rows:
                fh.write(json.dumps(row) + '\n')

        _, audit = load_replay_and_audit(tmp_dir, split_index)

    expected = {
        'keyframes_total': 4,
        'keyframes_train': 1,
        'keyframes_test_total': 2,
        'keyframes_test_in': 1,
        'keyframes_test_out': 1,
        'keyframes_test_other': 0,
        'keyframes_unknown': 1,
        'clouds_total': 5,
        'clouds_train': 2,
        'clouds_test_total': 2,
        'clouds_test_in': 1,
        'clouds_test_out': 1,
        'clouds_test_other': 0,
        'clouds_unknown': 1,
        'clouds_color_uid_matched_to_replay_kf': 4,
        'clouds_color_uid_missing_from_replay_kf': 1,
        'violating_records_count': 6,
        'zero_test_in_replay_metadata': False,
    }
    observed = {
        'keyframes_total': audit['keyframes_total'],
        'keyframes_train': audit['keyframes_train'],
        'keyframes_test_total': audit['keyframes_test_total'],
        'keyframes_test_in': audit['keyframes_test_in'],
        'keyframes_test_out': audit['keyframes_test_out'],
        'keyframes_test_other': audit['keyframes_test_other'],
        'keyframes_unknown': audit['keyframes_unknown'],
        'clouds_total': audit['clouds_total'],
        'clouds_train': audit['clouds_train'],
        'clouds_test_total': audit['clouds_test_total'],
        'clouds_test_in': audit['clouds_test_in'],
        'clouds_test_out': audit['clouds_test_out'],
        'clouds_test_other': audit['clouds_test_other'],
        'clouds_unknown': audit['clouds_unknown'],
        'clouds_color_uid_matched_to_replay_kf': audit['clouds_color_uid_matched_to_replay_kf'],
        'clouds_color_uid_missing_from_replay_kf': audit['clouds_color_uid_missing_from_replay_kf'],
        'violating_records_count': len(audit['violating_records']),
        'zero_test_in_replay_metadata': audit['zero_test_in_replay_metadata'],
    }
    passed = (observed == expected)
    if not passed:
        raise RuntimeError('Isolation counterexample fixture failed: expected=%s observed=%s'
                           % (expected, observed))
    return {
        'fixture_passed': passed,
        'in_uid_tested': in_uid,
        'out_uid_tested': out_uid,
        'unknown_uid_tested': unknown_uid,
        'unmatched_cloud_color_uid_tested': train_unmatched_uid,
        'expected': expected,
        'observed': observed,
    }


def compute_support_metrics(cam_set, test_entries, test_centers_on, test_axes_on):
    """Compute nearest distance, min angle, and joint (<=10 m AND <=30 deg) support."""
    if not cam_set:
        return {
            'n_cameras': 0,
            'joint_10m_30deg_count': 0,
            'joint_10m_30deg_frac': 0.0,
            'min_dist_m_stats': None,
            'min_angle_deg_stats': None,
            'per_test': [],
        }

    cam_centers = np.asarray([c['center'] for c in cam_set], dtype=np.float64)
    cam_axes = np.asarray([c['axis'] for c in cam_set], dtype=np.float64)
    cam_axes = cam_axes / np.maximum(np.linalg.norm(cam_axes, axis=1, keepdims=True), 1e-12)

    # dist[j, k] = ||cam_j - test_k||, shape (N_cam, N_test)
    dist = np.linalg.norm(test_centers_on[None, :, :] - cam_centers[:, None, :], axis=2)
    cos_ang = np.clip(cam_axes @ test_axes_on.T, -1.0, 1.0)
    angle = np.degrees(np.arccos(cos_ang))

    joint = (dist <= JOINT_DIST_M) & (angle <= JOINT_ANGLE_DEG)
    min_dist = dist.min(axis=0)
    argmin_dist = dist.argmin(axis=0)
    min_angle = angle.min(axis=0)
    argmin_angle = angle.argmin(axis=0)
    nearest_cam_angle = angle[argmin_dist, np.arange(len(test_entries))]
    joint_cover = joint.any(axis=0)

    per_test = []
    for k, entry in enumerate(test_entries):
        j_joint = None
        if joint_cover[k]:
            ok_idx = np.where(joint[:, k])[0]
            best = ok_idx[int(np.argmin(dist[ok_idx, k]))]
            j_joint = int(best)
        per_test.append({
            'uid': entry['uid'],
            'split': entry['split'],
            'source_time': float(entry['source_time']),
            'min_dist_m': float(min_dist[k]),
            'nearest_dist_cam_idx': int(argmin_dist[k]),
            'nearest_dist_cam_uid': cam_set[int(argmin_dist[k])]['uid'],
            'nearest_dist_cam_ts': float(cam_set[int(argmin_dist[k])]['source_time']),
            'nearest_cam_angle_deg': float(nearest_cam_angle[k]),
            'min_angle_deg': float(min_angle[k]),
            'nearest_angle_cam_idx': int(argmin_angle[k]),
            'nearest_angle_cam_uid': cam_set[int(argmin_angle[k])]['uid'],
            'joint_10m_30deg': bool(joint_cover[k]),
            'joint_cam_uid': None if j_joint is None else cam_set[j_joint]['uid'],
            'joint_cam_dist_m': None if j_joint is None else float(dist[j_joint, k]),
            'joint_cam_angle_deg': None if j_joint is None else float(angle[j_joint, k]),
        })

    return {
        'n_cameras': len(cam_set),
        'joint_10m_30deg_count': int(joint_cover.sum()),
        'joint_10m_30deg_frac': float(joint_cover.mean()),
        'min_dist_m_stats': _summary_stats(min_dist),
        'min_angle_deg_stats': _summary_stats(min_angle),
        'nearest_cam_angle_deg_stats': _summary_stats(nearest_cam_angle),
        'distance_bins': _bin_counts(min_dist, DIST_BINS),
        'angle_bins': _bin_counts(min_angle, ANGLE_BINS),
        'per_test': per_test,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='Standalone OXF-FULL-B0-R1 analysis')
    ap.add_argument('--run-dir', default=DEFAULT_RUN_DIR)
    ap.add_argument('--split-manifest', default=DEFAULT_SPLIT)
    ap.add_argument('--official-manifest', default=DEFAULT_MANIFEST)
    ap.add_argument('--references', default=DEFAULT_REFERENCES)
    ap.add_argument('--global8-admitted', default=DEFAULT_GLOBAL8_ADMITTED)
    ap.add_argument('--out-dir', default='')
    ap.add_argument('--cutoff-sec', type=float, default=None,
                    help='Optional source elapsed cutoff from first replay keyframe. '
                         'Defaults to full replay trace.')
    ap.add_argument('--self-test', action='store_true',
                    help='Run only the synthetic counterexample fixture check and exit.')
    args = ap.parse_args(argv)

    OxfGateContinuity, rotation_geodesic_deg, Cam0SplitIndex = _load_gate_and_helpers()
    split_index = Cam0SplitIndex.load(args.split_manifest)
    counterexample_fixture = run_isolation_counterexample_fixture(split_index)
    if args.self_test:
        print(json.dumps(counterexample_fixture, indent=2))
        return 0

    run_dir = os.path.abspath(args.run_dir)
    out_dir = os.path.abspath(args.out_dir) if args.out_dir else os.path.join(run_dir, 'b0_analysis')
    os.makedirs(out_dir, exist_ok=True)

    # ── 1. Load ledger & bridge status ─────────────────────────────────────
    ledger_path = os.path.join(run_dir, 'global8_ledger.json')
    bridge_path = os.path.join(run_dir, 'bridge_status.json')
    probe_path = os.path.join(run_dir, 'probe.json')
    ledger = json.load(open(ledger_path)) if os.path.isfile(ledger_path) else None
    bridge_status = json.load(open(bridge_path)) if os.path.isfile(bridge_path) else None
    probe_json = json.load(open(probe_path)) if os.path.isfile(probe_path) else None

    # ── 2. Load replay & audit isolation ───────────────────────────────────
    keyframes, isolation_replay = load_replay_and_audit(run_dir, split_index)
    if not keyframes:
        raise SystemExit('no replay keyframes found in %s' % run_dir)

    # Continuity on replay keyframes
    non_mono = 0
    gaps_gt_05 = []
    max_gap_sec = 0.0
    for i in range(1, len(keyframes)):
        dt_ns = keyframes[i]['header_ns'] - keyframes[i - 1]['header_ns']
        dt_sec = dt_ns / 1e9 if (keyframes[i]['header_ns'] and keyframes[i - 1]['header_ns']) else (
            keyframes[i]['header_ts'] - keyframes[i - 1]['header_ts'])
        if dt_sec < 0:
            non_mono += 1
        if dt_sec > max_gap_sec:
            max_gap_sec = float(dt_sec)
        if dt_sec > 0.5:
            gaps_gt_05.append({
                'idx': i,
                'prev_uid': keyframes[i - 1]['uid'],
                'uid': keyframes[i]['uid'],
                'gap_sec': float(dt_sec),
            })

    first_kf = keyframes[0]
    last_kf = keyframes[-1]
    covers_first_kf = (first_kf['header_ns'] <= FIRST_KF_NS)
    covers_last_out = (last_kf['header_ns'] >= LAST_OUT_NS)

    br = (bridge_status or {}).get('bridge', {}) or {}
    br_replay = br.get('replay', {}) or {}
    raw_bridge_retention = {
        'image_received': br.get('image_received'),
        'image_test_heldout_blocked': br.get('image_test'),
        'image_unknown_uid_blocked': br.get('image_unknown_uid'),
        'image_train_expected_at_snapshot': (
            None if br.get('image_received') is None
            else int(br.get('image_received', 0)) - int(br.get('image_test', 0)) - int(br.get('image_unknown_uid', 0))
        ),
        'cloud_received': br.get('cloud_received'),
        'cloud_accepted': br.get('cloud_accepted'),
        'cloud_heldout_uid_blocked': br.get('cloud_heldout_uid'),
        'cloud_unknown_uid_blocked': br.get('cloud_unknown_uid'),
        'cloud_meta_conflict': br.get('cloud_meta_conflict'),
        'cloud_pending_expired': br.get('cloud_pending_expired'),
        'replay_unknown_or_test_rejected': br_replay.get('unknown_or_test_rejected'),
        'note': 'Bridge-level held-out retention/rejection counts are listed separately from committed training replay.',
    }

    # Reconcile manifest/disk replay counts & bytes against bridge_status snapshot.
    disk_stats = isolation_replay['disk_stats']
    snap_kf = br_replay.get('keyframes')
    snap_pc = br_replay.get('clouds')
    snap_bytes = br_replay.get('bytes_written')
    snap_mbytes = br_replay.get('manifest_bytes')
    kf_diff = None if snap_kf is None else int(isolation_replay['keyframes_total']) - int(snap_kf)
    pc_diff = None if snap_pc is None else int(isolation_replay['clouds_total']) - int(snap_pc)
    bytes_diff = None if snap_bytes is None else int(disk_stats['npz_bytes']) - int(snap_bytes)
    mbytes_diff = None if snap_mbytes is None else int(disk_stats['manifest_bytes']) - int(snap_mbytes)

    last_kf_path = os.path.join(run_dir, 'replay', 'keyframes', '%06d.npz' % (len(keyframes) - 1))
    last_kf_file_bytes = int(os.path.getsize(last_kf_path)) if os.path.isfile(last_kf_path) else None
    manifest_lines_nonempty = []
    with open(os.path.join(run_dir, 'replay', 'manifest.jsonl'), 'r', encoding='utf-8') as fh:
        for ln in fh:
            if ln.strip():
                manifest_lines_nonempty.append(ln)
    last_manifest_line_bytes = len(manifest_lines_nonempty[-1].encode('utf-8')) if manifest_lines_nonempty else None
    penultimate_kf_ts = None if len(keyframes) < 2 else float(keyframes[-2]['header_ts'])
    snap_last_img_ts = br.get('last_image_source_ts')

    shutdown_race_reconciled = bool(
        kf_diff == 1
        and pc_diff == 0
        and last_kf_file_bytes is not None
        and bytes_diff == last_kf_file_bytes
        and last_manifest_line_bytes is not None
        and mbytes_diff == last_manifest_line_bytes
        and penultimate_kf_ts is not None
        and snap_last_img_ts is not None
        and abs(penultimate_kf_ts - float(snap_last_img_ts)) < 1e-5
    )

    manifest_vs_bridge_reconciliation = {
        'disk_keyframes': isolation_replay['keyframes_total'],
        'bridge_status_replay_keyframes': snap_kf,
        'delta_keyframes_disk_minus_snapshot': kf_diff,
        'disk_clouds': isolation_replay['clouds_total'],
        'bridge_status_replay_clouds': snap_pc,
        'delta_clouds_disk_minus_snapshot': pc_diff,
        'disk_npz_bytes': disk_stats['npz_bytes'],
        'bridge_status_replay_bytes_written': snap_bytes,
        'delta_npz_bytes_disk_minus_snapshot': bytes_diff,
        'last_keyframe_npz_bytes': last_kf_file_bytes,
        'disk_manifest_bytes': disk_stats['manifest_bytes'],
        'bridge_status_manifest_bytes': snap_mbytes,
        'delta_manifest_bytes_disk_minus_snapshot': mbytes_diff,
        'last_manifest_line_bytes': last_manifest_line_bytes,
        'bridge_last_image_source_ts': snap_last_img_ts,
        'penultimate_disk_kf_uid': None if len(keyframes) < 2 else keyframes[-2]['uid'],
        'penultimate_disk_kf_ts': penultimate_kf_ts,
        'final_disk_kf_uid': last_kf['uid'],
        'final_disk_kf_ts': float(last_kf['header_ts']),
        'reconciled_as_post_snapshot_pre_shutdown_keyframe': shutdown_race_reconciled,
        'explanation': (
            'oxford_bridge_consume.py snapshots bridge.oxford_stats() in write_status() before calling '
            'rospy.signal_shutdown(); one final synced train keyframe callback (cam0:1710256924.275847369) '
            'committed keyframes/004657.npz (%s B) and its manifest line (%s B) during that window, '
            'matching the exact byte and count deltas (+1 keyframe, 0 clouds).'
            % (last_kf_file_bytes, last_manifest_line_bytes)
            if shutdown_race_reconciled else
            'Disk manifest and bridge_status snapshot counts checked.'
        ),
    }

    bridge_health_pass = bool(
        ledger is not None
        and ledger.get('status') == 'complete'
        and not ledger.get('fatal')
        and ledger.get('use_sim_time') is False
        and ledger.get('clock_flag') is False
        and bridge_status is not None
        and bridge_status.get('phase') == 'complete'
        and not bridge_status.get('fatal')
        and (bridge_status.get('counts', {}).get('images', 0) > 0)
        and (bridge_status.get('counts', {}).get('clouds', 0) > 0)
        and br.get('cloud_accepted', 0) > 0
        and br.get('cloud_meta_conflict', -1) == 0
        and br_replay.get('incomplete') is False
        and br_replay.get('write_errors', -1) == 0
    )

    # ── 3. Same-trace two-arm replay (legacy vs OXF-GATE) ──────────────────
    t0 = first_kf['header_ts']
    if args.cutoff_sec is not None:
        used_frames = [f for f in keyframes if (f['header_ts'] - t0) <= float(args.cutoff_sec)]
    else:
        used_frames = list(keyframes)

    # Only 'train' keyframes belong to the trace; fail if any non-train slipped in.
    non_train_in_used = [f['uid'] for f in used_frames if f['derived_split'] != 'train']
    if non_train_in_used:
        raise SystemExit('ISOLATION BREACH: non-train keyframes in replay trace: %s'
                         % non_train_in_used[:5])

    legacy_counts = {'frames': 0, 'accepted': 0, 'outlier': 0, 'low_motion': 0, 'rate_limit': 0}
    gate_counts = {'frames': 0, 'accepted': 0, 'outlier': 0, 'low_motion': 0, 'rate_limit': 0, 'nonfinite': 0}
    gate_state = OxfGateContinuity(MAX_STEP_M, MAX_ROT_DEG, MIN_STEP_M, MIN_ROT_DEG)

    prev_c = prev_R = None
    legacy_last_train_ts = None
    gate_last_train_ts = None
    legacy_admitted = []
    gate_admitted = []
    legacy_outliers = []
    gate_outliers = []
    adj_jumps_gt2m = []
    adj_rots_gt45 = []
    trace_rows = []

    for idx, f in enumerate(used_frames):
        if idx > 0:
            pf = used_frames[idx - 1]
            adj_step = float(np.linalg.norm(f['center'] - pf['center']))
            adj_rot = rotation_geodesic_deg(pf['R'], f['R'])
            adj_dt = float((f['header_ns'] - pf['header_ns']) / 1e9) if (
                f['header_ns'] and pf['header_ns']) else float(f['header_ts'] - pf['header_ts'])
        else:
            adj_step = adj_rot = adj_dt = None

        ok_leg, r_leg, step_leg, rot_leg = legacy_decide(
            prev_c, prev_R, legacy_last_train_ts, f, rotation_geodesic_deg)
        legacy_counts['frames'] += 1
        if ok_leg:
            legacy_counts['accepted'] += 1
            prev_c = f['center'].copy()
            prev_R = f['R'].copy()
            legacy_last_train_ts = f['header_ts']
            legacy_admitted.append({
                'trace_idx': idx,
                'uid': f['uid'],
                'source_time': f['header_ts'],
                'header_ns': f['header_ns'],
                'center': f['center'],
                'axis': f['axis'],
            })
        else:
            legacy_counts[r_leg] += 1
            if r_leg == 'outlier':
                legacy_outliers.append({'idx': idx, 'uid': f['uid'], 'source_ts': f['header_ts'],
                                        'step_m': step_leg, 'rot_deg': rot_leg})

        rec_gate, r_gate = gate_decide(gate_state, f, gate_last_train_ts)
        gate_counts['frames'] += 1
        if r_gate is None:
            gate_counts['accepted'] += 1
            gate_state.note_train_admitted(f['center'], f['R'], f['header_ts'])
            gate_last_train_ts = f['header_ts']
            gate_admitted.append({
                'trace_idx': idx,
                'uid': f['uid'],
                'source_time': f['header_ts'],
                'header_ns': f['header_ns'],
                'center': f['center'],
                'axis': f['axis'],
            })
        else:
            gate_counts[r_gate] += 1
            if r_gate == 'outlier':
                gate_outliers.append({
                    'idx': idx,
                    'uid': f['uid'],
                    'source_ts': f['header_ts'],
                    'step_source_m': rec_gate['step_source_m'],
                    'rot_source_deg': rec_gate['rot_source_deg'],
                })

        old_dec = 'accept' if ok_leg else r_leg
        new_dec = r_gate or 'accept'

        if adj_step is not None and adj_step > MAX_STEP_M:
            adj_jumps_gt2m.append({
                'idx': idx,
                'prev_uid': used_frames[idx - 1]['uid'],
                'uid': f['uid'],
                'source_ts': f['header_ts'],
                'header_ns': f['header_ns'],
                'adj_source_step_m': adj_step,
                'adj_source_rot_deg': adj_rot,
                'adj_source_dt_sec': adj_dt,
                'old_decision': old_dec,
                'old_step_m': step_leg,
                'new_decision': new_dec,
                'new_step_source_m': rec_gate['step_source_m'],
            })
        if adj_rot is not None and adj_rot > MAX_ROT_DEG:
            adj_rots_gt45.append({
                'idx': idx,
                'prev_uid': used_frames[idx - 1]['uid'],
                'uid': f['uid'],
                'source_ts': f['header_ts'],
                'adj_source_step_m': adj_step,
                'adj_source_rot_deg': adj_rot,
                'old_decision': old_dec,
                'new_decision': new_dec,
            })

        trace_rows.append({
            'idx': idx,
            'uid': f['uid'],
            'source_ts': '%.9f' % f['header_ts'],
            'header_ns': f['header_ns'],
            'split': f['derived_split'],
            'adj_source_step_m': '' if adj_step is None else '%.6f' % adj_step,
            'adj_source_rot_deg': '' if adj_rot is None else '%.6f' % adj_rot,
            'adj_source_dt_sec': '' if adj_dt is None else '%.6f' % adj_dt,
            'old_decision': old_dec,
            'old_step_m': '' if step_leg is None else '%.6f' % step_leg,
            'old_rot_deg': '' if rot_leg is None else '%.6f' % rot_leg,
            'new_decision': new_dec,
            'new_step_source_m': '' if rec_gate['step_source_m'] is None else '%.6f' % rec_gate['step_source_m'],
            'new_rot_source_deg': '' if rec_gate['rot_source_deg'] is None else '%.6f' % rec_gate['rot_source_deg'],
            'new_step_train_m': '' if rec_gate['step_train_m'] is None else '%.6f' % rec_gate['step_train_m'],
            'new_rot_train_deg': '' if rec_gate['rot_train_deg'] is None else '%.6f' % rec_gate['rot_train_deg'],
            'new_source_advanced': int(bool(rec_gate['source_advanced'])),
        })

    trace_csv_path = os.path.join(out_dir, 'trace_b0_r1.csv')
    with open(trace_csv_path, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(trace_rows[0]))
        w.writeheader()
        w.writerows(trace_rows)

    jumps_csv_path = os.path.join(out_dir, 'adjacent_source_jumps_gt2m.csv')
    jump_fields = ['idx', 'prev_uid', 'uid', 'source_ts', 'header_ns',
                   'adj_source_step_m', 'adj_source_rot_deg', 'adj_source_dt_sec',
                   'old_decision', 'old_step_m', 'new_decision', 'new_step_source_m']
    with open(jumps_csv_path, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=jump_fields)
        w.writeheader()
        w.writerows(adj_jumps_gt2m)

    gate_last = gate_admitted[-1] if gate_admitted else None
    leg_last = legacy_admitted[-1] if legacy_admitted else None
    gate_reaches_last_out = bool(gate_last is not None and gate_last['header_ns'] >= LAST_OUT_NS)
    leg_reaches_last_out = bool(leg_last is not None and leg_last['header_ns'] >= LAST_OUT_NS)
    legacy_self_locked = bool(
        legacy_outliers and leg_last is not None and
        legacy_outliers[-1]['idx'] > leg_last['trace_idx'] and
        legacy_outliers[-1]['idx'] == len(used_frames) - 1
    )

    # ── 4. Exploratory appendix: frame-independent time reachability & not_measured cross-run support ──
    manifest = json.load(open(args.official_manifest))
    refs = json.load(open(args.references))
    g8_admitted_raw = json.load(open(args.global8_admitted))['entries']

    actual_grad_87 = []
    for a in g8_admitted_raw:
        c, ax = _camera_center_and_axis(a['w2c'])
        uid = str(a.get('source_uid') or '')
        actual_grad_87.append({
            'uid': uid,
            'source_time': float(a['source_time']),
            'header_ns': _uid_to_ns(uid) or 0,
            'center': c,
            'axis': ax,
        })
    old87_uids = {c['uid'] for c in actual_grad_87}
    old87_last_ns = max(c['header_ns'] for c in actual_grad_87)
    old87_last_ts = max(c['source_time'] for c in actual_grad_87)

    gate_incremental_after_old87 = [c for c in gate_admitted if c['header_ns'] > old87_last_ns]
    gate_incremental_uid_diff = [c for c in gate_admitted if c['uid'] not in old87_uids]

    # Map official test cameras ONLY into historical global8's own online gauge
    # to reproduce the historical global8 baseline self-check (0/105, 17/23).
    # Cross-run R1-to-global8 geometric comparison is NOT computed because no
    # validated common frame / registration exists between the new R1 run and
    # global8's online gauge (and no new registration is performed here).
    test_entries = list(manifest['entries'])
    test_centers_off = []
    test_axes_off = []
    for e in test_entries:
        c_off, a_off = _camera_center_and_axis(e['w2c_official_cv'])
        test_centers_off.append(c_off)
        test_axes_off.append(a_off)
    test_centers_on, test_axes_on, sim3_check = _apply_official_to_online_sim3(
        test_centers_off, test_axes_off, refs['official_to_online'])

    in_idx = [i for i, e in enumerate(test_entries) if e['split'] == 'in']
    out_idx = [i for i, e in enumerate(test_entries) if e['split'] == 'out']
    out_entries = [test_entries[i] for i in out_idx]
    out_centers_on = test_centers_on[out_idx]
    out_axes_on = test_axes_on[out_idx]
    in_entries = [test_entries[i] for i in in_idx]
    in_centers_on = test_centers_on[in_idx]
    in_axes_on = test_axes_on[in_idx]

    sup_old87_out = compute_support_metrics(actual_grad_87, out_entries, out_centers_on, out_axes_on)
    sup_old87_in = compute_support_metrics(actual_grad_87, in_entries, in_centers_on, in_axes_on)

    def _not_measured_cross_frame(n_cameras=None, role=None):
        out = {
            'status': 'not_measured',
            'reason': 'no_validated_common_frame_between_r1_fastlivo_run_and_global8_online_gauge',
            'new_registration_performed': False,
        }
        if n_cameras is not None:
            out['n_cameras'] = int(n_cameras)
        if role is not None:
            out['role'] = role
        return out

    # Build per-frame table for out105: timestamp reachability + historical
    # global8 own-gauge baseline only; cross-run R1 geometric columns are
    # explicitly marked 'not_measured'.
    out_comp_rows = []
    for k in range(len(out_entries)):
        r_old = sup_old87_out['per_test'][k]
        t_ns = _uid_to_ns(r_old['uid']) or 0
        out_comp_rows.append({
            'uid': r_old['uid'],
            'source_time': '%.9f' % r_old['source_time'],
            'reachable_old87_actual_grad': int(t_ns <= old87_last_ns),
            'reachable_r1_legacy_trace': int(leg_last is not None and t_ns <= leg_last['header_ns']),
            'reachable_r1_gate_trace': int(gate_last is not None and t_ns <= gate_last['header_ns']),
            'reachable_r1_replay': int(t_ns <= last_kf['header_ns']),
            'historical_old87_own_gauge_min_dist_m': '%.6f' % r_old['min_dist_m'],
            'historical_old87_own_gauge_min_angle_deg': '%.6f' % r_old['min_angle_deg'],
            'historical_old87_own_gauge_nearest_cam_angle_deg': '%.6f' % r_old['nearest_cam_angle_deg'],
            'historical_old87_own_gauge_joint_10m_30deg': int(r_old['joint_10m_30deg']),
            'r1_common_frame_status': 'not_measured',
            'r1_leg_min_dist_m': 'not_measured',
            'r1_leg_min_angle_deg': 'not_measured',
            'r1_leg_joint_10m_30deg': 'not_measured',
            'r1_gate_min_dist_m': 'not_measured',
            'r1_gate_min_angle_deg': 'not_measured',
            'r1_gate_nearest_cam_angle_deg': 'not_measured',
            'r1_gate_joint_10m_30deg': 'not_measured',
        })

    out_csv_path = os.path.join(out_dir, 'out105_support_comparison.csv')
    with open(out_csv_path, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(out_comp_rows[0]))
        w.writeheader()
        w.writerows(out_comp_rows)

    def _strip_per_test(d):
        return {k: v for k, v in d.items() if k != 'per_test'}

    time_reach = {
        'basis': 'integer_nanosecond_header_stamp_shared_bag0_frame_independent',
        'out105_total': len(out_entries),
        'out105_within_old87_actual_grad': sum(1 for e in out_entries if (_uid_to_ns(e['uid']) or 0) <= old87_last_ns),
        'out105_within_r1_legacy_trace': sum(1 for e in out_entries if leg_last is not None and (_uid_to_ns(e['uid']) or 0) <= leg_last['header_ns']),
        'out105_within_r1_gate_trace': sum(1 for e in out_entries if gate_last is not None and (_uid_to_ns(e['uid']) or 0) <= gate_last['header_ns']),
        'out105_within_r1_replay': sum(1 for e in out_entries if (_uid_to_ns(e['uid']) or 0) <= last_kf['header_ns']),
        'in23_total': len(in_entries),
        'in23_within_old87_actual_grad': sum(1 for e in in_entries if (_uid_to_ns(e['uid']) or 0) <= old87_last_ns),
        'in23_within_r1_legacy_trace': sum(1 for e in in_entries if leg_last is not None and (_uid_to_ns(e['uid']) or 0) <= leg_last['header_ns']),
        'in23_within_r1_gate_trace': sum(1 for e in in_entries if gate_last is not None and (_uid_to_ns(e['uid']) or 0) <= gate_last['header_ns']),
        'in23_within_r1_replay': sum(1 for e in in_entries if (_uid_to_ns(e['uid']) or 0) <= last_kf['header_ns']),
    }

    legacy_arm_split_counts = _tally_split_labels([c['uid'] for c in legacy_admitted], split_index)
    gate_arm_split_counts = _tally_split_labels([c['uid'] for c in gate_admitted], split_index)
    trace_arms_zero_test = bool(
        legacy_arm_split_counts['test_total'] == 0
        and legacy_arm_split_counts['unknown'] == 0
        and gate_arm_split_counts['test_total'] == 0
        and gate_arm_split_counts['unknown'] == 0
    )

    partial_metadata_isolation_pass = bool(
        counterexample_fixture['fixture_passed']
        and isolation_replay['zero_test_in_replay_metadata']
        and trace_arms_zero_test
        and raw_bridge_retention['cloud_meta_conflict'] == 0
    )
    derivation_pass = bool(
        bridge_health_pass
        and covers_first_kf
        and covers_last_out
        and non_mono == 0
    )
    two_arm_pass = bool(
        derivation_pass
        and gate_reaches_last_out
    )

    independent_denominators = {
        'official_split_manifest': {
            'in_count': len(split_index.in_set),
            'out_count': len(split_index.out),
            'total_test_count': len(split_index.test_set),
            'in_out_overlap': len(split_index.in_set & split_index.out),
            'tolerance_ns': int(getattr(split_index, 'tolerance_ns', 0) or 0),
        },
        'official_test_uids_within_partial_replay_span': {
            'span_first_ns': first_kf['header_ns'],
            'span_last_ns': last_kf['header_ns'],
            'in_in_span': time_reach['in23_within_r1_replay'],
            'out_in_span': time_reach['out105_within_r1_replay'],
            'total_test_in_span': time_reach['in23_within_r1_replay'] + time_reach['out105_within_r1_replay'],
        },
        'bridge_raw_counters_at_snapshot': {
            'image_received': br.get('image_received'),
            'image_test_blocked': br.get('image_test'),
            'image_unknown_uid_blocked': br.get('image_unknown_uid'),
            'cloud_received': br.get('cloud_received'),
            'cloud_accepted': br.get('cloud_accepted'),
            'cloud_heldout_uid_blocked': br.get('cloud_heldout_uid'),
            'cloud_unknown_uid_blocked': br.get('cloud_unknown_uid'),
        },
        'committed_replay_on_disk': {
            'keyframes_total': isolation_replay['keyframes_total'],
            'clouds_total': isolation_replay['clouds_total'],
        },
        'trace_simulated_arms': {
            'input_frames': len(used_frames),
            'legacy_accepted': legacy_arm_split_counts['total'],
            'gate_accepted': gate_arm_split_counts['total'],
        },
        'training_cache_and_gpu': {
            'status': 'not_measured',
            'reason': 'no_training_or_camera_provider_cache_execution_in_b0',
        },
    }

    summary = {
        'schema': 'oxf-full-b0-r1-analysis-v2',
        'run_dir': run_dir,
        'out_dir': out_dir,
        'cutoff_sec': args.cutoff_sec,
        'inputs': {
            'split_manifest': args.split_manifest,
            'official_manifest': args.official_manifest,
            'references': args.references,
            'global8_admitted': args.global8_admitted,
        },
        'derivation_and_endpoints': {
            'bridge_health_pass': bridge_health_pass,
            'ledger_status': None if ledger is None else ledger.get('status'),
            'ledger_fatal': None if ledger is None else ledger.get('fatal'),
            'bridge_phase': None if bridge_status is None else bridge_status.get('phase'),
            'bridge_source_elapsed_sec': None if bridge_status is None else bridge_status.get('source_elapsed'),
            'probe_ok': None if probe_json is None else probe_json.get('probe_ok'),
            'replay_bytes_written_snapshot': br_replay.get('bytes_written'),
            'replay_npz_bytes_disk': disk_stats['npz_bytes'],
            'replay_max_bytes': br_replay.get('max_bytes'),
            'target_first_kf_uid': FIRST_KF_UID,
            'target_first_kf_ns': FIRST_KF_NS,
            'target_last_out_uid': LAST_OUT_UID,
            'target_last_out_ns': LAST_OUT_NS,
            'replay_first_kf_uid': first_kf['uid'],
            'replay_first_kf_ns': first_kf['header_ns'],
            'replay_last_kf_uid': last_kf['uid'],
            'replay_last_kf_ns': last_kf['header_ns'],
            'replay_source_span_sec': (last_kf['header_ns'] - first_kf['header_ns']) / 1e9,
            'covers_first_kf': covers_first_kf,
            'covers_last_out': covers_last_out,
            'replay_non_monotone_hdr': non_mono,
            'replay_max_gap_sec': max_gap_sec,
            'replay_gaps_gt_0.5s_count': len(gaps_gt_05),
            'replay_gaps_gt_0.5s': gaps_gt_05,
        },
        'isolation_audit': {
            'audit_scope': 'partial_recorded_replay_metadata_only',
            'independent_denominators': independent_denominators,
            'training_replay_isolation': isolation_replay,
            'manifest_vs_bridge_reconciliation': manifest_vs_bridge_reconciliation,
            'raw_bridge_retention_and_rejects': raw_bridge_retention,
            'trace_arms_split_counts': {
                'legacy': legacy_arm_split_counts,
                'gate': gate_arm_split_counts,
            },
            'counterexample_fixture': counterexample_fixture,
            'camera_provider_training_cache': 'not_measured_no_training_in_b0',
            'training_cache_isolation_attested': False,
            'physical_image_source_provenance_attested': False,
            'partial_replay_metadata_isolation_pass': partial_metadata_isolation_pass,
            'end_to_end_isolation_status': 'not_measured',
        },
        'two_arm_trace': {
            'thresholds': {
                'max_step_m': MAX_STEP_M,
                'max_rot_deg': MAX_ROT_DEG,
                'min_step_m': MIN_STEP_M,
                'min_rot_deg': MIN_ROT_DEG,
                'rate_interval_sec': RATE_INTERVAL_SEC,
            },
            'candidate_replay_frames_in_trace': {
                'role': 'unfiltered_post_warp_train_candidate_stream',
                'count': len(used_frames),
                'first_uid': used_frames[0]['uid'],
                'last_uid': used_frames[-1]['uid'],
                'elapsed_sec': (used_frames[-1]['header_ns'] - used_frames[0]['header_ns']) / 1e9,
            },
            'legacy': {
                'role': 'trace_simulated_legacy_arm',
                'counts': legacy_counts,
                'first_accepted_uid': legacy_admitted[0]['uid'] if legacy_admitted else None,
                'last_accepted_uid': None if leg_last is None else leg_last['uid'],
                'last_accepted_ns': None if leg_last is None else leg_last['header_ns'],
                'last_accepted_ts': None if leg_last is None else leg_last['source_time'],
                'last_accepted_ge_last_out': leg_reaches_last_out,
                'outlier_count': len(legacy_outliers),
                'first_outlier': legacy_outliers[0] if legacy_outliers else None,
                'self_locked_to_end': legacy_self_locked,
            },
            'gate': {
                'role': 'trace_simulated_oxf_gate_candidate_not_actual_gradient',
                'counts': gate_counts,
                'oxf_gate_stats': gate_state.stats,
                'first_accepted_uid': gate_admitted[0]['uid'] if gate_admitted else None,
                'last_accepted_uid': None if gate_last is None else gate_last['uid'],
                'last_accepted_ns': None if gate_last is None else gate_last['header_ns'],
                'last_accepted_ts': None if gate_last is None else gate_last['source_time'],
                'last_accepted_ge_last_out': gate_reaches_last_out,
                'outlier_count': len(gate_outliers),
                'outliers': gate_outliers,
            },
            'true_adjacent_source_jumps_gt_2m_count': len(adj_jumps_gt2m),
            'true_adjacent_source_jumps_gt_2m': adj_jumps_gt2m,
            'true_adjacent_source_rots_gt_45deg_count': len(adj_rots_gt45),
            'true_adjacent_source_rots_gt_45deg': adj_rots_gt45,
        },
        'exploratory_appendix_out105': {
            'status': 'not_measured',
            'reason': 'no_validated_common_frame_between_r1_fastlivo_run_and_global8_online_gauge',
            'new_registration_attempted': False,
            'historical_global8_sim3_direction': 'official_nvs_to_global8_online_metric_only',
            'historical_global8_sim3_check': sim3_check,
            'time_reachability_timestamp_only': time_reach,
            'camera_sets_distinction': {
                'old87_actual_gradient': {
                    'role': 'actual_gpu_trained_gradient_cameras_global8_own_gauge',
                    'n': len(actual_grad_87),
                    'last_ts': old87_last_ts,
                    'last_ns': old87_last_ns,
                },
                'r1_legacy_trace_candidate': {
                    'role': 'trace_simulated_legacy_candidate_r1_unregistered_frame',
                    'n': len(legacy_admitted),
                    'last_ts': None if leg_last is None else leg_last['source_time'],
                    'last_ns': None if leg_last is None else leg_last['header_ns'],
                },
                'r1_gate_trace_candidate': {
                    'role': 'trace_simulated_gate_candidate_r1_unregistered_frame',
                    'n': len(gate_admitted),
                    'last_ts': None if gate_last is None else gate_last['source_time'],
                    'last_ns': None if gate_last is None else gate_last['header_ns'],
                },
                'r1_gate_incremental_after_old87': {
                    'role': 'trace_simulated_gate_candidate_after_old87_last_gradient_by_timestamp_only',
                    'n': len(gate_incremental_after_old87),
                    'n_uid_not_in_old87': len(gate_incremental_uid_diff),
                },
            },
            'out105_geometric_support': {
                'historical_global8_own_gauge_self_check_only': _strip_per_test(sup_old87_out),
                'r1_legacy_trace_candidate': _not_measured_cross_frame(
                    n_cameras=len(legacy_admitted),
                    role='trace_simulated_legacy_candidate_r1_unregistered_frame',
                ),
                'r1_gate_trace_candidate': _not_measured_cross_frame(
                    n_cameras=len(gate_admitted),
                    role='trace_simulated_gate_candidate_r1_unregistered_frame',
                ),
                'r1_gate_incremental_after_old87_only': _not_measured_cross_frame(
                    n_cameras=len(gate_incremental_after_old87),
                    role='trace_simulated_gate_candidate_after_old87_last_gradient',
                ),
                'delta_r1_gate_vs_old87_actual': _not_measured_cross_frame(),
                'delta_r1_gate_vs_r1_legacy_same_trace': _not_measured_cross_frame(),
            },
            'in23_geometric_support_crosscheck': {
                'historical_global8_own_gauge_self_check_only': _strip_per_test(sup_old87_in),
                'r1_gate_trace_candidate': _not_measured_cross_frame(
                    n_cameras=len(gate_admitted),
                    role='trace_simulated_gate_candidate_r1_unregistered_frame',
                ),
            },
            'caveats': {
                'time_reachability_and_geometric_support_separated': True,
                'cross_run_common_frame_validated': False,
                'not_quality_gain_or_causal_proof': True,
                'gate_admitted_is_trace_candidate_not_actual_gradient': True,
            },
        },
        'gates': {
            'b0_derivation': 'PASS' if derivation_pass else 'FAILED',
            'b0_legacy_vs_gate_trace': 'PASS' if two_arm_pass else 'FAILED',
            'b0_isolation_audit': 'PARTIAL_METADATA_ONLY' if partial_metadata_isolation_pass else 'FAILED',
            'b0_training_cache_and_full_isolation': 'not_measured',
            'b0_exploratory_appendix': 'not_measured',
        },
        'outputs': {
            'summary_json': os.path.join(out_dir, 'b0_r1_summary.json'),
            'trace_csv': trace_csv_path,
            'adjacent_jumps_csv': jumps_csv_path,
            'out105_comparison_csv': out_csv_path,
        },
    }

    summary_path = os.path.join(out_dir, 'b0_r1_summary.json')
    with open(summary_path, 'w') as fh:
        json.dump(summary, fh, indent=2)
    print(json.dumps({
        'gates': summary['gates'],
        'endpoints': {
            'replay_first': first_kf['uid'],
            'replay_last': last_kf['uid'],
            'covers_first_kf': covers_first_kf,
            'covers_last_out': covers_last_out,
            'legacy_accepted': legacy_counts['accepted'],
            'legacy_last': None if leg_last is None else leg_last['uid'],
            'gate_accepted': gate_counts['accepted'],
            'gate_last': None if gate_last is None else gate_last['uid'],
            'gate_reaches_last_out': gate_reaches_last_out,
            'adj_jumps_gt_2m': len(adj_jumps_gt2m),
        },
        'isolation_checks': {
            'counterexample_fixture_passed': counterexample_fixture['fixture_passed'],
            'clouds_color_uid_matched': isolation_replay['clouds_color_uid_matched_to_replay_kf'],
            'clouds_color_uid_missing': isolation_replay['clouds_color_uid_missing_from_replay_kf'],
            'manifest_vs_bridge_delta_kf': kf_diff,
            'reconciled_shutdown_race': shutdown_race_reconciled,
        },
        'out105_support': {
            'historical_old87_own_gauge_joint': sup_old87_out['joint_10m_30deg_count'],
            'historical_old87_in23_own_gauge_joint': sup_old87_in['joint_10m_30deg_count'],
            'r1_legacy_trace_joint': 'not_measured',
            'r1_gate_trace_joint': 'not_measured',
        },
        'summary_json': summary_path,
    }, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
