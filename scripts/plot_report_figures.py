#!/usr/bin/env python3
"""生成报告用示意图（可复现脚本）。

图1  fig_detection_compare.png  动态检测方法对比（残差mask/稀疏depth/稠密depth/语义框+残差）
图2  fig_engineering_fixes.png  工程修复量化（录制链路 修复前后；在线 A/B 实测 FPS/显存）
图3  fig_maskedadam_loss.png    train_slam.py 开 MaskedAdam 在线运行 loss 曲线（现场 A/B）

数据来源：
- output/stage3_eval/s3_{1,2,3}_*.json          (S3.1/S3.2/S3.3 masked pool 评估)
- output/eb1/C-B1-2_eval_*.json, C-B1-4_voxel_metrics.json (E-B1 dense depth)
- output/ea1/ea1_summary.json, voxel_pr_ea1.json (E-A1 semantic)
- docs/paper_evidence.md 记录的 E-T4 体素 baseline (P=0.0923 R=0.9999)
- output/ab_measure/masked_{on,off}/loss_log.csv (2026-09-07 现场 150 iter A/B)
- 录制链路：run_002 审计 (docs/stage1/run002_cloud_truncation_rootcause.md),
  run_003 T0 验收 (docs/stage1/s1_1_full_protocol_history.md / run003_recording_protocol.md)
"""
import csv
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "figures")
os.makedirs(OUT, exist_ok=True)

for f in fm.fontManager.ttflist:
    if "Noto Sans CJK" in f.name:
        plt.rcParams["font.sans-serif"] = [f.name]
        break
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["font.size"] = 10


def load_json(p):
    with open(os.path.join(ROOT, p)) as fh:
        return json.load(fh)


def read_loss_csv(p):
    rows = []
    with open(os.path.join(ROOT, p)) as fh:
        for row in csv.DictReader(fh):
            try:
                rows.append((float(row["iteration"]), float(row["loss"])))
            except (KeyError, ValueError):
                pass
    return zip(*rows) if rows else ([], [])


# ── 图1：动态检测方法对比 ────────────────────────────────────────────────
s31 = load_json("output/stage3_eval/s3_1_residual_only.json")["pooled"]
s32 = load_json("output/stage3_eval/s3_2_depth_only.json")["pooled"]
s33 = load_json("output/stage3_eval/s3_3_combined.json")["pooled"]
eb1c = load_json("output/eb1/C-B1-2_eval_combined.json")["pooled"]
ea1c = load_json("output/ea1/eval_2d_ea1_d5.json")["pooled"]
eb1v = load_json("output/eb1/C-B1-4_voxel_metrics.json")["pooled"]
ea1v = load_json("output/ea1/voxel_pr_ea1.json")["pooled"]
et4_v = {"tp": 103943, "fp": 1022126, "fn": 11}  # paper_evidence.md E-T4
et4v = {
    "precision": et4_v["tp"] / (et4_v["tp"] + et4_v["fp"]),
    "recall": et4_v["tp"] / (et4_v["tp"] + et4_v["fn"]),
}
static_fp = {
    "S3.1 残差mask": 251782,
    "S3.2 稀疏depth门控": 815,
    "S3.3 残差+稀疏depth": 620,
    "E-B1 稠密depth+残差": 100161,
    "E-A1 语义框AND残差": 3886,
}

labels_2d = ["S3.1 残差mask", "S3.2 稀疏depth门控", "S3.3 残差+稀疏depth",
             "E-B1 稠密depth+残差", "E-A1 语义框AND残差"]
p_2d = [s31["precision"], s32["precision"], s33["precision"], eb1c["precision"], ea1c["precision"]]
r_2d = [s31["recall"], s32["recall"], s33["recall"], eb1c["recall"], ea1c["recall"]]
f1_2d = [s31["f1"], s32["f1"], s33["f1"], eb1c["f1"], ea1c["f1"]]

fig, axes = plt.subplots(1, 3, figsize=(15, 4.6))
x = range(len(labels_2d))
w = 0.27
ax = axes[0]
ax.bar([i - w for i in x], p_2d, w, label="2D Precision", color="#4c72b0")
ax.bar([i for i in x], r_2d, w, label="2D Recall", color="#dd8452")
ax.bar([i + w for i in x], f1_2d, w, label="F1", color="#55a868")
ax.set_xticks(list(x))
ax.set_xticklabels(labels_2d, rotation=20, ha="right")
ax.set_ylabel("比值")
ax.set_ylim(0, 1.0)
ax.set_title("(a) 2D 像素级 P/R/F1（15帧 pooled，含6静态帧）")
ax.legend(loc="upper left", fontsize=8)
for i, (p, r) in enumerate(zip(p_2d, r_2d)):
    ax.text(i - w, p + 0.02, f"{p:.2f}", ha="center", fontsize=7.5)
    ax.text(i, r + 0.02, f"{r:.2f}", ha="center", fontsize=7.5)

ax = axes[1]
v_labels = ["E-T4 baseline\n(残差3D)", "E-B1\n(稠密depth)", "E-A1\n(语义框AND残差)"]
v_p = [et4v["precision"], eb1v["precision"], ea1v["precision"]]
v_r = [et4v["recall"], eb1v["recall"], ea1v["recall"]]
x = range(3)
ax.bar([i - w / 2 for i in x], v_p, w, label="体素 Precision", color="#4c72b0")
ax.bar([i + w / 2 for i in x], v_r, w, label="体素 Recall", color="#dd8452")
ax.set_xticks(list(x))
ax.set_xticklabels(v_labels, fontsize=8.5)
ax.set_ylim(0, 1.1)
ax.set_title("(b) 时序体素命中后 P/R（half-life 诊断协议）")
ax.legend(loc="upper right", fontsize=8)
for i, (p, r) in enumerate(zip(v_p, v_r)):
    ax.text(i - w / 2, p + 0.03, f"{p:.3f}", ha="center", fontsize=8.5)
    ax.text(i + w / 2, r + 0.03, f"{r:.3f}", ha="center", fontsize=8.5)

ax = axes[2]
ks = list(static_fp.keys())
vals = list(static_fp.values())
colors = ["#8c8c8c"] * 4 + ["#2a9d8f"]
ax.bar(range(len(ks)), vals, 0.6, color=colors)
ax.set_xticks(range(len(ks)))
ax.set_xticklabels(ks, rotation=20, ha="right", fontsize=9)
ax.set_yscale("log")
ax.set_ylabel("静态帧误报像素 (log)")
ax.set_title("(c) 静态帧 FP 像素（越小越好）")
for i, v in enumerate(vals):
    ax.text(i, v * 1.15, f"{v:,}", ha="center", fontsize=8)
fig.suptitle("动态检测方法对比：残差mask / 深度门控 / 语义框AND残差（D-01 kf150-299, iter1000）", fontsize=12)
fig.tight_layout(rect=[0, 0, 1, 0.94])
fig.savefig(os.path.join(OUT, "fig_detection_compare.png"), dpi=160)
print("saved", os.path.join(OUT, "fig_detection_compare.png"))

# ── 图2：工程修复量化 ────────────────────────────────────────────────────
fig, axes = plt.subplots(1, 3, figsize=(15, 4.4))

ax = axes[0]
keys = ["点云流跨度 (s)", "dt<=0.3s 可用\n关键帧 (%)", "覆盖率\n(点云跨度/记录全长 %)"]
before = [143.79, 69.77, 82.5]
after = [174.82, 100.0, 100.0]
x = range(len(keys))
w = 0.35
ax.bar([i - w / 2 for i in x], before, w, label="run_002（修复前）", color="#c44e52")
ax.bar([i + w / 2 for i in x], after, w, label="run_003（修复后）", color="#4c72b0")
ax.set_xticks(list(x))
ax.set_xticklabels(keys, fontsize=9)
ax.set_ylabel("s / %")
ax.set_ylim(0, 200)
ax.set_title("(a) 录制链路6项修复前后（T0 验收）")
ax.legend(fontsize=8.5)
for i, (b, a) in enumerate(zip(before, after)):
    ax.text(i - w / 2, b + 3, f"{b:.1f}", ha="center", fontsize=8)
    ax.text(i + w / 2, a + 3, f"{a:.1f}", ha="center", fontsize=8)

ax = axes[1]
name = ["Adam 缺省", "MaskedAdam"]
mem = [1526, 1520]
ax.bar(range(2), mem, 0.5, color="#c44e52")
ax.set_xticks(range(2))
ax.set_xticklabels(name, fontsize=9.5)
ax.set_ylabel("峰值显存 (MiB)")
ax.set_ylim(1200, 1650)
ax.set_title("(b) 峰值显存（现场 A/B）")
for i, m in enumerate(mem):
    ax.text(i, m + 8, f"{m}", ha="center", fontsize=9)

ax = axes[2]
wall = [49.1, 46.6]
ax.bar(range(2), wall, 0.5, color="#4c72b0")
ax.set_xticks(range(2))
ax.set_xticklabels(name, fontsize=9.5)
ax.set_ylabel("端到端 wall time (s)")
ax.set_ylim(0, 60)
ax.set_title("(c) 端到端耗时（含bootstrap/评估, 150 iter）")
for i, t in enumerate(wall):
    ax.text(i, t + 1.2, f"{t:.1f}s", ha="center", fontsize=9)
fig.suptitle("工程修复量化：录制链路数据完整性 + 在线训练实测 FPS/显存（6项修复无逐项FPS存留，右侧为现场同协议A/B）",
             fontsize=11.5)
fig.tight_layout(rect=[0, 0, 1, 0.94])
fig.savefig(os.path.join(OUT, "fig_engineering_fixes.png"), dpi=160)
print("saved", os.path.join(OUT, "fig_engineering_fixes.png"))

# ── 图3：MaskedAdam 在线运行 loss 曲线 ─────────────────────────────────────
fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.2))
for (name, path, color, ls) in [
    ("Adam (2026-09-07 现场A/B)", "output/ab_measure/masked_off/loss_log.csv", "#c44e52", "-"),
    ("MaskedAdam (2026-09-07 现场A/B)", "output/ab_measure/masked_on/loss_log.csv", "#2a9d8f", "-"),
]:
    it, loss = read_loss_csv(path)
    axes[0].plot(it, loss, ls, color=color, label=name, linewidth=1.6)
axes[0].set_xlabel("iteration")
axes[0].set_ylabel("loss")
axes[0].set_title("(a) 现场 A/B：train_slam.py 开/关 MaskedAdam（150 iter）")
axes[0].legend(fontsize=8.5)
axes[0].grid(alpha=0.3)

for (name, path, color, ls) in [
    ("历史基线 Adam (07-01)", "output/exp_baseline/loss_log.csv", "#8c8c8c", "--"),
    ("历史 MaskedAdam (07-01)", "output/exp_masked_adam/loss_log.csv", "#8c8c8c", ":"),
]:
    it, loss = read_loss_csv(path)
    axes[1].plot(it, loss, ls, color=color, label=name, linewidth=1.4)
axes[1].set_xlabel("iteration")
axes[1].set_ylabel("loss")
axes[1].set_title("(b) 历史在线运行（07-01, 950/1670 iters 参照）")
axes[1].legend(fontsize=8.5)
axes[1].grid(alpha=0.3)
fig.suptitle("train_slam.py 开启 MaskedAdam 后的在线运行 loss 曲线（离线回放同一协议，kf201-232 窗）", fontsize=11.5)
fig.tight_layout(rect=[0, 0, 1, 0.93])
fig.savefig(os.path.join(OUT, "fig_maskedadam_loss.png"), dpi=160)
print("saved", os.path.join(OUT, "fig_maskedadam_loss.png"))

# ── 图4：在线实时（FAST-LIVO2 + rosbag play）A/B ──────────────────────────
ON = {"iters": 2280, "loss0": 0.2231, "loss1": 0.1473, "wall": 171.5, "mem": 2322}
OFF = {"iters": 2320, "loss0": 0.2123, "loss1": 0.1296, "wall": 158.7, "mem": 2380}
fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.3))
for (mode, color, tag) in [("off", "#c44e52", "Adam 缺省"),
                           ("on", "#2a9d8f", "MaskedAdam")]:
    it, loss = read_loss_csv(f"output/ab_online/{mode}/loss_log.csv")
    axes[0].plot(it, loss, "-", color=color, linewidth=1.5,
                 label=f"{tag}（{int(it[-1])} iter, 末 loss={loss[-1]:.3f}）")
axes[0].set_xlabel("iteration")
axes[0].set_ylabel("loss")
axes[0].set_title("(a) 在线实时运行 loss 曲线（FAST-LIVO2 + rosbag play 1x, Dynamic01.bag）")
axes[0].legend(fontsize=8.5)
axes[0].grid(alpha=0.3)

ax = axes[1]
x = [0, 1]
ax.bar([i - w for i in x], [ON["mem"], OFF["mem"]], w * 0.9, label="峰值显存 (MiB)", color="#dd8452")
ax2 = ax.twinx()
iou = [ON["iters"] / ON["wall"], OFF["iters"] / OFF["wall"]]
ax2.bar([i + w for i in x], iou, w * 0.9, label="训练吞吐 (iter/s)", color="#4c72b0", alpha=0.7)
ax.set_xticks(x)
ax.set_xticklabels(["MaskedAdam", "Adam 缺省"])
ax.set_ylabel("峰值显存 (MiB)", color="#dd8452")
ax2.set_ylabel("iter/s", color="#4c72b0")
ax.set_ylim(1600, 2700)
ax2.set_ylim(0, 20)
ax.set_title("(b) 显存与吞吐（实时在线同 bag 运行）")
for i, m in enumerate([ON["mem"], OFF["mem"]]):
    ax.text(i - w, m + 30, f"{m}", ha="center", fontsize=8.5, color="#dd8452")
for i, v in enumerate(iou):
    ax2.text(i + w, v + 0.4, f"{v:.1f}", ha="center", fontsize=8.5, color="#4c72b0")
h1, l1 = ax.get_legend_handles_labels()
h2, l2 = ax2.get_legend_handles_labels()
ax.legend(h1 + h2, l1 + l2, fontsize=8.5, loc="upper right")
fig.suptitle("MaskedAdam 在线实时 A/B（RTX 3060 Laptop 6GB; 2026-09-08 现场）", fontsize=11.5)
fig.tight_layout(rect=[0, 0, 1, 0.93])
fig.savefig(os.path.join(OUT, "fig_online_maskedadam_ab.png"), dpi=160)
print("saved", os.path.join(OUT, "fig_online_maskedadam_ab.png"))
