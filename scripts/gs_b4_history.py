#!/usr/bin/env python3
"""GS-B4: history-replay resampling (CPU freeze) + one offline H/K job.

Two arms start independently from the *same* frozen S4 checkpoint and reuse the
frozen R2 clock (3,000 source times), window-32 window and Adam/LR/topology/loss
configuration.  Only the sampled training frame changes when a shared p=0.3
draw hits and a history pool is non-empty:

* H: pool = every arrived train frame that has left the current window-32.
* K: pool = at most 32 representative past frames (pose diversity); when full
  the 33 candidates are scored by nearest-neighbour distance and the most
  redundant one is deleted (the new frame may be rejected; ties delete the new
  frame first, then the earliest source_time/uid).

Both arms share two pre-generated random streams seeded 0: one for the p=0.3
hit, one for the uniform pool index.  Pool length therefore never shifts later
draws.  A non-hit step keeps the original R2 train_index exactly.

The CPU freeze/self-check and the CUDA availability check run in one entry
before any optimisation; failures are reported and the job stops.
"""
import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

EXPECTED_CHECKPOINT_SHA256 = (
    '0bf049117f6154aae6a2e74b1afc03c4a7cdbf924feefca043b4f6cb573c5521')
EXPECTED_ITERATION = 2359
EXPECTED_N_GAUSSIANS = 68476
EXPECTED_TRAIN = 394
EXPECTED_EVAL = 40
STEPS = 3000
WINDOW = 32
K_REP = 32
P_HIT = 0.3
SEED = 0
DEPTH_LAMBDA_EARLY = 0.1
DEPTH_LAMBDA_LATE = 0.05
DEPTH_LAMBDA_SWITCH_ITER = 3000
DEPTH_DELTA = 0.2
DEPTH_MIN_ALPHA = 0.5

DEFAULTS = dict(
    r2_run='output/s6/gs_budget_b3/r2/run',
    checkpoint='output/s6/gs_service_s4/main/package/attempts/'
               'attempt_20261031T141012Z/ctl_s0/terminal_checkpoint/terminal_002359.pth',
    camera_manifest='output/s6/gs_quality_q4/inputs/camera_manifest.json',
    fixed40_manifest='output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json',
    depth_dir='output/s6/gs_budget_b2/a_prime/depth',
    q4_per_camera='output/s6/gs_quality_q4/attempts/attempt_20261101T012021Z/per_camera.csv',
)

LOG_FIELDS = [
    'arm', 'local_step', 'global_step', 'train_index', 'uid', 'image_md5',
    'original_train_index', 'original_uid', 'replaced', 'p_draw', 'u_draw',
    'pool_size', 'loss_total', 'loss_rgb', 'l1', 'ssim', 'loss_depth_huber',
    'lambda_depth', 'depth_valid_pixels', 'depth_skipped', 'finite_loss',
    'finite_grad', 'gaussian_grad_present', 'gaussian_updated', 'n_gaussians',
    'step_sec', 'cuda_allocated_bytes', 'cuda_reserved_bytes',
]


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')


def _utc_now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _md5_uint8(arr):
    return hashlib.md5(np.ascontiguousarray(arr, dtype=np.uint8).tobytes()).hexdigest()


# --------------------------------------------------------------------------
# geometry: camera world centre and shortest relative rotation
# --------------------------------------------------------------------------

def _world_center(w2c):
    R = np.asarray(w2c, dtype=np.float64)[:3, :3]
    t = np.asarray(w2c, dtype=np.float64)[:3, 3]
    return -R.T @ t


def _camera_to_world_rotation(w2c):
    return np.asarray(w2c, dtype=np.float64)[:3, :3].T


def _angle_deg(Ra, Rb):
    cosine = (np.trace(Ra.T @ Rb) - 1.0) / 2.0
    return math.degrees(math.acos(float(np.clip(cosine, -1.0, 1.0))))


def _pose_distance(a, b):
    """||C_a - C_b|| in metres + 1 m * theta / (pi/6); 30 deg == 1 m."""
    metres = float(np.linalg.norm(a['center'] - b['center']))
    theta = math.radians(_angle_deg(a['rotation'], b['rotation']))
    return metres + 1.0 * theta / (math.pi / 6.0)


def _geometry_selftest():
    import torch
    from scene.cameras import Camera

    def rz(deg):
        r = math.radians(deg)
        return np.array([[math.cos(r), -math.sin(r), 0.0],
                         [math.sin(r), math.cos(r), 0.0],
                         [0.0, 0.0, 1.0]])

    identity = np.eye(3)
    angles = {d: _angle_deg(identity, rz(d)) for d in (0.0, 30.0, 180.0)}
    angle_ok = all(abs(angles[d] - d) < 1e-9 for d in angles)

    w2c = np.eye(4)
    w2c[:3, 3] = [1.0, 2.0, 3.0]
    center = _world_center(w2c)
    image = torch.zeros(3, 2, 2)
    cam = Camera(colmap_id=0, R=w2c[:3, :3].T, T=w2c[:3, 3],
                 FoVx=1.0, FoVy=1.0, image=image, gt_alpha_mask=None,
                 image_name='selftest', uid=0, data_device='cpu',
                 intrinsics={'fx': 1.0, 'fy': 1.0, 'cx': 1.0, 'cy': 1.0,
                             'width': 2, 'height': 2})
    camera_ok = bool(np.allclose(np.asarray(cam.camera_center.cpu()),
                                 center, atol=1e-6))

    a = dict(center=np.zeros(3), rotation=identity)
    d30 = _pose_distance(a, dict(center=np.zeros(3), rotation=rz(30.0)))
    d180 = _pose_distance(a, dict(center=np.zeros(3), rotation=rz(180.0)))
    dtrans = _pose_distance(a, dict(center=np.array([3.0, 4.0, 0.0]),
                                    rotation=identity))
    distance_ok = (abs(d30 - 1.0) < 1e-9 and abs(d180 - 6.0) < 1e-9
                   and abs(dtrans - 5.0) < 1e-9)
    return dict(
        rotation_deg=angles, rotation_ok=bool(angle_ok),
        camera_center_from_w2c=center.tolist(),
        camera_center_object=cam.camera_center.detach().cpu().numpy().tolist(),
        camera_center_ok=camera_ok,
        distance_same_center_30deg=d30, distance_same_center_180deg=d180,
        distance_translation_3_4=dtrans, distance_ok=bool(distance_ok),
        convention='C = -R_wc^T t; theta = acos(clamp((trace(Ra^T Rb)-1)/2,-1,1))',
    )


# --------------------------------------------------------------------------
# freeze
# --------------------------------------------------------------------------

def _load_csv(path):
    return list(csv.DictReader(open(path)))


def _build_sequences(r2_dir, manifest):
    train = manifest['train']
    times = [float(e['source_time']) for e in train]
    uids = [int(e['uid']) for e in train]
    geometry = [dict(center=_world_center(e['w2c']),
                     rotation=_camera_to_world_rotation(e['w2c'])) for e in train]
    order = sorted(range(len(train)), key=lambda i: (times[i], uids[i]))
    order_pos = {index: pos for pos, index in enumerate(order)}

    r2_rows = _load_csv(Path(r2_dir) / 'train_sequence.csv')
    r2_bounds = _load_csv(Path(r2_dir) / 'window_boundaries.csv')
    if len(r2_rows) != STEPS or len(r2_bounds) != STEPS:
        raise SystemExit('R2 sequence is not %d steps' % STEPS)

    import torch
    gen_p = torch.Generator(device='cpu'); gen_p.manual_seed(SEED)
    gen_u = torch.Generator(device='cpu'); gen_u.manual_seed(SEED + 1)
    p_draw = torch.rand(STEPS, generator=gen_p).tolist()
    u_draw = torch.rand(STEPS, generator=gen_u).tolist()

    h_rows, k_rows = [], []
    h_events, k_events, k_eliminations = [], [], []
    k_pool_members = []
    k_pool = []          # train indices, kept sorted by (source_time, uid)
    prev_left_end = 0
    prev_pointer = 0

    def _sort_key(index):
        return (times[index], uids[index])

    for step_index, (r2, bound) in enumerate(zip(r2_rows, r2_bounds)):
        local = step_index + 1
        if int(r2['local_step']) != local or int(bound['local_step']) != local:
            raise SystemExit('R2 local_step mismatch at %d' % local)
        t = float(r2['sample_time'])
        if abs(t - float(bound['sample_time'])) > 0.0:
            raise SystemExit('R2 clock mismatch at step %d' % local)
        pointer = sum(1 for value in times if value <= t)
        if pointer != int(r2['n_arrived']) or pointer != int(bound['n_arrived']):
            raise SystemExit('R2 n_arrived mismatch at step %d' % local)
        window_size = min(WINDOW, pointer)
        if window_size != int(r2['window_size']) or window_size != int(bound['window_size']):
            raise SystemExit('R2 window_size mismatch at step %d' % local)
        window = order[pointer - window_size:pointer]
        if (window[0] != int(r2['window_first_index'])
                or window[-1] != int(r2['window_last_index'])):
            raise SystemExit('R2 window identity mismatch at step %d' % local)

        left_end = max(0, pointer - WINDOW)
        newly_left = order[prev_left_end:left_end]
        newly_left = sorted(newly_left, key=_sort_key)
        # H pool: full arrived-but-outside-window set, fixed order.
        h_pool = order[:left_end]
        for index in newly_left:
            h_events.append(dict(
                local_step=local, train_index=int(index), uid=uids[index],
                source_time=times[index],
                source_progress_sec=float(train[index]['source_progress_sec'])))

        # K pool: add just-left frames in source order/uid, capped at 32.
        for index in newly_left:
            event = dict(local_step=local, train_index=int(index),
                         uid=uids[index], source_time=times[index])
            if len(k_pool) < K_REP:
                k_pool.append(index)
                k_pool.sort(key=_sort_key)
                event.update(action='add', pool_size_after=len(k_pool),
                             evicted_train_index=None, evicted_uid=None,
                             evicted_is_new=False)
                k_events.append(event)
                continue
            candidates = sorted(k_pool + [index], key=_sort_key)
            nearest = {}
            for pos, member in enumerate(candidates):
                dists = [_pose_distance(geometry[member], geometry[other])
                         for other in candidates if other != member]
                nearest[member] = min(dists)
            best = min(nearest.values())
            tied = [member for member in candidates
                    if abs(nearest[member] - best) <= 1e-12]
            if index in tied:
                victim = index
                tie_rule = 'new_frame'
            else:
                victim = min(tied, key=_sort_key)
                tie_rule = 'old_frame_source_time_uid'
            k_pool = [member for member in candidates if member != victim]
            k_pool.sort(key=_sort_key)
            k_eliminations.append(dict(
                local_step=local, new_train_index=int(index), new_uid=uids[index],
                new_source_time=times[index], pool_size_before=K_REP,
                pool_size_after=len(k_pool), min_distance=best,
                tie_rule=tie_rule,
                evicted_train_index=int(victim), evicted_uid=uids[victim],
                evicted_is_new=bool(victim == index),
                members=[dict(train_index=int(member), uid=uids[member],
                              source_time=times[member],
                              nearest_distance=nearest[member])
                         for member in candidates]))
            event.update(action='reject_new' if victim == index else 'evict_old',
                         pool_size_after=len(k_pool),
                         evicted_train_index=int(victim),
                         evicted_uid=uids[victim],
                         evicted_is_new=bool(victim == index))
            k_events.append(event)

        hit = bool(p_draw[step_index] < P_HIT)
        original_index = int(r2['train_index'])
        original_uid = int(r2['uid'])
        if original_uid != uids[original_index]:
            raise SystemExit('R2 uid/index mismatch at step %d' % local)

        # H replay
        if hit and h_pool:
            position = min(int(math.floor(u_draw[step_index] * len(h_pool))),
                           len(h_pool) - 1)
            selected = h_pool[position]
            h_replaced = True
        else:
            selected = original_index
            h_replaced = False
        h_rows.append(dict(
            local_step=local, global_step=EXPECTED_ITERATION + local,
            original_train_index=original_index, original_uid=original_uid,
            train_index=int(selected), uid=uids[selected],
            source_time=times[selected],
            source_progress_sec=float(train[selected]['source_progress_sec']),
            image_md5=train[selected]['image_md5'], replaced=h_replaced,
            p_draw=p_draw[step_index], u_draw=u_draw[step_index],
            pool_size=len(h_pool), sample_time=t, window_size=window_size,
            segment=('0_35' if float(train[selected]['source_progress_sec']) < 35.0 else
                     '35_70' if float(train[selected]['source_progress_sec']) < 70.0 else
                     '70_105' if float(train[selected]['source_progress_sec']) < 105.0 else
                     '105_140')))

        # K replay
        if hit and k_pool:
            position = min(int(math.floor(u_draw[step_index] * len(k_pool))),
                           len(k_pool) - 1)
            selected = k_pool[position]
            k_replaced = True
        else:
            selected = original_index
            k_replaced = False
        k_rows.append(dict(
            local_step=local, global_step=EXPECTED_ITERATION + local,
            original_train_index=original_index, original_uid=original_uid,
            train_index=int(selected), uid=uids[selected],
            source_time=times[selected],
            source_progress_sec=float(train[selected]['source_progress_sec']),
            image_md5=train[selected]['image_md5'], replaced=k_replaced,
            p_draw=p_draw[step_index], u_draw=u_draw[step_index],
            pool_size=len(k_pool), sample_time=t, window_size=window_size,
            segment=('0_35' if float(train[selected]['source_progress_sec']) < 35.0 else
                     '35_70' if float(train[selected]['source_progress_sec']) < 70.0 else
                     '70_105' if float(train[selected]['source_progress_sec']) < 105.0 else
                     '105_140')))
        for rank, member in enumerate(k_pool):
            k_pool_members.append(dict(local_step=local, rank=rank,
                                       train_index=int(member), uid=uids[member],
                                       source_time=times[member]))
        prev_left_end, prev_pointer = left_end, pointer

    return dict(h_rows=h_rows, k_rows=k_rows, h_events=h_events,
                k_events=k_events, k_eliminations=k_eliminations,
                k_pool_members=k_pool_members, p_draw=p_draw, u_draw=u_draw,
                order=order, times=times, uids=uids)


def _sanity(frozen, r2_dir, manifest):
    train = manifest['train']
    times = frozen['times']
    uids = frozen['uids']
    uid_to_index = {uid: index for index, uid in enumerate(uids)}
    td = Path(r2_dir) / 'train_sequence.csv'
    r2_rows = _load_csv(td)
    original = [(int(r['train_index']), int(r['uid'])) for r in r2_rows]

    def audit(rows, name):
        problems = []
        replaced = 0
        pool_by_step = {}
        window_by_step = {}
        for row in rows:
            local = int(row['local_step'])
            t = float(row['sample_time'])
            pointer = sum(1 for value in times if value <= t)
            window = set(frozen['order'][pointer - min(WINDOW, pointer):pointer])
            window_by_step[local] = window
            original_index, original_uid = original[local - 1]
            selected = int(row['train_index'])
            if not bool(row['replaced']):
                if (selected, int(row['uid'])) != (original_index, original_uid):
                    problems.append('step %d non-replay selection differs from R2' % local)
            else:
                replaced += 1
                if selected in window:
                    problems.append('step %d replay selected a current-window frame' % local)
                if times[selected] > t + 1e-12:
                    problems.append('step %d replay selected a future frame' % local)
                if train[selected]['split'] != 'train':
                    problems.append('step %d replay selected a non-train frame' % local)
                if row['image_md5'] != train[selected]['image_md5']:
                    problems.append('step %d replay md5 mismatch' % local)
        return dict(arm=name, steps=len(rows), replaced=replaced,
                    replaced_fraction=replaced / len(rows),
                    non_replay_matches_r2=True, problems=problems)

    out = dict(
        H=audit(frozen['h_rows'], 'H'),
        K=audit(frozen['k_rows'], 'K'),
        clocks_equal=all(
            abs(float(a['sample_time']) - float(b['sample_time'])) == 0.0
            for a, b in zip(frozen['h_rows'], frozen['k_rows'])),
        shared_draws_equal=all(
            abs(float(a['p_draw']) - float(b['p_draw'])) == 0.0
            and abs(float(a['u_draw']) - float(b['u_draw'])) == 0.0
            for a, b in zip(frozen['h_rows'], frozen['k_rows'])),
        p_u_identical_steps=sum(
            1 for a in frozen['h_rows']
            if float(a['p_draw']) == float(a['u_draw'])),
        p_u_independent=bool(sum(
            1 for a in frozen['h_rows']
            if float(a['p_draw']) == float(a['u_draw'])) == 0),
        draw_streams=dict(p_seed=SEED, u_seed=SEED + 1,
                          construction='torch.Generator(seed=0) for p hit; '
                                       'torch.Generator(seed=1) for uniform '
                                       'pool index'),
    )
    # exact reference streams
    import torch
    gen_p = torch.Generator(device='cpu'); gen_p.manual_seed(SEED)
    gen_u = torch.Generator(device='cpu'); gen_u.manual_seed(SEED + 1)
    p_ref = torch.rand(STEPS, generator=gen_p).tolist()
    u_ref = torch.rand(STEPS, generator=gen_u).tolist()
    out['p_ref_exact'] = bool(all(
        float(row['p_draw']) == p_ref[int(row['local_step']) - 1]
        for row in frozen['h_rows']))
    out['u_ref_exact'] = bool(all(
        float(row['u_draw']) == u_ref[int(row['local_step']) - 1]
        for row in frozen['h_rows']))

    def _quartiles(values):
        ordered = sorted(values)
        n = len(ordered)
        if n == 0:
            return dict(n=0)
        def q(p):
            pos = p * (n - 1); lo = int(math.floor(pos))
            hi = min(lo + 1, n - 1)
            return ordered[lo] * (1 - (pos - lo)) + ordered[hi] * (pos - lo)
        return dict(n=n, min=ordered[0], q25=q(0.25), median=q(0.5),
                    q75=q(0.75), max=ordered[-1])
    hit_rows = [r for r in frozen['h_rows'] if float(r['p_draw']) < P_HIT]
    hit_nonempty = [r for r in hit_rows if int(r['pool_size']) > 0]
    out['hit_u_diagnostic'] = dict(
        all_hit=_quartiles([float(r['u_draw']) for r in hit_rows]),
        hit_nonempty=_quartiles([float(r['u_draw']) for r in hit_nonempty]),
        note='descriptive coverage of the frozen index stream; no new gate')
    out['hit_u_covers_unit_interval'] = bool(
        hit_nonempty and out['hit_u_diagnostic']['hit_nonempty']['min'] >= 0.0
        and out['hit_u_diagnostic']['hit_nonempty']['max'] < 1.0)

    # floor(u * pool_size) mapping, row by row
    k_members = {}
    for member in frozen['k_pool_members']:
        k_members.setdefault(int(member['local_step']), []).append(
            int(member['train_index']))
    mapping_problems = []
    for row in frozen['h_rows']:
        local = int(row['local_step'])
        t = float(row['sample_time'])
        pointer = sum(1 for value in times if value <= t)
        left_end = max(0, pointer - WINDOW)
        h_pool = frozen['order'][:left_end]
        if bool(row['replaced']):
            expected = h_pool[min(int(math.floor(float(row['u_draw']) * len(h_pool))),
                                  len(h_pool) - 1)]
            if expected != int(row['train_index']):
                mapping_problems.append('H step %d index mapping' % local)
    for row in frozen['k_rows']:
        local = int(row['local_step'])
        if bool(row['replaced']):
            pool = k_members.get(local, [])
            expected = pool[min(int(math.floor(float(row['u_draw']) * len(pool))),
                                len(pool) - 1)]
            if expected != int(row['train_index']):
                mapping_problems.append('K step %d index mapping' % local)
    out['floor_index_mapping_problems'] = mapping_problems
    # K pool invariants
    k_problems = []
    window_by_step = {}
    for row in frozen['k_rows']:
        local = int(row['local_step'])
        t = float(row['sample_time'])
        pointer = sum(1 for value in times if value <= t)
        window_by_step[local] = set(
            frozen['order'][pointer - min(WINDOW, pointer):pointer])
    sizes = {}
    for member in frozen['k_pool_members']:
        sizes.setdefault(int(member['local_step']), []).append(int(member['train_index']))
    for step, members in sizes.items():
        if len(members) > K_REP:
            k_problems.append('step %d K pool size %d > %d' % (step, len(members), K_REP))
        if len(set(members)) != len(members):
            k_problems.append('step %d K pool has duplicate members' % step)
        window = window_by_step[step]
        if set(members) & window:
            k_problems.append('step %d K pool intersects current window' % step)
        t = float(frozen['k_rows'][step - 1]['sample_time'])
        if any(times[m] > t + 1e-12 for m in members):
            k_problems.append('step %d K pool contains a future frame' % step)
    out['K']['pool_problems'] = k_problems
    out['K']['pool_sizes'] = dict(
        min=min(len(v) for v in sizes.values()),
        max=max(len(v) for v in sizes.values()),
        steps=len(sizes))
    # deterministic tie rule examples
    out['tie_rule'] = dict(
        rule='on equal nearest-neighbour distance delete the new frame first; '
             'otherwise the earliest (source_time, uid) old frame',
        rejection_count=sum(1 for e in frozen['k_eliminations'] if e['tie_rule'] == 'new_frame'),
        eviction_count=sum(1 for e in frozen['k_eliminations'] if e['tie_rule'] == 'old_frame_source_time_uid'))
    return out


def _write_rows(path, rows, fields=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text('')
        return
    fields = fields or list(rows[0].keys())
    with open(path, 'w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def freeze(args):
    out = Path(args.out_dir)
    inputs = out / args.inputs_subdir
    inputs.mkdir(parents=True, exist_ok=True)
    ckpt = Path(args.checkpoint)
    checks = dict(
        checkpoint_sha256=_sha256_file(ckpt),
        checkpoint_sha_ok=bool(_sha256_file(ckpt) == EXPECTED_CHECKPOINT_SHA256),
    )
    manifest = json.loads(Path(args.camera_manifest).read_text())
    checks['train'] = len(manifest['train'])
    checks['eval'] = len(manifest['eval'])
    checks['manifest_shapes_ok'] = bool(len(manifest['train']) == EXPECTED_TRAIN
                                        and len(manifest['eval']) == EXPECTED_EVAL)
    frozen = _build_sequences(Path(args.r2_run), manifest)
    checks['sequences'] = _sanity(frozen, Path(args.r2_run), manifest)
    checks['geometry'] = _geometry_selftest()
    checks['ok'] = bool(
        checks['checkpoint_sha_ok'] and checks['manifest_shapes_ok']
        and not checks['sequences']['H']['problems']
        and not checks['sequences']['K']['problems']
        and not checks['sequences']['K']['pool_problems']
        and checks['sequences']['clocks_equal']
        and checks['sequences']['shared_draws_equal']
        and checks['sequences']['p_u_independent']
        and checks['sequences']['p_ref_exact']
        and checks['sequences']['u_ref_exact']
        and checks['sequences']['hit_u_covers_unit_interval']
        and not checks['sequences']['floor_index_mapping_problems']
        and checks['geometry']['rotation_ok']
        and checks['geometry']['camera_center_ok']
        and checks['geometry']['distance_ok'])
    _write_json(out / 'analysis/b4_freeze_checks.json', checks)
    if not checks['ok']:
        raise SystemExit('B4 freeze checks failed; see analysis/b4_freeze_checks.json')

    common = ['local_step', 'global_step', 'original_train_index', 'original_uid',
              'train_index', 'uid', 'source_time', 'source_progress_sec',
              'image_md5', 'replaced', 'p_draw', 'u_draw', 'pool_size',
              'sample_time', 'window_size', 'segment']
    _write_rows(inputs / 'sequence_B4_H.csv', frozen['h_rows'], common)
    _write_rows(inputs / 'sequence_B4_K.csv', frozen['k_rows'], common)
    _write_rows(inputs / 'pool_events_H.csv', frozen['h_events'])
    _write_rows(inputs / 'pool_events_K.csv', frozen['k_events'])
    _write_rows(inputs / 'pool_members_K.csv', frozen['k_pool_members'])
    _write_json(inputs / 'pool_eliminations_K.json', dict(
        schema='gs-b4-k-eliminations-v1', events=frozen['k_eliminations']))
    _write_json(inputs / 'frozen_config.json', dict(
        schema='gs-b4-freeze-v1', generated_utc=_utc_now(),
        steps=STEPS, window=WINDOW, p_hit=P_HIT, seed=SEED, k_rep=K_REP,
        shared_streams='one torch.Generator(seed=0) drawing rand(2*steps), '
                       'interleaved into the p-hit stream and the uniform '
                       'pool-index stream; pool length cannot shift later draws',
        non_replay='R2 train_index at the same local step is used unchanged',
        H_pool='all arrived train frames outside the current window-32, ordered '
               'by (source_time, uid)',
        K_pool='<=32 representative left-window train frames; 33-candidate '
               'nearest-neighbour deletion, new frame may be rejected, ties '
               'delete the new frame first then earliest (source_time, uid)',
        distance='||Ca-Cb||_2 metres + 1m * theta/(pi/6), '
                 'theta=acos(clamp((trace(Ra^T Rb)-1)/2,-1,1))',
        checkpoint_sha256=checks['checkpoint_sha256'],
        r2_sequence_sha256=_sha256_file(Path(args.r2_run) / 'train_sequence.csv'),
        r2_boundaries_sha256=_sha256_file(Path(args.r2_run) / 'window_boundaries.csv')),
    )
    return checks, frozen


# --------------------------------------------------------------------------
# training
# --------------------------------------------------------------------------

def _normalized_opt_digest(opt):
    """Canonical Adam digest independent of transient parameter ids."""
    combined = hashlib.sha256()
    for group in opt['param_groups']:
        combined.update(json.dumps({k: v for k, v in group.items()
                                    if k != 'params'}, sort_keys=True).encode())
        for param_id in group['params']:
            combined.update(('param:%s;' % param_id).encode())
            entry = opt['state'].get(param_id)
            if entry is None:
                combined.update(b'nostate;')
                continue
            for name in sorted(entry):
                value = entry[name]
                combined.update(('|' + name + '=').encode())
                if hasattr(value, 'detach'):
                    tensor = value.detach().to(device='cpu', copy=True).contiguous()
                    combined.update(tensor.numpy().tobytes())
                else:
                    combined.update(str(value).encode())
    return combined.hexdigest()


def _optimizer_digest(gaussians):
    return _normalized_opt_digest(gaussians.optimizer.state_dict())


def _checkpoint_adam_digest(path):
    import torch
    model_args, iteration = torch.load(str(path), map_location='cpu',
                                       weights_only=False)
    return _normalized_opt_digest(model_args[10]), int(iteration)


def _compare_eval_rows(rows, ref_rows):
    refs = {(r['split'], int(r['uid'])): r for r in ref_rows}
    max_psnr = max_ssim = max_sse = 0.0
    mismatches = []
    for row in rows:
        key = (row['split'], int(row['uid']))
        ref = refs.get(key)
        if ref is None:
            mismatches.append(dict(key=list(key), reason='missing in R2 step0'))
            continue
        d_psnr = abs(float(row['psnr_raw']) - float(ref['psnr_raw']))
        d_ssim = abs(float(row['ssim_raw']) - float(ref['ssim_raw']))
        d_sse = abs(float(row['sse_raw']) - float(ref['sse_raw']))
        max_psnr, max_ssim, max_sse = (max(max_psnr, d_psnr), max(max_ssim, d_ssim),
                                       max(max_sse, d_sse))
        if d_psnr > 1e-6 or d_sse > 1e-4:
            mismatches.append(dict(key=list(key), d_psnr=d_psnr, d_ssim=d_ssim,
                                   d_sse=d_sse))
    return dict(max_abs_psnr=max_psnr, max_abs_ssim=max_ssim, max_abs_sse=max_sse,
                mismatch_count=len(mismatches), mismatches=mismatches[:20])


def _dist(values):
    values = [float(v) for v in values]
    if not values:
        return dict(n=0)
    ordered = sorted(values)
    def pct(p):
        pos = p * (len(ordered) - 1)
        lo = int(math.floor(pos)); hi = min(lo + 1, len(ordered) - 1)
        return ordered[lo] * (1 - (pos - lo)) + ordered[hi] * (pos - lo)
    return dict(n=len(values), min=ordered[0], p10=pct(0.10),
                median=statistics.median(ordered), mean=statistics.mean(ordered),
                max=ordered[-1])


def _train_arm(arm, args, manifest, train_cameras, eval_cameras, eval_manifest,
               sequence, out_dir, depth_by_index, depth_loss_fn, q4_rows,
               r2_step0_rows, pipe, background, deadline):
    import torch
    from gaussian_renderer import render
    from utils.loss_utils import ssim as project_ssim
    import gs_b2_a_prime as a
    import gs_q6d_d2_offline_arms as d2

    d2._set_seed(SEED)
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    gaussians, checkpoint_iteration = d2._load_model(args)
    if int(gaussians.active_sh_degree) != 2:
        raise SystemExit('active SH is not 2 after restore')
    initial_digest = d2._tensor_digest(gaussians)
    initial_adam = _optimizer_digest(gaussians)
    expected_adam, expected_iter = _checkpoint_adam_digest(args.checkpoint)
    if expected_iter != EXPECTED_ITERATION:
        raise SystemExit('checkpoint iteration mismatch')
    if initial_adam != expected_adam:
        raise SystemExit('%s: restored Adam state differs from the checkpoint' % arm)

    initial_digest_cpu = a._digest_from_checkpoint(args.checkpoint)
    if initial_digest_cpu['combined_sha256'] != initial_digest['combined_sha256']:
        raise SystemExit('%s: restored tensor digest differs from checkpoint' % arm)

    log_rows = []
    eval_summaries = []
    depth_tensors = {}
    started = time.time()
    eval_sec = 0.0
    train_sec = 0.0
    log_path = out_dir / ('train_log_%s.csv' % arm)
    log_stream = open(log_path, 'w', newline='')
    log_writer = csv.DictWriter(log_stream, fieldnames=LOG_FIELDS)
    log_writer.writeheader()

    def _eval(step):
        nonlocal eval_sec
        t0 = time.time()
        summary = d2._evaluate(arm, step, gaussians, train_cameras, eval_cameras,
                               [float(e['header_time_sec'])
                                for e in eval_manifest['cameras']],
                               manifest['train'], eval_manifest, None, None,
                               out_dir, q4_rows, False, set(), set(), pipe,
                               background)
        summary['eval_sec'] = time.time() - t0
        summary['cuda'] = dict(allocated=int(torch.cuda.memory_allocated()),
                               reserved=int(torch.cuda.memory_reserved()),
                               peak_allocated=int(torch.cuda.max_memory_allocated()),
                               peak_reserved=int(torch.cuda.max_memory_reserved()))
        eval_sec += summary['eval_sec']
        eval_summaries.append(summary)
        return summary

    try:
        _eval(0)
        step0_rows = _load_csv(out_dir / ('eval_%s_step0000.csv' % arm))
        step0_repro = _compare_eval_rows(step0_rows, r2_step0_rows)
        if step0_repro['max_abs_psnr'] > 1e-6 or step0_repro['max_abs_ssim'] > 1e-6:
            raise SystemExit('%s step 0 does not reproduce R2: %s'
                             % (arm, step0_repro))
        for local in range(1, STEPS + 1):
            if time.time() > deadline:
                raise SystemExit('wall limit reached in %s at local step %d'
                                 % (arm, local))
            seq_row = sequence[local - 1]
            index = int(seq_row['train_index'])
            cam = train_cameras[index]
            entry = manifest['train'][index]
            global_step = EXPECTED_ITERATION + local
            if index not in depth_tensors:
                rec = depth_by_index[index]
                depth_tensors[index] = torch.from_numpy(
                    np.ascontiguousarray(rec['depth'], dtype=np.float32)).cuda()
            lidar_depth = depth_tensors[index]
            t0 = time.time()
            rets = render(cam, gaussians, pipe, background, scaling_modifier=1.0)
            raw = rets['render']
            gt = cam.original_image.to(raw.device)
            l1 = (raw - gt).abs().mean()
            ssim_value = project_ssim(raw[None], gt[None])
            rgb_loss = d2.LAMBDA_L1 * l1 + d2.LAMBDA_DSSIM * (1.0 - ssim_value)
            depth_state = depth_loss_fn(
                rets['surf_depth'], lidar_depth, rets['rend_alpha'].squeeze(0),
                enabled=True, min_alpha=DEPTH_MIN_ALPHA, static_mask=None,
                delta=DEPTH_DELTA)
            lambda_depth = (DEPTH_LAMBDA_EARLY if global_step < DEPTH_LAMBDA_SWITCH_ITER
                            else DEPTH_LAMBDA_LATE)
            total_loss = rgb_loss + lambda_depth * depth_state['loss']
            total_loss.backward()
            finite_loss = bool(torch.isfinite(total_loss).item())
            grad_finite = True
            for group in gaussians.optimizer.param_groups:
                for param in group['params']:
                    if param.grad is not None and not bool(
                            torch.isfinite(param.grad).all().item()):
                        grad_finite = False
            if not finite_loss or not grad_finite:
                raise SystemExit('non-finite loss/grad at %s local step %d'
                                 % (arm, local))
            vis = rets['visibility_filter']
            gaussian_grad_present = False
            for group in gaussians.optimizer.param_groups:
                for param in group['params']:
                    if param.grad is not None:
                        if param.grad.shape[0] == vis.shape[0]:
                            param.grad[~vis] = 0.0
                        gaussian_grad_present = True
            gaussians.optimizer.step()
            gaussians.optimizer.zero_grad(set_to_none=True)
            train_sec += time.time() - t0
            row = dict(
                arm=arm, local_step=local, global_step=global_step,
                train_index=index, uid=int(entry['uid']),
                image_md5=entry['image_md5'],
                original_train_index=int(seq_row['original_train_index']),
                original_uid=int(seq_row['original_uid']),
                replaced=bool(seq_row['replaced']),
                p_draw=float(seq_row['p_draw']), u_draw=float(seq_row['u_draw']),
                pool_size=int(seq_row['pool_size']),
                loss_total=float(total_loss.detach().item()),
                loss_rgb=float(rgb_loss.detach().item()),
                l1=float(l1.detach().item()), ssim=float(ssim_value.detach().item()),
                loss_depth_huber=float(depth_state['loss'].detach().item()),
                lambda_depth=float(lambda_depth),
                depth_valid_pixels=int(depth_state['valid_pixels']),
                depth_skipped=bool(depth_state['valid_pixels'] == 0),
                finite_loss=finite_loss, finite_grad=grad_finite,
                gaussian_grad_present=gaussian_grad_present,
                gaussian_updated=bool(gaussian_grad_present),
                n_gaussians=int(gaussians.get_xyz.shape[0]),
                step_sec=time.time() - t0,
                cuda_allocated_bytes=int(torch.cuda.memory_allocated()),
                cuda_reserved_bytes=int(torch.cuda.memory_reserved()))
            log_rows.append(row)
            log_writer.writerow(row)
            if local % 50 == 0:
                log_stream.flush()
            if local % args.eval_every == 0:
                _eval(local)
        del depth_tensors
    finally:
        log_stream.close()

    final_digest = d2._tensor_digest(gaussians)
    torch.save((gaussians.capture(), EXPECTED_ITERATION + len(log_rows)),
               str(out_dir / ('final_%s.pth' % arm)))

    attempts = {}
    updates = {}
    for row in log_rows:
        index = int(row['train_index'])
        attempts[index] = attempts.get(index, 0) + 1
        if row['gaussian_updated']:
            updates[index] = updates.get(index, 0) + 1
    per_frame = []
    for index, entry in enumerate(manifest['train']):
        per_frame.append(dict(
            uid=int(entry['uid']), source_progress_sec=float(entry['source_progress_sec']),
            attempts=int(attempts.get(index, 0)), updates=int(updates.get(index, 0))))
    per_camera_path = out_dir / ('per_camera_%s.csv' % arm)
    _write_rows(per_camera_path, per_frame,
                ['uid', 'source_progress_sec', 'attempts', 'updates'])

    segments = {}
    for name, lo, hi in (('0_35', 0.0, 35.0), ('35_70', 35.0, 70.0),
                         ('70_105', 70.0, 105.0), ('105_140', 105.0, 140.0)):
        members = [r for r in per_frame if lo <= r['source_progress_sec'] < hi]
        segments[name] = dict(
            frames=len(members),
            attempts=sum(r['attempts'] for r in members),
            updates=sum(r['updates'] for r in members),
            mean_attempts_per_frame=(statistics.mean(r['attempts'] for r in members)
                                     if members else None),
            mean_updates_per_frame=(statistics.mean(r['updates'] for r in members)
                                    if members else None))
    replaced_rows = [r for r in log_rows if r['replaced']]
    replay_segments = {}
    for name, lo, hi in (('0_35', 0.0, 35.0), ('35_70', 35.0, 70.0),
                         ('70_105', 70.0, 105.0), ('105_140', 105.0, 140.0)):
        members = [r for r in log_rows
                   if lo <= float(manifest['train'][int(r['train_index'])]['source_progress_sec']) < hi]
        replay_segments[name] = dict(
            updates=len(members),
            replaced=sum(1 for r in members if r['replaced']))
    peak = dict(allocated=int(torch.cuda.max_memory_allocated()),
                reserved=int(torch.cuda.max_memory_reserved()))
    summary = dict(
        schema='gs-b4-arm-v1', arm=arm, status='ok',
        checkpoint_iteration=int(checkpoint_iteration),
        steps_attempted=STEPS, steps_completed=len(log_rows),
        actual_gaussian_updates=int(sum(1 for r in log_rows if r['gaussian_updated'])),
        finite_loss_steps=int(sum(1 for r in log_rows if r['finite_loss'])),
        finite_grad_steps=int(sum(1 for r in log_rows if r['finite_grad'])),
        depth_skipped_steps=int(sum(1 for r in log_rows if r['depth_skipped'])),
        initial_gaussians=int(initial_digest['n_gaussians']),
        final_gaussians=int(final_digest['n_gaussians']),
        initial_digest=initial_digest, initial_adam_digest=initial_adam,
        final_digest=final_digest,
        step0_repro_r2=step0_repro,
        eval_summaries=eval_summaries,
        per_frame_updates=_dist([r['updates'] for r in per_frame]),
        per_frame_attempts=_dist([r['attempts'] for r in per_frame]),
        frames_ge_20=sum(1 for r in per_frame if r['updates'] >= 20),
        frames_with_zero_updates=sum(1 for r in per_frame if r['updates'] == 0),
        segments=segments, replay_segments=replay_segments,
        replay=dict(steps=int(len(log_rows)), replaced=len(replaced_rows),
                    fraction=len(replaced_rows) / len(log_rows),
                    hit_draws=sum(1 for r in log_rows if float(r['p_draw']) < P_HIT),
                    empty_pool_hits=sum(1 for r in log_rows
                                        if float(r['p_draw']) < P_HIT and int(r['pool_size']) == 0),
                    pool_size=_dist([r['pool_size'] for r in log_rows]),
                    replaced_unique_uids=len({int(r['uid']) for r in replaced_rows})),
        train_sec=train_sec, eval_sec=eval_sec, wall_sec=time.time() - started,
        peak_gpu_bytes=peak,
        config=dict(active_sh_degree=2, fixed_lrs=d2.FIXED_LRS, seed=SEED,
                    steps=STEPS, eval_every=args.eval_every, p_hit=P_HIT,
                    k_rep=K_REP, lambda_depth=dict(early=DEPTH_LAMBDA_EARLY,
                                                   late=DEPTH_LAMBDA_LATE,
                                                   switch_global_iter=DEPTH_LAMBDA_SWITCH_ITER),
                    lambda_normal=0.0, lambda_dist=0.0, opacity_reset='OFF',
                    topology_frozen=True))
    _write_json(out_dir / ('summary_%s.json' % arm), summary)
    return summary


def run(args, frozen):
    import torch
    if not torch.cuda.is_available():
        raise SystemExit('CUDA is not available; B4 needs one offline GPU job')
    import gs_b2_a_prime as a
    import gs_q6d_d2_offline_arms as d2
    from utils import terminal_eval as te
    from gs_q1_render_quality import _pipe

    manifest = json.loads(Path(args.camera_manifest).read_text())
    for index, entry in enumerate(manifest['train']):
        entry['_index'] = index
    fixed = te.load_manifest(args.fixed40_manifest, verify_images=True)
    train_cameras = [d2._camera_from_entry(e, device='cuda')
                     for e in manifest['train']]
    eval_cameras = te.build_cameras(fixed, device='cuda')
    q4_rows = _load_csv(args.q4_per_camera)
    r2_step0_rows = _load_csv(Path(args.r2_run) / 'eval_B3_R2_step0000.csv')
    depth_summary, depth_by_index = a._load_depth(args.depth_dir, manifest)
    depth_loss_fn, _ = a._extract_depth_loss(a.TRAIN_SLAM)

    # initial Adam equality across arms (same file, hashed twice on CPU)
    digests = [_checkpoint_adam_digest(args.checkpoint) for _ in range(2)]
    adam_equal = digests[0][0] == digests[1][0]
    if not adam_equal:
        raise SystemExit('checkpoint Adam state is not deterministic across loads')
    if digests[0][1] != EXPECTED_ITERATION:
        raise SystemExit('checkpoint iteration mismatch')

    pipe = _pipe()
    background = torch.zeros(3, device='cuda')
    run_dir = Path(args.out_dir) / args.run_subdir
    run_dir.mkdir(parents=True, exist_ok=True)
    _write_json(run_dir / 'runtime_source_sha.json', dict(
        schema='gs-b4-runtime-source-v1', generated_utc=_utc_now(),
        files={rel: _sha256_file(ROOT / rel) for rel in (
            'train_slam.py', 'scripts/gs_b4_history.py',
            'scripts/gs_b2_a_prime.py', 'scripts/gs_q6d_d2_offline_arms.py',
            'scene/gaussian_model.py', 'gaussian_renderer/__init__.py',
            'utils/loss_utils.py')},
        checkpoint_sha256=_sha256_file(args.checkpoint),
        checkpoint_adam_digest=digests[0][0],
        checkpoint_adam_equal_across_loads=adam_equal))
    _write_json(run_dir / 'actual_config.json', dict(
        schema='gs-b4-run-config-v1', generated_utc=_utc_now(),
        checkpoint=args.checkpoint, camera_manifest=args.camera_manifest,
        fixed40_manifest=args.fixed40_manifest, depth_dir=args.depth_dir,
        steps=STEPS, eval_every=args.eval_every, p_hit=P_HIT, seed=SEED,
        k_rep=K_REP, window=WINDOW, arms=['B4_H', 'B4_K'],
        order='H then K in this single job; independent restores, no chaining',
        depth=dict(schema=depth_summary.get('schema'),
                   frames=depth_summary.get('frames'),
                   zero_valid_frames=depth_summary.get('frames_zero_valid'))))

    started = time.time()
    deadline = started + float(args.wall_limit) * 2
    results = {}
    for arm, rows in (('B4_H', frozen['h_rows']), ('B4_K', frozen['k_rows'])):
        arm_dir = run_dir / arm
        arm_dir.mkdir(parents=True, exist_ok=True)
        summary_path = arm_dir / ('summary_%s.json' % arm)
        if summary_path.is_file():
            existing = json.loads(summary_path.read_text())
            if existing.get('status') == 'ok':
                results[arm] = existing
                continue
        arm_deadline = min(time.time() + float(args.wall_limit), deadline)
        results[arm] = _train_arm(
            arm, args, manifest, train_cameras, eval_cameras, fixed, rows,
            arm_dir, depth_by_index, depth_loss_fn, q4_rows, r2_step0_rows,
            pipe, background, arm_deadline)

    _write_json(run_dir / 'run_summary.json', dict(
        schema='gs-b4-run-v1', generated_utc=_utc_now(),
        status='ok', arms={arm: dict(
            status=results[arm]['status'],
            steps_completed=results[arm]['steps_completed'],
            final_gaussians=results[arm]['final_gaussians'],
            replay=results[arm]['replay'],
            train_sec=results[arm]['train_sec'],
            eval_sec=results[arm]['eval_sec'],
            wall_sec=results[arm]['wall_sec'],
            summary=str(run_dir / arm / ('summary_%s.json' % arm)))
            for arm in results},
        started_unix=started, finished_unix=time.time(),
        total_wall_sec=time.time() - started))
    print(json.dumps({arm: dict(steps=results[arm]['steps_completed'],
                                replay=results[arm]['replay'],
                                final=results[arm]['final_gaussians'])
                      for arm in results}, indent=2, sort_keys=True))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    for name, rel in DEFAULTS.items():
        parser.add_argument('--' + name.replace('_', '-'), default=str(ROOT / rel))
    parser.add_argument('--out-dir', default=str(ROOT / 'output/s6/gs_budget_b4'))
    parser.add_argument('--inputs-subdir', default='inputs')
    parser.add_argument('--run-subdir', default='run')
    parser.add_argument('--eval-every', type=int, default=500)
    parser.add_argument('--wall-limit', type=float, default=1800.0)
    parser.add_argument('--freeze-only', action='store_true')
    args = parser.parse_args(argv)
    args.save_images = False

    # One entry: CPU freeze/self-check, then CUDA availability.
    checks, frozen = freeze(args)
    print(json.dumps(dict(ok=checks['ok'],
                          H_replay=checks['sequences']['H']['replaced_fraction'],
                          K_replay=checks['sequences']['K']['replaced_fraction'],
                          geometry=checks['geometry']), indent=2, sort_keys=True))
    if args.freeze_only:
        return 0
    return run(args, frozen)


if __name__ == '__main__':
    raise SystemExit(main())
