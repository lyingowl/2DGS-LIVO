# KF-STOP R2 独立定点复核

日期：2026-10-22  
范围：只审 R2 增量 `revision2/increment_r2.patch`、新增真实 call-site CPU 夹具、run/dry-run 的行为保护，以及最终冻结 hash 链。R1 状态机、terminal fail-closed、bootstrap、既有输入和通过项不重审。未启动 ROS/GPU/训练或真实 attempt；未改 source、plan、包/manifest 或旧 review。

## 裁决

**`prepare_ready = true`。KF-STOP R2 准备闭合，可以立即交接主代理按既有授权执行且仅执行一次 `ctl_s0`。** 不需要新的权限确认或新增门槛。实跑命令以 `plan.md` §12.8.27 的最终命令为准；首失败保留 attempt 并停止，不重试、不调参。

## R2 增量与真实生产接线

独立核对 `scripts/test_tm_kf_stop_callsites.py` 导入实际 `train_slam`、`GaussianModel`、`PointCloudProvider`、`R3Probe` 和 stop-gate entry，并执行生产 helper / 生产对象，而非以同名测试实现代替。训练生产循环实际调用关系可定位于 `train_slam.py`：

- `_sh_degree_step`：定义于 624 行，生产循环调用于 3945 行；CPU夹具运行真实 `GaussianModel.oneupSHdegree` 和真实 `_map_writer`，验证 C 处拒绝、已接纳子操作可越 C，terminal freeze 后拒绝。
- optimizer：`_optimizer_gate_admit` / `_optimizer_gate_sync_complete` 定义于 653/679 行，训练循环调用于 4713/4850 行；夹具实际运行 CPU `torch.optim.Adam` 参数更新、ledger 与 gate 收据，并核验 D 时 completion 使 terminal invalid。
- voxel：helper 定义于 619/639 行，实际 lock 选择与更新位于 3630/4408–4417 行；夹具验证启用 R3/R4 时 lock 对象就是 `gaussians_lock`、真实 voxel 更新及 C 处拒绝不推进 source timestamp，并执行 ingest 查询锁路径。
- phase 3：夹具调用真实 `PointCloudProvider._process_cloud_lockfree`，经过实际 epoch recheck、R3 map mutation 和 gate admission；仅 CUDA 专用 `extend_xyz` body 由 CPU append fixture 替代。验证正常提交及 C 处不提交。
- terminal 尾部：`_stop_gate_seal` / `_terminal_capture_step` 定义于 694/712 行，实际尾部调用于 5294/5304 行；夹具验证达到原 D 后 close/capture，以及提前退出只记录 missing、不生成 terminal。

按 `CUDA_VISIBLE_DEVICES=''` 重跑新增测试：`python scripts/test_tm_kf_stop_callsites.py`，**22/22 通过**。实际对象、代码路径和断言名记录见 `scripts/test_tm_kf_stop_callsites.py` 及其标准输出；没有重跑旧全套，也没有把 reported 193/193 冒充本轮实测。

## 行为保护与启动前拒绝

`dry_run()` 实际调用共享 `_require_execute(False)`；夹具既验证该行为，也通过弱化 guard 的反例证明 dry-run 会失败，不依赖源码字符串搜索。

独立只读调用当前包 `_preflight_run(..., freeze_anchor_sha=<当前外部SHA>)` 成功。随后以 `_launch` 和 `_master_factory` 哨兵调用 `run`：

| 输入 | 结果 | launcher/master | attempt 目录变化 |
|---|---|---:|---:|
| `execute=False` | 拒绝 `--execute` | 0 | 无 |
| 缺外部 anchor SHA | 拒绝 `--freeze-anchor-sha` | 0 | 无 |
| 错误外部 SHA（全零） | 拒绝 anchor 不匹配 | 0 | 无 |

报告字段陈旧反例也由新增夹具验证拒绝。上述负例发生在 runner 启动、master 创建和 attempt 建立之前；未调用任何 ROS/GPU launcher。

## 冻结和重放核验

当前文件 SHA 与 `plan.md` §12.8.27 最终值一致：

| 对象 | SHA256 |
|---|---|
| task patch | `1dd20f9814799e6c6d3e9360c8079efb48bc886cd4270dd2ea096db7b850129e` |
| R2 increment | `644ffeba2a8e73ec92f1ca314eae8b1ba6e8ec325bd1f28c13633da2daea0e52` |
| prepare | `d70820abb9bc7e94675d9dc882dfa8d68a8772750215623c6502837f52b070d5` |
| manifest（实测文件） | `83e70934f44645c9970e14ec0b2288e2d502a3f40bd5ec41c31c7bed90950fbc` |
| external anchor（实测文件 SHA） | `e75e9927b596e51c9e4a761c79d333a549be5ba1152f22383063f90ba6b4c2d4` |
| prepare report | `96c43d2f68b428ff6ec91d2df042afe5bca744350015252fefc5ff7230d8f668` |
| prereg | `9bdaca411817f596ab4e8bcef926ce5ed040747f3d9f030a53102c91a8d903a4` |

Anchor 的 manifest/prepare/task-patch 三项均与当前文件一致；manifest 的 patch、prepare、report、prereg、delivery、`docs.sha256` 字段及 docs 两项均通过当前内容复算。pre-R2 snapshot 清单 SHA 为 `4f6c5dbc4cf4b96dfbbc30d7ec80a1435bf7493ea39d271158a88431be3f7d8f`。9 个 task source hash 全匹配，16 个 consumed source hash 全匹配。

在隔离临时目录分别以原 `baseline/files/` 重放总 patch、以 `revision2/pre_r2/files/` 重放 R2 increment；两条路径最终均对 9 个命名 task source **9/9 字节一致**。工作树中直接 `git apply --check` 会因补丁已在工作树而报告文件已存在/上下文已应用；它不是重放基线，本裁决依据上述两个隔离基线重放结果。

R1 历史 `execution/preflight_run.log` 仍记录旧 anchor，属于保留的旧日志，不作为 R2 冻结证据；本轮已对当前冻结包用当前外部 SHA 重新执行只读 preflight 并通过。Coder自然语言交接中 manifest hash 的复制笔误不改变实测文件及 anchor 链，也不构成算法阻断。

## 边界与交接

本复核只证明 CPU 接线、包完整性和启动前拒绝行为，不证明 GPU/ROS 实验成功、质量、服务率或 `g=0.500s` 对真实负载有保证。R2 CPU 夹具仅替代 CUDA synchronization 与 CUDA-only point append body；其余上述生产接点按实际代码执行。

**最终判定：`prepare_ready = true`；交接主代理立即执行 plan 中冻结命令一次：**

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_kf_stop_gate.py run --execute --freeze-anchor-sha e75e9927b596e51c9e4a761c79d333a549be5ba1152f22383063f90ba6b4c2d4
```

执行失败时依预注册保留 attempt 并停止，不重试或扩大实验范围。
