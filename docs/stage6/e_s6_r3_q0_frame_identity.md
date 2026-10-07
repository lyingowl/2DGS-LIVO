# E-S6-R3 T-S6-R3-Q0 评估报告（W-1~W-4 返工修订版）

**状态**：Q0 交付并经 review 复审（2026-10-05）；返工完成（2026-10-07）。
**性质**：评估 + 实测验证（**未实现掩膜加载改造**；三方案不写死，交用户裁定）。
**路线背景**：用户已裁定由「永久留出」改为「**序贯留出（prequential）**」主口径、
永久留出仅作诊断口径（plan §12.8.10.2）；掩膜挂载简化为**当次 run 内 `uid`**，
跨 run 稳定键不再作为阻塞项。
**代码基准**：插桩 `6bfe7d4`；首轮证据 `b5d5e68`；报告修订 `8744db1`；
**本轮返工 `a2d29a6`**（W-1~W-4 代码/工具）。run 执行态见各 raw 目录 `gs_git.txt`
（HEAD `5cb6f4d` + 未提交插桩；`scene/__init__.py`、`utils/frame_identity_probe.py`、
`train_slam.py` 在 run 后未改动；`s6_run_online.py` 仅追加非行为性 `.gitignore` 写入）。
**不改判 H6、不重开阶段 6、不解锁阶段 7、不写入 `docs/paper_evidence.md`**。

**本次返工对应关系**：

| 返工项 | 问题（review 2026-10-05） | 处理 |
|---|---|---|
| W-1 | 61 帧候选按 `idx%8==0`，与真实 split `(idx+1)%8` 命中 0/61 | 以**真实 provider** 重生成清单并逐帧断言（§6）；旧清单作废不追认 |
| W-2 | 1 ms 舍入被称 "exact"；覆盖率仅共同帧条件精度 | 统计三分离 + 全参考帧覆盖率（§2.3/§3）；"exact" 仅用于原值 |
| W-3 | 120 s 统计区间措辞、探针"零开销"、`scene:302` flushed 保留 | 新增区间统计脚本；措辞更正；默认路径不再保留 flushed 列表（§2.1/§3.1） |
| W-4 | 人工标注与检测器校准混用同一批帧 | 候选清单加 `role_proposed`（calibration/acceptance 互斥）；Q2 输出契约（§6/§7） |

---

## 0. 摘要（供用户裁定决策 1/2/3）

1. **决策 1（帧标识键）**：live 闭环三种现有键（header / LiDAR 时间戳代理 / uid）
   **跨 run 均不可复现**——接受为限定负结果（review 已确认；本报告 W-2 口径下 live
   header **原值一致 0/123**，量化 1 ms 后才 21/123）。
   **推荐路线**（review 决策 1）：**固定 keyframe manifest 的离线增量 replay**——
   以 manifest 的 `frame_uid = replay_index` 为主键（复用现有 `replay_bridge.py:234` 语义），
   把 `header_ts` 写入 manifest 作查找/审计字段；**固定 split、固定 seed 集合、固定
   摄入/评测预算**。该路线需 Planner 显式登记**范围变更**：只回答「固定前端输出下后端
   质量/遗忘」，**不支撑「真实在线闭环动态质量」**；若必须保留 live，须另立源身份/
   固定评测集任务。**不得**把「仅回放 derived bag」当作等价固定集合方案（control 对
   test 交集仅 19/61，48 个共同内容帧 train/test 身份变化）。
2. **决策 2（标注帧集合）**：W-1 修正清单 = 增量 replay 全序列 **61 帧**
   （frame_uid 7,15,…,487，逐帧断言均不在训练集；`annotation_candidates_incremental.csv`）；
   静态 replay 切片另有 4 帧（slice_start=456 冻结，`annotation_candidates_static.csv`）。
   并按 W-4 给出确定性 `role_proposed`：**21 帧校准 / 40 帧验收**（互斥，待用户确认）。
   工作量：全序列 61 帧人工标注约 **1–2 h**；8–12 帧工具链 pilot（取自验收子集）约
   **10–25 min**。全序列结论必须覆盖冻结全序列 test 集，不得以检测器结果补齐未标帧
   后合报 61 帧。
3. **决策 3（第三方检测器）**：仍推荐 **M-detector（hku-mars，commit `0645dabe`）为
   优先试验候选**，但**不得**在安装、运行、与人工标注校准前写成"已验证检测器"；
   须先冻结 motion 定义、时间对齐、坐标变换、z-buffer、body frame 对齐与**缺失像素
   有效域**（未投影/遮挡/无深度像素**不得默认为静态**）。Grounded-SAM 仅作标注辅助/
   语义交叉（语义≠运动）。人工校准帧与验收帧两套指标分别输出（§7）。

---

## 1. 背景与阻塞项（B-1，已被 route 变更降级）

`_load_external_dynamic_mask`（`train_slam.py:270-293`）按 `kf{int(view_uid):06d}.png`
加载掩膜；`frame_uid` 仅在 replay 路径赋值（`replay_bridge.py:234`），在线
`CameraProvider` 无此属性，只有摄入递增 `uid`（`scene/__init__.py:146`）。

序贯留出路线（§12.8.10.2）下：掩膜按**当次 run 内 `uid`** 挂载并归档 `uid→header_ts`
表；B-1「跨 run 稳定键」**降级解除**为 per-run 有效性断言。本报告保留的三键跨 run
实测仍作为路线裁定的证据基础（live 不可复现），并为「固定 manifest replay」方案提供
对照。

---

## 2. 方法

### 2.1 插桩（门控默认 OFF）与 W-3 更正

`utils/frame_identity_probe.py` + `CameraProvider` 挂点：
- 仅在 `--frame_identity_probe_path` 非空时构造（默认 `''` = OFF；AST 测试断言）；
- 逐关键帧 JSONL：`uid / split / ts / header_ts / odom_header_ts / recv_ts /
  time_mode / lidar_cloud_ts / lidar_depth_dt / lidar_depth_bound / pose_t /
  image_md5 / queue_depth / ingest_wall`，另有 `drop` / `flush` 事件；
- 图像 MD5 仅作**本样本内的物理帧对齐基准**（review P2：相同像素不必然是同一观测
  事件——重复发布/静止帧/相同曝光图像；不构成通用身份保证）；
- 筛选手势（刷队列到最新、陈旧门、位姿门）语义不变。

**W-3 措辞更正（照 review）**：
- 「零开销/不改摄入时序」改为：**默认不创建探针、筛选规则保留；启用时探针
  （逐帧 MD5 + JSONL 写、以及同时启用的 `ReplayRecorder` npz 落盘）的 CPU/IO 开销
  未独立量化**。本轮所有 run 均在「探针+录制」配置下运行，**没有**关闭诊断的匹配
  对照，因此 25.2% 覆盖率等数值**只能声明为该配置下的摄入非确定性**，不能外推到
  无诊断生产配置；
- 探针已加固：构造（含目录创建）与所有 record 路径的异常均自禁用、不逃逸；但不对
  外围 `CameraProvider` 代码作绝对「无异常」声明；
- `scene/__init__.py` 刷队列循环：**默认（无探针）不物化 `flushed` 列表**，行为与
  原始代码逐字一致；仅启用探针时保留被刷帧（供 `flush` 事件）。此前版本默认路径也
  会保留旧 kf 对象的行为已登记并修复；
- 统计区间：探针 JSONL 覆盖**全运行**（T0→SIGINT，约 145.3–145.8 s）；报告同时给出
  `[T1, T1+measure_sec]` 窗口子集（`probe_interval_stats.json`，§3.1）。

### 2.2 run 规格（4 次 run；live 对、control 对各自内部同规格）

统一由 `scripts/s6_run_online.py` 执行：`--mode full --clock-mode sim --no-rviz
--frame-identity-probe --record-replay`，`measure_sec=120 / stabilize=10`；
`Dynamic01.bag`（sha256 `a32001be…d7f0`，175 s）；GS 侧 `window_size=32, test_every=8,
seed=0`；`min_pose_step_m=0.1 / min_pose_rot_deg=5.0`（CameraProvider 构造默认）、
`max_pose_step_m=2.0 / max_pose_rot_deg=45.0`、`lidar_depth_max_dt=0.1`。

```bash
# live 对（r3q0_run00X）：
python -B scripts/s6_run_online.py --run-id r3q0_run00X --mode full --clock-mode sim \
    --no-rviz --frame-identity-probe --record-replay
# control 对（r3q0_ctl00X，唯一差别 = 不启动 FAST-LIVO2 + 回放固定 derived bag）：
python -B scripts/s6_run_online.py --run-id r3q0_ctl00X --mode full --clock-mode sim \
    --no-rviz --frame-identity-probe --record-replay --no-livo \
    --derived-bag output/s6_iso/derived_w1.bag
```

FAST-LIVO2 HEAD（run 期间）：`b145cbdd5816176f2962036ce081d6c6cf2fcf9a`。
完整命令、T0/T1、provenance 见各 raw 目录 `run_notes.md` / `s6_run_meta.json` /
`gs_git.txt` / `fastlivo2_git.txt` / `slam_cfg.json`。

### 2.3 比对指标（W-2 更正后；脚本可重复运行）

`scripts/s6_compare_frame_identity.py`（`--selftest`）：
- **物理帧覆盖**：共同 image MD5 / 参考帧、Jaccard、test-only；
- **run 内键唯一性**：raw 与各量化精度的碰撞键数（键→多个 MD5）；
- **跨 run 三种统计（分离输出）**：
  1. `raw_exact_equal`：**未舍入**原值相等（float/int 严格 `==`）；
  2. `quantized_equal_{1ms,10ms,50ms}`：定点量化后相等，字段内显式写明
     `floor(v/q+0.5)*q` 与精度标签；**"exact" 不得用于此列**；
  3. `raw_tolerance_within_{exact,1e-6s,1e-3s,1e-2s,5e-2s}`：原值 `|Δ|` 容差；
- **全参考帧覆盖率**（W-2/review P2）：`nearest_match_100ms` 遍历**全部**参考帧，
  报告 `coverage_of_all_reference_frames`、`precision_among_keyed`、
  `n_no_frame_within_max_delta`、`n_ambiguous`、`n_wrong_physical`；
- **split 身份变化**：共同物理帧中 train/test 归属不同的数量；
- uid：raw exact、漂移分位、`exact_uid` 全参考帧覆盖率。

复现命令：

```bash
python scripts/s6_compare_frame_identity.py \
  --probe docs/stage6/s6_r3q0_run001_raw_results/frame_identity_probe.jsonl \
  --probe docs/stage6/s6_r3q0_run002_raw_results/frame_identity_probe.jsonl \
  --labels live_run001 live_run002 \
  --out docs/stage6/s6_r3q0_frame_identity/live_pair.json
python scripts/s6_frame_identity_interval_stats.py \
  --probe <probe> --meta <s6_run_meta.json> ... \
  --out docs/stage6/s6_r3q0_frame_identity/probe_interval_stats.json
```

---

## 3. 实测结果（W-2 口径）

### 3.1 单 run 摄入行为与统计区间（W-3）

| run | kept 全 JSONL | kept 在 `[T1,T1+120s]` | low_motion | 队列 flush | 全 JSONL 跨度 | 窗口跨度 |
|---|---|---|---|---|---|---|
| live run001 | 489（428/61） | **396** | 2211 | 174 | 145.3 s | 119.4 s |
| live run002 | 483（423/60） | **391** | 2224 | 188 | 145.3 s | 118.9 s |
| ctl run001 | 488（427/61） | **393** | 2241 | 169 | 145.8 s | 118.7 s |
| ctl run002 | 489（428/61） | **395** | 2237 | 170 | 145.8 s | 118.7 s |

输入 /rgb_img 约 19.7 Hz；约 77% 输入帧被 `low_motion` 策略门丢弃、约 6% 在训练侧
队列刷除时丢弃；三方案 raw 与各量化精度在单 run 内均**无键碰撞**
（`n_collision_keys=0`），即键在 run 内可唯一标识帧。**上述 kept 计数为探针+录制
启用配置下的全运行值**（review P2 限制，见 §2.1）。

### 3.2 live 对（生产路径，`r3q0_run001 → r3q0_run002`）

物理帧：matched 123/489 = **25.2%**（Jaccard 0.145）；**test-only 1/61 = 1.6%**；
共同帧中 **30/123 的 train/test 身份不同**；同一物理帧位姿差中位 4.09 mm、p90 11.4 mm、
max 38.1 mm。

| 指标 | sensor（`lidar_cloud_ts` 代理） | header（RGB header stamp） | uid |
|---|---|---|---|
| **raw_exact_equal（原值）** | **0/121 = 0.0%** | **0/123 = 0.0%** | 10/123 = 8.1% |
| quantized 1 ms | 14.9% | 17.1% | — |
| quantized 10 ms | 58.7% | 58.5% | — |
| quantized 50 ms | 84.3% | 85.4% | — |
| raw tolerance ≤1 ms | 30.6% | 30.9% | — |
| raw tolerance ≤10 ms | 86.8% | 87.0% | — |
| raw tolerance ≤50 ms | 100% | 100% | — |
| \|Δ\| 中位 / p90 / max | 3.34 / 10.27 / 20.09 ms | 3.34 / 10.29 / 20.09 ms | Δuid 中位 −2；\|Δ\|≤1 44.7%、≤2 74.0%、≤5 100% |
| **nearest≤100 ms 全参考帧覆盖率** | **24.7%**（121/489） | **25.2%**（123/489） | exact-uid 全参考帧覆盖 2.0%（10/489） |
| nearest 细分 | no_frame 121、ambiguous 6、wrong 239 | no_frame 120、ambiguous 6、wrong 240 | — |

### 3.3 control 对（固定消息流、无 LVIO，`ctl001 → ctl002`）

物理帧：matched 340/488 = **69.7%**（Jaccard 0.534）；**test-only 19/61 = 31.1%**；
共同帧中 **48/340 的 train/test 身份不同**；同一物理帧位姿差中位/p90 = 0、max 44.8 mm。

| 指标 | sensor | header | uid |
|---|---|---|---|
| **raw_exact_equal（原值）** | 332/339 = **97.9%**（2 帧缺键） | **340/340 = 100%** | 160/340 = 47.1% |
| quantized 1 ms / 10 ms / 50 ms | 97.9% / 97.9% / 98.8% | 100% / 100% / 100% | — |
| raw tolerance ≤1 ms / ≤10 ms / ≤50 ms | 97.9% / 97.9% / 99.1% | 100% / 100% / 100% | — |
| \|Δ\| 中位 / p90 / max | 0 / 0 / 100.6 ms | 0 / 0 / 0 | Δuid 中位 +1；\|Δ\|≤2 92.9% |
| **nearest≤100 ms 全参考帧覆盖率** | **69.1%**（337/488） | **69.7%**（340/488） | exact-uid 全参考帧覆盖 32.8%（160/488） |
| nearest 细分 | no_frame 72、ambiguous 0、wrong 77 | no_frame 72、ambiguous 0、wrong 76 | — |

**结论**：固定消息流下 **header 原值 100% 可复现**（"逐位"仅在此限定下成立），
sensor 代理受最近点云绑定影响约 2% 不稳定，uid 仅 47%；但**即使输入逐位相同，
两次 run 的物理帧集合仍只有 69.7% 重合（test 帧 31.1%）**——**header 键稳定 ≠ 评测
集合稳定**（review P1）。评测集合的确定性只能由**固定 manifest/offline replay 的
确定性帧列表**保证，不能由回放 derived bag 保证。

### 3.4 live 与 control 交叉（代表性检查）

`live_run001 ↔ ctl_run001`：共同物理帧 327/489 = 66.9%（test 20/61 = 32.8%），
同一物理帧位姿差中位 ≈ 1.7e-8 m，header raw exact 0/327（量化 1 ms 15.3%）、
uid raw exact 52.9%。即 derived 录制流覆盖 live 的三分之二、几何等价；差异集中在
LVIO 发布时序/摄入调度。

### 3.5 旁证（既有 run001/run002 loss_log，非本轮规格）

旧 `s6_run001/002_raw_results/loss_log.csv` 的 40 个共同 `view_uid` 抽样中
`view_ts`（= header_ts）**无一个原值一致**（uid0 差 0.6 ms、uid19 差 113 ms），
与本轮 live 对同向；旧 run 规格/代码不同，仅作旁证。

---

## 4. 机制归因

1. **时间戳不可复现的来源是 LVIO 重写 header（E0-03）+ sim-clock 发布时序**：
   同一物理帧在 live 两 run 的 `header_ts/ts/odom_header_ts/recv_ts` 原值均不一致
   （`recv_ts` 最差，p90 20.9 ms、max 204.6 ms）。control 对（逐位相同消息流）header
   原值差为 0，证明抖动来自实时重发布而非键本身。
2. **帧选择不可复现的来源是摄入调度，而非 VIO 几何**：同一物理帧位姿差 live 中位
   4.1 mm、control 中位 0（p90 0）。但 `low_motion` 门跟随「上一个被保留帧」，一次
   队列 flush/时延差异会联级改变后续保留集合，且 `test_every` 计数基于保留序，
   导致 test 集合也不可复现（live test 交集仅 1/61）。
3. **sensor 键是 LiDAR 最近点云绑定代理**（review P2）：不是 RGB 源消息时间戳；
   control 对出现 2 帧缺键 + 7 帧绑定差 10–101 ms。本结果能否定该代理键，不能否定
   未来保留 RGB 源时间戳/源消息 ID 的路线（那需要前端契约改造，属另一任务）。
4. **uid 漂移幅度有限但非零**：live |Δuid|≤2 占 74%、≤5 占 100%；control ≤2 占 93%。
   在固定 manifest replay 中 `frame_uid = replay_index` 是确定性索引，与在线 uid
   的失败不矛盾。

---

## 5. 三方案对照与决策 1 推荐（按 review 决策边界修订）

| 方案 | live 闭环跨 run | 固定消息流（control） | run 内唯一性 | 结论 |
|---|---|---|---|---|
| (i) sensor（LiDAR 绑定代理） | 原值 0/121；全参考帧 nearest 覆盖 24.7% | 原值 97.9% | 无碰撞 | 不推荐为跨 run 键（代理语义且约 2% 不稳定） |
| (ii) header stamp | 原值 0/123；量化 1 ms 17.1%；全参考帧 nearest 覆盖 25.2% | 原值 340/340 | 无碰撞 | 固定 manifest 下可作**审计/查找字段** |
| (iii) uid | 原值 8.1%；exact-uid 全参考帧覆盖 2.0% | 原值 47.1% | 无碰撞 | 在线跨 run 不可用；固定 manifest 下改用 `replay_index` |

**推荐（决策 1 输入）**：
- **固定 keyframe manifest 的离线增量 replay**：单条冻结录制 + 完整 SHA256 + 固定
  split + 固定 seed 集合 + 预先指定摄入/评测预算；**主键用 manifest
  `frame_uid = replay_index`**（复用现有 replay 代码语义），`header_ts` 写入 manifest
  作为查找/审计字段；掩膜键可用 `frame_uid`，无需另发明主键。
- **live 闭环三方案均不可用**（反事实 5 触发/已确认）。若研究目的必须保留 live，
  须另立「源身份/固定 holdout」任务，Q0 未解决它。
- **不得**把「仅回放 derived bag」当作等价固定集合方案（test 交集 19/61、48 帧
  train/test 身份变化）。改走 replay 需 Planner 明确登记**降低在线闭环结论范围**。
- Q0 测试的是 live 摄入 uid **与** live 三键，不是固定 manifest replay 的
  `replay_index`；不能把前者失败外推为后者不可用（review 修正）。

---

## 6. 决策 2：修正后的标注帧清单与工作量（W-1 + W-4）

### 6.1 真实 split 规则与重生成（W-1）

旧清单 `annotation_candidates.csv`（`idx%8==0`）与真实 test 规则命中 **0/61**，已**作废**
（不通过事后替换 split 追认）。新清单由 `scripts/s6_gen_annotation_candidates.py`
以**真实 `ReplayCameraProvider`**（CPU stub 替代相机，pose 过滤禁用）驱动生成：

- **增量 replay**（`replay_bridge.py:394`）：`(replay_idx + 1) % test_every == 0`
  → `frame_uid = 7,15,23,…,487`，共 **61 帧**；
- **静态 replay**（`:341`）：`train_slice = cameras[-window_size:]`，
  **slice_start = 456 冻结**，切片内 `(i+1)%8==0` → `frame_uid = 463,471,479,487`，
  共 **4 帧**；
- **逐帧断言**：每个候选帧的 `frame_uid` 均不出现在训练集（增量 61/61、静态 4/4
  `assertion_not_in_train=1`）；断言与预期集合逐项相等（provider 输出 == 规则预测）；
- 全量 **488 关键帧 inventory**（`replay_keyframe_inventory.csv`，含逐帧
  `header_ts / ts / image_hw / npz_sha256`）便于冻结核对。

| 清单 | 帧数 | frame_uid | SHA256 | 备注 |
|---|---|---|---|---|
| `annotation_candidates_incremental.csv` | 61 | 7…487 step 8 | `924265d1…c8d9` | 主口径（推荐 route） |
| `annotation_candidates_static.csv` | 4 | 463,471,479,487 | `130cf6d9…512a` | slice_start=456 |
| `replay_keyframe_inventory.csv` | 488 | 0…487 | `53fa788c…8a3a` | 冻结录制审计 |
| `annotation_candidates_meta.json` | — | — | `8fe3fc68…9e0b` | 规则/断言/哈希 |

分辨率 **240×320**（训练输入原生尺寸）。参考录制：`output/s6/r3q0_ctl001/replay/`
（488 帧，manifest sha256 见 meta）；用户确认后可将其复制到冻结位置。

### 6.2 校准/验收分离（W-4）

候选清单含确定性 `role_proposed`（互斥、覆盖全时间轴）：
- **calibration**：位置 `pos % 3 == 0` 的 21 帧（增量清单）；
- **acceptance**：其余 40 帧（增量清单）。

规则：检测器参数/提示词/稠密化规则**只允许**在 calibration 帧上选择；最终 P/R/IoU
与质量结论**只允许**在 acceptance 帧上报告；两套指标分别输出，并报告共同有效域
（人工与检测器都定义掩膜的像素集合）与像素占比。此前「同一 61 帧调参并验收」的
做法禁止。该划分是**建议**，最终以用户裁定为准（可将两组重新指定，但必须互斥）。

### 6.3 工作量估算

| 方式 | 单帧 | 61 帧（全序列） | 8–12 帧（工具链 pilot，取自 acceptance） |
|---|---|---|---|
| 纯人工 | 45–90 s | **约 1–2 h**（含 QC） | **约 10–25 min** |
| 检测器预填 + 用户逐帧确认 | 15–30 s | 约 15–30 min | 约 3–6 min |

**建议**：先做 8–12 帧 pilot 跑通 Q1 三列指标与多 seed 配对；**全序列结论必须覆盖
冻结全序列 test 集**（61 帧），不得只用 pilot 子集或检测器补齐未标帧后称"全序列"。
Q1 必须先冻结评测检查点/迭代号、窗口范围与预算，不得随结果选帧。

---

## 7. 决策 3：第三方检测器（调研，未安装/未运行；含 review 附加约束）

| 候选 | 类型/输入 | 与本项目（MID-360+单目/3060 6 GB） | 许可/维护 | 主要风险 |
|---|---|---|---|---|
| **M-detector**（hku-mars，`0645dabe`，2025-06） | LiDAR 遮挡几何、逐点移动事件（Nature Comm. 2023） | 高：订阅 `/aft_mapped_to_init` + 配准点云；纯 CPU 不占显存；MID-360 FOV 配置已有 | GPLv2，**仅学术免费** | 需调参；输出稀疏 LiDAR 点→2D 掩膜需投影+稠密化；当前工作树无 `/cloud_registered_body`，需派生 body 帧 |
| **Grounded-SAM**（IDEA-Research，`126abe6`） | RGB 开放词表检测（GroundingDINO）+ 分割（SAM） | 中：离线可跑；6 GB 需 EfficientSAM/MobileSAM | Apache-2.0 系 | **语义≠运动**（静止人 FP）；提示词/阈值须冻结 |
| Grounded-SAM-2（`b7a9c29`） | 开放词表检测 + SAM2 视频分割 | 中低：更重，6 GB 边缘 | Apache-2.0 系 | 同上 + 资源 |
| YOLOv8n-pose（项目内 R-A1 试点） | RGB 人检测，7–8 ms/帧 | 高（已集成） | Ultralytics 许可 | 已有反证：P=0.4706（失败线），FP 主体为静止人语义错位 |
| 光流 RAFT（计划 R-A2 备选） | RGB 稠密光流 | 中 | BSD 系 | 相机自运动/弱纹理/静止人；非语义 |

**推荐（决策 3 输入）**：M-detector 作为**优先试验候选**；Grounded-SAM 作为标注辅助
与语义交叉；不建议单独用 YOLO。**采纳前必须完成**（review 决策 3 附加要求）：
1. **冻结检测契约**：motion 定义、时间对齐、坐标变换（world/camera/body）、z-buffer、
   body frame 对齐、缺失像素**有效域**；
2. **未投影/遮挡/无深度像素不得默认为静态**，否则 `PSNR_static` 会吸收漏检动态像素；
3. 若用 SAM 稠密化，新增模型与传播规则均属掩膜来源，须独立归档、人工检验；
4. **校准与验收分离**（§6.2），人工与检测器两套指标分别报告，共同有效域与像素占比
   一并输出；一致性低时按反事实 9 分别登记，不得平均/互相替代；
5. 外部 commit/许可/硬件说法须在 pilot 时保留具体上游来源与固定版本；
6. CPU 检测如用于在线则可能与 Python/ROS 前端争用资源；离线生成掩膜不得计入在线
   吞吐。

---

## 8. 反事实与停止条件核对

- **反事实 5**：live 闭环三键均不可跨 run 复现（本报告 §3.2/§5，review 已确认）→
  **触发**；本报告提交固定 manifest replay 路线供 Planner 登记范围变更。
- **反事实 7/8（序贯路线新增）**：需 Q1 实施后判定，本轮不涉及。
- **反事实 9**：人工 vs 检测器一致性低时分别登记；→ 已落到 §7 第 4 条输出契约。
- 停止条件：本轮为评估/返工任务，无质量指标判定；未重跑 GPU。

---

## 9. 验收标准自检（plan §12.8.9 三·附 + §12.8.10.3）

| 验收项 | 结果 |
|---|---|
| (a) 三方案跨 run 一致性有实测证据 | ✅ 4 次同规格 run + 3 份比对 JSON；物理身份由图像 MD5（样本内对齐）给定 |
| (b) 明确推荐方案 | ✅ 固定 manifest 离线增量 replay（`frame_uid=replay_index`）；live 三键均不可用 |
| (c) 不可复现方案给出差异量 | ✅ W-2 三分离统计 + 全参考帧覆盖率 + 歧义/缺失/误配计数 |
| (d) 门控默认 OFF、不改生产路径 | ✅ 默认不创建探针；筛选规则保留；默认路径不再保留 flushed 列表；未改训练语义 |
| W-1 按真实 split 重生成清单 + 逐帧断言 + SHA256 | ✅ §6.1（增量 61、静态 4，断言 61/61、4/4） |
| W-2 三统计分离 + 全参考帧覆盖率 | ✅ §2.3/§3；"exact" 仅用于原值 |
| W-3 区间与开销措辞更正 + flushed 登记 | ✅ §2.1/§3.1；探针加固；区间统计脚本 |
| W-4 校准/验收分离与两套指标 | ✅ §6.2/§7（候选含 `role_proposed`；Q2 输出契约） |

**归档哈希（本修订版）**：

| 文件 | sha256（完整） |
|---|---|
| `s6_r3q0_run001_raw_results/frame_identity_probe.jsonl` | `e7d59dd9b2d5cc12f5efd1d34f53a59555e876e55c4e3b3fb1d05f1ab3d6a31e` |
| `s6_r3q0_run002_raw_results/frame_identity_probe.jsonl` | `b50b83a6ac60f5fd434105b4ecf5ebb5e8c6f6770e5d44390a18925bcd4cc787` |
| `s6_r3q0_ctl001_raw_results/frame_identity_probe.jsonl` | `8d7255f0ef3885ebee80b9e5c4ccc2f86dcff93101927296f1620f677a997745` |
| `s6_r3q0_ctl002_raw_results/frame_identity_probe.jsonl` | `11c0b53b5031677fb9e7eb271b94199c62cf991e0c7acc0f3b6ca7c6705fbe44` |
| `s6_r3q0_frame_identity/live_pair.json`（W-2 重算） | `89486bba0262835e42cd1c50c88ba40528ff07e24bb916b09a41462f76bac1c8` |
| `s6_r3q0_frame_identity/controlled_pair.json`（W-2 重算） | `35a2414ee1994d28e81e4f41acbb583ad75155ca768e926c43ed8040046ed79f` |
| `s6_r3q0_frame_identity/live_vs_controlled.json`（W-2 重算） | `c3e5ee1bb263ae73401e419742464e26647a7b98e1ad3835cff4560e39e2b3bf` |
| `s6_r3q0_frame_identity/probe_interval_stats.json` | `3c32d3718315740989471ed3b512cb4e144e3324a71fade4373889a637b99daa` |
| `s6_r3q0_frame_identity/annotation_candidates_incremental.csv` | `924265d13f241c6315b1f2642afee95cf7bdcec21ca515634da057fb60a5c8d9` |
| `s6_r3q0_frame_identity/annotation_candidates_static.csv` | `130cf6d9eec585642378bf1780c70116667d774d0f3d7fa4f1420a0747f6512a` |
| `s6_r3q0_frame_identity/replay_keyframe_inventory.csv` | `53fa788c227c278c222c53829819f55821bd31172186132063d030b3b01f8a3a` |
| `s6_r3q0_frame_identity/annotation_candidates_meta.json` | `8fe3fc68d6c19cc1b9cfc28ab7a93e0d638e01fd184102420ecc1ac1e18d9e0b` |

---

## 10. 边界、状态与待裁定

- 本轮**未**实现掩膜加载改造、**未**标注、**未**安装/运行检测器；三方案不写死。
- 不改变 H6（NOT PASSED）/阶段 6（已关闭未通过）/阶段 7（不解锁）；不入
  `paper_evidence.md`。
- **待用户裁定**：决策 1（固定 manifest replay 路线与范围变更）、决策 2（采用 61 帧
  incremental 清单及 calibration/acceptance 划分）、决策 3（M-detector 是否进入
  安装+校准 pilot）。决策确认后 Q1/Q2/S 方可启动（plan §12.8.10.4）。
