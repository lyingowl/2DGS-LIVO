# OXF-FULL-B1-R1 宿主尝试 · 独立审查

MCP Antigravity Gemini 4 Hydrogen 只读会话 `0bfd0aa6-70cd-4277-bd6a-3cdde96c630c`，基于随任务提供的已核对证据。下文“批准”指技术审查意见，不代用户授权下一轮。

### 独立审查结论（仅基于本次提供的已核对记录）

#### 1. 事实与根因核对
* **运行与清理状态**：唯一宿主尝试 `guard` 在 `315.487716963s` 退出（`exit0`），`group_reaped=true`，`READY` / `null` watermark 缺失；私有 master state 已清理；watchdog 状态 clean，但 `probe_lines=2`、`r4_events=7`（仅记录过程事件，**非完成账本**）。
* **阻断链条**：训练日志报 `no valid point cloud timeout`；R3 events 记录 `measurement_stopped`、`iteration=0`、`no valid point-cloud bootstrap`；R3 inputs SQLite 中两条记录（RGB keyframe `cam0:1710256665.278851035` 与 cloud `cam0:1710256665.328850535`）均被判定为 `unknown`，原因为 `bag run id mismatch`。
* **配置语义冲突**：当前 train 将训练身份 `release_plan.run_id`（`20261119T_oxf_full_b1_r1`）直接作为 `CausalReplayBridge.run_id` 并写入 `input_provenance.bag_run_id`，而冻结采集标识 `R3.mapping.bag_run_id` 为 `20261119T_oxf_ram_fix`，导致 `classify` 按严格来源校验拒绝不同 ID，bootstrap 阶段即零迭代中止。
* **次生观测点**：GPU 评测未运行；此外已核对记录指出真实相机构造代码中的 `.cuda()` 位于 `lidar_depth bind` 失败日志之前（本轮在 bootstrap 阶段已停止，GPU 侧未产出有效结果）。

---

#### 2. 分项审批意见
1. **接受停止并保守计 1 个 stage**：**同意**。本轮 `iteration=0`、无有效点云引导且 GPU 评测未运行，仅计入一个保守消耗 stage 符合真实账本，不得将 `probe_lines=2` / `r4_events=7` 视作完成。
2. **最小下一 CPU 修复且不放宽来源**：**同意**。修复应严格限定为职责分离——保持 `classify` 对 `bag_run_id` 不一致的拒绝策略不变，仅将传入 `CausalReplayBridge` / `input_provenance.bag_run_id` 的来源标识从训练身份 `release_plan.run_id`（`20261119T_oxf_full_b1_r1`）修正为冻结采集标识 `R3.mapping.bag_run_id`（`20261119T_oxf_ram_fix`），保留 `release_plan.run_id` 仅作本次训练身份标识；先完成该 CPU 侧最小修复与校验，不在此步改动不相关逻辑或放宽 provenance 门禁。
3. **保留参数与禁止自动补跑**：**同意**。维持 `seed1/1x/360/480+180` 既有实验配置不变（本轮失败与该配置无关），且在 CPU 修复与来源校验通过前**不自动补跑**。

---

#### 3. 正式简短结论
**批准当前处置方案**：接受本次运行停止并保守计入 1 个 stage；批准在不放宽 `classify` 来源校验的前提下，实施“分离 `release_plan.run_id` 与 `R3.mapping.bag_run_id`、使 `CausalReplayBridge` / `input_provenance.bag_run_id` 对齐 `R3.mapping.bag_run_id`”的最小 CPU 修复；批准保留 `seed1/1x/360/480+180` 配置，且暂不自动补跑。
