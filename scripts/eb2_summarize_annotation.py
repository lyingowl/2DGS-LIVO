"""[T-B2-4, plan.md §11.5] Read-only summarizer for the user-filled ghost montage labels.

Applies ONLY the frozen counting rule, it does NOT make visual judgements:
  - counts better / same / worse / inconclusive over the held-out frame set
  - missing/empty labels count as inconclusive (plan §11.5 "留空或标 inconclusive")
  - inconclusive frames are excluded from the denominator
  - improved  <=> (better + same) > worse;  not_improved <=> worse >= better + same
  - if inconclusive > 30% of held-out frames -> "no_conclusion"
Empty template (user has not annotated yet) -> no verdict, exit code 2.

Supports both T-B2-4 schemas:
  - two-way (plan 2026-09-14 revision): `frame_id, label, notes` (one row per frame,
    label = non-reference arm vs reference arm, default arm1 vs arm0)
  - multi-arm (earlier revision): `frame_id, arm_id, label, notes`

Usage:
  conda run -n gs_env python -B scripts/eb2_summarize_annotation.py \
      --csv output/eb2/floater_review/annotation_template.csv \
      --out output/eb2/floater_review/annotation_summary.json
"""
import argparse
import csv
import json
import sys
from pathlib import Path

VALID = {'better', 'same', 'worse', 'inconclusive'}
INCONCLUSIVE_RATIO = 0.30


def count_labels(rows):
    counts = {'better': 0, 'same': 0, 'worse': 0, 'inconclusive': 0}
    for r in rows:
        label = r['label'].strip().lower()
        counts[label if label in VALID else 'inconclusive'] += 1
    return counts


def verdict_for(counts, n_frames):
    denom = counts['better'] + counts['same'] + counts['worse']
    inc_ratio = counts['inconclusive'] / n_frames if n_frames else 1.0
    if inc_ratio > INCONCLUSIVE_RATIO or denom == 0:
        return 'no_conclusion', denom, inc_ratio
    if (counts['better'] + counts['same']) > counts['worse']:
        return 'improved', denom, inc_ratio
    return 'not_improved', denom, inc_ratio


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', required=True)
    ap.add_argument('--out', default='')
    ap.add_argument('--target_arm', default='arm1',
                    help='two-way schema: non-reference arm the labels refer to')
    ap.add_argument('--reference_arm', default='arm0')
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.csv)))
    if not rows:
        raise SystemExit('[eb2-annotation] empty csv')
    fields = set(rows[0].keys())
    invalid = [r for r in rows if r['label'].strip().lower() not in VALID | {''}]
    if invalid:
        raise SystemExit(f'[eb2-annotation] invalid labels (use better/same/worse/inconclusive): {invalid[:3]}')

    if 'arm_id' in fields:
        frames = sorted({r['frame_id'] for r in rows})
        arms = sorted({r['arm_id'] for r in rows})
        summary = {'csv': args.csv, 'schema': 'multi_arm', 'n_frames': len(frames),
                   'n_rows': len(rows), 'arms': {}}
        any_conclusion = False
        for arm in arms:
            sub = [r for r in rows if r['arm_id'] == arm]
            counts = count_labels(sub)
            verdict, denom, inc_ratio = verdict_for(counts, len(frames))
            unfilled = sum(1 for r in sub if r['label'].strip() == '')
            summary['arms'][arm] = {'counts': counts, 'unfilled_rows': unfilled,
                                    'denominator': denom,
                                    'inconclusive_ratio': round(inc_ratio, 4),
                                    'verdict': verdict}
            print(f'[eb2-annotation] {arm}: {counts} denom={denom} '
                  f'inconclusive_ratio={inc_ratio:.2%} -> {verdict}', flush=True)
            any_conclusion |= verdict != 'no_conclusion'
    else:
        if not {'frame_id', 'label', 'notes'}.issubset(fields):
            raise SystemExit(f'[eb2-annotation] unexpected columns: {sorted(fields)}')
        n_frames = len(rows)
        counts = count_labels(rows)
        verdict, denom, inc_ratio = verdict_for(counts, n_frames)
        unfilled = sum(1 for r in rows if r['label'].strip() == '')
        summary = {'csv': args.csv, 'schema': 'two_way',
                   'reference_arm': args.reference_arm, 'target_arm': args.target_arm,
                   'n_frames': n_frames, 'n_rows': len(rows), 'unfilled_rows': unfilled,
                   'counts': counts, 'denominator': denom,
                   'inconclusive_ratio': round(inc_ratio, 4), 'verdict': verdict}
        print(f'[eb2-annotation] {args.target_arm} vs {args.reference_arm}: {counts} '
              f'denom={denom} inconclusive_ratio={inc_ratio:.2%} -> {verdict}', flush=True)
        any_conclusion = verdict != 'no_conclusion'

    if args.out:
        Path(args.out).write_text(json.dumps(summary, indent=2))
        print(f'[eb2-annotation] -> {args.out}', flush=True)
    if not any_conclusion:
        print('[eb2-annotation] no verdict yet (template empty or inconclusive >30%); '
              'H2 remains undecided', flush=True)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
