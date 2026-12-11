# Handoff Note

- **交接日期**：2026-12-09 UTC · **`In flight: none`**（无残留 ROS / 前端 / 2DGS 进程）
- **仓库与分支状态**：
  - 工作目录：`/home/zcyf/Project/2d-gaussian-splatting`，分支：`code-advice-priority-implementation`。
  - 当前基础提交：`9197d27`（领先远端 `origin/code-advice-priority-implementation` `481be7d` **3 个未推送提交**：`8b266b2`, `4996a86`, `9197d27`；另注意 `FRONT-ZERO-R1` 原提交 `bf27aee` 曾被 amend 为 `481be7d` 并混入 `FRONT-ZERO-R2` 轮前文件）。
  - 当前工作区包含 `AUDIT-RECONCILE-20261209`（[`DEC-062`](decisions.md#dec-062-2026-12-09-独立全链条审计纠偏与台账统一裁决)）审计纠偏脚本、证据 JSON、勘误报告、台账同步与修订后升级草案（待用户审批提交）；`submodules/simple-knn` 有历史未跟踪构建产物 `build/` 与 `simple_knn.egg-info/`，切勿暂存提交。

## 真实落地与结论边界（`DEC-062` 核查）

1. **核心源码落地边界**：
   - `5c89791..HEAD`（后 `23` 个提交）核心 2DGS SLAM 与 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/` 头文件/`vio.cpp` 改动为 **`0` 行**（零语义前端仅存于 `scripts/front_*/` 补丁与隔离工作副本）。
   - `c1d2f07..HEAD` 唯一正向核心改动为 [scene/\_\_init\_\_.py](../scene/__init__.py#L1273) `_sample_rng`（**未同步**至冻结 Oxford 母仓）；而被否决的 `SLAM-POSE-R6` `--map_loc_sidecar` 仍留有 **1,111 行**死代码在主干（`utils/map_sidecar_loc.py` 等）。
2. **三项已纠偏误结论（后续轮次严禁沿用旧口径）**：
   - **`E1`（`FRONT-ZERO-R1/R2`）**：`causal_2dgs_server.py` 存在扩展 `opacity=0.40` 平局裁剪失效（`D03=121,441`, `Oxford=120,896 > 120k`）与 `normals=0` 退化，且缺 `D03`/`Oxford` `R2_z1_fix` 对照与 `ERRATA-R2-1` 未修；`D03 0.66%`（`1626/5666` 后全 `0`）与 `Oxford 0` 命中不能代表室外 2DGS 上限或有效先验零误剔。
   - **`E2`（`BACKEND-ZERO-R1`）**：该轮跑于桌面 `170 W / --no-hw-lock`（非 Laptop `100 W`），且对称时移扫描下 `F0` 最优交叉杆臂 ATE 为 `0.838–1.478 cm`（vs `F_zero 0.596–0.665 cm`），严禁继续引用单边 `+0.100 s` 制造的 `-87.7% / -89.4%` 降幅。
   - **`E3`（2026-12-07 CPU 草案）**：`raw_virtual` 相对官方 GT/渲染存在约 `1.0–1.5 px` 几何错位（非 `+0.5 px` 像素中心约定）；`in23` 为 `DEC-014` 主测试集，不可作常规校准集消耗。
3. **当前最新多种子基准结论**：
   - **`SEED-OXF-R1`（`closed`, `Codex Round 4 PASS`）**：Oxford `360 s` `--white_background --pose_refine_mode off` 3 种子下，`BDG` 压低零重放（`54.94% → 8.95%`）并守住等规模上限（`-8.0%`），但在无因果深度与未触发 `lambda_normal_from_iter=7000` 下全面弱于 `B0`（`in23 16.855` vs `16.968 dB < 22 dB`, `Δ_forget 1.602` vs `1.544 dB`, `TLS chamfer 0.509` vs `0.470 m`, `14.24 < 20 iter/s`）。
   - **全部主要目标（`G8/G10/G14/G15/G16/G17`）维持 `open`**（`G4` 维持 `negative/withdrawn`，`G5` 维持 `closed_limited`）。

## 下一步待用户拍板方向

1. **先决清理（可选）**：提交当前 `AUDIT-RECONCILE-20261209` 台账纠偏；决定是否清理 `SLAM-POSE-R6` 遗留的 1,111 行 `--map_loc_sidecar` 死代码及将 `_sample_rng` 同步至冻结 Oxford 母仓（若保留冻结母仓策略则继续隔离补丁）。
2. **后端路线（[next_round_upgrade_proposal_draft.md](../docs/graduation/next_round_upgrade_proposal_draft.md) `P0 -> P1 -> P2 -> P3`）**：先修复 Oxford 因果深度与提前法向（`P1`），再单因子解耦 Module B/G 静态超参（`P2`）与 `640×480` 试飞（`P3`）。
3. **前端/双向闭环路线（`P4` 前置）**：若要继续验证 2DGS 先验反哺 `FAST-LIVO2`，**必须先修** `causal_2dgs_server.py` 裁剪预算逻辑、`normals=0`、`ERRATA-R2-1` UB 及补齐 `D03`/`Oxford` `R2_z1_fix` 对照。

## 可复制给新对话

> 请在 `/home/zcyf/Project/2d-gaussian-splatting` 的 `code-advice-priority-implementation` 分支接手。先核对 `git status --short`、`git log -n 5`（应含 `9197d27` 与待提交或已提交的 `AUDIT-RECONCILE-20261209` 纠偏），并阅读 `AGENTS.md`、`research/handoff.md`、`research/current_state.md`、`docs/graduation/audit_reconcile_20261209_errata.md` 与 `docs/graduation/next_round_upgrade_proposal_draft.md`。严禁沿用已被 `DEC-062` 纠偏的 `E1`/`E2`/`E3` 旧口径，启动任何 GPU 训练或核心源码修改前先按 `research/protocol.md` 呈报 step card 待用户确认。用简单中文汇报。

<a id="archive-map"></a>

## Confirmed archive mapping / restored historical references

2026-11-17 UTC: user rejected the link waiver and required restoration first. Actual archive root is `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`; `MOVE_MANIFEST_2026-11-17.txt` explicitly records “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries.

| Historical archive reference | Restored root-relative target |
|---|---|
| `research/archive/plan_history/plan_history_before_b6_slim.md` | `output/s6/gs_quality_q4/analysis/quality_budget_scatter.png` |
| same archive | `output/s6/gs_quality_q4/task.diff` |
| same archive | `output/s6/gs_quality_q5/analysis/next_budget_feasibility.md` |
| `research/archive/legacy/review_before_slim_20261114.md` | `output/s6/gs_budget_b4/analysis/haiku_review_evidence.json` |
| same archive | `output/s6/gs_budget_b3/analysis/haiku_review_evidence.json` |

Detailed [storage policy](protocol.md#storage-policy) unchanged: only latest full round local, old bulk external, preserve entry points/recovery/unique copies.

## 最新质量主口径

主口径为同一轨迹留出帧的全图PSNR/SSIM/LPIPS，逐帧均值并报中位数；D01=fixed40、Oxford=in23。每个数据集取3个seed的主口径PSNR均值，≥22dB通过。Oxford out105单列泛化，不参与22dB判定；all128仅汇总参考。人物框外仅动态数据集辅助列，不作通过门。 Replica训练口径为用户说明；原件、历史数值和裁定不变。
