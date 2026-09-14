"""[T-B2-4, plan.md §11.5] Read-only summarizer for the user-filled ghost montage labels.

Applies ONLY the frozen counting rule, it does NOT make visual judgements:
  - per arm: better / same / worse / inconclusive counts over the held-out frame set
  - missing/empty labels count as inconclusive (plan §11.5 "留空或标 inconclusive")
  - inconclusive frames are excluded from the denominator
  - improved  <=> (better + same) > worse
  - if inconclusive > 30% of held-out frames -> arm verdict is "no_conclusion"
Empty template (user has not annotated yet) -> no verdict, exit code 2.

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', required=True)
    ap.add_argument('--out', default='')
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.csv)))
    if not rows:
        raise SystemExit('[eb2-annotation] empty csv')
    required = {'frame_id', 'arm_id', 'label', 'notes'}
    if not required.issubset(rows[0].keys()):
        raise SystemExit(f'[eb2-annotation] missing columns: {required - set(rows[0].keys())}')

    frames = sorted({r['frame_id'] for r in rows})
    n_frames = len(frames)
    arms = sorted({r['arm_id'] for r in rows})
    invalid = [r for r in rows if r['label'].strip().lower() not in VALID | {''}]
    if invalid:
        raise SystemExit(f'[eb2-annotation] invalid labels (use better/same/worse/inconclusive): {invalid[:3]}')

    summary = {'csv': args.csv, 'n_frames': n_frames, 'n_rows': len(rows), 'arms': {}}
    any_conclusion = False
    for arm in arms:
        sub = [r for r in rows if r['arm_id'] == arm]
        counts = {'better': 0, 'same': 0, 'worse': 0, 'inconclusive': 0}
        for r in sub:
            label = r['label'].strip().lower()
            counts[label if label in VALID else 'inconclusive'] += 1
        unfilled = sum(1 for r in sub if r['label'].strip() == '')
        denom = counts['better'] + counts['same'] + counts['worse']
        inc_ratio = counts['inconclusive'] / n_frames if n_frames else 1.0
        if inc_ratio > INCONCLUSIVE_RATIO or denom == 0:
            verdict = 'no_conclusion'
        else:
            verdict = 'improved' if (counts['better'] + counts['same']) > counts['worse'] else 'not_improved'
            any_conclusion = True
        summary['arms'][arm] = {'counts': counts, 'unfilled_rows': unfilled,
                                'denominator': denom,
                                'inconclusive_ratio': round(inc_ratio, 4),
                                'verdict': verdict}
        print(f'[eb2-annotation] {arm}: {counts} denom={denom} '
              f'inconclusive_ratio={inc_ratio:.2%} -> {verdict}', flush=True)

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
