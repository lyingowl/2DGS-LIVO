# KF-STOP 实现准备独立复核

日期：2026-10-22  
范围：只审新增 8 文件 patch、真实生产接线、默认关闭与单臂包 preflight；不重审既有
通过项。Reviewer 未启动 ROS/GPU，未改 source/plan/package manifest/旧 review/旧
attempt；只做 CPU 反例和只读文件核对。

## 裁决

**`prepare_ready = false`。当前不能据此执行真实 `ctl_s0`。**

已确认的正向项：8 文件 patch 可对真实 dirty baseline 重放，5 个修改文件与 3 个新增
文件逐字节匹配；包仅 `ctl_s0`，margin `0.500000000`，D=`ready+139.869257s`，
publisher grace 10s，默认 off；实际 `test_tm_kf_stop_gate.py` 为 32/32，但它的覆盖
不等于生产接线覆盖。

## 1. P0：终端没有消费 StopGate 的 failed/active/迟到完成

`train_slam.py:5256-5265` 在 D 到达后调用 `stop_gate.close()`、设置
`r3_probe.frozen=True`，然后**无条件继续** R3 terminal capture。检查链中没有把 gate
的 `active_count`、`failed`、`completion_after_d` 传给 terminal：

- `R3Probe.capture_terminal` 不读取 `stop_gate`；
- `utils/terminal_eval.py:400,459` 只拒绝 `map_mutation_failed`/overrun/receipt；
- `scripts/tm_n5_runner.py:895` 只检查 `not_map_mutation_failed`；
- 新入口 `analyze` 虽会标 `stop_gate_incomplete_or_leaked`，但 fixed-40 已经渲染完成，
  只能事后判错，不能满足“terminal 拒绝”。

CPU 反例：`StopGate.close(now=D)` 在仍有一个 optimizer token 时返回
`active_count=1`；`stop_gate.json` 保留 `active_count=1`。随后 late `complete`
只更新内存，不更新已写出的 summary。生产路径仍会继续 terminal capture。由此
optimizer/SH/voxel 的 active 或 `completion_after_d` 可留在合法 fixed-40 端点；
map 的失败恰好还能通过 `map_mutation_failed` 传播，但其它 writer 不会。

**最小修法：** `close()` 后检查 `closed && active_count==0 && failed==0 &&
completion_after_d==0`；任一不满足调用 `note_terminal_missing`/禁止 fixed-40，并把
stop_gate summary 写入 terminal manifest；`terminal_eval` 与 `tm_n5_runner` 同时拒绝。
补 active/failed/late-completion 的 CPU 终端反例。

## 2. P0：pre-bound 非 bootstrap 地图写入被放行

`utils/tmr_boundary.py:692` 对所有 `map_mutation(kind)` 都使用
`gate.try_begin(kind, allow_unbound=True)`。`R3Probe.map_write_allowed()` 在 gate
enabled 但尚未 bound 时也返回 True。`PointCloudProvider` 在训练线程绑定 D 之前仍可
处理第二朵云，因此 `pointcloud_extend`/densify/reset 等非 bootstrap 路径可在 ready
前进入地图。

实际 CPU 反例（实际 `R3Probe`，不是复制实现）：

```text
gate enabled, unbound
with probe.map_mutation('pointcloud_extend') as tok:
    tok['allowed'] == True
```

这与预注册“ready 前仅 bootstrap 初始化域”冲突。测试 S7 只直接测试了
`StopGate.try_begin(..., allow_unbound=False)`，没有测试生产 `map_mutation`/Provider
路径。

**最小修法：** 在 `StopGate` 或 `R3Probe.map_mutation` 中把 unbound 限制为
`pointcloud_bootstrap`；`map_write_allowed` 在 enabled/unbound 时对非 bootstrap
返回 False；用真实 R3Probe + PointCloudProvider 测试 bootstrap 放行、extend/densify/
reset 拒绝。

## 3. P1：CPU 32/32 未覆盖真实生产接点

`test_tm_kf_stop_gate.py` 只 import `StopGate`、`R3Probe`、`CameraProvider`、
`PointCloudProvider`，**没有** import `train_slam`、`GaussianModel`、`terminal_eval`
或 `tm_kf_stop_gate`。因此没有覆盖：

- 实际 optimizer gate/真实同步完成；
- SH degree、voxel update/cleanup；
- phase 3 dedup 后的 commit；
- optimizer 后 densify/reset/dynamic prune；
- terminal fail-closed；
- 单臂入口的 preflight/run/no-execute。

S9 的“真实共享锁”是测试里新建的 `threading.Lock()` 包住 `probe.map_mutation`，不是
`gaussians_lock`/`GaussianModel._map_writer`/Provider `_lock`。`dry_run` 的
`explicit_execute` 只是搜索源码字符串；`execution/preflight_run.log` 只记录
no-execute 拒绝，不是实际 `_preflight_run` 的正/负例。

**最小修法：** 对实际生产 call site（或它们调用的最小 helper）补 CPU 测试；用真实
共享锁对象；覆盖 SH/voxel/optimizer/densify/reset/phase3/terminal gate，并用真实
`tm_kf_stop_gate.run` 测试 no-execute，而不是静态字符串。

## 4. P1：preflight 未冻结 frozen-40 与关键 argv/hash

`_preflight_run` 检查了 source、terminal_eval、alternatives、index、bag、identity，
但没有检查 `prepare.frozen40`；`input.sha256` 也没有 frozen-40。实际 CPU 反例：

- 把 `prepare.frozen40.manifest_sha256` 改成 64 个 `0`，`_preflight_run` 仍通过；
- 从 train argv 删除 `--tmr_release_plan`，`_preflight_run` 仍通过（它只读
  `commands.paths.release_plan`）。

此外 preflight 没有独立校验 `prepare.json`/`manifest.json`/任务 patch 的冻结 hash，
`prepare` 本身又提供 expected source hash；这不足以形成完整 hash 冻结。当前真实
`_preflight_run` 通过，不代表上述负例会被拒绝。

**最小修法：** 把 frozen-40 加入 input/预检；校验 `--tmr_release_plan` 及全部关键
argv 路径与冻结文件一致；在启动前校验 prepare/manifest/task-patch 锚点；补篡改
frozen-40、删 release-plan argv、篡改 prepare/manifest 的 CPU 负例。

## 5. P1：voxel 未使用统一 gaussians lock

`train_slam.py:3519` 创建独立的 `dynamic_voxel_lock`，voxel 的 gate 和 update 在
`with dynamic_voxel_lock:` 内（约 4315-4336），不是 optimizer/map/SH/phase3 使用的
`gaussians_lock`。若“所有 writer 共享锁”按字面验收，这一点未满足；当前只能说明
voxel 有自己独立的串行锁和 C 重查。

**最小修法：** 使用统一 `gaussians_lock` 覆盖 voxel admission/update（保持与 ingest
filter 的锁顺序），或明确把 voxel 定义为独立状态域并证明它不影响共享 render-state，
同时补锁顺序/竞争 CPU 测试。

## 6. Hash / baseline 说明

- patch：`4a654f0a2e220628753faedb6c5234b87156bc1760256d5d002625a67df2b63e`，8 文件。
- 对 baseline 的 5 个修改文件 + 3 个新增文件重放 8/8 全部匹配当前 source。
- package `prepare.json` `ac223f...`，`manifest.json` `acddb7...`，`source.sha256`
  `b098a2...`，`input.sha256` `937328...`，`generated.sha256` `4fdfdd...`；这些文件
  自身 hash 与 manifest 记录一致。
- `source.sha256` 只有 8 个 task 文件，`prepare.source_sha256` 有 16 个 consumed
  source；`manifest.source.files=8`，报告也写 8，但运行 preflight 实际检查 16。应
  明确 named scope。
- `manifest.baseline.files_sha256` 为 `6ab06184...`，实际是 `baseline.sha256` 文件的
  hash（该文件只 hash `source_baseline.json`），不是 `baseline/files` 的聚合 digest
  （独立计算为 `69518f94...`）。patch 重放本身通过，但 manifests baseline 字段名
  与实际语义不一致。

**最小修法：** 明确 8 task vs 16 consumed source；让 baseline `files_sha256` 真正
覆盖 `baseline/files` 或改名为 `baseline_manifest_sha256`，避免把 baseline 副本
hash 误解为清单 hash。

## 7. 结论

`prepare_ready=false`。本轮不启动 GPU/ROS、不重试、不调 margin、不新增 guard。需要
先关闭终端 fail-closed、pre-bound bootstrap 限制、真实生产 CPU 覆盖、frozen-40/
argv/hash 冻结和 voxel 共享锁语义，再重新独立复核。当前包不能作为真实 `ctl_s0`
执行包。
