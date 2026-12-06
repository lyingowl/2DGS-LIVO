# 独立只读复核记录 — `SEED-OXF-R1`

- **实验编号**：`SEED-OXF-R1`（`Oxford Spires keble_04` `360 s @ 1.0x`, `seed = 1, 2, 3` 串行配对 `6` 臂）
- **独立复核代理**：Codex CLI（只读沙盒 `read-only`，独立多轮闭环复核）
- **最终裁定**：**`PASS`**（Round 4 复核零阻塞勘误通过）

---

## 复核轮次演化轨迹（Rounds 1 → 4）

1. **Round 1（报告初稿与数据对账，提出 5 项非阻塞口径/报告勘误）**：
   - 核验全部 `6/6` 训练与加固评测均 `exit=0`、`0` 核心 SLAM 修改、`0` 泄漏、`hard_stops=[]`；
   - 发现初版报告 5 处细节偏差（配对零重放 SD `3.08 pp`、近黑均值小数进位 `3.35e-5`、`updates_per_sec` 写明 `[ready,+360s)` 与 `dl=419s` 双窗口口径、端到端总墙钟拆分 `3,035.3 + 417.5 = 3,452.7 s`、`--pose_refine_mode off` 下不外推 `oxf_fix_bdg_pose` 的归因）；全部于当轮立即修订对齐实测产物。
2. **Round 2（深度代码与门禁审计，裁定 `FAIL` 指出 5 项独立脚本/导出严谨性缺陷）**：
   - 独立检查 [eval_seed_oxf_r1.py](../../scripts/seed_oxf_r1/eval_seed_oxf_r1.py)、[analyze_seed_oxf_r1.py](../../scripts/seed_oxf_r1/analyze_seed_oxf_r1.py) 与 [test_seed_oxf_r1.py](../../scripts/seed_oxf_r1/test_seed_oxf_r1.py)，未要求重跑 GPU，指出以下 5 项脚本与导出缺口：
     1. 独立运行 `eval_seed_oxf_r1.py` 时若缺失 `eval_pid_gpu_telemetry.json` 或 `eval_gpu_telemetry_summary.json` 未强制 fail-closed；
     2. `ready_mf.get("ready_wall_sec") or 0.0` 在缺失 `ready_wall_sec` 时默认回退 `0.0`；
     3. `test_assembled_workcopy_pointcloud_seed_determinism` 中存在未消费的 `_cid` / 固定列表 `[101, 102]` 占位；
     4. 吞吐窗口边界单测未显式覆盖严格上界 `common_deadline_monotonic_ns`（`419_000_001_000`）；
     5. `analysis.json` 缺少逐臂 `"rows"` 及 `eval_torch_reserved_mib`、`eval_pid_peak_vram_mib`、`total_arm_wall_sec` 指标。
3. **Round 3（返修复核，5 项中 3 项 PASS、2 项指出剩余 GPU-summary `sample_count` 校验缺口，裁定 `FAIL`）**：
   - **PASS**：`run_seed_oxf_r1.py`（`--allow-live-eval-vram-defer` + 监控退出后立即 `--finalize-eval-vram`）、`analyze_seed_oxf_r1.py` + `analysis.json` 全量字段、核心零修改与报告数字全部通过；
   - **FAIL 剩余单点**：`_check_eval_vram_files()` 仅检查了 `eval_pid_gpu_telemetry.json` 的 `sample_count > 0`，未同时校验 `eval_gpu_telemetry_summary.json` 的 `sample_count > 0` 及对应单测负例。
4. **Round 4（定点修复复核，Verdict: `PASS`）**：
   - 已在 `_check_eval_vram_files()` 中强制同时检查 `eval_gpu["sample_count"] > 0` 与 `eval_pid["sample_count"] > 0`（及双端峰显存 `<= 6144.0 MiB`），并在 `test_seed_oxf_r1.py` 中补齐 GPU 汇总文件 `sample_count=0` / `7000.0 MiB` 负例断言；
   - 重新运行 `py_compile`、AST 长度门禁（最长函数 `eval_seed_oxf_r1.py:main = 117 <= 120` 行）、`ALL_SEED_OXF_R1_CPU_TESTS_PASSED`、全部 6 臂 `--finalize-eval-vram`（均 `hard_stops=[]`、`eval_vram_deferred=false`）及 `analyze_seed_oxf_r1.py`；
   - Codex Round 4 对 3 项审查要点全部裁定 **`PASS`**，核心 SLAM 5 路径及冻结母仓 `git diff --stat HEAD --` 为空，准予结案。
