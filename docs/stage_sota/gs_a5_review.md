# GS-A5 独立审查报告（定点修订版，代权：agy Gemini 3.8 Flash，只读 CPU）

- **审查身份**：GS-A5 唯一独立 Reviewer（只读 CPU 审计，未参与 A5 方案设计与代码实现，不派代理）。
- **执行边界**：只读 CPU，零 GPU/在线操作、零训练重跑、未改动源码及原始日志、无新平台与旧阶段矩阵重建、不新增渲染。
- **复算证据**：全量复用已落盘于 `output/stage_sota/gs_a5/review/` 的结构化证据（`audit_conservation.json`、`audit_lag_and_optimizer.json`、`audit_metrics.json`、`visual_inspection.json`），独立核对原始 `per_image.csv`、`events.jsonl`、`gs_a4_clouds.csv`、`gs_a5_clouds.csv`、`train.log` 及图像。

---

## 1. 核心裁定汇总

| 审查维度 | 裁定 | 核心依据 |
|---|---|---|
| **1. 数值复算** | **通过/受限 (PASS with limitations)** | fixed40/末段98/Person-16 逐图独立复算与原始输出完全闭合。**主合同达成**：Q_latest 在 fixed40 框外 PSNR 逐图均值（mean-per-image）达 **19.059 dB**（主合同 ≥19 dB 成立，PASS），pooled 值为 18.766 dB（仅作加权参考补充，不另立失败门）。Q_latest 相比 Q_fifo 在 fixed40 框外 PSNR 逐图均值提升 **+0.3186 dB**（逐图样本标准误 SE 0.1003 dB，胜 26/40），strict SSIM 提升 **+0.0090**（SE 0.0034，胜 24/40）；末段98 框外 PSNR 提升 **+0.2468 dB**（SE 0.0759 dB，胜 60/98）。F_latest 相比 Q_latest 框外 PSNR 为 **−0.0425 dB**（SE 0.0523 dB，胜 18/40，未达计划门槛 ≥+0.2 dB FAIL），strict SSIM 为 **+0.0021**（SE 0.0020，胜 21/40，未达计划门槛 ≥+0.005 FAIL）。因本轮因果匹配率仅 ~51.8% 未形成闭环，F_latest 在静态框外与重影比对中未现预期净化收益（该局限限于本配置，不推广至算法本质无效）。 |
| **2. 功能实现** | **受限 (RESTRICTED)** | ① 代码冻结 manifest（487 文件 SHA）与 57 个运行时加载模块完整核验一致，未发生 A4 式的运行期改码与热补丁（PASS）；② Latest-K4 原子提取、最老驱逐与显式 supersede 语义属实；③ **明确实现缺陷**：观测缓存未按计划实现“所有到达非测试 RGB 缓存”，`note_arrival` 被置于位姿低动态过滤（low-motion）之后，导致 1,654 帧有效 RGB 在入队前被丢弃，缓存供给频率降至 ~6.4 Hz，造成时标稀疏；但在无反事实实测前，不宜断言其单独解释全部时延与幽灵。④ 报告生成器对 Q_fifo 忽略了 A5 水位落盘，依赖事后重构。 |
| **3. 实时因果** | **未达 (FAIL)** | Latest-K4 成功将均值排队等待时间从 18.57 s 压缩至 128~135 ms（arrival→commit 从 18.82 s 降至 ~284 ms），排队积压彻底消除（PASS）。① 运行期 source lag ≤0.2 s 达标率仅 5.71%（Q_latest）与 3.57%（F_latest），低于全程实时目标（FAIL）；② 终态 source lag 为 0.534 s / 0.523 s，窄幅未达 <0.5 s 目标；③ 消费端因果匹配率仅 **51.1% / 51.8%**（门槛 >85% FAIL）；④ **决策时延核实**：`decision_lag` 代码定义为 `cam_ts - cloud_ts`，核实 `cam_ts` 确为匹配到的“最近缓存观测时戳”（`snap.obs.source_ts`），非“最大已到达相机水位”；报告 §4.3 将其误称为“末期排队积压”，实为缓存断续引起的观测时标距离。 |
| **4. 协议与合同** | **违规/纠偏 (VIOLATION / REVISED)** | ① **报告数据失真纠偏**：§3.1 表 3.1 误将 Q_fifo 满队丢弃报为 0、入队报为 5532，实际 `r4/events.jsonl` 证实严格守恒 `5595 = 63 (invalid) + 2014 (drop_full) + 3518 (enqueued)`；② **概念混淆纠偏**：表 3.2 将“送入去重前的候选点”列为“Added to map”，实际经去重真正新增入高斯地图的点数仅为 **Q_fifo 91,677 / Q_latest 84,153 / F_latest 78,465**；③ **终态规模与对象定位**：实际 eval 加载的终态 PyTorch 检查点（`terminal_*.pth`）规模为 **32.8~37.8 万**（Q_fifo 378,452, Q_latest 327,844, F_latest 327,638），未进 18~22 万指标区间；中间数字 27.1 万为点云流扩展停止时（iter 3740/3770）的日志快照，磁盘未导出 PLY（缺证保留），不可混作终态；④ **吞吐率纠偏**：落实有效 GPU 完成事件速率（分母为首尾事件单调时钟跨度），Q_latest 为 **27.393 events/s**（PASS [27, 30] 门槛），F_latest 为 **27.601 events/s**（PASS [27, 30] 门槛）；Q_fifo 为基准臂（25.836 events/s），不适用两 latest 臂的 [27, 30] 目标，撤销对基准臂的这项 FAIL。交付 Coder 订正。 |

**总体判定：GS-A5 阶段主目标未通过（FAIL）**。Latest-K4 队列机制有效消除了 FIFO 臂约 18 s 的陈旧历史积压，Q_latest 实现了主合同要求的 fixed40 框外均值 19.059 dB（PASS），但在本配置下因观测缓存前置 low-motion 过滤等缺陷导致因果匹配率仅 ~51.8%、未形成有效闭环，F_latest 未测出计划门槛质量增益（差值 −0.043 dB），终态检查点点数（32.8~37.8 万）与实时源时延（0.52~0.53 s）未达预设指标。严禁将 A5 作为生产默认，不得擅自修改代码或开辟第 4 臂。

---

## 2. 独立复算与 Person-16 审计

从原始逐帧输出 `runs/<arm>/results/<arm_lower>/per_image.csv` 提取逐图配对全精度复算（全精度收敛，见 `output/stage_sota/gs_a5/review/audit_metrics.json`）：

### 2.1 fixed40（40 图，背景排除 11×11 膨胀人框）

- **Q_fifo（A4 baseline 沿用臂）**：
  - 全图 PSNR：逐图均值 17.5535 dB，pooled 16.9536 dB
  - 框外 PSNR：逐图均值 18.7407 dB，pooled 18.4273 dB
  - legacy SSIM：0.60156，strict SSIM：0.60246
- **Q_latest（Latest-K4，间隔 220）**：
  - 全图 PSNR：逐图均值 17.8450 dB，pooled 17.2038 dB
  - 框外 PSNR：逐图均值 **19.0593 dB**，pooled 18.7657 dB
  - legacy SSIM：0.61043，strict SSIM：0.61145
- **F_latest（Latest-K4 + 源过滤）**：
  - 全图 PSNR：逐图均值 17.8083 dB，pooled 17.1709 dB
  - 框外 PSNR：逐图均值 19.0167 dB，pooled 18.7323 dB
  - legacy SSIM：0.61254，strict SSIM：0.61354

### 2.2 配对差分（Paired Deltas）与门槛裁决

> [!NOTE]
> **关于标准误 (SE) 的统计口径声明**：下表中的标准误（SE）严格为单次运行、单 seed 下 40 或 98 幅测试图像间指标差分的**逐图样本标准误（sample SE across images within single run）**，度量的是单次评测中不同视角样本的离散程度，**不可称作“跨运行稳定性”或“算法显著性”**。

| 比较对 | 指标 | 逐图均值差 Δ | 胜 / 负 / 平 | 逐图样本 SE | 目标门槛 | 裁决 |
|---|---|---|---|---|---|---|
| **Q_latest − Q_fifo** | fixed40 框外 PSNR | **+0.3186 dB** | 26 / 14 / 0 | 0.1003 | — | 逐图均值改善 +0.3186 dB (胜 26/40) |
|  | fixed40 strict SSIM | **+0.0090** | 24 / 16 / 0 | 0.0034 | — | 逐图均值改善 +0.0090 (胜 24/40) |
|  | 末段98 框外 PSNR | **+0.2468 dB** | 60 / 38 / 0 | 0.0759 | — | 逐图均值改善 +0.2468 dB (胜 60/98) |
|  | 末段98 strict SSIM | **+0.0026** | 56 / 42 / 0 | 0.0023 | — | 逐图均值改善 +0.0026 (胜 56/42) |
| **F_latest − Q_latest** | fixed40 框外 PSNR | **−0.0425 dB** | 18 / 22 / 0 | 0.0523 | ≥ +0.2 dB | **未达门槛 (FAIL，反降 0.043 dB)** |
|  | fixed40 strict SSIM | **+0.0021** | 21 / 19 / 0 | 0.0020 | ≥ +0.005 | **未达门槛 (FAIL，增益微弱)** |
|  | 末段98 框外 PSNR | **+0.0096 dB** | 53 / 45 / 0 | 0.0515 | — | 逐图均值差异微弱 (+0.010 dB) |
|  | 末段98 strict SSIM | **−0.0005** | 53 / 45 / 0 | 0.0013 | — | 逐图均值差异微弱 (−0.0005) |

- **质量目标达成核实**：
  - **Q_latest 主合同达标**：Q_latest fixed40 框外 PSNR 逐图均值（mean-per-image）为 **19.059 dB**，达到计划主合同要求的 ≥19 dB 目标（**PASS**）；pooled 值为 18.766 dB，作为体量加权参考列出，不构成另立的失败门槛；
  - **F_latest 未达增益门槛**：F_latest 框外 PSNR 逐图均值为 19.017 dB（未达 20 dB 目标），相比 Q_latest 的框外 PSNR 差值为 −0.0425 dB、严格 SSIM 差值为 +0.0021，均未达计划门槛（FAIL）；
  - **因果界定**：F_latest 本轮未测出正收益的原因仍待高匹配率反事实检验，不能写“直接根源已确定”；实测仅确认在本运行配置下因果匹配率仅 ~51.8%、观测缓存断续导致源过滤未能有效闭环，该局限限于当前运行配置，不应推广为高匹配率修复后的源过滤算法无效。

### 2.3 Person-16 审计（16 帧冻结人框子集）

- **身份核验**：16 帧固定序列（ord 01, 03, 08, 09, 10, 14, 15, 16, 21, 22, 23, 28, 29, 33, 34, 35）与 A2 冻结 MD5 完全一致，未发生重选或洗牌。
- **人物域指标**：
  - Q_fifo: 框外 PSNR 18.7085 dB，框内 12.7415 dB，strict SSIM 0.56605
  - Q_latest: 框外 PSNR 19.1341 dB，框内 12.7700 dB，strict SSIM 0.57826
  - F_latest: 框外 PSNR 19.1189 dB，框内 12.9065 dB，strict SSIM 0.58166
- **评价基准澄清**：
  - 人框误差本身无法区分未拟合动态人体与地图残影，不能反向断言为“主动不拟合”；判定质量的依据必须统一为**静态框外（background outside person box）指标与可见静态重影比对**；
  - 严禁将人框内高差分直接等同于“几何幽灵”；
  - F 相比 Q 在人物框内 PSNR 变化仅 +0.137 dB（8 胜 8 负，样本 SE 0.130 dB），框外变化 −0.015 dB，表明源过滤在本轮断流配置下未对动静态区域造成显著分异。

---

## 3. 实现与代码执行审计

### 3.1 源码冻结与运行期完整性（PASS）
- 依据 `prepare/source_manifest.json`，只读副本目录 `output/stage_sota/gs_a5/source/repo` 下 487 个源码文件的 SHA-256 校验全部通过（`missing=0, changed=0, extra=0`）。
- 运行时模块分析（`model/gs_a5_loaded_modules.json`）：全部 57 个 Python 模块均严格来源于上述冻结源码目录，无任何在运行期间就地修改源码（hot-patching）、无外部目录注入或动态编译替换，彻底规避了 A4 阶段的违规行为。

### 3.2 Latest-K4 队列与 Supersede 语义（PASS）
- `scene/__init__.py` 中的 Latest 队列实现了受原子锁保护的 `evict oldest pending` 逻辑：当新点云到达时，若待处理队满，则主动将最老未出队点云标记为 `superseded` 并递增计数，终态最新两臂成功产生 3,112 与 3,255 次显式淘汰；
- 每次出队调用 `take_latest(max_k=4)`，单批最多聚合 4 朵点云，退役了 A4 的盲目 K8 累积模式。

### 3.3 观测缓存实现缺陷定位（RESTRICTED）
- **计划要求**：A5-8 要求在消费时刻基于“所有已到达的非测试/非 fixed40 真实 RGB 观测”建立因果缓存，并达成 >85% 的匹配率。
- **实测缺陷**：代码将 `observation_queue.note_arrival()` 调用插入在 `CameraProvider` 的位姿配对过滤之后。在实际运行中，前置 `low_motion` 漏 1,654 帧；依据既有已交证据，实际并入观测缓存的为 non-test 的 890 / 892 帧（源于 offered 1,126 / 1,128 帧），而非“仅 318 帧”（318 属于下游训练准入链计数，其下游 `rate_limit` 808 帧亦不等于在 metadata cache 前被丢弃）。
- **影响与因果克制**：这导致 2 秒滑动观测缓存仅接收到 ~6.4 Hz 的断续相机元数据（而非 20 Hz 的完整到达流），造成观测时标稀疏，是因果匹配率低（~51%）的明确已知缺陷。但因缺乏反事实消融对照（未在修正插桩位置后重跑对比），不宜断言该单一缺陷单独解释全部时延增加与残影现象。

### 3.4 记账生成器的臂间不对称（受限）
- 报告生成逻辑将 `gs_a5_first_optimizer_complete.json` 等文件的落盘硬编码挂载在 `_a5_latest_enabled` 开关下，导致 Q_fifo 臂未生成该快照，被迫在审查阶段通过事件流和单调时钟进行事后重构。

---

## 4. 实时因果、源过滤与归因辨析

### 4.1 延迟与排队表现（主机制生效，但时延末段未达）

```
[排队等待与提交时延对比]
Q_fifo   | 均值等待 18.57 s | p50 21.95 s | p95 30.50 s | Max 31.27 s (历史积压严重)
Q_latest | 均值等待 0.128 s | p50 0.130 s | p95 0.186 s | Max 0.457 s (积压彻底消除)
F_latest | 均值等待 0.135 s | p50 0.134 s | p95 0.212 s | Max 0.311 s (积压彻底消除)
```

- **Arrival → Commit 延迟**：Q_latest 与 F_latest 均值仅 284.2 ms / 298.4 ms（p50 277.1 ms / 289.3 ms），相比 Q_fifo 的 18.82 s 缩短了 98.5%；
- **Source Lag 指标测量**：
  - 终态 lag：Q_latest 0.534 s，F_latest 0.523 s（计划目标 <0.5 s，窄幅未达）；
  - 运行期 lag ≤0.2 s 占比：Q_latest 仅 5.71%，F_latest 仅 3.57%（计划目标全程实时，未达）；
  - **客观耗时分析**：Latest-K4 虽消除了队列排队，但 worker 执行点云采样、统一去重与 extend 提交批处理平均耗时约 130 ms，结合在途（in-flight）任务交叠，实测表现出 0.52~0.53 s 的终态源时延（删去“固有的 0.5s 处理下限”这一未经证实的理论下限断言）。

### 4.2 决策时延（Decision Lag）变量核实与代码最小上下文引用

- **调用点最小上下文**（`scene/__init__.py:1865-1875`）：
  ```python
  cam_ts = (snap.get('obs') or {}).get('source_ts')
  cloud_ts = pc.get('ts')
  if cam_ts is not None and cloud_ts is not None:
      try:
          d = float(cam_ts) - float(cloud_ts)
          wm['decision_lag_sec_sum'] = float(
              wm.get('decision_lag_sec_sum') or 0.0) + abs(d)
          wm['decision_lag_sec_max'] = max(
              float(wm.get('decision_lag_sec_max') or 0.0), abs(d))
          wm['decision_lag_n'] = int(
              wm.get('decision_lag_n') or 0) + 1
      except (TypeError, ValueError):
          pass
  ```
- **定义最小上下文**（`scene/gs_a3_source_filter.py:160-173` 与 `scene/gs_a4_pipeline.py:39-64`）：
  `snap` 由 `build_consumption_snapshot` 经 `observation_queue.nearest(cloud_ts, decision_mono=now)` 计算得出：
  ```python
  eligible = [r for r in self._records if r['arrival_mono'] <= decision_mono]
  best = min(eligible, key=lambda r: abs(r['source_ts'] - ts)) if eligible else None
  return best, abs(best['source_ts'] - ts), dict(
      n=len(eligible), max_arrived_source_ts=self.stats['max_arrived_source_ts'])
  ```
  `snap['obs']` 严格由 `best` 构成，而“最大已到达相机水位”记录在 `watermark['max_arrived_source_ts']` 中。
- **定点裁决**：
  1. `cam_ts` **确凿为匹配到的“最近缓存观测时戳”（matched nearest cached observation timestamp）**，而非“最大已到达相机水位”；
  2. 报告 §4.3 将最大 `decision_lag` >1.9 s 误称作“末期排队积压（late-run backlog/drain）导致的墙钟时延”，确属变量概念混淆；
  3. **因果克制**：变量差 $|cam_ts - cloud_ts|$ 反映的是点云与缓存中最近观测在源时戳上的距离。`low_motion` 漏帧造成缓存稀疏是明确缺陷，但在无反事实实测前，不能仅凭变量差断言其单独解释全部时延或幽灵。

### 4.3 消费端因果匹配率（FAIL）
- 计划目标：因果匹配率 >85%；
- 实测结果：Q_latest 为 51.1%（1237/2420），F_latest 为 51.8%（1179/2277）；
- 失配剖析：`dt_fail` 分别为 1,157 与 1,072 次（占 ~47%）。由于匹配率低导致多数点云跳过源过滤，本配置下算法未形成有效闭环。

### 4.4 首更优化步水位（First Optimizer Step）
- 首个 optimizer step（iter=1）完成时：
  - Q_latest 与 F_latest 真实快照均记录到 22 朵已提交点云，对应最后提交源时戳 1732437230.4468584 s；
  - 独立审查对 Q_fifo 事件流与账本做等效时间重构，证实 Q_fifo 在 iter=1 完成瞬间同样恰好提交了 22 朵点云，最后时戳完全对齐（PASS）。

---

## 5. 协议、守恒核对与账本审计

### 5.1 消息守恒闭合核算

依据 `output/stage_sota/gs_a5/review/audit_conservation.json` 针对原始 `events.jsonl` 的复算：

```mermaid
flowchart LR
    A["Bridge Received (5595)"] --> B["Invalid ROS (63)"]
    A --> C["Dropped Queue Full (Q_fifo: 2014 / Latest: 0)"]
    A --> D["Bridge Enqueued (Q_fifo: 3518 / Latest: 5532)"]
    D --> E["Superseded by Latest (Q_fifo: 0 / Q_latest: 3112 / F_latest: 3255)"]
    D --> F["Taken Count / Dequeued (Q_fifo: 3518 / Q_latest: 2420 / F_latest: 2277)"]
```

- **Q_latest 守恒式**：`5595 = 63 (invalid) + 0 (dropped) + 5532 (enqueued)`；`5532 = 3112 (superseded) + 2420 (taken)`；`2420 = 2409 (committed) + 11 (uncommitted)`，严格闭合。
- **F_latest 守恒式**：`5595 = 63 (invalid) + 0 (dropped) + 5532 (enqueued)`；`5532 = 3255 (superseded) + 2277 (taken)`；`2277 = 2267 (committed) + 10 (uncommitted)`，严格闭合。
- **Q_fifo 守恒式**：`5595 = 63 (invalid) + 2014 (dropped_queue_full) + 3518 (enqueued)`；出队 3518 = 账本 3347 + 停机排空拒止 171，严格闭合。

### 5.2 发现报告的两项重大失真与最小修正（交付 Coder 订正）

> [!WARNING]
> **失真 1：Q_fifo 队列满丢弃数被误报为 0**
> - **报告声称**（§3.1 表 3.1 及行 114）：Q_fifo `Enqueued=5532, dropped_queue_full=0, 2185 unconsumed`。
> - **真实证据**：`r4/events.jsonl` 明确记录 Q_fifo 的 `drop_full=2014, enqueued=3518`。Q_fifo 沿用了 A4 的容量 20 阻塞队列，因消费慢导致 2,014 朵点云在入队时被物理丢弃！报告作者混淆了最新臂与 FIFO 臂的队列行为。
> - **最小修正**：更正表 3.1 中 Q_fifo 的 Enqueued 为 3,518，dropped_queue_full 为 2,014。

> [!WARNING]
> **失真 2：将“送入去重前的候选点”谎称为“Added to map”**
> - **报告声称**（§3.2 表 3.2）："Added to map: Q_fifo 4,050,289; Q_latest 2,866,944; F_latest 2,661,390"。
> - **真实证据**：查阅代码与账本累加，上述 405万/286万/266万 实为 `points_committed` 字段，即**通过过滤后送入 extend 函数的候选点总和**。在 extend 内部经空间去重后，**真正新增入高斯地图的点数仅为：Q_fifo 91,677；Q_latest 84,153；F_latest 78,465**！
> - **最小修正**：将表 3.2 列名 "Added to map" 纠正为 "Offered to extend (pre-dedup)"，并补充真实并入点数。

### 5.3 运行吞吐与高斯规模指标（定点纠偏）

#### 1. 有效 GPU 完成事件吞吐率核算（纠正 raw iteration 差率）
- **核算原则**：落实原合同中“有效 GPU 完成事件计数/秒”标准，严格以 `events.jsonl` 中验证通过的 `optimizer_completed` 事件数为分子，以首尾完成事件的单调时钟跨度（$\Delta t_{\text{span}} = t_{\text{last}} - t_{\text{first}}$）为分母，剔除无有效梯度更新的跳过迭代（skipped iterations）：
  - **Q_fifo（基准对照臂）**：
    - 完成事件计数：4,098（剔除 22 次 skip）
    - 计数区间与分母：158.613 s（单调时钟 22097.112 s 至 22255.725 s）
    - 有效完成事件率：**25.836 events/s**（raw iteration 差率为 25.969 iter/s）
    - **裁定**：Q_fifo 作为沿用 A4 基准对照臂，计划 §17 的 [27, 30] 优化速率目标仅适用于两 latest 提速臂，**不适用于基准臂**；**正式撤销对 Q_fifo 的 FAIL 裁定**。
  - **Q_latest（Latest-K4 臂）**：
    - 完成事件计数：4,348（剔除 17 次 skip）
    - 计数区间与分母：158.724 s（单调时钟 22572.974 s 至 22731.698 s）
    - 有效完成事件率：**27.393 events/s**（raw iteration 差率为 27.494 iter/s）
    - **裁定**：落入 [27, 30] 目标区间，**PASS**。
  - **F_latest（Latest-K4 + 源过滤臂）**：
    - 完成事件计数：4,381（剔除 17 次 skip）
    - 计数区间与分母：158.724 s（单调时钟 22919.403 s 至 23078.127 s）
    - 有效完成事件率：**27.601 events/s**（raw iteration 差率为 27.702 iter/s）
    - **裁定**：落入 [27, 30] 目标区间，**PASS**。
- **交办事项**：指示 Coder 在 `docs/stage_sota/gs_a5_report.md` 中修正吞吐率表，统一使用上述有效事件完成率。

#### 2. 终态高斯规模与快照对象定位（连对象汇报，保留 PLY 缺证）
- **实际 Eval 加载对象**：
  - 评测脚本 `scripts/gs_a5_eval.py` 严格以 PyTorch 权重文件（`terminal_*.pth`）为加载目标，终态规模为：
    - Q_fifo: **378,452**（`terminal_004121.pth`）
    - Q_latest: **327,844**（`terminal_004366.pth`）
    - F_latest: **327,638**（`terminal_004399.pth`）
  - 所有 `summary.json`、`per_image.csv` 及图像指标均基于上述 checkpoint 渲染评估；三臂规模均超出 180~220 k 目标区间。
- **中间 EXTEND 停止快照定位**：
  - 此前审计中出现的 271,298（Q_latest）与 271,029（F_latest）**并非终态高斯模型**，而是点云扩展停止时（最后一次 `[EXTEND]` 调用分别发生于 iter 3740 与 3770）的在内存量快照；
  - 在 EXTEND 停止后至停机前，模型继续执行优化，并在 ~3950 与 ~4170 两次 densification split/clone 中新增约 5.6 万高斯，最终达到检查点的 327,844 / 327,638。
- **PLY 产物缺证声明**：
  - 经查验，磁盘上未生成、未保存亦未加载任何终态 PLY 文件，**确保证据客观性，维持 PLY 缺证**；
  - 严禁将点云停止扩展快照与模型终态检查点混淆，不开展任何新增渲染。

---

## 6. 视觉核验与最终裁决

### 6.1 图像查看清单与观察记录

独立审查直接查验了已落盘的图像产物（路径与客观特征记录于 `output/stage_sota/gs_a5/review/visual_inspection.json`）：

1. **综合拼图**：
   - `output/stage_sota/gs_a5/results/figures/contact_fixed_a5.jpg`
   - `output/stage_sota/gs_a5/results/figures/contact_person16_a5.jpg`
2. **源过滤投影图（全部 6 幅，尺寸 320×240）**：
   - `subcloud_uid14_20281c3f_mdt0.0000.jpg`: 蓝框内红点 635（拒点），绿点 3386（留点），蓝框边沿 24 px，证实源过滤模块已实际运转；
   - 其余 5 幅投影图证实根据时标与 ROI 边界执行了点过滤。
3. **重点帧逐帧特征比对（聚焦静态框外背景与可见重影）**：
   - **ord_26（fixed40 最差背景帧，无人物框）**：三臂在背景立柱与网格区域均存在模糊与高频条纹（sharpness variance 135~138，背景 MAE ~29.1~29.5），Q_latest 与 F_latest 并无显著清晰度改善；
   - **ord_28（Person-16 典型人物帧）**：
     - 背景 MAE（静态框外）：Q_fifo 21.52，Q_latest 21.41，F_latest 21.52；
     - 人物 MAE（人框内）：Q_fifo 66.01，Q_latest 64.98，F_latest 65.77；
     - 现象说明：人框误差本身无法区分未拟合动态人体与地图残影，判质量依据必须聚焦于框外与可见重影；在静态框外背景中，三臂重建质量与可见边缘重影差异极小，F_latest 未表现出优于 Q_latest 的背景纯净度；
   - **ord_03（大幅人物遮挡帧）**：背景区域三臂差异在 1 以内，动态人框区域均呈大光度残差。

### 6.2 视觉裁决总结
- **客观裁定**：
  1. Latest-K4 消除了 FIFO 臂约 18 s 的陈旧历史积压，在背景静态区域指标上优于 FIFO（fixed40 框外 PSNR 差值 +0.319 dB）；此前“消除了全局大漂移”属未证实因果，不予采纳；
  2. F_latest 的源过滤剔除了 33,788 点（占候选点 1.25%），但在因果匹配率仅 ~51.8%、~47% 点云因时差超过阈值而跳过过滤的情况下，源过滤在本运行配置下未形成有效闭环。静态背景与可见重影比对中，Q_latest 与 F_latest 无肉眼可分辨的质量改善。

### 6.3 裁定建议与后续边界
- **对 Coder 报告的订正要求**：
  1. 表 3.1 更正 Q_fifo 丢包数据（dropped_queue_full=2014, enqueued=3518）；
  2. 表 3.2 纠正点数表头为 "Offered to extend (pre-dedup)"，并补充真实并入点数（91k/84k/78k）；
  3. 吞吐率修正为有效 GPU 完成事件速率（Q_fifo 25.836, Q_latest 27.393, F_latest 27.601 events/s），明确分母与计数区间，解除 Q_fifo 的基准 FAIL；
  4. 终态点数明确说明对象为终态检查点（32.8~37.8 万），阐明 27.1 万为扩展停止快照，注明 PLY 缺证；
  5. 删去关于“固有 0.5s 下限”“消除全局大漂移”“人框差分证实几何幽灵”等未证实因果表述；说明 F 无收益原因仍待高匹配率反事实，不能写“直接根源已确定”，该局限不推广至算法本质无效。
- **下一阶段指令**：
  - 严禁擅自在本阶段追加新实验、新训练或热修代码；
  - 若在后续阶段（GS-A6）推进源过滤闭环，必须在基准代码中纠正 `note_arrival` 插桩位置以实现完整观测流供给，并在高匹配率条件下重新评估净化增益。
