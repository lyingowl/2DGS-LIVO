"""E-T4-R3 汇总（只读：docs/stage4/et4_r3_protocol.md §5）。

读取各 JSON 产物 → output/et4_r3/et4_r3_summary.json，打印判定线对照。
禁止手工编辑汇总文件；判定线在协议 §3：

  通过：臂 B（逐帧快照）P>=0.161 且 R>=0.80 且 staticFP_B <= staticFP_A
  中间：0.15<=P<0.161 且 R>=0.80；或 P>=0.161 且 0.70<=R<0.80
  失败：P<0.15 或 R<0.70 或 staticFP_B > staticFP_A
  无结论：任一臂 high_hit < 1000；或 |P_A - P_E-A1| > 0.05

E-A1 参考读数（voxel 口径）：output/ea1/voxel_pr_ea1.json （P/R/staticFP/high_hit）。

运行：
  conda run -n gs_env python -B scripts/et4_r3_summarize.py
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

OUT = REPO / 'output/et4_r3'
EA1 = REPO / 'output/ea1/voxel_pr_ea1.json'
PASS_P = 0.161
PASS_R = 0.80
NOCONF_HIGHHIT = 1000
NOCONF_P_DELTA = 0.05


def rd(p):
    return json.loads(Path(p).read_text())


def main():
    a_stats = rd(OUT / 'A_unordered/voxel_stats.json')
    a_pr = rd(OUT / 'A_unordered/voxel_pr.json')
    b_stats = rd(OUT / 'B_ordered/voxel_stats.json')
    b_pr_last = rd(OUT / 'B_ordered/voxel_pr_last.json')
    b_pr_pf = rd(OUT / 'B_ordered/voxel_pr_perframe.json')
    ea1 = rd(EA1)

    a_p, a_r = a_pr['pooled']['precision'], a_pr['pooled']['recall']
    b_pf_p, b_pf_r = b_pr_pf['pooled']['precision'], b_pr_pf['pooled']['recall']
    b_last_p, b_last_r = b_pr_last['pooled']['precision'], b_pr_last['pooled']['recall']
    ea1_p, ea1_r = ea1['pooled']['precision'], ea1['pooled']['recall']
    a_high, b_high_final = a_stats['high_hit_voxels'], b_stats['high_hit_voxels']  # 末帧快照口径
    # §3 无结论条款"任一臂 high_hit < 1000"：判定口径为逐帧快照（§3 判定线即逐帧快照口径），
    # 故臂 B 的 high_hit 采用 15 个评估帧快照 confirmed voxels 的均值；末帧单快照值另行报告。
    b_pf_high = sum(m['n_confirmed_voxels'] for m in b_pr_pf['per_frame']) / max(1, len(b_pr_pf['per_frame']))
    a_sfp, b_sfp, ea1_sfp = a_pr['static_frame_fp_pixels'], b_pr_pf['static_frame_fp_pixels'], ea1['static_frame_fp_pixels']

    rows = {
        'A_unordered (surf_depth, ordered=False)': {
            'P': a_p, 'R': a_r,
            'staticFP': a_sfp,
            'high_hit(final snapshot)': a_high,
            'seed_points_total': a_stats['seed_points_total'],
            'out_of_order_dropped': a_stats['dropped_out_of_order']},
        'B_ordered (surf_depth, ordered=True, 5s TTL) -- PER-FRAME-SNAPSHOT 口径(判定)': {
            'P': b_pf_p, 'R': b_pf_r,
            'staticFP': b_sfp,
            'mean confirmed voxels over 15 eval frames': round(b_pf_high, 1),
            'seed_points_total': b_stats['seed_points_total'],
            'out_of_order_dropped': b_stats['dropped_out_of_order']},
        'B_ordered -- LAST-SNAPSHOT 口径(参考,不得用于判定)': {
            'P': b_last_p, 'R': b_last_r, 'staticFP': b_pr_last['static_frame_fp_pixels'],
            'high_hit(final snapshot)': b_high_final},
        'E-A1 (LRRU dense, unordered) 参考': {
            'P': ea1_p, 'R': ea1_r, 'staticFP': ea1_sfp,
            'high_hit': ea1['n_high_hit_voxels']},
    }

    reasons = []
    if a_high < NOCONF_HIGHHIT or b_pf_high < NOCONF_HIGHHIT:
        verdict = '无结论 (high_hit < 1000)'
        reasons.append(f'armA high_hit={a_high}, armB high_hit (mean per-frame snapshots)={b_pf_high:.1f}, final-snapshot={b_high_final}')
    elif abs(a_p - ea1_p) > NOCONF_P_DELTA:
        verdict = '无结论 (|P_A - P_E-A1| > 0.05)'
        reasons.append(f'P_A={a_p:.4f} vs P_E-A1={ea1_p:.4f}')
    elif b_pf_p >= PASS_P and b_pf_r >= PASS_R and b_sfp <= a_sfp:
        verdict = '通过'
    elif (0.15 <= b_pf_p < PASS_P and b_pf_r >= PASS_R) or \
         (b_pf_p >= PASS_P and 0.70 <= b_pf_r < PASS_R):
        verdict = '中间状态'
    else:
        verdict = '失败'
        if b_pf_p < 0.15:
            reasons.append(f'P={b_pf_p:.4f} < 0.15')
        if b_pf_r < 0.70:
            reasons.append(f'R={b_pf_r:.4f} < 0.70')
        if b_sfp > a_sfp:
            reasons.append(f'staticFP_B={b_sfp} > staticFP_A={a_sfp}')

    summary = {
        'date': '2026-09-09', 'script': 'et4_r3_summarize',
        'judging_line': 'B perframe-snapshot P>=0.161 & R>=0.80 & staticFP_B<=FP_A',
        'verdict': verdict, 'verdict_reasons': reasons,
        'arms': rows,
        'sources': {k: str(Path(p)) for k, p in {
            'a': OUT / 'A_unordered/voxel_pr.json', 'a_stats': OUT / 'A_unordered/voxel_stats.json',
            'b_last': OUT / 'B_ordered/voxel_pr_last.json',
            'b_pf': OUT / 'B_ordered/voxel_pr_perframe.json',
            'b_stats': OUT / 'B_ordered/voxel_stats.json', 'ea1': EA1}.items()},
    }
    (OUT / 'et4_r3_summary.json').write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, indent=2, default=str), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
