# T-M1 budget runner 最终定点复验（reviewer，独立新会话）

对象：`scripts/tm_budget_runner.py`、`scripts/test_tm_budget_runner.py`、
`docs/stage6/tmr_preflight/tm_budget_runner_report.md`、
`docs/stage6/tmr_preflight/tm_budget_pilot_prereg.md`，
交付包 `output/s6/tmr_preflight/m1_budget_runner/`。
本轮只做 read-only 代码/参数/产物核查与 CPU 复算：不启动 GPU/ROS/bag/训练，不读 /tmp 会话日志，
不重做旧 R0/R3/PF1 盘点或回归，不修改实现/plan/旧产物。输出仅落在
`docs/stage6/tmr_preflight/tm_budget_runner_independent_review.md` 与
`output/s6/tmr_preflight/m1_budget_runner_review/`。

## 0. 结论

- **限定接受（accept with scope）。** 首轮 4 个阻断项（F1 配置只写盘、F2 120 目标未接线、
  发布器未用冻结 manifest、run 生命周期）与 prereg 缺项在本版均已被真实修复，并用**独立真实
  argparse 解析**、CPU 生命周期测试和**最终补丁 apply/逐字节比对**复核；未发现阻碍 M1 准备的缺陷。
- 真实 train/test 隔离、120→140 可取状态、停止后无有效优化、OFF/ON 共有预算、探针成本与资源
  仍属 M2 实跑判定，按 plan §12.8.24.24 不阻塞 M1 交付。
- 本报告重写当前结论；首轮发现保留在 §7 作为修正历史，**首轮 hash 不再代表最新版本**。

## 1. 受审时点与最终 hash（非首轮）

- 工作区 HEAD `630f0f9ca334084647d4ec5207d41896f2e9f18a`，dirty worktree。
- 逐文件重算 sha256，**与 `delivery_manifest.json["current"]` 完全一致**；`baseline/*.before`
  与 `["baseline"]` 完全一致；补丁 sha256 与 `["patch"]["sha256"]` 一致。明细见
  `m1_budget_runner_review/final_timepoint_hashes.txt`（**最终时点**）。关键值：
  - `ros_bridge.py 1d234049…`、`scene/__init__.py 08b3b7e8…`、`scripts/pf1_handshake.py 432ed4d9…`、
    `train_slam.py 6e4329ce…`、`utils/tmr_boundary.py fa066b55…`、`utils/tmr_flow.py 6a9c23de…`、
    `utils/tmr_handshake.py 2043f51a…`、`scripts/tm_budget_runner.py b3ef1dff…`、
    `scripts/test_tm_budget_runner.py fdc83581…`；`increment.patch d2ace12a…`。
- 与首轮 `timepoint_hashes.txt`（`ros_bridge.py caf1f433…`、`train_slam.py 80e8081d…`、
  `utils/tmr_handshake.py 5ae4f309…` 等）**不同**：Coder 在首轮后继续改动过 runner/测试及
  run/hash 透传相关文件。旧文件仅作历史，不作为最新依据。
- **判定：本次审的是 Coder 声明的封包版本。** 若封包后任何文件再变，需重标时点重核 §6。

## 2. F1 实际配置生效（独立复算）

方法：用真实 `train_slam.py` 的 `__main__` argparse 块（exec 真参数定义，含 train 自身
5156–5168 行后处理）解析 `commands.json` 生成的真实 argv，再与 `runs/<id>/slam_cfg.json`。
复现脚本与产物：
`m1_budget_runner_review/tests/independent_config_parity_probe.py|.json`。

- **effective == 声明：两臂 mismatch = 0**（`arm_ok=True`）。`arm_overrides()` 的 20 个键
  **全部是真实 argparse dest**，无幽灵键；首轮幽灵键 `disable_iter_eval` 已移除
  （`test_overrides_are_real_parser_keys` 断言）。
- **声明 vs T-M4 基线**逐键 diff，差异仅为：4 个声明覆盖
  `prequential_eval(true→false)`、`prequential_run_id(tm4_ctl_s0→'')`、`eval_wall_sec([30,60,90,120]→null)`、
  `record_replay_dir(replay→'')`；其余为路径/身份标签（`model_path/source_path/bag_provenance_file/tmr_*`
  及 `frame_lifecycle_run_id`、`frame_identity_probe_run_id`= 运行标签）。**未声明行为差异 = 0**。
- 基线几何/去重/深度/动态掩膜/发布设置与 T-M4 **完全一致**且被显式 argv 固化：
  `--loop_dedup`（= `use_exact_vectorized_dedup False`）、`--dynamic_mask_from_depth`、
  `--dynamic_mask_from_residual`、`--publish_dynamic_voxels`、`--dynamic_voxel_frame_id camera_init`、
  `--test_iterations 999999999`。两臂共同开启 `--frame_lifecycle_csv` 与身份探针。
- 两臂配置 diff **仅** R3 manifest + 路径/身份标签（见 §3），符合“质量差异仅 ON 的 R3 探针”。
- 相机仍由 `--calib_yaml config/pinhole_m3dgr.yaml` 固定（320×240，fx≈303.899），
  与 `runs/*/slam_cfg.json` 的 `calibration.renderer_intrinsics` 一致。

## 3. F2 双目标与冻结发布

- `TARGETS_SEC=(120.0,140.0)`；`build_r3_manifest` 同时写 `targets_sec` 与
  **`checkpoint_targets_sec=[120,140]`**（`tm_budget_runner.py:146-153`）；
  `R3Probe` 取 `config.get('checkpoint_targets_sec', [config['target_progress_sec']])`
  （`utils/tmr_boundary.py:345-346`），train 在 `train_slam.py:2661-2667` 用该 manifest 构造 probe。
  故 120 快照已真正接线。
- 共同截止 **未变**：`target_progress_sec=140`、`first_remaining_progress_sec=0.130743`、
  `offset=139.869257s`；`dry_run.json` 两臂均得 139.869257；150 s 仅硬上限。
- 发布器命令**显式带** `--manifest output/s6/tmr_preflight/pf1_current_bag/manifest.json`
  （`commands.json` 两臂），`dry_run()` 断言其存在且值等于冻结路径。`pf1_handshake.split_records`
  在 manifest 存在时按 `startup_prefix.end_record_index`（=7）冻结前缀，
  `write_release_plan` 以 manifest `publication_origin_sec` 作原点、以实际首余流记录算
  `first_remaining_progress_sec`，与 prepare 预写计划在全部行为字段上一致（发布版本仅多
  `prepared_at_unix` 非行为字段）。
- 截止前未达目标记缺测、不延期，prereg/report 均写明。

## 4. F3 单次运行生命周期

- `residual_artifacts()`（`tm_budget_runner.py:427-442`）检测 `ready/ready.json`、`ready/` 下其它
  残留、非空 `bag_provenance.jsonl`、非空 `r4/` 或 `model/`；`run()` 在非 `--new-attempt` 时
  命中即 `SystemExit` 拒绝复用，**不自动删除旧证据**。`--new-attempt` 走
  `materialize_attempt()` 写独立 `attempts/attempt_<nonce>/`，旧目录字节保持（测试
  `test_new_attempt_preserves_dirty_dir` 断言 `ready.json` 内容不变）。
- `supervise()`（`:471-500`）同时监控发布/训练两进程：任一非零即 `_stop` 另一方并返回失败状态；
  `run()` 汇总 `ok=False`，`main()` 返回 1。发布器 `rc==0`（释放完冻结输入）不误判失败。
- `--dataset` 经 `prepare` 进入 `commands.json` 的 `-s` 与生成 argv（测试
  `test_commands_wire_manifest_targets_and_dataset` 断言 `train[train.index('-s')+1]==dataset`）。
- CPU 测试：独立复跑 `scripts/test_tm_budget_runner.py`，**24/24 通过**（含残留 ready 拒绝、
  发布早退、训练失败、正常结束、fresh-attempt 保全、config parity、120/140、publisher manifest/dataset）。

## 5. F4 预注册与封包

`tm_budget_pilot_prereg.md` 已与 plan §12.8.24.24 末段口径对齐：

- 两跑命令：`prepare --dataset <path>` → `dry-run` → `run --execute`（或分臂 / `--new-attempt`），
  `commands.json` 保存逐臂发布/训练 argv。
- 测量窗 `[ready+5s, ready+139.869257s)`、`W` 为实际时长、主吞吐 `r=N_completed/W` 只计窗内
  **完成 receipt**；提前退出标不完整、不与完整窗混判。
- `C = 1 - r_ON/r_OFF`，**OFF 分母须 >0**，工程线 `C≤0.05`，负值如实；探针自身耗时另报。
- ≥90% 覆盖**分母**=ON 实际已离窗且命中冻结 train40 身份的帧，分子=其中具合法 first/exit 的帧；
  合法 `(first,exit,final)` 三元数另检 **≥20**。
- 整体接受帧 MD5 与跨臂共同 MD5 **两域分报**，保留同 MD5 多 occurrence 与 split 冲突，不事后挑交集。
- 过程/整卡资源、点数、OOM、缺测、越界步，140 后终评耗时**单列**。

## 6. 封包一致性（hash / check / apply）

- 以 `baseline/*.before` 在 `tempfile` 临时树重建基线，`subprocess` cwd 执行
  `git apply --check --whitespace=error-all increment.patch` → **rc=0**；实际 `git apply` 后
  **9/9 文件与工作树逐字节相同**。
- `git apply --numstat` 显示补丁仅 9 文件：7 个既有 + 2 个新文件
  （`scripts/tm_budget_runner.py`、`scripts/test_tm_budget_runner.py`），无无关文件。
- 最终 hash 与 `delivery_manifest.json` 的 `current`/`baseline`/`patch` 全部一致 →
  **可视为已封包**，本次核到最终 hash/check/apply，无需空等。

## 7. 修正历史（首轮发现 → 现状）

| 首轮发现 | 现状 | 证据 |
|---|---|---|
| 阻断 A：runner 只写盘，未把声明基线传入 train；22 键不一致；幽灵键 `disable_iter_eval` | 已修：显式 argv 复算 mismatch=0；override 全为真 dest；幽灵键移除 | §2、`independent_config_parity_probe.json`、`test_overrides_are_real_parser_keys` |
| 阻断 B：`TARGETS_SEC=(140,)`；R3 无 `checkpoint_targets_sec`，120 不产生 | 已修：`(120,140)` + `checkpoint_targets_sec=[120,140]`，R3Probe 读取 | §3、`r3_manifest.json`、`dry_run.json` |
| 发布器未传 `--manifest`，前缀/origin 被重算覆盖 | 已修：发布命令带冻结 manifest，dry-run 断言 | §3、`commands.json` |
| run 不清理旧 ready/provenance；不校验子进程 rc；OFF 缺 FrameLifecycle；`--dataset` 不生效 | 已修：残留检测/拒绝、`--new-attempt`、双进程监督非零失败、两臂 `--frame_lifecycle_csv`、dataset 入 argv | §4、Lifecycle/PreparedPackage 测试 |
| prereg 缺 120、成本分母、共同 MD5、完整命令 | 已补 | §5 |

## 8. 非阻塞观察（不影响 M1 准备）

- `commands.json` 的 `dataset` 为占位 `…/data/m3dgr`，当前**该路径不存在**；按 prereg 第 1 步
  `prepare --dataset <dataset_path>` 会重建 argv，属预期占位，不阻塞。
- report 称发布器计划“equals the prepared plan”：全部**行为字段**一致，仅 `prepared_at_unix`
  不同，措辞略强，非缺陷。
- report 把 `test_iterations=999999999` 描述为“switched off”，实际 T-M4 基线即该值
  （baseline-preserved），属措辞而非行为差异。
- `baseline/` 另含 `scripts/test_tmr_r3b.py.before`、`scripts/test_tmr_r4.py.before`，不在补丁/清单内，
  为回归基线残留，无影响。

## 9. 最终回答

**限定接受。** F1–F4 修法均已核到，最终 hash/check/apply 一致，未发现阻碍 M1 准备的缺陷；
真实质量/资源/吞吐按 plan 留待 M2 实跑判定，不作为 M1 阻塞。
