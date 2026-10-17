# KF-STOP R1 定点复核

日期：2026-10-22  
范围：只核 R1 六项（terminal fail-closed、pre-bound bootstrap、voxel 锁、真实
helper 接线、run/preflight 与冻结输入、baseline/scope hash），不重开既有通过项。
未启动 ROS/GPU，未改 source/plan/package manifest/旧 review。只做必要 CPU 核对，
未重复整套旧测试。

## 裁决

**`prepare_ready = false`。不能执行真实 `ctl_s0`。**

R1 的核心语义修复已明显到位：51/51 真实 CPU 测试通过；实际 `R3Probe` terminal
会消费 active/failed/late gate；unbound 仅 bootstrap；voxel lock 已别名到
`gaussians_lock`；package preflight 已有 frozen40/argv/anchor 检查；8 文件 patch
重放 8/8。但最终 hash 交接和部分生产 helper 覆盖仍未闭合。

## 1. P0：交付 hash 与给定冻结值不一致，且 manifest 内部 report hash 已过期

按用户给出的最终值核对：

| 项 | 给定/期望 | 当前实际 |
|---|---|---|
| task patch | `222be430…6d62` | `222be430…6d62` 一致 |
| manifest | `b7d379ef…1937` | **`7f5993e1…e458`** |
| freeze_anchor | `9f90d670…4777` | **`6a6979ac…826e`** |

当前包内部是新的一对：`freeze_anchor.json` 记录 manifest `7f5993…`，preflight
日志也记录 anchor `6a6979…`；但这不是用户交付的 `b7d379… / 9f90d670…` 对。无论哪
一版是最终版，当前都不能声称与给定最终 hash 一致。

另有一个直接内部过期：

- `manifest.report.sha256 = 7aaec196…ef1a`
- 实际 `tm_kf_stop_prepare_report.md = 1327a306…40b2`
- `docs.sha256` 已记录实际 `1327a306…`，但 manifest 仍指向旧报告。

`_check_anchor` 只用 `freeze_anchor` 对 prepare/manifest/patch 做比较，没有把
`freeze_anchor.json` 本身与外部给定 hash 绑定，也没有校验 manifest 的
report/docs 字段；因此一个自洽但不同的 package 仍能通过 preflight。

**最小修法：** 冻结唯一 manifest/anchor 对；用当前报告重新生成 manifest 的
report/docs hash；把外部给定的 freeze_anchor hash（或 `--freeze-anchor`）纳入
preflight；统一 delivery/evidence/preflight 日志。达成前不能执行。

## 2. P1：CPU 51/51 仍未覆盖全部真实生产 helper

51/51 是真实通过的，但测试范围仍是“核心类 + 局部 helper”，不等于真实
`train_slam` 全 call chain：

- S10 用 `SubmitLedger` + `run_guarded` lambda 模拟 optimizer/SH/voxel，不是实际
  `train_slam` optimizer/SH/voxel 调用；
- 没有实际 `_process_cloud_lockfree` phase 3 commit 的测试；
- 没有实际 `GaussianModel._map_writer` 跨 C 的子操作测试；S5 用实际 `R3Probe`，
  但不是实际 `_map_writer`；
- S11/S12 直接测 `R3Probe.capture_terminal` / `terminal_eval`，没有实际
  `train_slam` 尾部 terminal 调用；
- voxel 源码中 `dynamic_voxel_lock = gaussians_lock`（约 3522）已修正，但测试没有
  断言这个别名或 ingest-filter 的锁顺序。

这些不是要求重跑整套旧测试；应补最小真实 call-site 反例：optimizer、SH、voxel、
phase3、`GaussianModel._map_writer`、terminal 尾部和 voxel 锁别名/顺序。否则不能
证明“真实 helper 接入而不是测试同名替代”。

## 3. P2：dry-run 的 execute 保护仍是静态字符串

`dry_run` 的 `explicit_execute` 仍是搜索源码中
`'refusing to start stop-gate run without --execute'`。`run(execute=False)` 已在 51
中有行为测试，但 dry-run 自身仍可能因字符串残留而假通过。改为共享的行为测试或
直接调用 no-execute helper。

## 4. 已关闭的 R1 项

- **Terminal fail-closed**：`StopGate.terminal_status` 检查 enabled/bound/closed/
  active=0/failed=0/completion_after_d=0；`R3Probe.capture_terminal` 在 invalid 时
  `note_terminal_missing`；`StopGate.complete`/`abort` 在 close 后刷新 summary；
  `terminal_eval` 与 `tm_n5_runner` 检查 `stop_gate_valid`。S11/S12 通过。
- **Pre-bound bootstrap**：`R3Probe.map_mutation` 只对 `pointcloud_bootstrap` 使用
  unbound；`map_write_allowed` 在 enabled/unbound 时返回 false；S9 实际 R3Probe +
  `PointCloudProvider._map_write` 通过。
- **Accepted operation across C / low-level**：`GaussianModel._r3_write_allowed` 仍
  仅看 frozen，不在 C 处半途拒绝已接纳子操作；顶层 admission 由 gate 负责。
- **Voxel**：源码已把 `dynamic_voxel_lock` 别名到 `gaussians_lock`（R3/R4 存在时）。
  代码语义通过，测试覆盖仍为上述 P1。
- **Frozen input/preflight**：`input.sha256` 已加入 frozen40；`_check_frozen40`、
  `_check_critical_argv`、`_check_anchor` 当前内部 preflight 通过；51 的真实 package
  preflight/fake single-arm run 通过。
- **Patch/baseline**：`task_increment.patch` `222be430…` 8 文件；baseline 的 5 个修改
  文件与 3 个新增文件重放全部匹配；`source.sha256` 8 个命名文件、consumed 16 个
  文件语义已分开；`manifest.baseline.files_sha256` 现已对应
  `baseline/files.sha256`。

## 5. 结论

R1 的代码语义修复基本完成，但**最终 hash 交接未闭合**（manifest/anchor 与给定值
不一致、manifest.report 过期、无外部 anchor 校验），以及**生产 helper 覆盖仍不完整**。
因此 `prepare_ready=false`。本轮不启动 GPU/ROS、不执行真实单臂、不新增 guard；先
冻结唯一 hash 对并补最小真实 call-site CPU 反例，再复核。复核通过后才可按用户既有
授权执行。
