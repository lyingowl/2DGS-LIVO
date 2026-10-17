#!/usr/bin/env python3
"""中期报告图表 v2（学术排版版）。

风格约定（参照 3DGS/2DGS/SplaTAM 等论文插图）：
  - 标题与结论写在报告正文的图题中，图内不放长句；子图仅标 (a)(b)…
  - 衬线中文字体（Noto Serif CJK SC）+ Times 风格英文/数字，字号 8–9 pt；
  - 图宽按单栏 8.6 cm / 双栏 17.8 cm 设计，同时输出 PDF（矢量）与 300 dpi PNG；
  - 定性图使用无缝图像网格，列标题在顶部，红框标出关注区域，PSNR 写在图像角落。
只读实验产物，只写本目录 v2/ 子目录。用法：
    python3 docs/midterm/figures/make_figures_v2.py
"""
import csv
import json
import os
import statistics
import tempfile

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.font_manager as fm  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402
from PIL import Image  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(HERE, "v2")
os.makedirs(OUT, exist_ok=True)
CM = 1 / 2.54
W1, W2 = 8.6 * CM, 17.8 * CM  # 单栏 / 双栏宽度


def P(*p):
    return os.path.join(ROOT, *p)


def load_json(*p):
    with open(P(*p), encoding="utf-8") as fh:
        return json.load(fh)


def read_csv(*p):
    with open(P(*p), encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


# ---------------------------------------------------------------- 字体与样式
def setup_style():
    cache = os.path.join(tempfile.gettempdir(), "midterm_fig_fonts")
    os.makedirs(cache, exist_ok=True)
    from fontTools.ttLib import TTCollection
    cjk = None
    for wt in ("Regular", "Bold"):
        dst = os.path.join(cache, f"NotoSerifCJKsc-{wt}.otf")
        if not os.path.exists(dst):
            for f in TTCollection(f"/usr/share/fonts/opentype/noto/NotoSerifCJK-{wt}.ttc").fonts:
                if f["name"].getDebugName(1) == "Noto Serif CJK SC":
                    f.save(dst)
                    break
        fm.fontManager.addfont(dst)
        cjk = cjk or fm.FontProperties(fname=dst).get_name()
    # 逐字形回退：英文/数字用 Liberation Serif（Times 等宽替代），汉字回退到思源宋体
    plt.rcParams.update({
        "font.family": ["Liberation Serif", cjk],
        "font.monospace": ["DejaVu Sans Mono", cjk],
        "mathtext.fontset": "stix",
        "font.size": 8,
        "axes.titlesize": 8,
        "axes.labelsize": 8,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 7,
        "axes.linewidth": 0.6,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.direction": "in",
        "ytick.direction": "in",
        "axes.unicode_minus": False,
        "legend.frameon": False,
        "savefig.dpi": 300,
        "pdf.fonttype": 42,
    })


# 低饱和、色盲友好的配色（Okabe–Ito 子集）
C = {"ours": "#D55E00", "blue": "#0072B2", "sky": "#56B4E9", "green": "#009E73",
     "yellow": "#E69F00", "gray": "#7F7F7F", "lgray": "#BDBDBD", "purple": "#CC79A7"}


def save(fig, name):
    for ext in ("pdf", "png"):
        fig.savefig(os.path.join(OUT, f"{name}.{ext}"), bbox_inches="tight", pad_inches=0.02,
                    facecolor="white")
    plt.close(fig)
    print("saved", name)


def panel_label(ax, s, x=-0.16, y=1.02):
    ax.text(x, y, s, transform=ax.transAxes, fontsize=9, fontweight="bold", va="bottom")


# ================================================================ 图：系统框图
def fig_system():
    """系统数据流图。模块、话题名与参数核对自 ros_bridge.py（话题、50 ms 同步）、
    scene/__init__.py（窗口 32、5 cm 体素去重、距离分层采样）、train_slam.py（损失、发布话题、动态体素 0.1 m）。"""
    fig = plt.figure(figsize=(W2, 10.6 * CM))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 180)
    ax.set_ylim(0, 106)
    ax.axis("off")
    K = "#333333"

    def box(x, y, w, h, title, sub="", fc="#FFFFFF", ec=K, lw=0.7):
        ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec=ec, lw=lw, zorder=2))
        if sub:
            ax.text(x + w / 2, y + h - 3.2, title, ha="center", va="center", fontsize=7, fontweight="bold", zorder=3)
            ax.text(x + w / 2, y + (h - 5.5) / 2, sub, ha="center", va="center", fontsize=5.8, zorder=3,
                    linespacing=1.35)
        else:
            ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=7, fontweight="bold", zorder=3)

    def group(x, y, w, h, title, fc):
        ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec="#888888", lw=0.6, ls=(0, (4, 2)), zorder=1))
        ax.text(x + 1.5, y + h - 1.5, title, ha="left", va="top", fontsize=7.5, fontweight="bold", zorder=3)

    def arr(p0, p1, color=K, ls="-"):
        ax.annotate("", xy=p1, xytext=p0, zorder=4,
                    arrowprops=dict(arrowstyle="-|>", lw=0.7, color=color, ls=ls, shrinkA=0, shrinkB=0,
                                    mutation_scale=7))

    def lab(x, y, s, ha="center", va="bottom", fs=5.6, color=K, **kw):
        ax.text(x, y, s, ha=ha, va=va, fontsize=fs, color=color, zorder=5, **kw)

    # ---------------- 传感器
    group(1, 52, 19, 52, "传感器", "#F5F5F5")
    box(2.5, 84, 16, 10, "RGB 相机", "30 Hz")
    box(2.5, 70, 16, 10, "LiDAR", "Mid-360\n10 Hz")
    box(2.5, 56, 16, 10, "IMU", "200 Hz")

    # ---------------- 前端
    group(23, 52, 22, 52, "前端", "#EAF2FA")
    box(24.5, 56, 19, 38, "FAST-LIVO2", "激光–惯性–视觉\n紧耦合里程计\n\nLIO 体素地图\nVIO 特征地图")
    for y in (89, 75, 61):
        arr((18.5, y), (24.5, y))

    # ---------------- ROS 话题
    lab(60, 99, "ROS 话题（世界系）", fs=6.2, style="italic")
    arr((43.5, 87), (78, 87)); lab(60.5, 87.7, "/cloud_registered  40 Hz", family="monospace", fs=5.3)
    arr((43.5, 69), (78, 69)); lab(60.5, 69.7, "/rgb_img  20 Hz", family="monospace", fs=5.3)
    arr((43.5, 63), (78, 63)); lab(60.5, 63.7, "/aft_mapped_to_init  20 Hz", family="monospace", fs=5.3)

    # ---------------- 后端
    group(76, 2, 103, 102, "后端：在线 2D 高斯建图（本文）", "#FDF2EA")
    box(78, 81, 22, 12, "点云队列", "异步接收")
    box(78, 60, 22, 12, "时间同步", "图像–位姿\n容差 50 ms")
    box(105, 81, 31, 12, "点云管理", "5 cm 体素去重、距离分层采样\n首帧初始化、增量扩展")
    box(105, 60, 31, 12, "关键帧管理", "滑动窗口 32 帧、位姿跳变过滤\n绑定稀疏 LiDAR 深度")
    arr((100, 87), (105, 87))
    arr((100, 66), (105, 66))
    box(142, 60, 32, 33, "2D 高斯面元地图", "中心 / 切向量 / 尺度\n不透明度 / 球谐颜色")
    arr((136, 87), (142, 87)); lab(139, 88, "插入", fs=5.3)

    box(105, 38, 31, 13, "可微面元光栅化", "渲染 RGB、深度、法线")
    box(142, 38, 32, 13, "损失函数", "L1 + SSIM、LiDAR 深度 Huber\n法线一致性、深度畸变正则")
    box(105, 19, 31, 13, "动态掩膜", "语义行人框 ∩ 光度残差", fc="#FFE6D2", ec=C["ours"], lw=1.1)
    box(142, 19, 32, 13, "优化与拓扑维护", "Adam；增密、剪枝、合并\n周期性不透明度重置")

    arr((120.5, 60), (120.5, 51)); lab(121.5, 55.5, "抽取训练帧", ha="left", va="center")
    arr((158, 60), (158, 51)); lab(159, 55.5, "高斯参数", ha="left", va="center")
    arr((136, 44.5), (142, 44.5))
    arr((112, 38), (112, 32)); lab(111, 35, "残差", ha="right", va="center")
    arr((136, 28), (146, 38)); lab(139.6, 34.5, "屏蔽", ha="right", va="center", fs=5.3)
    arr((158, 38), (158, 32)); lab(159, 35, "梯度", ha="left", va="center")
    # 参数更新回路（右侧走线）
    ax.plot([174, 177], [25.5, 25.5], color=K, lw=0.7, zorder=4)
    ax.plot([177, 177], [25.5, 76], color=K, lw=0.7, zorder=4)
    arr((177, 76), (174, 76))
    lab(178.4, 50, "参数更新", ha="center", va="center", rotation=90)

    # 输出
    box(78, 5, 22, 11, "动态体素", "0.1 m，超时过期")
    ax.plot([105, 89], [22, 22], color=K, lw=0.7, zorder=4)
    arr((89, 22), (89, 16)); lab(97, 22.7, "反投影", fs=5.3)
    ax.add_patch(Rectangle((105, 5), 69, 10, fc="#FFFFFF", ec=K, lw=0.7, zorder=2))
    lab(107, 10, "ROS 输出", ha="left", va="center", fs=6.5, fontweight="bold")
    for (x, y, t) in [(118, 12.3, "/slam_2dgs/render"), (145, 12.3, "/slam_2dgs/render_gt"),
                      (118, 7.6, "/slam_2dgs/lidar_overlay"), (145, 7.6, "/slam_2dgs/dynamic_voxels")]:
        lab(x, y, t, ha="left", va="center", family="monospace", fs=4.7)
    arr((100, 10), (105, 10))

    # 规划中的反馈
    ax.plot([78, 34], [8, 8], color=C["gray"], lw=0.7, ls=(0, (3, 2)), zorder=4)
    arr((34, 8), (34, 52), color=C["gray"], ls=(0, (3, 2)))
    lab(36, 30, "动态点反馈前端：\n点云过滤与历史地图清理\n（计划中）", ha="left", va="center", fs=5.8,
        color=C["gray"], linespacing=1.35)

    # 图例
    ax.add_patch(Rectangle((2, 20), 5, 3, fc="#FFE6D2", ec=C["ours"], lw=1.1))
    lab(8, 21.5, "本文动态处理模块", ha="left", va="center", fs=6)
    ax.plot([2, 7], [15, 15], ls=(0, (3, 2)), color=C["gray"], lw=0.8)
    lab(8, 15, "计划中、尚未实现", ha="left", va="center", fs=6)
    save(fig, "fig_system")


# ================================================================ 定性图
QUAL_DIR = P("output", "midterm_qual", "renders")


def fig_qual():
    """源：docs/midterm/figures/render_qual.py 的输出（output/midterm_qual/renders/）。
    模型：离线回放 run_003 第150–209帧，60 帧窗口，7000 次迭代，seed 0；无保护 vs 损失屏蔽。
    所示帧均为每 8 帧留出的测试视角（未参与训练）。"""
    rows = {r["kf"]: r for r in csv.DictReader(open(os.path.join(QUAL_DIR, "per_frame.csv")))}
    frames = ["181", "173"]
    # 关注区域框（像素坐标 x0,y0,x1,y1；对应行人经过后残影所在位置）
    roi = {"181": (25, 0, 125, 205), "173": (25, 0, 135, 200), "157": (0, 0, 95, 200)}
    cols = [("gt", "真实图像"), ("dmask", "动态掩膜"), ("base", "无保护"), ("mask", "损失屏蔽（本文）")]
    h_img = 240 / 320
    fig, axes = plt.subplots(len(frames), len(cols), figsize=(W2, W2 / len(cols) * h_img * len(frames) + 0.5 * CM))
    for i, kf in enumerate(frames):
        gt = np.asarray(Image.open(os.path.join(QUAL_DIR, f"{kf}_gt.png")).convert("RGB"))
        for j, (k, title) in enumerate(cols):
            ax = axes[i, j]
            if k == "dmask":
                m = np.asarray(Image.open(os.path.join(QUAL_DIR, f"{kf}_dmask.png"))) > 0
                img = (gt * 0.45).astype(np.uint8).copy()
                img[m] = (0.45 * gt[m] + 0.55 * np.array([213, 94, 0])).astype(np.uint8)
            else:
                img = np.asarray(Image.open(os.path.join(QUAL_DIR, f"{kf}_{k}.png")).convert("RGB"))
            ax.imshow(img)
            ax.set_xticks([])
            ax.set_yticks([])
            for s in ax.spines.values():
                s.set_visible(False)
            if k in ("base", "mask"):
                x0, y0, x1, y1 = roi[kf]
                ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="#E41A1C", lw=0.9))
                ps = float(rows[kf][f"psnr_static_{k}"])
                ax.text(316, 236, f"{ps:.2f} dB", ha="right", va="bottom", fontsize=6.5, color="white",
                        bbox=dict(fc="black", ec="none", alpha=0.55, pad=1.2))
            if i == 0:
                ax.set_title(title, fontsize=8, pad=3)
    fig.subplots_adjust(wspace=0.02, hspace=0.02)
    save(fig, "fig_qual_ghost")


# ================================================================ 检测
DET = [("光度残差", "output/stage3_eval/s3_1_residual_only.json"),
       ("稀疏深度", "output/stage3_eval/s3_2_depth_only.json"),
       ("残差+稀疏深度", "output/stage3_eval/s3_3_combined.json"),
       ("残差+稠密深度", "output/eb1/C-B1-2_eval_combined.json"),
       ("本文", "output/ea1/eval_2d_ea1_d5.json")]


def det_metrics():
    out = []
    for name, path in DET:
        d = load_json(path)
        p = d["pooled"]
        pr = p["tp"] / (p["tp"] + p["fp"])
        rc = p["tp"] / (p["tp"] + p["fn"])
        out.append((name, pr, rc, 2 * pr * rc / (pr + rc), d["static_frame_fp_pixels"]))
    return out


def fig_det_qual():
    """源：output/stage3_annotation/frames/kf*_rgb.{png,json}（人工框），
    output/stage3_eval/s3_masks/residual/（仅残差），output/ea1/yolo_masks/combined_d5/（本文）。"""
    frames = [180, 190, 250]
    cols = ["输入图像与人工标注", "光度残差", "本文"]
    fig, axes = plt.subplots(len(frames), 3, figsize=(W1 * 1.25, W1 * 1.25 / 3 * 0.75 * len(frames) + 0.4 * CM))
    per = {f["kf"]: f for f in load_json("output", "ea1", "eval_2d_ea1_d5.json")["per_frame"]}
    per_r = {f["kf"]: f for f in load_json("output", "stage3_eval", "s3_1_residual_only.json")["per_frame"]} \
        if "per_frame" in load_json("output", "stage3_eval", "s3_1_residual_only.json") else {}
    for i, kf in enumerate(frames):
        rgb = np.asarray(Image.open(P("output", "stage3_annotation", "frames", f"kf{kf:06d}_rgb.png")).convert("RGB"))
        ann = json.load(open(P("output", "stage3_annotation", "frames", f"kf{kf:06d}_rgb.json")))
        res = np.asarray(Image.open(P("output", "stage3_eval", "s3_masks", "residual", f"kf{kf:06d}.png"))) > 0
        ours = np.asarray(Image.open(P("output", "ea1", "yolo_masks", "combined_d5", f"kf{kf:06d}.png"))) > 0
        res = res[..., 0] if res.ndim == 3 else res
        ours = ours[..., 0] if ours.ndim == 3 else ours
        for j in range(3):
            ax = axes[i, j]
            if j == 0:
                ax.imshow(rgb)
                for s in ann["shapes"]:
                    (x0, y0), (x1, y1) = s["points"]
                    ax.add_patch(Rectangle((min(x0, x1), min(y0, y1)), abs(x1 - x0), abs(y1 - y0),
                                           fill=False, ec="#00C853", lw=1.0))
            else:
                m = res if j == 1 else ours
                img = (rgb * 0.4).astype(np.uint8).copy()
                img[m] = (0.4 * rgb[m] + 0.6 * np.array([213, 94, 0])).astype(np.uint8)
                ax.imshow(img)
                src = per_r if j == 1 else per
                if kf in src:
                    ax.text(316, 236, f"F1 {src[kf]['f1']:.2f}", ha="right", va="bottom", fontsize=6,
                            color="white", bbox=dict(fc="black", ec="none", alpha=0.55, pad=1.0))
            ax.set_xticks([])
            ax.set_yticks([])
            for s in ax.spines.values():
                s.set_visible(False)
            if i == 0:
                ax.set_title(cols[j], fontsize=7.5, pad=3)
    fig.subplots_adjust(wspace=0.02, hspace=0.02)
    save(fig, "fig_det_qual")


# ================================================================ 静态基线
def fig_static():
    s1 = load_json("output", "S1_1_static_baseline", "summary_r2.json")["seed_spread_heldout_psnr_iter1000"]
    s2 = load_json("output", "S2_1_sliding_window", "summary_s2.json")["window_summary"]
    fig, axes = plt.subplots(1, 2, figsize=(W1 * 1.3, 4.4 * CM), gridspec_kw={"width_ratios": [1, 1]})
    ax = axes[0]
    for i, (key, name) in enumerate([("W-C", "片段 A"), ("W-D", "片段 B")]):
        ps = s1[key]["psnrs"]
        jit = np.linspace(-0.12, 0.12, len(ps))
        ax.scatter(np.full(len(ps), i) + jit, ps, s=10, color=C["blue"], zorder=3, lw=0)
        ax.errorbar(i + 0.28, np.mean(ps), yerr=[[np.mean(ps) - min(ps)], [max(ps) - np.mean(ps)]],
                    fmt="o", ms=3, color="black", capsize=2, lw=0.7)
        ax.text(i + 0.36, np.mean(ps), f"Δ={s1[key]['range_db']:.2f}", fontsize=6, va="center")
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["片段 A\n(3 个种子)", "片段 B\n(5 个种子)"])
    ax.set_xlim(-0.5, 1.9)
    ax.set_ylabel("留出 PSNR / dB")
    panel_label(ax, "(a)", x=-0.3)

    ax = axes[1]
    w = 0.34
    a = [s2[k]["t5_static_mean_psnr1000"] for k in ("W-C", "W-D")]
    b = [s2[k]["s2_mean_psnr1000"] for k in ("W-C", "W-D")]
    x = np.arange(2)
    ax.bar(x - w / 2, a, w, color=C["lgray"], ec="black", lw=0.5, label="全部帧一次给出")
    ax.bar(x + w / 2, b, w, color=C["blue"], ec="black", lw=0.5, label="帧逐步进入窗口")
    for xi, (u, v) in enumerate(zip(a, b)):
        ax.text(xi, max(u, v) + 0.25, f"{v - u:+.2f}", ha="center", fontsize=6)
    ax.set_xticks(x)
    ax.set_xticklabels(["片段 A", "片段 B"])
    ax.set_ylim(15, 22)
    ax.set_ylabel("平均留出 PSNR / dB")
    ax.legend(loc="upper right", handlelength=1.2)
    panel_label(ax, "(b)", x=-0.3)
    fig.tight_layout(w_pad=1.2)
    save(fig, "fig_static_baseline")


# ================================================================ 保护策略
def fig_protection():
    d = load_json("output", "eb2", "eb2_quality_deltas.json")
    ann = load_json("output", "eb2", "floater_review_superseded_4arm", "annotation_summary.json")["arms"]
    arms = [("arm1", "损失屏蔽（本文）", C["ours"]), ("arm2", "软衰减", C["sky"]), ("arm3", "硬删除", C["blue"])]
    groups = [("整幅", None), ("静态", "gt_static"), ("未触及静态", "gt_static_untouched"), ("动态", "gt_dyn")]
    fig, axes = plt.subplots(1, 2, figsize=(W2, 4.6 * CM), gridspec_kw={"width_ratios": [1.6, 1]})
    ax = axes[0]
    x = np.arange(len(groups))
    w = 0.26
    for k, (a, lab, col) in enumerate(arms):
        v = [d["overall"][a]["psnr_test_delta"] if key is None else d["region_ann_psnr_delta"][a][key]
             for _, key in groups]
        ax.bar(x + (k - 1) * w, v, w, color=col, ec="black", lw=0.4, label=lab)
    ax.axhline(0, color="black", lw=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels([g[0] for g in groups])
    ax.set_ylabel("相对无保护的 ΔPSNR / dB")
    ax.legend(ncol=3, loc="lower center", bbox_to_anchor=(0.5, 1.0), handlelength=1.2, columnspacing=0.8)
    ax.set_ylim(-6.2, 1.0)
    panel_label(ax, "(a)", x=-0.13, y=1.06)

    ax = axes[1]
    cats = [("better", "改善", C["green"]), ("same", "持平", C["lgray"]), ("worse", "变差", C["ours"]),
            ("inconclusive", "无法判断", "#FFFFFF")]
    ys = np.arange(len(arms))[::-1]
    for y, (a, lab, _) in zip(ys, arms):
        cnt = ann[a]["counts"]
        tot = sum(cnt.values())
        left = 0
        for key, cl, col in cats:
            v = cnt[key] / tot
            ax.barh(y, v, left=left, color=col, ec="black", lw=0.4, height=0.6,
                    label=cl if y == ys[0] else None)
            if cnt[key] >= 2:
                ax.text(left + v / 2, y, str(cnt[key]), ha="center", va="center", fontsize=6)
            left += v
    ax.set_yticks(ys)
    ax.set_yticklabels([a[1] for a in arms])
    ax.set_xlim(0, 1)
    ax.set_xlabel("人工鬼影评判比例（18 帧）")
    ax.legend(ncol=4, loc="lower center", bbox_to_anchor=(0.4, 1.0), handlelength=1, columnspacing=0.6)
    panel_label(ax, "(b)", x=-0.42, y=1.06)
    fig.tight_layout(w_pad=1.5)
    save(fig, "fig_protection")


# ================================================================ 在线速度
ONLINE = [("depth_s1", "C1"), ("nodepth_s1", "C2"), ("nodepth_s2", "C3"), ("depth_s2", "C4")]


def fps_series(path):
    rows = [r for r in read_csv(path) if r.get("sample_source", "periodic") == "periodic"]
    return np.array([float(r["fps"]) for r in rows])


def fig_speed():
    """源：docs/stage6/s6_run00{1,2}_raw_results/fps_log.csv（早期版本）；
    output/s6/psnr_live_*/fps_log.csv 与 docs/research/psnr_online_20261016_artifacts/run_summary.csv（当前版本）。
    中位数/p10 以 run_summary.csv 与 s6_analysis.md 登记值为准（测量窗口定义见原报告）。"""
    rs = {r["run"]: r for r in read_csv("docs", "research", "psnr_online_20261016_artifacts", "run_summary.csv")}
    early = [("E1", 14.1, 11.0, 2197, "docs/stage6/s6_run001_raw_results/fps_log.csv"),
             ("E2", 14.4, 10.2, 2145, "docs/stage6/s6_run002_raw_results/fps_log.csv")]
    cur = [(lab, float(rs[f"psnr_live_{k}"]["fps_median"]), float(rs[f"psnr_live_{k}"]["fps_p10"]),
            float(rs[f"psnr_live_{k}"]["gpu_peak_mib"]), f"output/s6/psnr_live_{k}/fps_log.csv") for k, lab in ONLINE]
    allr = early + cur
    fig, axes = plt.subplots(1, 2, figsize=(W2, 4.6 * CM), gridspec_kw={"width_ratios": [1.7, 1]})
    ax = axes[0]
    data = [fps_series(P(r[4])) for r in allr]
    data = [v[v > 0] for v in data]
    pos = np.arange(len(allr))
    bp = ax.boxplot(data, positions=pos, widths=0.5, patch_artist=True, showfliers=False,
                    medianprops=dict(color="black", lw=0.8), whiskerprops=dict(lw=0.6),
                    capprops=dict(lw=0.6), boxprops=dict(lw=0.6))
    for i, b in enumerate(bp["boxes"]):
        b.set_facecolor(C["lgray"] if i < 2 else C["ours"])
        b.set_alpha(0.85)
    ax.axhline(20, color=C["blue"], lw=0.7, ls="--")
    ax.text(-0.4, 20.4, "图像输入 ≈20 Hz", fontsize=6, color=C["blue"], ha="left", va="bottom")
    ax.axhline(30, color="black", lw=0.7, ls=":")
    ax.text(-0.4, 30.4, "初始目标 30", fontsize=6, ha="left", va="bottom")
    ax.set_xticks(pos)
    ax.set_xticklabels([r[0] for r in allr])
    ax.axvline(1.5, color="#999999", lw=0.5)
    ax.text(0.5, 1.0, "早期版本", transform=ax.get_xaxis_transform(), ha="center", va="bottom", fontsize=7)
    ax.text(3.5, 1.0, "当前版本", transform=ax.get_xaxis_transform(), ha="center", va="bottom", fontsize=7)
    ax.set_ylabel("优化吞吐 / (次/s)")
    ax.set_ylim(0, 36)
    panel_label(ax, "(a)", x=-0.1, y=1.06)

    ax = axes[1]
    ax.bar(pos, [r[3] / 1024 for r in allr], color=[C["lgray"]] * 2 + [C["ours"]] * 4, ec="black", lw=0.4, width=0.6)
    ax.axhline(6.0, color="black", lw=0.7, ls=":")
    ax.text(5.3, 5.75, "显存上限 6 GB", fontsize=6, ha="right", va="top")
    ax.set_xticks(pos)
    ax.set_xticklabels([r[0] for r in allr])
    ax.set_ylim(0, 6.5)
    ax.set_ylabel("整卡显存峰值 / GiB")
    panel_label(ax, "(b)", x=-0.25, y=1.06)
    fig.tight_layout(w_pad=1.5)
    save(fig, "fig_speed")
    return allr


# ================================================================ 生命周期（遗忘）
def fig_lifecycle():
    A = ("docs", "research", "psnr_online_20261016_artifacts")
    lc = read_csv(*A, "frame_lifecycle.csv")
    fig, axes = plt.subplots(1, 2, figsize=(W2, 4.6 * CM), gridspec_kw={"width_ratios": [1, 1.25]})
    ax = axes[0]
    runs = [f"psnr_live_{k}" for k, _ in ONLINE]
    data = [[] for _ in range(3)]
    for s, key in enumerate(("first_psnr", "exit_psnr", "final_psnr")):
        data[s] = [float(x[key]) for x in lc if x["run"] in runs and x[key] not in ("", "nan")]
    bp = ax.boxplot(data, positions=[0, 1, 2], widths=0.45, patch_artist=True, showfliers=False,
                    medianprops=dict(color="black", lw=0.8), boxprops=dict(lw=0.6),
                    whiskerprops=dict(lw=0.6), capprops=dict(lw=0.6))
    for b, col in zip(bp["boxes"], [C["lgray"], C["green"], C["ours"]]):
        b.set_facecolor(col)
        b.set_alpha(0.8)
    for r, (k, lab) in zip(runs, ONLINE):
        med = [statistics.median([float(x[key]) for x in lc if x["run"] == r and x[key] not in ("", "nan")])
               for key in ("first_psnr", "exit_psnr", "final_psnr")]
        ax.plot([0, 1, 2], med, "-", color="#444444", lw=0.5, alpha=0.7, marker="o", ms=1.8)
    ax.set_xticks([0, 1, 2])
    ax.set_xticklabels(["首次入窗", "离开窗口", "运行结束"])
    ax.set_ylabel("同一图像的 PSNR / dB")
    panel_label(ax, "(a)", x=-0.2)

    ax = axes[1]
    tr = read_csv(*A, "fixed_test_trajectory.csv")
    xk, yk = "phase", "psnr_mean"

    def ph(s):  # "source_15" -> 15；final 用该行实际平均源时间 + 年龄近似不可得，取 last_source_sec
        return float(s.split("_")[1]) if s.startswith("source_") else None
    rs = {r["run"]: r for r in read_csv(*A, "run_summary.csv")}
    for (k, lab), col in zip(ONLINE, [C["blue"], C["sky"], C["green"], C["ours"]]):
        run = f"psnr_live_{k}"
        pts = []
        for x in tr:
            if x["run"] != run or x["cohort"] != "all_milestones_test_intersection":
                continue
            t = ph(x["phase"]) if x["phase"] != "final" else float(rs[run]["last_source_sec"])
            if t is not None:
                pts.append((t, float(x[yk])))
        pts.sort()
        ax.plot([p[0] for p in pts], [p[1] for p in pts], "-o", ms=2, lw=0.8, color=col, label=lab)
    ax.set_xlabel("回放进度 / s")
    ax.set_ylabel("固定早期留出帧 PSNR / dB")
    ax.legend(ncol=4, loc="upper right", handlelength=1.2, columnspacing=0.8)
    panel_label(ax, "(b)", x=-0.16)
    fig.tight_layout(w_pad=1.5)
    save(fig, "fig_lifecycle")
    return xk, yk


# ================================================================ 透明度修复
def _prune(run):
    rows = read_csv("output", "s6", run, "prune_log.csv")
    pts = [(int(r["iteration"]), int(r["n_after"])) for r in rows if r["kind"] == "densify_and_prune"]
    g = [r for r in rows if r["kind"] == "densify_and_prune" and int(r["iteration"]) == 3100][0]
    return pts, int(g["n_after"]) / int(g["n_before"])


def fig_opacity():
    fig, axes = plt.subplots(1, 2, figsize=(W2, 4.6 * CM), gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axes[0]
    ratios = {}
    for run, lab, col, ls in [("r3or_R0_s0", "原策略（重置值 0.01）", C["gray"], "-"),
                              ("r3or_R2_s0", "改进策略（重置值 0.1）", C["ours"], "-")]:
        pts, ratio = _prune(run)
        ax.plot([p[0] for p in pts], [p[1] / 1e4 for p in pts], ls, color=col, lw=1.0, label=lab)
    for run in ("r3or_R0_s0", "r3or_R0_s1", "r3or_R2_s0", "r3or_R2_s1"):
        ratios[run] = _prune(run)[1]
    ax.axvline(3000, color="black", lw=0.5, ls=":")
    ax.text(2950, ax.get_ylim()[1] * 0.96, "不透明度重置", fontsize=6, ha="right", va="top")
    ax.set_xlabel("迭代次数")
    ax.set_ylabel("高斯数量 / 万")
    ax.legend(loc="upper left", handlelength=1.4)
    panel_label(ax, "(a)", x=-0.12)

    ax = axes[1]
    tm = load_json("docs", "stage6", "s6_tm3_reset_check.json")["per_seed"]
    phases = [("pre_reset", "重置前"), ("post_prune", "剪枝后"), ("recovery", "恢复期"), ("final", "结束")]
    seed_keys = list(tm.keys())
    for si, sk in enumerate(seed_keys):
        a = [tm[sk][p]["median_psnr_reset001"] for p, _ in phases]
        b = [tm[sk][p]["median_psnr_reset01"] for p, _ in phases]
        ls = "-" if si == 0 else "--"
        ax.plot(range(4), a, ls, marker="s", ms=2.5, lw=0.9, color=C["gray"],
                label="原策略" if si == 0 else None)
        ax.plot(range(4), b, ls, marker="o", ms=2.5, lw=0.9, color=C["ours"],
                label="改进策略" if si == 0 else None)
    ax.set_xticks(range(4))
    ax.set_xticklabels([p[1] for p in phases])
    ax.set_ylabel("固定 21 帧 PSNR 中位数 / dB")
    ax.legend(loc="lower left", handlelength=1.4)
    panel_label(ax, "(b)", x=-0.25)
    fig.tight_layout(w_pad=2.5)
    save(fig, "fig_opacity_fix")
    return ratios


# ================================================================ 分区域质量
def fig_regions():
    def cols(fname):
        q = load_json("docs", "stage6", fname)["runs"]
        return [[q[k]["masked_rows"][c]["median"] for c in ("psnr_static", "psnr_dynamic", "psnr_full")]
                for k in ("human_s0", "human_s1")]
    after = np.array(cols("s6_r3q1c_three_columns_acceptance_rerun.json"))
    before = np.array(cols("s6_r3q1a_three_columns_acceptance.json"))
    fig, ax = plt.subplots(figsize=(W1, 4.6 * CM))
    x = np.arange(3)
    w = 0.36
    ax.bar(x - w / 2, before.mean(0), w, yerr=[before.mean(0) - before.min(0), before.max(0) - before.mean(0)],
           color=C["lgray"], ec="black", lw=0.4, capsize=1.5, error_kw=dict(lw=0.6), label="修复前")
    ax.bar(x + w / 2, after.mean(0), w, yerr=[after.mean(0) - after.min(0), after.max(0) - after.mean(0)],
           color=C["ours"], ec="black", lw=0.4, capsize=1.5, error_kw=dict(lw=0.6), label="修复后")
    for xi, v in zip(x + w / 2, after.mean(0)):
        ax.text(xi, v + 0.35, f"{v:.2f}", ha="center", fontsize=6)
    ax.set_xticks(x)
    ax.set_xticklabels(["静态区域", "动态区域", "整幅"])
    ax.set_ylabel("PSNR 中位数 / dB")
    ax.set_ylim(0, 20)
    ax.legend(loc="upper right", ncol=2, handlelength=1.2)
    fig.tight_layout()
    save(fig, "fig_regions")
    return before, after


# ================================================================ 文献对比
def fig_literature():
    """文献值：WildGS-SLAM arXiv 2504.03886；Gassidy arXiv 2411.15476；FGS-SLAM arXiv 2503.01109；
    Photo-SLAM arXiv 2311.16728；Spectral GS-SLAM（research_notes.md）。DynaGSLAM 数值未在仓库文档核实，未画。"""
    fig, axes = plt.subplots(1, 2, figsize=(W2, 5.0 * CM), gridspec_kw={"width_ratios": [1, 1.25]})
    ax = axes[0]
    bands = [(15, 24, "序列内留出", "#DCEAF6"), (25, 30, "训练视角", "#FBE7D5"), (31, 38, "离线精修", "#ECE3F1")]
    for lo, hi, lab, col in bands:
        ax.axhspan(lo, hi, color=col, zorder=0, lw=0)
        ax.text(0.02, hi - 0.5, lab, transform=ax.get_yaxis_transform(), fontsize=6, va="top", color="#444444")
    pts = [("WildGS-SLAM\n(单目, 离线)", 20.59, "o", C["gray"]),
           ("Gassidy\n(RGB-D 室内)", 24.5, "o", C["gray"]),
           ("本文 静态片段", 20.25, "*", C["ours"]),
           ("本文 动态序列\n静态区域", 17.20, "*", C["ours"])]
    for i, (lab, v, mk, col) in enumerate(pts):
        ax.scatter(i + 1, v, marker=mk, s=40 if mk == "*" else 18, color=col, ec="black", lw=0.4, zorder=3)
        ax.text(i + 1, v - 0.9, f"{v:.2f}", ha="center", va="top", fontsize=6)
    ax.set_xticks(range(1, len(pts) + 1))
    ax.set_xticklabels([p[0] for p in pts], fontsize=6)
    ax.set_xlim(0.4, len(pts) + 0.6)
    ax.set_ylim(13, 38)
    ax.set_ylabel("PSNR / dB")
    panel_label(ax, "(a)", x=-0.14)

    ax = axes[1]
    items = [("WildGS-SLAM 完整", 0.49, "整系统", "—"), ("WildGS-SLAM 快速", 8.71, "整系统", "—"),
             ("Photo-SLAM (Jetson)", 17.926, "跟踪", "Orin"), ("本文", 23.4, "建图迭代", "3060L 6G"),
             ("FGS-SLAM", 36, "整系统", "4090"), ("Spectral GS-SLAM", 40.14, "整系统", "—"),
             ("Photo-SLAM", 42.485, "跟踪", "4090")]
    y = np.arange(len(items))
    ax.barh(y, [i[1] for i in items], color=[C["ours"] if i[0] == "本文" else C["lgray"] for i in items],
            ec="black", lw=0.4, height=0.6)
    ax.set_xscale("log")
    for yi, it in zip(y, items):
        ax.text(it[1] * 1.12, yi, f"{it[1]:g}  [{it[2]}; {it[3]}]", va="center", fontsize=5.8)
    ax.set_yticks(y)
    ax.set_yticklabels([i[0] for i in items], fontsize=6.5)
    ax.set_xlim(0.3, 400)
    ax.set_xticks([0.5, 1, 2, 5, 10, 20, 50, 100])
    ax.set_xticklabels(["0.5", "1", "2", "5", "10", "20", "50", "100"])
    ax.minorticks_off()
    ax.set_xlabel("每秒次数（对数轴）")
    panel_label(ax, "(b)", x=-0.36)
    fig.tight_layout(w_pad=1.2)
    save(fig, "fig_literature")


# ================================================================ 表格数据导出（供正文表格使用）
def export_tables():
    rows = det_metrics()
    with open(os.path.join(OUT, "table_detection.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["方法", "精确率", "召回率", "F1", "静态帧误报像素"])
        for r in rows:
            w.writerow([r[0], f"{r[1]:.3f}", f"{r[2]:.3f}", f"{r[3]:.3f}", r[4]])
    q = list(csv.DictReader(open(os.path.join(QUAL_DIR, "per_frame.csv"))))
    t = [r for r in q if r["split"] == "test"]
    with open(os.path.join(OUT, "table_qual_heldout.csv"), "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["帧", "动态像素比例", "整幅_无保护", "整幅_屏蔽", "静态_无保护", "静态_屏蔽"])
        for r in t:
            w.writerow([r["kf"], f"{float(r['dyn_ratio']):.3f}"] +
                       [f"{float(r[k]):.2f}" for k in ("psnr_base", "psnr_mask", "psnr_static_base", "psnr_static_mask")])
    print("tables exported")


if __name__ == "__main__":
    setup_style()
    fig_system()
    fig_qual()
    fig_det_qual()
    fig_static()
    fig_protection()
    fig_speed()
    fig_lifecycle()
    fig_opacity()
    fig_regions()
    # fig_literature()  # 跨方法数值口径不一致，不再使用
    export_tables()
