"""Score old vs new background depth sampling across diagnostic and independent windows."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np


def summarize(rows, prefix):
    counts = {}
    for arm in ('two', f'{prefix}_axial', f'{prefix}_joint'):
        short = arm.replace(f'{prefix}_', '')
        counts[short] = {}
        for label in ('static', 'moving', 'unknown'):
            group = [p for p in rows if p['label'] == label]
            cut = [p for p in group if p[arm]]
            counts[short][label] = {
                'cut': len(cut),
                'n': len(group),
                'cut_regions': len({(p['stamp'], p['region']) for p in cut}),
                'regions': len({(p['stamp'], p['region']) for p in group}),
                'cut_frames': len({p['stamp'] for p in cut}),
                'frames': len({p['stamp'] for p in group}),
            }
    return counts


def frame_bg_summary(logs):
    summary = {}
    for arm in ('old', 'new'):
        pose_frames = [v for v in logs.values() if v['pose']]
        ge15 = [v[arm] for v in pose_frames if v[arm]['bg_pairs'] >= 15]
        all_arm = [v[arm] for v in pose_frames]
        summary[arm] = dict(
            pose_frames=len(pose_frames),
            ge15_frames=len(ge15),
            bg_pairs_med=float(np.median([a['bg_pairs'] for a in all_arm])) if all_arm else 0.0,
            bg_pairs_min=int(min([a['bg_pairs'] for a in all_arm])) if all_arm else 0,
            bg_pairs_max=int(max([a['bg_pairs'] for a in all_arm])) if all_arm else 0,
            cells_8x6_med=float(np.median([a['spatial']['cells_8x6'] for a in all_arm])) if all_arm else 0.0,
            cells_16x12_med=float(np.median([a['spatial']['cells_16x12'] for a in all_arm])) if all_arm else 0.0,
            u_span_med=float(np.median([a['spatial']['u_span'] for a in all_arm])) if all_arm else 0.0,
            v_span_med=float(np.median([a['spatial']['v_span'] for a in all_arm])) if all_arm else 0.0,
            bias_abs_med=float(np.median([abs(a['bias']) for a in ge15])) if ge15 else None,
            sigma_med=float(np.median([a['sigma'] for a in ge15])) if ge15 else None,
        )
    return summary


def score_dataset(source: Path, maskdir: Path, pts: list, out_prefix: str = ''):
    logs = json.loads((source / 'paired_r3.json').read_text())
    samples = {int(r['stamp']): r['id'] for r in json.loads((source / 'samples.json').read_text())}
    out = []
    components = {}
    for p in pts:
        stamp = int(p['stamp'])
        if stamp not in components:
            mask = cv2.imread(str(maskdir / f'{stamp}.png'), 0)
            components[stamp] = cv2.connectedComponents(mask)[1]
        j = int(components[stamp][int(float(p['y'])), int(float(p['x']))])
        assert j > 0
        f_log = logs[str(stamp)]
        o = f_log['old']['regions'][j - 1]
        nw = f_log['new']['regions'][j - 1]
        out.append(
            dict(
                id=p['id'],
                frame=samples[stamp],
                stamp=stamp,
                region=j,
                label=p['label'],
                x=p['x'],
                y=p['y'],
                two=int(o['two']),
                old_axial=int(o['axial']),
                old_joint=int(o['joint']),
                old_reason=o['reason'],
                old_bg_pairs=f_log['old']['bg_pairs'],
                old_cells8x6=f_log['old'].get('spatial', {}).get('cells_8x6', 0),
                old_bias=f_log['old'].get('bias'),
                old_sigma=f_log['old'].get('sigma'),
                old_dz=o.get('dz'),
                old_threshold=o.get('threshold'),
                new_axial=int(nw['axial']),
                new_joint=int(nw['joint']),
                new_reason=nw['reason'],
                new_bg_pairs=f_log['new']['bg_pairs'],
                new_cells8x6=f_log['new'].get('spatial', {}).get('cells_8x6', 0),
                new_cells16x12=f_log['new'].get('spatial', {}).get('cells_16x12', 0),
                new_bias=f_log['new'].get('bias'),
                new_sigma=f_log['new'].get('sigma'),
                new_dz=nw.get('dz'),
                new_threshold=nw.get('threshold'),
                tracks=nw.get('tracks', 0),
                pairs=nw.get('support', o.get('support', 0)),
                pix=nw.get('pix'),
            )
        )
    csv_path = source / f'{out_prefix}scored_r3.csv'
    if out:
        with csv_path.open('w') as f:
            w = csv.DictWriter(f, out[0].keys(), lineterminator='\n')
            w.writeheader()
            w.writerows(out)
    else:
        csv_path.write_text('')

    old_mov_reg = {(p['stamp'], p['region']) for p in out if p['label'] == 'moving' and p['old_joint']}
    new_mov_reg = {(p['stamp'], p['region']) for p in out if p['label'] == 'moving' and p['new_joint']}
    two_mov_reg = {(p['stamp'], p['region']) for p in out if p['label'] == 'moving' and p['two']}
    # Also check mixed-label components
    by_comp = {}
    for p in out:
        by_comp.setdefault((p['stamp'], p['region']), set()).add(p['label'])
    mixed_comps = [f'{samples[k[0]]}-R{k[1]}:{sorted(v)}' for k, v in sorted(by_comp.items()) if len(v) > 1]

    flips_old_to_new = [
        dict(
            id=p['id'],
            frame=p['frame'],
            region=p['region'],
            label=p['label'],
            two=p['two'],
            old=p['old_joint'],
            new=p['new_joint'],
            new_axial=p['new_axial'],
            old_reason=p['old_reason'],
            new_reason=p['new_reason'],
        )
        for p in out
        if p['old_joint'] != p['new_joint']
    ]
    gained_over_two_axial = [p['id'] for p in out if p['label'] == 'moving' and p['new_joint'] and not p['two'] and p['new_axial']]
    gained_over_two_2d_unblock = [p['id'] for p in out if p['label'] == 'moving' and p['new_joint'] and p['two'] and not p['old_joint']]
    lost_vs_old = [p['id'] for p in out if p['label'] == 'moving' and p['old_joint'] and not p['new_joint']]

    new_counts = summarize(out, 'new')
    old_counts = summarize(out, 'old')
    s, m, u = [new_counts['joint'][k] for k in ('static', 'moving', 'unknown')]
    cuts = s['cut'] + m['cut'] + u['cut']
    prereq_ok = s['n'] >= 3 and m['n'] >= 3 and cuts > 0
    gates = dict(
        prereq=prereq_ok,
        static=s['n'] >= 3 and (s['n'] - s['cut']) * 4 >= s['n'] * 3,
        moving=m['n'] >= 3 and m['cut'] * 3 >= m['n'] * 2,
        risk=cuts > 0 and 3 * (s['cut'] + u['cut']) <= cuts,
        retain_old_moving_regions=old_mov_reg.issubset(new_mov_reg),
        extra_over_two_regions=len(new_mov_reg - two_mov_reg) > 0,
    )
    res = dict(
        n_points=len(out),
        frames=len({p['stamp'] for p in out}),
        frame_bg=frame_bg_summary(logs),
        old_counts=old_counts,
        new_counts=new_counts,
        mixed_components=mixed_comps,
        flips_old_to_new=flips_old_to_new,
        gained_over_two_ids=sorted(set(gained_over_two_axial + gained_over_two_2d_unblock)),
        gained_over_two_pure_axial_ids=gained_over_two_axial,
        gained_over_two_2d_unblock_ids=gained_over_two_2d_unblock,
        lost_vs_old_ids=lost_vs_old,
        new_vs_two_gain_regions=len(new_mov_reg - two_mov_reg),
        new_vs_old_gain_regions=len(new_mov_reg - old_mov_reg),
        new_vs_old_lost_regions=len(old_mov_reg - new_mov_reg),
        old_fallback=dict(Counter(p['old_reason'] for p in out)),
        new_fallback=dict(Counter(p['new_reason'] for p in out)),
        gates=gates,
        inconclusive=not prereq_ok,
        qualifies=all(gates.values()),
    )
    (source / f'{out_prefix}score_r3.json').write_text(json.dumps(res, indent=2))
    print(f'=== {source} ===')
    print('old:', {a: {l: (c['cut'], c['n'], c['cut_regions'], c['regions']) for l, c in v.items()} for a, v in old_counts.items()})
    print('new:', {a: {l: (c['cut'], c['n'], c['cut_regions'], c['regions']) for l, c in v.items()} for a, v in new_counts.items()})
    print('gates:', gates, 'inconclusive:', res['inconclusive'], 'flips:', len(flips_old_to_new))
    return res


def evaluate_promotion(results: list, min_windows: int = 2):
    """Evaluate preregistered Gate 1-4 across independent windows (at least one adds >=1 moving region over 2D)."""
    if len(results) < min_windows:
        return dict(qualifies=False, per_window_ok=False, extra_over_two_any=False, n_windows=len(results))
    per_window_ok = all(
        r['gates']['prereq']
        and r['gates']['static']
        and r['gates']['moving']
        and r['gates']['risk']
        and r['gates']['retain_old_moving_regions']
        for r in results
    )
    extra_over_two_any = any(r['new_vs_two_gain_regions'] > 0 for r in results)
    return dict(
        n_windows=len(results),
        per_window_ok=per_window_ok,
        extra_over_two_any=extra_over_two_any,
        qualifies=bool(per_window_ok and extra_over_two_any),
    )


def load_pts(points_json: Path, labels_csv: Path):
    pts = json.loads(points_json.read_text())['chosen']
    labels = list(csv.DictReader(labels_csv.open()))
    assert len(pts) == len(labels)
    for p, l in zip(pts, labels):
        assert p['id'] == l['id'] and l['label'] in ('static', 'moving', 'unknown')
        p['label'] = l['label']
    return pts


if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'diag':
        r2 = Path('output/graduation/front_motion_r2')
        r1m = Path('output/graduation/front_motion_r1/masks')
        d03_pts = json.loads(Path('output/graduation/front_motion_r1/scored_points.json').read_text())
        score_dataset(r2 / 'dev', r1m, d03_pts, 'diag_')
        d02_pts = load_pts(r2 / 'points.json', Path('scripts/front_motion_r2/labels.csv'))
        score_dataset(r2, r2 / 'masks', d02_pts, 'diag_')
    elif mode == 'pair':
        r3 = Path('output/graduation/front_motion_r3')
        res = []
        for sub, lbl in [('d03_new', 'd03_new_labels.csv'), ('d01_new', 'd01_new_labels.csv')]:
            pts = load_pts(r3 / sub / 'points.json', Path('scripts/front_motion_r3') / lbl)
            res.append(score_dataset(r3 / sub, r3 / sub / 'masks', pts))
        print('pair_promotion:', evaluate_promotion(res))
    else:
        source, maskdir, points_json, labels_csv = map(Path, sys.argv[2:6])
        pts = load_pts(points_json, labels_csv)
        score_dataset(source, maskdir, pts)
