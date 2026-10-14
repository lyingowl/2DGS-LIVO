#!/usr/bin/env python3
"""E-S6-R3 Q1 未关闭项②：live 序贯评测覆盖率缺口的逐帧原因分类（离线，无 GPU）。

机制依据（代码）：
  - 训练窗口 = deque(maxlen=window_size)，新 train 帧入窗、最老帧被逐出（scene/__init__.py）。
  - live 路径 viewpoint_stack 只在为空时整体复制窗口快照，之后每迭代 pop 一个（train_slam.py），
    所以一个快照内的帧都会被选中；序贯评测在帧首次被选中时触发。
  => 一个 train 帧被评测 当且仅当 它在窗口中驻留期间至少发生过一次快照刷新。

逐帧分类（对每个未评测的 train uid）：
  stall_zero_iter      驻留期间训练迭代数 = 0（训练循环停顿，例如 iter1000 评测）
  no_refill_in_window  驻留期间有迭代，但没有落入任何快照刷新时刻
  stall_ingested_evicted_at_resume  停顿中摄入、训练恢复时即被逐出（插值把少量迭代摊到它身上）
  run_ended_in_window  run 结束时仍在窗口中
  unexplained          被某个快照覆盖却仍未被评测（与上述机制矛盾，需单独核查）

迭代 <-> 墙钟 用 fps_log.csv（每 5 s 一行）线性插值；刷新时刻由 prequential_outcomes.csv
的选择序列推断（同一快照内 uid 不重复，出现重复即视为新快照）。两者都是近似，报告中注明。

用法：
  python3 scripts/s6_classify_coverage_gaps.py --run docs/stage6/s6_r3q1_live_run001_raw_results \
      --out docs/stage6/s6_r3q1_coverage_gaps_run001.json
"""
import argparse
import bisect
import collections
import csv
import json
from pathlib import Path


def load(run):
    run = Path(run)
    frames = []
    for line in open(run / 'frame_identity_probe.jsonl'):
        d = json.loads(line)
        if d.get('event') == 'frame' and d.get('uid') is not None:
            frames.append(d)
    frames.sort(key=lambda d: d['ingest_wall'])
    evaluated = {int(r['uid']) for r in csv.DictReader(open(run / 'prequential_uid_map.csv'))}
    outcomes = sorted(csv.DictReader(open(run / 'prequential_outcomes.csv')),
                      key=lambda r: int(r['iteration']))
    fps = list(csv.DictReader(open(run / 'fps_log.csv')))
    window = int(json.load(open(run / 'slam_cfg.json')).get('window_size', 32))
    return frames, evaluated, outcomes, fps, window


def wall_to_iter_fn(fps, t_first_frame):
    # anchor (t_first_frame, 0) then fps_log rows (wall_time, n_iters_total)
    xs = [t_first_frame] + [float(r['wall_time']) for r in fps]
    ys = [0.0] + [float(r['n_iters_total']) for r in fps]

    def f(t):
        if t <= xs[0]:
            return 0.0
        if t >= xs[-1]:
            return ys[-1]
        i = bisect.bisect_right(xs, t)
        x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
        return y0 + (y1 - y0) * (t - x0) / (x1 - x0) if x1 > x0 else y0
    return f


def refill_snapshots(outcomes, window):
    """Return [(start_iteration, set_of_uids_selected_from_that_snapshot), ...].

    A new snapshot starts when a uid repeats, or when the current one already
    holds ``window`` uids (a snapshot is a copy of the window, so it can never
    be larger; without this rule two snapshots straddling a stall merge).
    """
    snaps = []
    for r in outcomes:
        u = int(r['uid'])
        if not snaps or u in snaps[-1][1] or len(snaps[-1][1]) >= window:
            snaps.append((int(r['iteration']), set()))
        snaps[-1][1].add(u)
    return snaps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    frames, evaluated, outcomes, fps, window = load(a.run)
    w2i = wall_to_iter_fn(fps, frames[0]['ingest_wall'])
    snaps = refill_snapshots(outcomes, window)
    refills = [s for s, _ in snaps]
    train = [d for d in frames if d.get('split') == 'train']
    # wall intervals where n_iters_total did not change between consecutive fps_log rows
    plateaus = [(float(a['wall_time']), float(b['wall_time'])) for a, b in zip(fps, fps[1:])
                if a['n_iters_total'] == b['n_iters_total']]
    last_wall = float(fps[-1]['wall_time'])

    rows, counts = [], collections.Counter()
    for k, d in enumerate(train):
        uid = int(d['uid'])
        t_in = float(d['ingest_wall'])
        t_out = float(train[k + window]['ingest_wall']) if k + window < len(train) else last_wall
        it_in, it_out = w2i(t_in), w2i(t_out)
        n_iter = it_out - it_in
        # A refill only covers this frame if the frame had already been ingested,
        # i.e. the snapshot already held uids >= this one.  Checked on snapshot
        # contents, so the coarse wall->iteration interpolation cannot misplace it.
        # The window is contiguous in train-uid order and every frame of a snapshot
        # is selected, so a snapshot covered this frame iff min(us) <= uid <= max(us).
        n_refill = sum(1 for s, us in snaps if us and min(us) <= uid <= max(us))
        in_plateau = any(a0 <= t_in <= a1 for a0, a1 in plateaus)
        if uid in evaluated:
            continue
        if k + window >= len(train):
            reason = 'run_ended_in_window'
        elif n_iter < 1.0:
            reason = 'stall_zero_iter'
        elif in_plateau and n_refill == 0:
            # ingested while iterations were frozen, evicted right as training
            # resumed; the 5 s interpolation smears a few iterations onto it
            reason = 'stall_ingested_evicted_at_resume'
        elif n_refill == 0:
            reason = 'no_refill_in_window'
        else:
            reason = 'unexplained'
        counts[reason] += 1
        rows.append({'uid': uid, 'ingest_wall': t_in, 'evict_wall': t_out,
                     'residency_sec': round(t_out - t_in, 3),
                     'iter_in': round(it_in, 1), 'iter_out': round(it_out, 1),
                     'iters_in_window': round(n_iter, 1), 'refills_in_window': n_refill,
                     'reason': reason})

    sizes = [b - a for a, b in zip(refills, refills[1:])]
    res = {
        'schema': 1, 'run': a.run, 'window_size': window,
        'n_train_frames': len(train), 'n_evaluated_train': sum(1 for d in train if int(d['uid']) in evaluated),
        'n_missing': len(rows), 'reason_counts': dict(counts),
        'n_refills_inferred': len(refills),
        'snapshot_size_median': sorted(sizes)[len(sizes) // 2] if sizes else None,
        'approximations': ['iteration<->wall via linear interpolation of 5 s fps_log rows',
                           'refill instants inferred from first repeated uid in the selection sequence'],
        'missing': rows,
    }
    Path(a.out).write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(json.dumps({k: res[k] for k in ('n_train_frames', 'n_evaluated_train', 'n_missing',
                                          'reason_counts', 'n_refills_inferred', 'snapshot_size_median')},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
