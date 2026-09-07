"""T6：held-out PSNR 随迭代步变化曲线图（S1.1-R2 / T6，docs/stage1/heldout_degradation_analysis.md）。

数据来源（全部为既有原始产物，不重新计算）：
- output/S1_1_static_baseline/t6_existing_evidence.json   —— W-C/W-D seed{0,1,2} 十点曲线
- output/S1_1_static_baseline/W-D_seed{4,5}/t5_run_metrics.json —— W-D seed{4,5}（T6a 补跑）
- output/S1_1_static_baseline/t6_densify_ablation.json    —— densify_until_iter=500 对照

输出：output/S1_1_static_baseline/t6_heldout_psnr_curves.png（三面板）
运行（gs_env）：
  conda run -n gs_env python -B scripts/plot_t6_heldout_curves.py
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager

_cjk = [f.name for f in font_manager.fontManager.ttflist
        if 'CJK' in f.name]
plt.rcParams['font.sans-serif'] = _cjk + ['DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / 'output/S1_1_static_baseline'
OUT = BASE / 't6_heldout_psnr_curves.png'
GRID = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]


def flat_curve(d):
    """Normalise {iter: float|{psnr:..}} -> (iters, psnrs)."""
    iters, psnrs = [], []
    for k in sorted(d, key=lambda x: int(x)):
        v = d[k]
        if isinstance(v, dict):
            v = v.get('psnr')
        if v is None or not np.isfinite(v):
            continue
        iters.append(int(k))
        psnrs.append(float(v))
    return np.asarray(iters), np.asarray(psnrs)


def main():
    ev = json.loads((BASE / 't6_existing_evidence.json').read_text())
    abl = json.loads((BASE / 't6_densify_ablation.json').read_text())
    runs = ev['runs']
    curves = {}
    for w, seeds in (('W-C', (0, 1, 2)), ('W-D', (0, 1, 2))):
        for s in seeds:
            it, ps = flat_curve(runs[f'{w}_seed{s}']['heldout_psnr'])
            curves[f'T5 {w} s{s}'] = (it, ps)
    for s in (4, 5):
        m = json.loads((BASE / f'W-D_seed{s}/t5_run_metrics.json').read_text())
        it, ps = flat_curve(m['heldout_psnr_curve'])
        curves[f'T5 {("W-D")} s{s}'] = (it, ps)

    abl_runs = {}
    for r in (abl['runs'] if isinstance(abl.get('runs'), list) else []):
        nm = (r.get('name') or str(r.get('model_dir', '')).split('/')[-1])
        it, ps = flat_curve(r.get('heldout_psnr_curve', {}))
        abl_runs[nm] = (it, ps)

    fig, ax = plt.subplots(1, 3, figsize=(16, 4.6))
    colors = ('#4477aa', '#66ccee', '#994455', '#ee6677', '#ccbb44', '#228833')

    def plot_panel(a, title, items, labels_map=None, show_legend=True):
        for i, (nm, (it, ps)) in enumerate(items):
            a.plot(it, ps, 'o-', ms=3.5, lw=1.3, color=colors[i % len(colors)],
                   label=labels_map(nm) if labels_map else nm)
        a.axvline(600, color='gray', ls='--', lw=1)
        a.annotate('iter600\n(首轮 densify)', xy=(600, a.get_ylim()[0] + 0.05 * (a.get_ylim()[1] - a.get_ylim()[0])),
                   fontsize=7, ha='center', color='gray')
        a.set_xlabel('iteration'); a.set_ylabel('held-out PSNR (dB)')
        a.set_title(title); a.grid(alpha=0.3)
        if show_legend:
            a.legend(fontsize=7)

    wc_items = [(nm, v) for nm, v in curves.items() if nm.startswith('T5 W-C')]
    wd_items = [(nm, v) for nm, v in curves.items() if nm.startswith('T5 W-D')]
    plot_panel(ax[0], 'W-C (kf201-232) T5 seeds {0,1,2}', wc_items,
               labels_map=lambda n: n.replace('T5 W-C s', 's'))
    plot_panel(ax[1], 'W-D (kf440-471) T5+T6a seeds {0,1,2,4,5}', wd_items,
               labels_map=lambda n: n.replace('T5 W-D s', 's'))

    # panel C: densify500 对照 vs T5 同窗 seed0
    ax[2].plot(*curves['T5 W-C s0'], 'o-', ms=3.5, lw=1.1, color='#4477aa',
               label='T5 W-C s0')
    ax[2].plot(*curves['T5 W-D s0'], 's-', ms=3.5, lw=1.1, color='#994455',
               label='T5 W-D s0')
    for nm, col, ms in (('T6_densify500_W-C_seed0', '#aa3377', 'o'),
                        ('T6_densify500_W-D_seed0', '#228833', 's')):
        if nm in abl_runs:
            it, ps = abl_runs[nm]
            lab = nm.removeprefix('T6_densify500_').replace('_seed0', ' s0')
            ax[2].plot(it, ps, ms + '-', ms=3.5, lw=1.4, color=col, label=f'densify500 {lab}')
    ax[2].axvline(600, color='gray', ls='--', lw=1)
    ax[2].set_xlabel('iteration'); ax[2].set_ylabel('held-out PSNR (dB)')
    ax[2].set_title('对照: densify_until=500（无 iter600 扰动）vs T5')
    ax[2].grid(alpha=0.3); ax[2].legend(fontsize=7)
    fig.suptitle('S1.1-R2 T6: held-out PSNR 随迭代曲线（T5/T6a 正确窗口; 十点评估）', y=1.02)
    plt.tight_layout()
    plt.savefig(OUT, dpi=150, bbox_inches='tight')
    print(f'[t6-plot] -> {OUT}', flush=True)


if __name__ == '__main__':
    main()
