# §8.0 三项前置处置 + §8.0.1 协议记录（Coder 交付，供 Planner 核认）

> 依据 plan.md §8.0：阶段 2（增量滑动窗口基线）正式解锁，但启动 §8.1 实验前必须完成
> R1a / R2a / R3a 三项前置处置并填写 §8.0.1 协议记录，由 Planner 签字核认。
> 本文件为 Coder 的独立交付物（不修改 plan.md / review.md，按 §0 协议）。

日期：2026-08-31
角色：Coder / Implementer
git 基线：`f932c14`（T10/T11/T12）→ 本轮新增提交见文末。

---

## §8.0.1 协议记录（Coder 填写，Planner 核认）

```text
录制路径策略（每轮新目录+fresh_session=True / 续录fresh_session=False）：
  [Coder 声明] 每轮新目录 + fresh_session=True（推荐路径）。
  理由：阶段 2 主实验（§8.1）使用 --offline_replay_dir 回放 run_003，不触发任何
  新录制会话；后续任何真实录制一律使用新的 replay_dir（如 run_XXX_sessionYYYY），
  并保持 fresh_session=True（新会话截断旧 manifest），从而 R1 跨会话去重缺口
  不被激活。若未来确有续录需求，再单独提交跨会话去重实现，不在本轮范围。

新会话目录命名规则（如 run_XXX_sessionYYYY）：
  [Coder 声明] run_{dataset}_{YYYYMMDD}_{seq}（如 run_dynamic01_20260831_1），
  每次录制递增 seq，禁止复用旧目录。

残留文件处置方式（换新目录 / 启动时清空旧目录）：
  [Coder 声明] 换新目录（推荐），并在 fresh_session=True 时由 ReplayRecorder 截断
  旧 manifest；磁盘上遗留的旧 npz（编号高于新会话写入范围）不会进入新 manifest，
  不参与样本计数。人工审计按 manifest 读取，不按目录扫描；如确需目录级审计，
  须先核对 manifest 唯一 idx 后再统计。

R1a 状态（新目录路径无需额外实现 / 续录路径已提交跨会话去重回归）：
  [Coder 声明] 新目录路径，无需额外实现（R1 视为已规避）。

R2a 状态（协议已在本节声明，无代码修改）：
  [Coder 声明] 已在本节声明换新目录策略，无代码修改。

R3a 状态（scripts/test_extend_optimizer_lifecycle.py，exit 0 PASS）：
  [Coder 声明] 已交付，真实执行 12 轮（≥10），exit 0 PASS，非 SKIP。
  覆盖 (a) 每轮旧行 exp_avg/exp_avg_sq 不变；(b) 新行零初始化；
  (c) xyz_gradient_accum/denom/max_radii2D 每轮正确扩充（旧行不变、新行为零）；
  (d) 每轮 optimizer 各点参数组行数 == get_xyz 行数（256==256 终态）。
  详见 §R3a 小节与 scripts/test_extend_optimizer_lifecycle.py。

Planner 核认（日期/备注）：[待 Planner 填写]
```

---

## R1a — fresh_session 跨会话去重缺口：声明规避路径

- **风险原文（§7.11.13/§8.0 R1）**：`ReplayRecorder(fresh_session=False)` 续录模式没有
  跨会话 `(type, idx)` 重复保护；T12 会话内防御在跨会话下等价于裸 append。
- **处置**：选择 **每轮新目录 + fresh_session=True** 路径，R1 不激活。
  阶段 2 全部实验走 `--offline_replay_dir`（只读 run_003，不写新录制），因此该风险
  在本阶段无触发面。
- **证据**：`replay_bridge.py:ReplayRecorder.__init__`（fresh_session=True 时
  `manifest_path.unlink()`）+ `test_recorder_manifest_dedup.py`（既有，PASS）。

## R2a — 残留文件清理缺口：协议声明

- **风险原文**：`fresh_session=True` 截断 manifest 但不清理旧 npz；目录扫描审计与
  manifest 不一致。
- **处置**：换新目录 + 按 manifest 审计（协议文字），无需代码修改。
- **证据**：本节 §8.0.1 声明；`test_recorder_manifest_dedup.py` 验证截断语义。

## R3a — 在线 extend 多轮生命周期回归（阻塞 §8.1，已交付）

- **目标**：补齐 T9 只验证单轮合成 extend 的缺口，模拟 ≥10 轮在线 extend。
- **交付**：`scripts/test_extend_optimizer_lifecycle.py`。
- **实现要点**：
  - bootstrap 64 点 → 12 轮（每轮 +16 点）→ 终态 256 点；
  - 每轮 extend 前快照 optimizer 各行 exp_avg/exp_avg_sq 与
    xyz_gradient_accum/denom/max_radii2D，extend 后逐行对比；
  - 第 6 轮起在 extend 之间穿插真实 `optimizer.step()`，使"旧行不变"断言
    在非平凡 momentum 下仍然成立；
  - 每轮断言 (a)(b)(c)(d) 全部成立。
- **执行结果**（本机 RTX 3060 Laptop，`torch.cuda.is_available()=True`）：

```
[r3a] round  1: 64 -> 80 pts, opt_rows=80 ok
[r3a] round  2: 80 -> 96 pts, opt_rows=96 ok
...
[r3a] round 12: 240 -> 256 pts, opt_rows=256 ok
[r3a] PASS: 12 extend rounds, final 256 pts, optimizer rows == {'xyz': 256, 'f_dc': 256, 'f_rest': 256, 'opacity': 256, 'scaling': 256, 'rotation': 256}
```

- **验收对照（§8.0 R3a 门槛）**：
  | 项 | 要求 | 结果 |
  |---|---|---|
  | (a) 每轮旧行 exp_avg/exp_avg_sq 不变 | 逐行对比 | PASS（12/12 轮） |
  | (b) 新行 exp_avg/exp_avg_sq 为零 | count_nonzero==0 | PASS |
  | (c) accum/denom/radii 正确扩充 | shape+16、旧行不变、新行为零 | PASS |
  | (d) optimizer 行数 == get_xyz 行数 | 各参数组 | PASS（256==256） |
  | exit 0、非 SKIP | 真实执行 | PASS |
- **边界**：合成数据（无 ROS），验证的是 `GaussianModel.extend_xyz` 的长期 state
  连续性；`ReplayPointCloudProvider`/`PointCloudProvider` 的帧级调度不在此测试范围
  （由 §8.1 实验覆盖）。

---

## §8.1 代码任务 1：offline replay 滑动窗口路径核验（供 Planner 决策）

plan.md §8.1 代码任务 1 要求确认"`CameraProvider`/`PointCloudProvider` 的滑动窗口
路径在 `--offline_replay_dir` 模式下已可配置激活"，若未实现需提交最小实现。Coder
核验结果如下：

| 组件 | 状态 | 激活方式 |
|---|---|---|
| `ReplayCameraProvider` 滑动窗口 | **已实现** | `--replay_ingest_every_n_iters N`（N>0）+ `camera_provider.advance(iteration)`；`train_slam.py:1734-1735` 每迭代调用 |
| `ReplayPointCloudProvider` 增量 extend | **未实现** | 仅 `_load()` 一次性 bootstrap（`replay_bridge.py`），无 `advance`/`_extend`；训练循环只在 `point_provider.wait_for_init` 后即不再调用 pointcloud 侧增量 |
| 在线 `PointCloudProvider`（ROS 模式） | 已实现 | 队列消费 + `_extend()`（`scene/__init__.py`），与 §8.1 无关 |

**含义**：`--offline_replay_dir + --replay_ingest_every_n_iters` 能驱动**相机窗口**
增量进出，但**点云不会随窗口扩展**——这正好把 §8.1 的"帧进入/退出"与"地图增长
（extend）"两个变量分离。若 §8.1 需要同时验证 extend 对 held-out 的影响，必须在
`ReplayPointCloudProvider` 增加增量 extend 路径（最小实现，不引入新架构）。

**给 Planner 的决策点**（不在本轮实现，因 §8.1 尚未激活且 §8.0 需先核认）：
1. **方案 A（推荐，纯窗口变量）**：§8.1 先用现有 `--replay_ingest_every_n_iters`
   只驱动相机滑窗、点云冻结（bootstrap 一次），度量"帧进入/退出是否破坏质量/尺度"。
   优点：零新增代码、单变量干净；缺点：未覆盖 extend 对质量的耦合影响。
2. **方案 B（含 extend）**：在 `ReplayPointCloudProvider` 增加增量 extend（每轮
   `advance` 时把新进入窗口时间窗内的点云做 dedup 后 `extend_xyz`），再跑 §8.1。
   需要 Planner 批准实现后另行提交。
3. 无论 A/B，`R3a` 已保证 `GaussianModel.extend_xyz` 本身的多轮 state 正确性，
   方案 B 的 provider 级实现只需复用该语义。

> Coder 本轮按 §8.0 交付 R1a/R2a/R3a；§8.1 的代码任务 1 以本核验结论 + 决策点
> 交 Planner，不擅自实现方案 B。

---

## 交付清单

```
scripts/test_extend_optimizer_lifecycle.py   # R3a 回归（12 轮，PASS）
docs/stage2/s2_0_protocol_record.md          # 本文件（§8.0.1 协议记录 + R1a/R2a/R3a + §8.1 核验）
```

既有相关产物（不新增）：
```
scripts/test_recorder_manifest_dedup.py      # T12 写侧去重（R1/R2 相关）
replay_bridge.py                             # ReplayRecorder fresh_session + _load_manifest 去重
```

git 提交：见 commit（`[S2-preflight] §8.0 R1a/R2a/R3a + §8.1 滑动窗口核验`）。
