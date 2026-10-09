#!/usr/bin/env python3
"""T-S6-R3-F: forgetting-attribution stratified analyzer (frozen: plan.md 12.8.17).

Owns ONLY this file (implementer B of plan.md 12.8.17).  Imports the frozen
pure module ``utils/forgetting_strata.py`` read-only and never reimplements the
strata logic: every strata assignment and every per-stratum statistic comes from
that module.

Diagnostic only -- there is NO pass/fail threshold here.  This script does not
judge H6, does not reopen Stage 6, does not unlock Stage 7.

What it does
------------
Reads one ``forgetting_strata.csv`` per run (the per-frame CSV written by the
gated hook in train_slam.py, one file per seed), and for every checkpoint
(``iteration``) present:

  1. emits the plan.md 12.8.17.4 table per run: rows near / mid / far / pooled
     ``all``, each with n_frames, PSNR median / mean / p10, SSIM mean+median;
  2. emits the ACROSS-SEED same-stratum spread (min / max / median / std over
     runs) for each stratum and for the pooled row;
  3. emits an outcome label per checkpoint from plan.md 12.8.17.5
     (F-1 / F-2 / F-3 / "no conclusion");
  4. echoes the raw per-stratum uid + header_ts lists for re-derivation, plus
     window_latest_ts / n_gaussians / map_epoch per run and checkpoint;
  5. surfaces every stratum flagged ``insufficient_sample`` and withholds that
     stratum from the F-1/F-2/F-3 verdict.

Outcome rules (plan.md 12.8.17.5)
---------------------------------
Let ``noise_nf = max(spread(near), spread(far))`` and
``noise_all = max(spread(near), spread(mid), spread(far))`` where ``spread`` is
the same-stratum across-seed spread (max - min of the per-run stratum medians).

  * any of near/mid/far missing or ``insufficient_sample``  -> "no conclusion"
  * fewer than 2 runs contributing to a needed stratum       -> "no conclusion"
  * every pairwise stratum median difference <= noise_all (flat) -> decided by
    ``--flat-strata-policy``: default "no_conclusion" applies the frozen
    significance rule and carries the F-2/F-3 shape in
    ``alternatives_considered``; "f2" selects F-2, or F-3 when
    ``--base-quality-ref-db`` is given and the near median is below it.  The
    script never picks silently either way.
  * (near_median - far_median) > noise_nf                    -> F-1
  * anything else (e.g. the significant difference is mid-vs-near, or the far
    layer is *above* the near layer)                          -> "no conclusion"
    with a descriptive pattern field; the frozen protocol defines no outcome
    for those shapes and the script must not resolve them by picking.

Whenever the same-stratum seed spread exceeds the inter-stratum median
difference, ``noise > difference`` holds, nothing can be called significant, and
under the default policy no outcome is selected.

Threshold provenance
--------------------
The 10 s / 60 s cut points are a Planner engineering choice frozen in plan.md
12.8.17.3, NOT an external basis; they are echoed in the outputs and labelled as
such.  The protocol allows widening them exactly once and only for a recorded
"insufficient sample" reason -- never to steer an outcome.

Usage
-----
  python3 scripts/s6_analyze_forgetting_strata.py \
      --run-dir output/s6/fs_s0 --run-dir output/s6/fs_s1 \
      --out-dir  output/s6/fs_analysis

  python3 scripts/s6_analyze_forgetting_strata.py \
      --csv a/forgetting_strata.csv --csv b/forgetting_strata.csv --format md
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import numpy as np  # noqa: E402

from utils.forgetting_strata import (  # noqa: E402  (path set above)
    SCHEMA_VERSION,
    STRATA,
    STRATUM_ALL,
    INSUFFICIENT_SAMPLE_MARKER,
    MIN_STRATUM_FRAMES,
    NEAR_MAX_SEC,
    MID_MAX_SEC,
    FORGETTING_FRAME_FIELDS,
    assign_stratum,
    aggregate_strata,
    summarize_stratum,
    format_stratum_table,
)

# ---------------------------------------------------------------------------
# frozen protocol constants (this script owns none of them; it only reads them)
# ---------------------------------------------------------------------------

DEFAULT_CSV_NAME = 'forgetting_strata.csv'
DEFAULT_SPLIT = 'test'

OUTCOME_F1 = 'F-1'          # forgetting significant: far median < near median
OUTCOME_F2 = 'F-2'          # forgetting not significant: strata agree
OUTCOME_F3 = 'F-3'          # near layer itself low: base-quality problem
OUTCOME_NONE = 'no conclusion'

# How to resolve the plan.md 12.8.17.5 tension for the FLAT case (all layer
# pairs within the same-stratum seed spread): the doc both names that shape as
# the F-2 observation and states that when the seed spread exceeds the layer
# difference the result is "no conclusion" and must not be selected.  Default:
# the strict reading.  'f2': select F-2 (the negative claim), F-3 when the near
# layer is also below the optional base-quality reference.
FLAT_POLICY_NO_CONCLUSION = 'no_conclusion'
FLAT_POLICY_F2 = 'f2'
FLAT_POLICIES = (FLAT_POLICY_NO_CONCLUSION, FLAT_POLICY_F2)

TABLE_CSV_NAME = 'forgetting_strata_table.csv'
TABLE_JSON_NAME = 'forgetting_strata_table.json'

TABLE_CSV_FIELDS = (
    'row_kind',            # 'per_run' | 'cross_seed'
    'run_id',              # per_run: the run; cross_seed: '' (see n_runs)
    'iteration',
    'stratum',             # near | mid | far | all
    'n_frames',
    'n_uids',
    'n_runs',              # cross_seed only: runs contributing a finite median
    'psnr_median',
    'psnr_mean',
    'psnr_p10',
    'ssim_mean',
    'ssim_median',
    'insufficient_sample',
    'marker',
    'seed_median_across_runs',
    'seed_min_across_runs',
    'seed_max_across_runs',
    'seed_spread',
    'seed_std',
    'outcome',
    'outcome_reason',
    'outcome_alternatives_considered',
)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _num(value: Any) -> Optional[float]:
    """Best-effort float, None for blank / unparseable / non-finite."""
    if value is None or value == '':
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _int(value: Any) -> Optional[int]:
    v = _num(value)
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None or value == '':
        return ''
    try:
        return f'{float(value):.{digits}f}'
    except (TypeError, ValueError):
        return ''


def _round(value: Any, digits: int = 6) -> Any:
    """Round floats for JSON output; leave everything else untouched."""
    if isinstance(value, float):
        if not np.isfinite(value):
            return None
        return round(value, digits)
    return value


def _read_csv(path: str) -> List[Dict[str, str]]:
    with open(path, newline='') as handle:
        return list(csv.DictReader(handle))


# ---------------------------------------------------------------------------
# input loading / grouping
# ---------------------------------------------------------------------------

class RunInput:
    """One per-frame CSV, grouped into (run identity, checkpoint)."""

    def __init__(self, label: str, path: str, rows: List[Dict[str, str]]) -> None:
        self.label = label
        self.path = path
        self.rows = rows
        run_ids = [str(r.get('run_id', '') or '').strip() for r in rows]
        non_empty = [r for r in run_ids if r]
        self.run_id = Counter(non_empty).most_common(1)[0][0] if non_empty else ''
        self.identity = self.run_id or label
        self.missing_columns = [c for c in FORGETTING_FRAME_FIELDS
                               if rows and c not in rows[0]]


def load_inputs(run_dirs: Sequence[str], csv_paths: Sequence[str],
                csv_name: str) -> List[RunInput]:
    specs: List[Tuple[str, str]] = []
    for d in run_dirs:
        path = os.path.join(d, csv_name)
        label = os.path.basename(os.path.normpath(d)) or d
        specs.append((label, path))
    for p in csv_paths:
        label = os.path.basename(os.path.dirname(os.path.abspath(p))) or p
        specs.append((label, p))

    inputs: List[RunInput] = []
    missing: List[Tuple[str, str]] = []
    seen: Dict[str, str] = {}
    for label, path in specs:
        if not os.path.isfile(path):
            missing.append((label, path))
            continue
        base_label = label
        n = 1
        while label in seen:
            n += 1
            label = f'{base_label}#{n}'
        seen[label] = path
        inputs.append(RunInput(label, path, _read_csv(path)))
    return inputs, missing


# ---------------------------------------------------------------------------
# per-checkpoint per-run stratum table
# ---------------------------------------------------------------------------

def build_run_table(rows: Sequence[Dict[str, str]], near_max: float,
                    mid_max: float, min_frames: int, split: str,
                    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """12.8.17.4 table + audit lists for one (run, checkpoint).

    Strata assignment and every numeric field come from
    ``utils.forgetting_strata``; this function only partitions the rows by
    checkpoint/split and builds the uid/header_ts audit lists.
    """
    table = aggregate_strata(rows, near_max_sec=near_max, mid_max_sec=mid_max,
                            min_frames=min_frames, split=split)

    audit: Dict[str, Dict[str, Any]] = {s: {'frames': []} for s in STRATA}
    unknown_rows = 0
    label_mismatches = 0
    for row in rows:
        if str(row.get('split', split)) != str(split):
            continue
        d = _num(row.get('distance_sec'))
        csv_label = str(row.get('stratum', '') or '').strip()
        if d is not None:
            label = assign_stratum(d, near_max, mid_max)
        else:
            label = csv_label if csv_label in STRATA else 'unknown'
        if csv_label and csv_label in STRATA and label in STRATA and csv_label != label:
            label_mismatches += 1
        if label not in STRATA:
            unknown_rows += 1
            continue
        audit[label]['frames'].append({
            'uid': _int(row.get('uid')),
            'header_ts': _num(row.get('header_ts')),
            'distance_sec': d,
            'psnr': _num(row.get('psnr')),
            'ssim': _num(row.get('ssim')),
        })

    # Replace the module's uid list (raw CSV strings) with the audit-derived
    # ints, keeping membership identical and verifying it.
    for s in STRATA:
        uids = sorted({f['uid'] for f in audit[s]['frames'] if f['uid'] is not None})
        module_uids = table[s].get('uids') or []
        if len(module_uids) != len({u for u in module_uids}):
            module_uids = sorted(set(module_uids))
        audit[s]['uids'] = uids
        audit[s]['n_uids'] = len(audit[s]['frames'])
        audit[s]['uids_match_aggregate'] = (len(uids) == len(module_uids))
        table[s]['uids'] = uids

    meta = {
        'unknown_rows': unknown_rows,
        'stratum_label_mismatches': label_mismatches,
        'n_split_rows': sum(1 for r in rows
                            if str(r.get('split', split)) == str(split)),
    }
    return table, {'strata': audit, **meta}


def checkpoint_echo(rows: Sequence[Dict[str, str]], split: str) -> Dict[str, Any]:
    """Echo window_latest_ts / n_gaussians / map_epoch for one (run, ckpt)."""
    def _collect(key: str):
        vals = [_num(r.get(key)) for r in rows
                if str(r.get('split', split)) == str(split)]
        vals = [v for v in vals if v is not None]
        if not vals:
            return {'min': None, 'max': None, 'n': 0, 'consistent': None}
        lo, hi = min(vals), max(vals)
        return {'min': lo, 'max': hi, 'n': len(vals),
                'consistent': bool(abs(hi - lo) <= 1e-9)}

    g = _collect('n_gaussians')
    e = _collect('map_epoch')
    return {
        'window_latest_ts': _collect('window_latest_ts'),
        # legacy field name kept for readers of the earlier plan text
        'window_latest_ts_consistent':
            _collect('window_latest_ts')['consistent'],
        'n_gaussians': g,
        'map_epoch': e,
        # convenience scalars (single value when consistent)
        'n_gaussians_min': g['min'],
        'n_gaussians_max': g['max'],
        'map_epoch_min': e['min'],
        'map_epoch_max': e['max'],
    }


# ---------------------------------------------------------------------------
# cross-seed spread
# ---------------------------------------------------------------------------

def cross_seed_stats(per_run: Dict[str, Optional[float]],
                     min_frames: int) -> Dict[str, Any]:
    """Same-stratum spread over runs.  Median/mean/p10 come from the module."""
    finite = [v for v in per_run.values() if v is not None and np.isfinite(v)]
    summary = summarize_stratum(finite, [], min_frames)
    arr = np.asarray(finite, dtype=np.float64) if finite else np.asarray([])
    out = {
        'n_runs': int(arr.size),
        'per_run_median': {k: _round(v) for k, v in per_run.items()},
        'median': _round(summary['psnr_median']),
        'mean': _round(summary['psnr_mean']),
        'p10': _round(summary['psnr_p10']),
        'min': _round(float(arr.min())) if arr.size else None,
        'max': _round(float(arr.max())) if arr.size else None,
        'spread_max_minus_min': _round(float(arr.max() - arr.min())) if arr.size else None,
        'std': (_round(float(arr.std(ddof=1))) if arr.size >= 2 else None),
    }
    return out


# ---------------------------------------------------------------------------
# outcome (plan.md 12.8.17.5)
# ---------------------------------------------------------------------------

def decide_outcome(cs: Dict[str, Dict[str, Any]],
                   insufficient_strata: Sequence[str],
                   base_quality_ref_db: Optional[float],
                   flat_strata_policy: str = FLAT_POLICY_NO_CONCLUSION,
                   ) -> Dict[str, Any]:
    """F-1 / F-2 / F-3 / 'no conclusion' with the deciding quantities attached.

    Order of precedence, all from plan.md 12.8.17.5:

    1. a stratum below the frozen minimum sample, a missing median, or fewer
       than two runs contributing a stratum -> 'no conclusion';
    2. the flat case (every layer pair within the same-stratum seed spread):
       the frozen doc states this shape twice -- as the F-2 observation and as
       the "seed spread exceeds the layer difference -> record 'no conclusion'
       and do not select one" gate.  The default policy resolves the ambiguity
       the strict way ('no conclusion', with F-2/F-3 carried as
       ``alternatives_considered``); ``--flat-strata-policy f2`` selects F-2
       instead.  Either way the script never picks silently;
    3. far below near by more than the near/far same-layer seed noise -> F-1;
    4. anything else (far above near, or a significant difference that is not
       near-vs-far) -> 'no conclusion' with the descriptive pattern named.
    """
    def med(name):
        return cs.get(name, {}).get('median')

    def spread(name):
        v = cs.get(name, {}).get('spread_max_minus_min')
        return v if v is not None else 0.0

    near_m, mid_m, far_m = med('near'), med('mid'), med('far')
    evidence = {
        'near_psnr_median': near_m,
        'mid_psnr_median': mid_m,
        'far_psnr_median': far_m,
        'all_psnr_median': med('all'),
        'near_median_minus_far_median':
            (None if (near_m is None or far_m is None) else round(near_m - far_m, 6)),
        'same_stratum_seed_spread': {
            s: cs.get(s, {}).get('spread_max_minus_min') for s in STRATA
        },
        'n_runs_per_stratum': {s: cs.get(s, {}).get('n_runs') for s in STRATA},
        'base_quality_ref_db': base_quality_ref_db,
        'flat_strata_policy': flat_strata_policy,
    }

    if insufficient_strata:
        return {
            'label': OUTCOME_NONE, 'selected': False,
            'reason': 'insufficient_sample:' + ','.join(insufficient_strata),
            'note': 'a stratum below the frozen minimum sample is never used '
                    'for the verdict and is never merged or dropped',
            'evidence': evidence,
        }

    if near_m is None or mid_m is None or far_m is None:
        return {
            'label': OUTCOME_NONE, 'selected': False,
            'reason': 'stratum_median_unavailable',
            'note': 'near/mid/far medians must all exist to state an outcome',
            'evidence': evidence,
        }

    runs_near = cs.get('near', {}).get('n_runs') or 0
    runs_far = cs.get('far', {}).get('n_runs') or 0
    runs_mid = cs.get('mid', {}).get('n_runs') or 0
    if min(runs_near, runs_mid, runs_far) < 2:
        return {
            'label': OUTCOME_NONE, 'selected': False,
            'reason': 'cross_seed_spread_unavailable',
            'note': 'the protocol requires >=2 seeds; with a single run there '
                    'is no same-stratum seed noise to compare against, so no '
                    'outcome may be selected',
            'evidence': evidence,
        }

    noise_nf = round(max(spread('near'), spread('far')), 6)
    noise_all = round(max(spread('near'), spread('mid'), spread('far')), 6)
    diff_nf = near_m - far_m
    diffs = {'near_minus_mid': abs(near_m - mid_m),
             'near_minus_far': abs(near_m - far_m),
             'mid_minus_far': abs(mid_m - far_m)}
    diff_max_pair = round(float(max(diffs.values())), 6)
    evidence['noise_near_far'] = noise_nf
    evidence['noise_all_strata'] = noise_all
    evidence['max_pairwise_median_diff'] = diff_max_pair
    evidence['pairwise_median_diffs'] = {k: round(v, 6) for k, v in diffs.items()}

    near_below_ref = (base_quality_ref_db is not None
                      and near_m < float(base_quality_ref_db))

    # ── 2. flat: every layer pair within the same-stratum seed noise ───────
    if diff_max_pair <= noise_all:
        alternatives = [OUTCOME_F2]
        if base_quality_ref_db is not None:
            alternatives = ([OUTCOME_F3] if near_below_ref else [OUTCOME_F2])
        flat_note = ('near/mid/far agree within the same-stratum seed spread: '
                     'no layer difference exceeds the seed noise')
        if flat_strata_policy == FLAT_POLICY_F2:
            if near_below_ref:
                return {
                    'label': OUTCOME_F3, 'selected': True,
                    'reason': 'strata_agree_and_near_below_base_quality_ref',
                    'note': flat_note + '; the near layer itself sits below the '
                            'supplied base-quality reference, so the attribution '
                            'moves to representation / geometry / supervision '
                            'rather than forgetting',
                    'evidence': evidence,
                }
            note2 = flat_note
            if base_quality_ref_db is None:
                note2 += ('; F-2 vs F-3 is a base-quality judgement the frozen '
                          'protocol sets no absolute line for -- supply '
                          '--base-quality-ref-db to resolve it, otherwise F-2 '
                          'is reported and the F-3 question stays open')
            return {
                'label': OUTCOME_F2, 'selected': True,
                'reason': 'strata_agree_within_seed_spread',
                'note': note2,
                'alternatives_considered': ([OUTCOME_F3]
                                            if base_quality_ref_db is None else []),
                'evidence': evidence,
            }
        return {
            'label': OUTCOME_NONE, 'selected': False,
            'reason': 'seed_spread_exceeds_layer_difference',
            'observed_pattern': 'seed_spread_exceeds_layer_difference',
            'note': 'the same-stratum seed spread is not smaller than any '
                    'layer-to-layer difference, so no layer separation is '
                    'demonstrable; the frozen significance rule (plan.md '
                    '12.8.17.5) forbids selecting an outcome here. The flat '
                    'shape is the one F-2 describes -- it is carried in '
                    'alternatives_considered, not selected. Re-run '
                    '--flat-strata-policy f2 only if the Planner rules that '
                    'the negative claim may be registered.',
            'alternatives_considered': alternatives,
            'evidence': evidence,
        }

    # ── 3. far below near, beyond the same-layer seed noise ────────────────
    if diff_nf > noise_nf:
        return {
            'label': OUTCOME_F1, 'selected': True,
            'reason': 'far_below_near_beyond_same_stratum_seed_spread',
            'note': 'the far layer is lower than the near layer by more than '
                    'the same-layer seed noise: forgetting signal present; '
                    'report the magnitude (near - far) in dB',
            'evidence': evidence,
        }

    # ── 4. some significant difference, but not the F-1 shape ──────────────
    if (far_m - near_m) > noise_nf:
        pattern = 'far_above_near'
        alternatives = [OUTCOME_F3]
    else:
        pattern = 'difference_not_near_vs_far'
        alternatives = [OUTCOME_F1]
    return {
        'label': OUTCOME_NONE, 'selected': False,
        'reason': pattern,
        'note': 'the observed pattern does not match F-1 (far below near) and '
                'the layers do not agree either; the frozen protocol defines '
                'no outcome for this shape and the script must not resolve it '
                'by picking one',
        'observed_pattern': pattern,
        'alternatives_considered': alternatives,
        'evidence': evidence,
    }


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------

def render_text(report: Dict[str, Any]) -> str:
    lines: List[str] = []
    p = report['params']
    lines.append('T-S6-R3-F forgetting-attribution stratification '
                 '(plan.md 12.8.17) -- diagnostic, no pass/fail threshold')
    lines.append(f"  split={p['split']}  near<= {p['near_max_sec']}s  "
                 f"mid<= {p['mid_max_sec']}s  min_frames={p['min_frames']}")
    lines.append(f"  thresholds provenance: {p['thresholds_provenance']}")
    if report.get('missing_inputs'):
        for label, path in report['missing_inputs']:
            lines.append(f"  !! MISSING INPUT {label}: {path}")
    for ck in report['checkpoints']:
        lines.append('')
        lines.append(f"=== iteration {ck['iteration']} ===")
        for run_id, run in ck['runs'].items():
            lines.append(f"  [run {run_id}]  {run['csv']}")
            lines.append('  ' + format_stratum_table(run['table']).replace('\n', '\n  '))
            ins = run['insufficient_strata']
            if ins:
                lines.append(f"    insufficient_sample strata: {', '.join(ins)}")
        lines.append('  cross-seed same-stratum spread over runs:')
        for s in list(STRATA) + [STRATUM_ALL]:
            cs = ck['cross_seed']['strata'].get(s, {})
            lines.append(
                f"    {s:>7} n_runs={cs.get('n_runs')} "
                f"min={_fmt(cs.get('min'))} max={_fmt(cs.get('max'))} "
                f"median={_fmt(cs.get('median'))} "
                f"spread={_fmt(cs.get('spread_max_minus_min'))} "
                f"std={_fmt(cs.get('std'))}")
        out = ck['outcome']
        lines.append(f"  OUTCOME: {out['label']}"
                     f"{'' if out['selected'] else '  (NOT SELECTED)'}"
                     f"  reason={out['reason']}")
        if out.get('observed_pattern'):
            lines.append(f"    observed_pattern={out['observed_pattern']}")
        if out.get('alternatives_considered'):
            lines.append('    alternatives_considered='
                         + ', '.join(out['alternatives_considered'])
                         + ' (not selected)')
        ev = out.get('evidence', {})
        lines.append(
            f"    near={_fmt(ev.get('near_psnr_median'))} "
            f"mid={_fmt(ev.get('mid_psnr_median'))} "
            f"far={_fmt(ev.get('far_psnr_median'))} "
            f"all={_fmt(ev.get('all_psnr_median'))} "
            f"near-far={_fmt(ev.get('near_median_minus_far_median'))} "
            f"noise_nf={_fmt(ev.get('noise_near_far'))} "
            f"noise_all={_fmt(ev.get('noise_all_strata'))}")
        lines.append(f"    note: {out.get('note', '')}")
    lines.append('')
    lines.append('outcome summary: ' + ', '.join(
        f"iter{k}={v}" for k, v in report['outcome_summary'].items()))
    for n in report.get('notes', []):
        lines.append(f'note: {n}')
    return '\n'.join(lines)


def render_md(report: Dict[str, Any]) -> str:
    p = report['params']
    lines: List[str] = []
    lines.append('# T-S6-R3-F forgetting-attribution stratification '
                 '(plan.md 12.8.17)')
    lines.append('')
    lines.append('Diagnostic only -- no pass/fail threshold. '
                 'Does not judge H6, reopen Stage 6, or unlock Stage 7.')
    lines.append('')
    lines.append(f"- split: `{p['split']}`")
    lines.append(f"- strata: near <= {p['near_max_sec']} s, "
                 f"mid ({p['near_max_sec']}, {p['mid_max_sec']}] s, "
                 f"far > {p['mid_max_sec']} s")
    lines.append(f"- min_frames per stratum: {p['min_frames']}")
    lines.append(f"- threshold provenance: {p['thresholds_provenance']}")
    for ck in report['checkpoints']:
        lines.append('')
        lines.append(f"## iteration {ck['iteration']}")
        for run_id, run in ck['runs'].items():
            lines.append('')
            lines.append(f"### run `{run_id}`")
            lines.append('')
            lines.append('| stratum | n_frames | PSNR med | PSNR mean | p10 | '
                         'SSIM mean | SSIM med | note |')
            lines.append('|---|---|---|---|---|---|---|---|')
            for s in list(STRATA) + [STRATUM_ALL]:
                r = run['table'].get(s, {})
                lines.append(
                    f"| {s} | {r.get('n_frames', 0)} | {_fmt(r.get('psnr_median'))} | "
                    f"{_fmt(r.get('psnr_mean'))} | {_fmt(r.get('psnr_p10'))} | "
                    f"{_fmt(r.get('ssim_mean'))} | {_fmt(r.get('ssim_median'))} | "
                    f"{r.get('marker', '') or ''} |")
        lines.append('')
        lines.append('### cross-seed same-stratum spread')
        lines.append('')
        lines.append('| stratum | n_runs | min | max | median | spread | std |')
        lines.append('|---|---|---|---|---|---|---|')
        for s in list(STRATA) + [STRATUM_ALL]:
            cs = ck['cross_seed']['strata'].get(s, {})
            lines.append(
                f"| {s} | {cs.get('n_runs')} | {_fmt(cs.get('min'))} | "
                f"{_fmt(cs.get('max'))} | {_fmt(cs.get('median'))} | "
                f"{_fmt(cs.get('spread_max_minus_min'))} | {_fmt(cs.get('std'))} |")
        out = ck['outcome']
        lines.append('')
        lines.append(f"### outcome: **{out['label']}**"
                     f"{'' if out['selected'] else ' (not selected)'}")
        lines.append('')
        lines.append(f"- reason: `{out['reason']}`")
        if out.get('observed_pattern'):
            lines.append(f"- observed pattern: `{out['observed_pattern']}`")
        if out.get('alternatives_considered'):
            lines.append('- alternatives considered (not selected): '
                         + ', '.join(f'`{a}`'
                                     for a in out['alternatives_considered']))
        lines.append(f"- {out.get('note', '')}")
    lines.append('')
    lines.append('## outcome summary')
    lines.append('')
    for k, v in report['outcome_summary'].items():
        lines.append(f"- iteration {k}: **{v}**")
    for n in report.get('notes', []):
        lines.append(f"- note: {n}")
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def build_report(args) -> Dict[str, Any]:
    inputs, missing = load_inputs(args.run_dir, args.csv, args.csv_name)

    near_max = float(args.near_max_sec)
    mid_max = float(args.mid_max_sec)
    min_frames = int(args.min_frames)
    split = str(args.split)

    notes: List[str] = [
        'Diagnostic only: no pass/fail threshold; H6 not judged, Stage 6 stays '
        'closed, Stage 7 stays locked, docs/paper_evidence.md untouched.',
        'Thresholds 10 s / 60 s are a Planner engineering choice frozen in '
        'plan.md 12.8.17.3, NOT an external basis; any widening must be '
        'recorded once with the reason "insufficient sample".',
        'insufficient_sample strata are always present with their true '
        'n_frames, are never merged into a neighbour or into the pooled row, '
        'and are withheld from the F-1/F-2/F-3 verdict.',
        'A checkpoint whose same-stratum seed spread exceeds the inter-stratum '
        'difference is reported as "no conclusion" and no outcome is selected.',
        'The flat case (all layer pairs within the seed spread) is the shape '
        'F-2 describes and also the shape the frozen significance rule says '
        'must not be selected; the default --flat-strata-policy no_conclusion '
        'follows the rule and carries F-2/F-3 in alternatives_considered.',
        'The F-2 vs F-3 split is a base-quality judgement; the frozen protocol '
        'sets no absolute line, so pass --base-quality-ref-db to resolve it.',
        'Conclusions from this protocol apply to the fixed-replay setting only '
        'and do not extrapolate to the live online loop (plan.md 12.8.17.6).',
    ]

    for ri in inputs:
        if ri.missing_columns:
            notes.append(f"input {ri.label} ({ri.path}) is missing columns: "
                         f"{', '.join(ri.missing_columns)}")

    # ── group rows: identity -> iteration -> rows ──────────────────────────
    grouped: Dict[str, Dict[int, List[Dict[str, str]]]] = defaultdict(dict)
    identity_order: List[str] = []
    identity_meta: Dict[str, Dict[str, Any]] = {}
    for ri in inputs:
        if ri.identity not in identity_meta:
            identity_order.append(ri.identity)
            identity_meta[ri.identity] = {
                'run_id': ri.run_id, 'label': ri.label, 'csv': ri.path,
                'n_rows': len(ri.rows),
            }
        elif identity_meta[ri.identity]['csv'] != ri.path:
            notes.append(f"duplicate run identity '{ri.identity}' from "
                         f"{ri.path} (already loaded from "
                         f"{identity_meta[ri.identity]['csv']}); the two inputs "
                         f"are combined under one identity")
        bucket = grouped[ri.identity]
        for row in ri.rows:
            it = _int(row.get('iteration'))
            if it is None:
                continue
            if args.iteration is not None and it != int(args.iteration):
                continue
            bucket.setdefault(it, []).append(row)

    iterations = sorted({it for per_run in grouped.values() for it in per_run})

    checkpoints: List[Dict[str, Any]] = []
    outcome_summary: Dict[str, str] = {}

    for it in iterations:
        runs_out: Dict[str, Any] = {}
        cross_input: Dict[str, Dict[str, Optional[float]]] = {
            s: {} for s in list(STRATA) + [STRATUM_ALL]
        }
        insufficient: Dict[str, List[str]] = {}

        for identity in identity_order:
            rows = grouped.get(identity, {}).get(it)
            if not rows:
                continue
            table, audit = build_run_table(rows, near_max, mid_max, min_frames,
                                          split)
            echo = checkpoint_echo(rows, split)
            ins = [s for s in STRATA if table[s].get('insufficient_sample')]
            insufficient[identity] = ins
            runs_out[identity] = {
                'run_id': identity_meta[identity]['run_id'],
                'csv': identity_meta[identity]['csv'],
                'n_rows_this_checkpoint': len(rows),
                'table': table,
                'insufficient_strata': ins,
                'echo': echo,
                'audit': audit,
            }
            for s in list(STRATA) + [STRATUM_ALL]:
                if s == STRATUM_ALL or not table[s].get('insufficient_sample'):
                    cross_input[s][identity] = table[s].get('psnr_median')

        cs = {s: cross_seed_stats(cross_input[s], min_frames)
              for s in list(STRATA) + [STRATUM_ALL]}

        # a stratum insufficient in ANY run cannot support a verdict
        ins_union = sorted({s for lst in insufficient.values() for s in lst})
        outcome = decide_outcome(cs, ins_union, args.base_quality_ref_db,
                                 args.flat_strata_policy)

        echo_summary = {'per_run': {rid: r['echo'] for rid, r in runs_out.items()}}
        for key in ('window_latest_ts', 'n_gaussians_min', 'n_gaussians_max',
                    'map_epoch_min', 'map_epoch_max'):
            vals = [r['echo'][key] if key == 'window_latest_ts'
                    else r['echo'].get(key)
                    for r in runs_out.values()]
            if key == 'window_latest_ts':
                vals = [v.get('min') for v in vals]
            vals = [v for v in vals if v is not None]
            if not vals:
                echo_summary[key] = {'min': None, 'max': None}
            elif len(set(vals)) == 1:
                echo_summary[key] = {'min': vals[0], 'max': vals[0],
                                     'consistent_across_runs': True}
            else:
                echo_summary[key] = {'min': min(vals), 'max': max(vals),
                                     'consistent_across_runs': False}
        for rid, r in runs_out.items():
            wl = r['echo']['window_latest_ts']
            if wl['consistent'] is False:
                notes.append(f"iteration {it} run {rid}: window_latest_ts is "
                             f"not constant inside the checkpoint "
                             f"(min={wl['min']}, max={wl['max']})")
            ng = r['echo']['n_gaussians']
            if ng['consistent'] is False:
                notes.append(f"iteration {it} run {rid}: n_gaussians changed "
                             f"during the checkpoint (min={ng['min']}, "
                             f"max={ng['max']}) -- the test render takes the "
                             f"lock per frame")

        checkpoints.append({
            'iteration': it,
            'runs': runs_out,
            'cross_seed': {
                'strata': cs,
                'noise_near_far': outcome.get('evidence', {}).get('noise_near_far'),
                'noise_all_strata': outcome.get('evidence', {}).get('noise_all_strata'),
                'near_median_minus_far_median':
                    outcome.get('evidence', {}).get('near_median_minus_far_median'),
                'max_pairwise_median_diff':
                    outcome.get('evidence', {}).get('max_pairwise_median_diff'),
            },
            'insufficient_sample_strata': ins_union,
            'echo': echo_summary,
            'outcome': outcome,
        })
        outcome_summary[str(it)] = outcome['label']

    report = {
        'schema': 1,
        'protocol': 'T-S6-R3-F (plan.md 12.8.17)',
        'generated_from': {
            'module': 'utils/forgetting_strata.py',
            'module_schema_version': SCHEMA_VERSION,
        },
        'params': {
            'near_max_sec': near_max,
            'mid_max_sec': mid_max,
            'min_frames': min_frames,
            'split': split,
            'iteration_filter': (int(args.iteration)
                                 if args.iteration is not None else None),
            'base_quality_ref_db': args.base_quality_ref_db,
            'flat_strata_policy': args.flat_strata_policy,
            'thresholds_provenance': (
                'Planner engineering choice, frozen in plan.md 12.8.17.3; not '
                'derived from an external basis'),
            'defaults_frozen': {
                'NEAR_MAX_SEC': NEAR_MAX_SEC,
                'MID_MAX_SEC': MID_MAX_SEC,
                'MIN_STRATUM_FRAMES': MIN_STRATUM_FRAMES,
            },
        },
        'inputs': [
            {'run_id': identity_meta[i]['run_id'], 'label': identity_meta[i]['label'],
             'csv': identity_meta[i]['csv'],
             'n_rows': identity_meta[i]['n_rows'],
             'checkpoints': sorted(grouped.get(i, {}).keys())}
            for i in identity_order
        ],
        'missing_inputs': [list(m) for m in missing],
        'checkpoints': checkpoints,
        'outcome_summary': outcome_summary,
        'notes': notes,
    }
    return report


def write_table_csv(report: Dict[str, Any], path: str) -> None:
    with open(path, 'w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(TABLE_CSV_FIELDS),
                                extrasaction='ignore')
        writer.writeheader()
        for ck in report['checkpoints']:
            it = ck['iteration']
            out = ck['outcome']
            alts = '|'.join(out.get('alternatives_considered') or [])
            for run_id, run in ck['runs'].items():
                for s in list(STRATA) + [STRATUM_ALL]:
                    r = run['table'].get(s, {})
                    writer.writerow({
                        'row_kind': 'per_run', 'run_id': run_id,
                        'iteration': it, 'stratum': s,
                        'n_frames': r.get('n_frames'),
                        'n_uids': run['audit']['strata'].get(s, {}).get('n_uids'),
                        'n_runs': 1,
                        'psnr_median': r.get('psnr_median'),
                        'psnr_mean': r.get('psnr_mean'),
                        'psnr_p10': r.get('psnr_p10'),
                        'ssim_mean': r.get('ssim_mean'),
                        'ssim_median': r.get('ssim_median'),
                        'insufficient_sample': r.get('insufficient_sample'),
                        'marker': r.get('marker'),
                        'outcome': out['label'],
                        'outcome_reason': out['reason'],
                        'outcome_alternatives_considered': alts,
                    })
            for s in list(STRATA) + [STRATUM_ALL]:
                cs = ck['cross_seed']['strata'].get(s, {})
                writer.writerow({
                    'row_kind': 'cross_seed', 'run_id': '',
                    'iteration': it, 'stratum': s,
                    'n_frames': '', 'n_uids': '',
                    'n_runs': cs.get('n_runs'),
                    'psnr_median': cs.get('median'),
                    'psnr_mean': cs.get('mean'),
                    'psnr_p10': cs.get('p10'),
                    'insufficient_sample': s in ck['insufficient_sample_strata'],
                    'marker': (INSUFFICIENT_SAMPLE_MARKER
                               if s in ck['insufficient_sample_strata'] else ''),
                    'seed_median_across_runs': cs.get('median'),
                    'seed_min_across_runs': cs.get('min'),
                    'seed_max_across_runs': cs.get('max'),
                    'seed_spread': cs.get('spread_max_minus_min'),
                    'seed_std': cs.get('std'),
                    'outcome': out['label'],
                    'outcome_reason': out['reason'],
                    'outcome_alternatives_considered': alts,
                })


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description='T-S6-R3-F forgetting-attribution stratified analyzer '
                    '(plan.md 12.8.17). Diagnostic; no pass/fail threshold.')
    ap.add_argument('--run-dir', action='append', default=[],
                    help='model_path containing forgetting_strata.csv '
                         '(repeat per seed)')
    ap.add_argument('--csv', action='append', default=[],
                    help='explicit forgetting_strata.csv path (repeatable)')
    ap.add_argument('--csv-name', default=DEFAULT_CSV_NAME,
                    help=f'per-run CSV filename inside --run-dir '
                         f'(default {DEFAULT_CSV_NAME})')
    ap.add_argument('--out-dir', default=None,
                    help='where the table CSV/JSON are written '
                         '(default: first --run-dir, else first --csv dir)')
    ap.add_argument('--near-max-sec', type=float, default=NEAR_MAX_SEC,
                    help='frozen near cut point in seconds (default 10.0)')
    ap.add_argument('--mid-max-sec', type=float, default=MID_MAX_SEC,
                    help='frozen mid cut point in seconds (default 60.0)')
    ap.add_argument('--min-frames', type=int, default=MIN_STRATUM_FRAMES,
                    help='frozen minimum frames per stratum (default 5)')
    ap.add_argument('--iteration', type=int, default=None,
                    help='restrict to one checkpoint (default: every '
                         'iteration present)')
    ap.add_argument('--split', default=DEFAULT_SPLIT,
                    help="row split to score (default 'test')")
    ap.add_argument('--base-quality-ref-db', type=float, default=None,
                    help='optional absolute PSNR (dB) used ONLY to split F-2 '
                         'from F-3 (near below it -> F-3); not a pass/fail line')
    ap.add_argument('--flat-strata-policy', choices=list(FLAT_POLICIES),
                    default=FLAT_POLICY_NO_CONCLUSION,
                    help='how to treat the flat case, where every layer pair is '
                         'within the same-stratum seed spread: '
                         '"no_conclusion" (default) applies the plan.md '
                         '12.8.17.5 significance rule and carries the F-2/F-3 '
                         'shape as alternatives_considered; "f2" selects F-2 '
                         '(F-3 when --base-quality-ref-db says the near layer '
                         'is low)')
    ap.add_argument('--format', choices=('text', 'json', 'md'), default='text',
                    help='stdout rendering (default text)')
    ap.add_argument('--out-prefix', default=None,
                    help='output basename; files are <prefix>.csv/.json '
                         '(default: forgetting_strata_table)')
    args = ap.parse_args(argv)

    if not args.run_dir and not args.csv:
        ap.error('at least one --run-dir or --csv is required')

    out_dir = args.out_dir
    if not out_dir:
        if args.run_dir:
            out_dir = args.run_dir[0]
        else:
            out_dir = os.path.dirname(os.path.abspath(args.csv[0])) or '.'
    os.makedirs(out_dir, exist_ok=True)

    report = build_report(args)

    prefix = args.out_prefix or 'forgetting_strata_table'
    csv_path = os.path.join(out_dir, f'{prefix}.csv')
    json_path = os.path.join(out_dir, f'{prefix}.json')
    report['outputs'] = {'table_csv': csv_path, 'table_json': json_path}
    write_table_csv(report, csv_path)
    with open(json_path, 'w') as handle:
        json.dump(report, handle, indent=2, sort_keys=True, default=str)

    if args.format == 'json':
        sys.stdout.write(json.dumps(report, indent=2, sort_keys=True,
                                    default=str))
        sys.stdout.write('\n')
    elif args.format == 'md':
        sys.stdout.write(render_md(report) + '\n')
    else:
        sys.stdout.write(render_text(report) + '\n')

    sys.stdout.write(f'\nwrote {csv_path}\nwrote {json_path}\n')
    if report['missing_inputs']:
        for label, path in report['missing_inputs']:
            sys.stderr.write(f'MISSING INPUT {label}: {path}\n')
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
