# E-S6-R3 T-S6-R3-Q0 评估报告：在线稳定帧身份 → 掩膜映射

**状态**：完成（2026-10-05）。本轮唯一执行项 = T-S6-R3-Q0（plan.md §12.8.9 三·附）。
**性质**：评估 + 实测验证（**不实现掩膜加载改造**；三方案不写死，交用户裁定决策 1）。
**代码基准**：插桩与比对代码提交 `6bfe7d4`；run 执行时 GS 工作树为 `5cb6f4d` + 未提交
插桩（原始 `gs_git.txt` 已随各 run 归档）。`scene/__init__.py`、`utils/frame_identity_probe.py`、
`train_slam.py` 在 run 后未再改动，运行态 = `6bfe7d4` 对应文件；`scripts/s6_run_online.py`
在 run 后仅追加了「finally 中写 raw 目录 `.gitignore`（忽略 `_logs/`）」这一非行为性改动，
不参与 train 命令构造；比对脚本 `scripts/s6_compare_frame_identity.py` 在生成最终三份
JSON 前已定稿。**不改判 H6、不重开阶段 6、不解锁阶段 7、不写入
`docs/paper_evidence.md`**；不改训练语义/相机几何/loss/densify；探针门控默认 OFF。

---

## 0. 摘要（供用户裁定决策 1/2/3）

1. **决策 1（帧标识键）**：推荐 **方案 (ii) RGB header stamp（float64 原值定点存储）**，
   **但仅在固定输入流口径下成立**——即评测使用「录制一次、逐位回放」的 derived bag 或
   离线 replay 路径（control 对：共同物理帧 340/340 键值完全一致，100%）。
   **在线 live 闭环下三种方案均不可复现**（live 对：header 仅 17.1% 完全一致、
   uid 仅 8.1%、共同物理帧覆盖率 25.2%、test 帧仅 1/61），**触发 §12.8.9 四·反事实 5**：
   轴二若坚持在线闭环评测，须回 §12.8.6/§12.8.9 重新裁定（例如改走离线 replay 口径并显式
   降低结论范围）。本轮实测依据见 §3–§5。
2. **决策 2（标注帧集合）**：给出确定性参考流上的 **61 帧候选清单**（240×320，附 header_ts
   与 npz SHA256，`s6_r3q0_frame_identity/annotation_candidates.csv`）与工作量估算：
   全序列口径人工标注约 **1–2 小时**；窗口内最小集（2–3 个评测窗口 × 每窗约 4 个 test 帧，
   共 8–12 帧）约 **10–25 分钟**。两口径对应关系见 §6。
3. **决策 3（第三方检测器）**：首选 **M-detector（hku-mars，GPLv2 学术免费，commit
   `0645dabe`）**——LiDAR 运动语义与本评测「动态」定义一致、可直接消费 FAST-LIVO2 同源
   话题、纯 CPU 不占 6GB 显存；次选 **Grounded-SAM（commit `126abe6`）** 做语义交叉验证/
   掩膜稠密化；**不建议单独使用 YOLO 系**（项目内 R-A1 试点已给出静止人 FP 反证）。
   本轮仅调研，未安装/运行检测器；依据见 §7。

---

## 1. 背景与阻塞项（B-1）

`_load_external_dynamic_mask`（`train_slam.py:270-293`）按 `kf{int(view_uid):06d}.png` 加载
固定掩膜；`frame_uid` 仅在 replay 路径赋值（`replay_bridge.py:234`），在线 `CameraProvider`
没有 `frame_uid`，相机只有 `uid=cam_id`（`scene/__init__.py:146`，摄入递增计数器）。因此
「固定人工掩膜 → 在线帧」缺少稳定身份键（plan §12.8.9 二·B-1）。

三条候选键（plan §12.8.9 二表）：
- (i) **传感器时间戳**：本管线无可用的 `cam.source_timestamp`，实测以 `cam.lidar_cloud_ts`
  （最近 LiDAR 点云时间，`CameraProvider` 绑定）代理；
- (ii) **RGB header stamp**：`cam.header_ts`（= `kf['header_ts']`，FAST-LIVO2 重写后的
  发布时间；E0-03）；
- (iii) **在在线路径补 `frame_uid` + 归档映射表**：以摄入序号 `uid` 为键。

本轮不实现掩膜加载，只验证三种键的跨 run 一致性。

---

## 2. 方法

### 2.1 插桩（门控默认 OFF）

新增 `utils/frame_identity_probe.py` 与 `CameraProvider` 挂点（`scene/__init__.py`）：
- 仅在 `train_slam.py --frame_identity_probe_path` 非空时构造（默认 `''` = OFF；
  `scripts/test_frame_identity_probe.py` 内含 CLI 默认值的 AST 断言）；
- 逐关键帧追加 JSONL：`uid / split / ts / header_ts / odom_header_ts / recv_ts /
  time_mode / lidar_cloud_ts / lidar_depth_dt / lidar_depth_bound / pose_t / image_md5 /
  queue_depth / ingest_wall`；
- 另记 `drop`（`stale` / `outlier` / `low_motion`）与 `flush`（队列刷除帧的 ts 列表）事件；
- 图像 MD5 作为**独立于三种键的物理帧身份基准**（同一 uint8 图像跨 run 逐位相同即同帧）；
- 探针只读取摄入线程已算出的值；`probe=None` 时零开销；写失败自禁用，不向摄入线程抛异常；
- 摄入逻辑语义不变（刷队列/陈旧门/位姿过滤路径重排仅为把 drop 记录移到锁外）。

### 2.2 run 规格（4 次 run；live 对、control 对各自内部同规格）

统一由 `scripts/s6_run_online.py` 执行：`--mode full --clock-mode sim --no-rviz
--frame-identity-probe --record-replay`，`measure_sec=120 / stabilize=10`；
`Dynamic01.bag`（sha256 `a32001be…d7f0`，175 s）；GS 侧 `window_size=32, test_every=8,
seed=0`；`min_pose_step_m=0.1 / min_pose_rot_deg=5.0`（CameraProvider 构造默认，未暴露
CLI）、`max_pose_step_m=2.0 / max_pose_rot_deg=45.0`、`lidar_depth_max_dt=0.1`。

```bash
# live 对（r3q0_run00X）：
python -B scripts/s6_run_online.py --run-id r3q0_run00X --mode full --clock-mode sim \
    --no-rviz --frame-identity-probe --record-replay
# control 对（r3q0_ctl00X，唯一差别 = 不启动 FAST-LIVO2 + 回放固定 derived bag）：
python -B scripts/s6_run_online.py --run-id r3q0_ctl00X --mode full --clock-mode sim \
    --no-rviz --frame-identity-probe --record-replay --no-livo \
    --derived-bag output/s6_iso/derived_w1.bag
```

完整 `train_slam.py` 命令、T0/T1、provenance 均在各 raw 目录的 `run_notes.md` /
`s6_run_meta.json` / `gs_git.txt` / `fastlivo2_git.txt` / `slam_cfg.json` 中。

| 对 | run id | 输入流 | FAST-LIVO2 | T0→T1→end (epoch) | 归档 |
|---|---|---|---|---|---|
| live | `r3q0_run001` / `r3q0_run002` | Dynamic01.bag 原始 bag | 同机开启 | 1791190139→149→283 / 1791190311→321→455 | `docs/stage6/s6_r3q0_run00{1,2}_raw_results/` |
| control | `r3q0_ctl001` / `r3q0_ctl002` | `output/s6_iso/derived_w1.bag`（146 s，录自 T-S6-6 w1） | **关闭**（`--no-livo`） | 1791190493→503→636 / 1791190658→668→802 | `docs/stage6/s6_r3q0_ctl00{1,2}_raw_results/` |

FAST-LIVO2 HEAD（两对 run 期间一致）：`b145cbdd5816176f2962036ce081d6c6cf2fcf9a`。
live 对用于覆盖生产路径（含 LVIO 重写 header）；control 对固定消息流，用于把「输入流
不确定性」与「摄入调度不确定性」分离。

另有一次 `r3q0_smoke`（25 s measure）仅作插桩冒烟验证（mapping 与 live 对同构，不参与判定）。

### 2.3 比对指标（脚本可重复运行）

`scripts/s6_compare_frame_identity.py`（含 `--selftest`）：
- 物理帧覆盖率 / Jaccard（以 image MD5）、test-only（`test_every=8`）覆盖率；
- 键唯一性：run 内碰撞键数（键→多个 MD5）；
- 跨 run：同一物理帧键值 **精确一致率**、时间差 `|Δ|` 分位、容差内占比、
  **50 ms 分桶同桶率**及分桶碰撞、**最近时间戳匹配（≤100 ms）后 MD5 命中率**；
- uid 漂移 `Δuid` 分布；同一物理帧位姿平移差（机制归因）。

复现命令：

```bash
python scripts/s6_compare_frame_identity.py \
  --probe docs/stage6/s6_r3q0_run001_raw_results/frame_identity_probe.jsonl \
  --probe docs/stage6/s6_r3q0_run002_raw_results/frame_identity_probe.jsonl \
  --labels live_run001 live_run002 \
  --out docs/stage6/s6_r3q0_frame_identity/live_pair.json
# control：ctl001/ctl002；cross：run001/ctl001（命令同上换文件）
```

---

## 3. 实测结果

### 3.1 单 run 摄入行为（120 s 测量窗）

| run | kept（train/test） | low_motion drop | 队列 flush | stale/outlier | kept 速率 | 摄入帧 MD5 唯一 |
|---|---|---|---|---|---|---|
| live run001 | 489（428/61） | 2211 | 174 | 0 / 0 | 3.36 Hz | 489/489 |
| live run002 | 483（423/60） | 2224 | 188 | 0 / 0 | 3.35 Hz | 483/483 |
| ctl run001 | 488（427/61） | 2241 | 169 | 0 / 0 | 3.34 Hz | 488/488 |
| ctl run002 | 489（428/61） | 2237 | 170 | 0 / 0 | 3.35 Hz | 489/489 |

输入 /rgb_img 约 19.7 Hz（145.5 s 内约 2874 条），**仅约 17% 成为相机**：约 77% 被
`low_motion` 策略门（步长 <0.1 m 或转角 <5°）丢弃，约 6% 在训练侧队列刷除时丢弃。
三方案在单 run 内均无键碰撞（1 ms 量化，`n_collision_keys=0`），即键在 run 内可唯一标识
帧；问题只出在跨 run。

### 3.2 live 对（生产路径）：跨 run 不可复现

| 指标 | sensor (lidar_cloud_ts) | header (RGB header stamp) | uid |
|---|---|---|---|
| 共同物理帧上精确一致 | 18/121 = **14.9%** | 21/123 = **17.1%** | 10/123 = **8.1%** |
| 时间差 / 漂移 | \|Δ\| 中位 3.0 ms、p90 11.0 ms、max 20.0 ms | 同左 | Δuid 中位 −2，\|Δ\|≤1 44.7%、≤2 74.0%、≤5 100% |
| 容差内占比 | ≤10 ms 89.3%、≤50 ms 100% | 同左 | — |
| 50 ms 定桶同桶率 | 81.0%（无桶碰撞） | 82.9%（无桶碰撞） | — |
| 最近时间戳（≤100 ms）匹配后 MD5 命中 | 98.4% | **100%** | — |
| 物理帧覆盖（run001→run002） | 123/489 = 25.2%；Jaccard 0.145；**test-only 1/61 = 1.6%** | 同左 | 同左 |
| 同一物理帧位姿差 | 中位 4.1 mm、p90 11.4 mm、max 38.1 mm | — | — |

结论：即使两 run 播同一 bag，**（a）哪些物理帧进入训练/测试集高度不一致（test 帧仅 1/61
重合）；（b）同一物理帧被 LVIO 重写的 header 时间戳不一致（中位 3 ms、最大 20 ms）；
（c）uid 因摄入漂移而不一致**。1 ms/10 ms 定点截断键在此抖动下不可用；50 ms 桶仍有约
17% 跨桶、且 250 ms 桶会出现同桶碰撞（40 键含多帧）。

### 3.3 control 对（固定消息流、无 LVIO）：header 键逐位可复现，覆盖率仍非确定

| 指标 | sensor | header | uid |
|---|---|---|---|
| 共同物理帧上精确一致 | 332/339 = **97.9%** | **340/340 = 100%** | 160/340 = 47.1% |
| 差异细节 | 2 帧无点云绑定（NaN）；7 帧最近点云绑定差 10–101 ms | 0 差异 | Δuid 中位 +1、max 3；\|Δ\|≤2 92.9% |
| 最近时间戳（≤100 ms）匹配后 MD5 命中 | 99.7% | 100% | — |
| 物理帧覆盖（ctl001→ctl002） | 340/488 = 69.7%；Jaccard 0.534；**test-only 19/61 = 31.1%** | 同左 | 同左 |
| 同一物理帧位姿差 | 中位/p90 = 0.0 m、max 44.8 mm | — | — |

结论：**固定流下 header stamp 是唯一 100% 可复现的键**；sensor 键受最近点云绑定影响有
约 2% 不稳定；uid 键在固定流下也只有 47% 一致（队列 flush + 位姿门联级造成）。同时，
**即使输入逐位相同，两 run 仍有 30% 的帧只出现在其中一次 run（test 帧 31% 覆盖）**——
评测帧集合本身不是确定性的（除非走离线 replay 的固定 keyframe 列表）。

### 3.4 live 与 control 的交叉（代表性检查）

`live_run001 ↔ ctl_run001`：共同物理帧 327 个（覆盖 live 的 66.9%，test 20/61=32.8%），
同一物理帧位姿差中位 ≈ 1.7e-8 m（**完全一致**），header 精确一致 15.3%、uid 53.0%。
即 derived 录制流覆盖 live 的三分之二、几何等价，可作为固定评测流的代表；差异集中在
LVIO 发布时序/摄入调度。

### 3.5 旁证（既有 run001/run002 loss_log，非本轮规格）

对旧 `s6_run001/002_raw_results/loss_log.csv` 的 40 个共同 `view_uid` 抽样，`view_ts`
（=header_ts）**无一个逐位一致**（uid0 差 0.6 ms、uid4 差 1.5 ms、uid19 差 113 ms），
与本轮 live 对结论同向；因旧 run 规格/代码不同，仅作旁证不计入判定。

---

## 4. 机制归因

1. **时间戳不可复现的来源是 LVIO 重写 header（E0-03）+ sim-clock 发布时序**：
   同一物理帧在 live 两 run 的 `header_ts/ts/odom_header_ts/recv_ts` 均不一致，
   `recv_ts` 最差（p90 20.9 ms、max 204.6 ms）。control 对（逐位相同消息流）header 差为 0，
   证明抖动来自实时重发布而非键本身。
2. **帧选择不可复现的来源是摄入调度，而非 VIO 几何**：同一物理帧的位姿差 live 中位仅
   4.1 mm、control 中位 0（p90 0），说明 FAST-LIVO2 对同一帧的位姿解算几乎确定；但
   `low_motion` 门跟随「上一个被保留帧」，一次队列 flush/时延差异会联级改变后续保留集合
   （现象：早期 uid 0/1 对齐，uid 2–24 只在 run001 出现，uid 25 起又对齐；uid 53 起整体
   漂移 1 帧；uid 56 起 train/test 归属也分歧）。
3. **sensor 键弱于 header 键**：live 中 121/123 帧 `lidar_cloud_ts == header_ts`（同源发布），
   但最近点云绑定时序受摄入影响；control 对出现 2 帧 NaN + 7 帧 10–101 ms 绑定差。
4. **uid 漂移幅度有限但非零**：live |Δuid|≤2 占 74%、≤5 占 100%；control ≤2 占 93%。
   即使归档 uid→ts 映射表，也因 ts 不确定而无法事后稳定对齐（键自身不可复现）。

---

## 5. 三方案对照与决策 1 推荐

| 方案 | live 闭环跨 run | 固定流（derived 回放/离线 replay） | run 内唯一性 | 结论 |
|---|---|---|---|---|
| (i) sensor（`lidar_cloud_ts`） | 精确一致 14.9%、覆盖 25.2%、test 1.6% | 97.9%（受点云绑定影响） | 无碰撞 | **不推荐**（被 (ii) 支配） |
| (ii) header stamp | 精确一致 17.1%、覆盖 25.2%、test 1.6% | **100%（340/340）** | 无碰撞（50 ms 桶有 17% 跨桶） | **固定流下推荐**；live 不可用 |
| (iii) uid + 映射表 | 精确一致 8.1%、覆盖 25.2% | 47.1%（抖动 ±1–3） | 无碰撞 | **不推荐**（run 内序号可用，跨 run 不可用） |

**推荐（决策 1 输入）**：
- 采用 **方案 (ii) RGB header stamp**，以 float64 原值（十进制全精度，不做 1 ms 截断）
  作为掩膜键，**并且把轴二评测改到固定输入流上执行**：录制一次 derived bag（或直接使用
  `--offline_replay_dir` 的 replay 记录，其 keyframe 列表由 manifest 固定），各 seed 评测
  回放同一流。此时掩膜的挂载目标逐位唯一，且评测帧集合可预先固定（B-2 可满足）。
- **若用户坚持「在线 live 闭环」评测**：三种方案**均不可用**（反事实 5 触发），须回
  §12.8.6/§12.8.9 重裁；不得用不稳定的标识强行挂载。
- 附带观察（非三方案内、供裁定参考）：图像 MD5 在本管线中跨 run 逐位稳定（同一物理帧
  live 对可匹配出 123 个完全相同 MD5），是唯一无条件可复现的物理身份；若用户愿开放
  第 4 种键（内容哈希 + 存在性/交集协议），可在 live 路径继续，但需另立预注册。

---

## 6. 决策 2：标注帧清单与工作量估算

**推荐参考流**：由于 live 的评测帧集合不可复现，标注集合必须定义在固定参考流上。候选清单
取自 control 参考录制 `output/s6/r3q0_ctl001/replay/`（488 关键帧，240×320），取
`idx % 8 == 0` 的 **61 个 test 帧**（与 `test_every=8` 的离线 replay 评测集一一对应）：

- 清单：`docs/stage6/s6_r3q0_frame_identity/annotation_candidates.csv`
  （列：`replay_idx / npz_path / header_ts / ts / image_hw / npz_sha256 / npz_bytes`）；
- 时间跨度：header_ts 1732437229.843 → 1732437374.164（约 144.3 s）；
- 分辨率：**240×320**（训练输入原生尺寸；掩膜 PNG 同尺寸、单通道、固定阈值归档）；
- 用户确认后，Q2 需导出 PNG + 记录掩膜 SHA256（本轮不导出、不标注）。

**与两口径的对应**：

| 口径 | 帧集合 | 数量（本参考流） |
|---|---|---|
| 全序列 | 全部 test 帧 | 61 |
| 窗口内 | 评测迭代时训练窗口 `[min_ts, max_ts]` 内的 test 帧 | 窗口 32 kept 帧 ≈ 9.5 s、约 4 个 test 帧/窗口；若在 3–5 个固定检查点评测，并集约 12–20 帧 |

**工作量估算**（labelme 多边形/笔刷 + 逐帧人工复核）：

| 方式 | 单帧 | 61 帧（全序列） | 8–12 帧（窗口内最小集） |
|---|---|---|---|
| 纯人工 | 45–90 s | **约 1–2 h**（含 QC） | **约 10–25 min** |
| 检测器预填 + 用户逐帧确认（需决策 3 检测器 + SAM/Grounded-SAM 稠密化） | 15–30 s | 约 15–30 min | 约 3–6 min |

**建议**：分两阶段——先做窗口内最小集（8–12 帧）以跑通 Q1 三列指标与多 seed 配对，再按需
扩到全序列 61 帧。Q1 必须先冻结「评测检查点/迭代号」，窗口内子集才能作为预注册帧集合。
若用户不接受以 control 录制为参考流，Q2 应先用同一命令重录一条专用参考流再生成清单
（流程与 SHA256 归档不变）。

---

## 7. 决策 3：第三方检测器调研（仅调研，未安装/未运行）

| 候选 | 类型/输入 | 输出 | 与本项目 LiDAR+RGB（MID-360 + 单目，RTX 3060 6 GB）契合度 | 许可/维护 | 主要风险 |
|---|---|---|---|---|---|
| **M-detector**（hku-mars，commit `0645dabe`，2025-06） | LiDAR 遮挡几何、逐点移动事件检测（Nature Communications 2023） | 逐点 dynamic 标签 / 帧级簇；附 IoU 评估脚本 | **高**：订阅 `/aft_mapped_to_init` + 配准点云（与 FAST-LIVO2 同源）；纯 CPU、无 GPU 显存占用；MID-360 FOV 配置（up 52/down −7）已有 | GPLv2，**仅学术免费** | 需在 D-01 调参（补充材料 §8）；输出为稀疏 LiDAR 点，转 2D 掩膜需 K/pose 投影+稠密化；工作树无 `/cloud_registered_body` 话题，需由 `/cloud_registered`+odom 派生 body 帧点云 |
| **Grounded-SAM**（IDEA-Research，commit `126abe6`，2024-09） | RGB 开放词表检测（GroundingDINO）+ 可提示分割（SAM）（arXiv 2401.14159） | 2D 框 + 掩膜 | 中：离线可跑；文本提示 `person` 即可；6 GB 需 EfficientSAM/MobileSAM 或小分辨率 | Apache-2.0 系（权重需逐项核对） | **语义 ≠ 运动**（静止人 FP，与 R-A1 YOLO 试点同风险）；ViT-H 显存/速度紧张；提示词/阈值须冻结 |
| Grounded-SAM-2（commit `b7a9c29`） | 开放词表检测 + SAM2 视频分割/跟踪 | 视频级掩膜链 | 中低：时间一致性更好但更重，6 GB 边缘 | Apache-2.0 系 | 同上语义风险 + 资源风险 |
| YOLOv8n-pose（项目内 R-A1 试点，`scripts/ra1_pilot_yolo.py`） | RGB 人检测 | 框/关键点，7–8 ms/帧 | 高（已集成、K 显存小） | Ultralytics 许可需注意 | **已有反证**：冻结口径 P=0.4706（失败线），FP 主体（6–7/9）是静止人语义错位 → 不能单独作为动态检测器 |
| 光流 RAFT（计划 R-A2 备选） | RGB 稠密光流 | 运动掩膜 | 中：无 GPU 训练冲突小 | BSD 系 | 需补偿相机自运动；弱纹理/静止人；非语义 |

**推荐（决策 3 输入）**：
1. **首选 M-detector** 作为轴二的第三方动态检测器：其检测量是「运动」而非「人」，与评测
   掩膜要表达的 dynamic 语义一致；直接消费本项目已有话题；CPU 运行不挤占 6 GB 训练显存；
   输出可经与渲染相同的 K/pose 投影成 2D 动态点集，与人工标注做 precision/recall/IoU
   对照（裁定 2「人工标注用于验证/校准检测器」）。须冻结 commit、参数与投影脚本，并处理
   body 帧点云派生。
2. **次选 Grounded-SAM** 做语义交叉验证与掩膜稠密化（尤其把 M-detector 的动态簇扩展成
   稠密 2D 掩膜）；固定 checkpoint/阈值，明确其静止人语义局限。若资源不足，可用
   EfficientSAM/MobileSAM 变体并登记偏差。
3. **不建议单独采用 YOLO 系**作为动态检测器（项目内已有反证）；可作为廉价语义旁路。
4. 附注：FAST-LIVO2 当前工作树声明了 `/dyn_obj{,_removed,_dbg_hist}` 发布器但**无发布
   调用**（已核查），不构成可用候选。

---

## 8. 反事实与停止条件核对

- **反事实 5（plan §12.8.9 四）**：live 闭环下三方案均不可跨 run 复现（§3.2/§5）→ **触发**。
  本报告不自行改口径，只提交证据与两个可选路径（固定流 (ii) / 另立内容哈希预注册）。
- 反事实 4（人工 vs 检测器一致性低时分别登记）：本轮未进入，标注/检测器属 Q2 启动后。
- 反事实 6（多 seed 相对差 >10%）：属 Q1 执行后判定，本轮不涉及。
- 停止条件：本轮为评估任务，无质量指标判定；run 均无 OOM/崩溃（GPU 峰值见归档）。

---

## 9. 验收标准自检（plan §12.8.9 三·附）

| 验收项 | 结果 |
|---|---|
| (a) 三方案跨 run 一致性有实测证据 | ✅ 4 次同规格 run（2 live + 2 control）+ 3 份比对 JSON，物理身份由图像 MD5 独立给定 |
| (b) 给出明确推荐方案（三选一或均不可用） | ✅ (ii) header stamp（固定流）；live 闭环「均不可用」 |
| (c) 不可复现方案给出差异量 | ✅ 精确一致率、Δts 分位、Δuid 分位、覆盖率、桶一致率、最近匹配率 |
| (d) 不改生产路径行为（门控默认 OFF） | ✅ 探针 `probe=None` 零开销；CLI 默认空；AST 测试；未改训练语义/相机几何/摄入时序；未实现掩膜加载 |
| 额外：比对脚本可重复运行 | ✅ `scripts/s6_compare_frame_identity.py`（`--selftest`），输入/输出 SHA256 随 JSON 归档 |
| 额外：最小可行性测试 | ✅ `scripts/test_frame_identity_probe.py`（探针 schema/默认 OFF/比对 selftest） |

**归档哈希（本次交付）**：

| 文件 | sha256 |
|---|---|
| `s6_r3q0_run001_raw_results/frame_identity_probe.jsonl` | `e7d59dd9b2d5cc12f5efd1d34f53a59555e876e55c4e3b3fb1d05f1ab3d6a31e` |
| `s6_r3q0_run002_raw_results/frame_identity_probe.jsonl` | `b50b83a6ac60f5fd434105b4ecf5ebb5e8c6f6770e5d44390a18925bcd4cc787` |
| `s6_r3q0_ctl001_raw_results/frame_identity_probe.jsonl` | `8d7255f0ef3885ebee80b9e5c4ccc2f86dcff93101927296f1620f677a997745` |
| `s6_r3q0_ctl002_raw_results/frame_identity_probe.jsonl` | `11c0b53b5031677fb9e7eb271b94199c62cf991e0c7acc0f3b6ca7c6705fbe44` |
| `s6_r3q0_frame_identity/live_pair.json` | `b85b2560bc2a9e3f34a7c19bea67efb14dc21b8c16e29ee377dd31ac2a0b770f` |
| `s6_r3q0_frame_identity/controlled_pair.json` | `f9f9935c3662c1028185e88d4af5fefc92b866dbc2089c16e38fe270b7e026d5` |
| `s6_r3q0_frame_identity/live_vs_controlled.json` | `7228eac0ffcf6f9ad7665d547cb8b4e250ecef5d03ec23c03e11f03080712dfe` |
| `s6_r3q0_frame_identity/annotation_candidates.csv` | 见随文件（逐行 npz_sha256） |

---

## 10. 边界与状态

- 本轮**未**实现掩膜加载改造、**未**标注、**未**安装第三方检测器；三方案不写死。
- 探针为诊断插桩（默认 OFF）；生产路径默认行为不变；不改 loss/densify/训练语义。
- 本报告不改变 H6（NOT PASSED）/阶段 6（已关闭未通过）/阶段 7（不解锁）；不入
  `paper_evidence.md`。
- **待用户裁定**：决策 1（帧标识键 + 是否接受固定流口径）、决策 2（标注帧集合与工作量）、
  决策 3（第三方检测器）。三项确认后 Q1/Q2/S 方可启动（plan §12.8.9 三）。
