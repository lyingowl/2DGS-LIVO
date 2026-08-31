"""T6a (plan.md §7.11.11): W-D seed 4/5 under the frozen T5 protocol.

Appends to summary_r2.json. Does not overwrite seed 0/1/2 records.
Does not change densify/LR/window. Unique variable is --seed.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from t5_run_baseline import (  # noqa: E402
    JOBS as T5_JOBS,
    OUT,
    git_state,
    gpu_name,
    run_job,
    summarize,
)

T6A_JOBS = [
    {'win': 'W-D', 'start': 440, 'seed': 4},
    {'win': 'W-D', 'start': 440, 'seed': 5},
]


def load_existing_summary():
    path = OUT / 'summary_r2.json'
    if not path.exists():
        raise SystemExit(f'missing {path}; T5 must exist before T6a')
    return json.loads(path.read_text()), path


def main():
    existing, path = load_existing_summary()
    meta = {
        'git': git_state(),
        'gpu': gpu_name(),
        'replay': existing.get('meta', {}).get('replay'),
        't6a_note': (
            'Frozen T5 CLI; only --seed in {4,5} on W-D (kf440-471). '
            'Existing seed 0/1/2 records are kept; this run appends.'
        ),
    }
    print(json.dumps(meta, indent=2, default=str), flush=True)

    new_runs = []
    for job in T6A_JOBS:
        out_dir = OUT / f"{job['win']}_seed{job['seed']}"
        if (out_dir / 't5_run_metrics.json').exists() and (out_dir / 'chkpnt1000.pth').exists():
            rec = json.loads((out_dir / 't5_run_metrics.json').read_text())
            print(f"[skip-retrain] {job['win']} seed{job['seed']} already has artefacts", flush=True)
        else:
            rec = run_job(job)
        new_runs.append(rec)

    old_runs = existing.get('runs') or []
    kept = [r for r in old_runs if not (r.get('window') == 'W-D' and r.get('seed') in (4, 5))]
    merged_runs = kept + new_runs
    # Recompute spread from all W-C seed0/1/2 + W-D seed0/1/2/4/5.
    summary = summarize(merged_runs, {**existing.get('meta', {}), 't6a': meta})
    summary['date'] = __import__('time').strftime('%Y-%m-%d')
    summary['step'] = 'S1.1-R2/T5+T6a'
    summary['protocol_note'] = (
        existing.get('protocol_note', '')
        + ' T6a appended W-D seed 4/5 with identical CLI; seed-spread for W-D '
          'is recomputed over seeds {0,1,2,4,5}.'
    )
    wd = summary['seed_spread_heldout_psnr_iter1000'].get('W-D', {})
    psnrs = wd.get('psnrs') or []
    rng = wd.get('range_db')
    if rng is None:
        verdict = 'inconclusive'
        reason = 'missing W-D psnrs'
    elif rng <= 0.5:
        verdict = 'reproducible'
        reason = f'W-D 5-seed range {rng:.3f} dB <= 0.5'
    elif rng > 1.0:
        verdict = 'not_reproducible'
        reason = f'W-D 5-seed range {rng:.3f} dB > 1.0; remove W-D from T5 baseline, keep artefacts'
    else:
        verdict = 'inconclusive_final'
        reason = f'W-D 5-seed range {rng:.3f} dB in (0.5, 1.0]; no further seeds'
    summary['t6a'] = {
        'seeds_added': [4, 5],
        'wd_psnrs_iter1000': psnrs,
        'wd_range_db': rng,
        'verdict': verdict,
        'reason': reason,
        'n_wd_seeds': len(psnrs),
        'new_runs': new_runs,
    }
    summary['verdict'] = existing.get('verdict')
    bak = path.with_name('summary_r2_pre_t6a.json')
    if not bak.exists():
        bak.write_text(json.dumps(existing, indent=2, default=str))
    path.write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary['t6a'], indent=2, default=str), flush=True)
    print('wrote', path, 'backup', bak, flush=True)
    print(f'T6a W-D verdict={verdict} range={rng} n={len(psnrs)}', flush=True)


if __name__ == '__main__':
    main()
