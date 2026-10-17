# T-M2V revision2 独立定点复验（L1–L3 与最终封包）

日期：2026-10-20  
范围：仅复核 M2V revision2 的 M2V-L1（Provider 锁内截止/点云写污染）、M2V-L2（显式 `recv` 接线）、M2V-L3（C≤5%、HIST60 运行时适用性、stride 文本）及最终 patch/delivery/hash。  
方式：只读源码与已交产物、独立 CPU 反例、一次 v2 测试重跑、tempfile+subprocess 的 patch check/apply/字节核对。**未启动 GPU、ROS 节点、发布器或训练，未重扫 bag，未修改实现/plan/旧 run。**

## 1. 裁定

**限定接受 M2V revision2 的 L1–L3 修复与最终封包，可交用户审核新的 OFF→ON 两跑。**

未发现新的真实运行阻断。质量、吞吐、C、OOM、资源峰值和 120/140 目标可达性仍属运行期待测，不构成本轮 CPU 复验阻断；新 GPU/ROS 运行仍须用户另行授权，本轮未运行。revision1 已通过的 F1–F3 证据保留，本轮不重复全面审查。

## 2. 复验输入与保留状态

| 项 | 结果 |
|---|---|
| `tm_budget_v2_prereg.md` | SHA256 `944a6e803a1bc1e63654d926a206d1cb49abab83f27eaf803ff775974578799b` |
| `tm_budget_v2_implementation_report.md` | SHA256 `136848b6aae3a27303a33c065527acfb7725cc47cdee1306098ec5053961cebb` |
| `revision2/summary.json` | SHA256 `5a30f07eb9023a19d6f6f024174b90084569576571744e252379af5249ade3a5` |
| `checks.json` | SHA256 `d5968b7102889f7410c715209bae14c8f244c3b86b8faa1c988b3832252a2a69` |
| `identity_split.json` | SHA256 `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| probe selected-list | `fff5431a428c3a74b3e965663c22df1524659d1705160182564ce76df337983b`（由独立选择行重算一致） |
| bag | `output/s6_iso/derived_w1.bag`，沿用 PF1 hash；`bag_rescanned=false`，本轮未重算 |
| revision1 / revision2 前置包 | `revision1/`、`revision2/before/`、`revision2/baseline/` 保留；未用旧 M2 结果回填 |

## 3. L1：Provider 锁内截止与点云写污染

源码核对：

- `scene/__init__.py:588-598`：CameraProvider 在同时持有 `probe.map_lock` 与 `_cameras_lock` 后重查 `_measurement_closed()`，命中则 `policy_reject`，pending 时清一次 `_r3_pending_kf` 后退出，否则跳过；不会在锁等待越 deadline 后再 `offer`/接纳。
- `scene/__init__.py:1022-1036`：PointCloudProvider 取得 `probe.map_lock` 后重查；`scene/__init__.py:1097-1103` 与 `:1176-1178`、`:1248-1250` 又在 `self._lock` 内重查，覆盖 OFF/R4 无 `offer` 门的情况。
- `scene/__init__.py:1038-1046`：`_map_write()` 复用 `probe.map_mutation()`；bootstrap/extend 的四处真实写（`:1105`、`:1148`、`:1180`、`:1276`）均已包入。`utils/tmr_boundary.py:568-582` 在写完成后 `torch.cuda.synchronize()` 再 `end_map_mutation()`，`:535-566` 以完成时间标记 `map_mutation_after_deadline`。
- `utils/tmr_boundary.py:712-722`、`:786-788`：terminal 将越界 map mutation 合入 `overrun_contaminated`，且 strict adopt 同时要求完整 receipt；缺 receipt 或写跨 deadline 均不能 strict 采用。

独立反例（`output/s6/tmr_preflight/m2v_review/revision2/provider_race.json`，真实 Provider/Probe 接口，未 mock `_measurement_closed`）：

- 持 `map_lock` 等待越 deadline 后释放：ON 点云线程无 bootstrap/extend；OFF/R4 自锁重查同样无写。
- 合法开始、写入过程中跨 deadline：真实 `map_mutation` 记录 `pointcloud_bootstrap`，`map_mutation_after_deadline=true`，无 optimizer receipt 时 `receipt_status=missing`、`overrun_contaminated=true`、`strict_same_budget_quality_adopt=false`。
- 相机等待 `map_lock+_cameras_lock` 跨 deadline：train/test 均为 0，`_total_ingested=0`。
- pending 关键帧在截止后清空并退出一次，不重复终结。
- 反向说明：测试未通过把 `_measurement_closed` 强行 mock 为恒 False 来掩盖修法；OFF 用例使用真实 `common_deadline_reached` 接口的受控 flow。

补充源码核对：R3 在 backward 前 `train_slam.py:4011-4014`、optimizer step 前 `:4120-4123` 均有截止检查；densify/merge、opacity reset、dynamic prune 分别包入 `map_mutation`（`:4051`、`:4076`、`:4172`）。

## 4. L2：显式 `recv` 参数进入真实运行路径

- `train_slam.py:2408-2432` 新增 `_apply_tmr_time_alignment_mode()`：校验 `header|recv|offset`，`rospy.set_param('~time_alignment_mode', ...)`；`recv` 同时设 `~time_offset_sec=0.0`，再 `get_param` 回读并校验。
- 调用点 `train_slam.py:2454-2457` 在 `rospy.init_node('slam_2dgs_train')` 之后、`SLAMDataBridge(...)`（`:2862`）之前；bridge 构造器 `ros_bridge.py:126-127` 读取这两个私有参数。
- 命令行参数 `train_slam.py:4746-4749` 已注册；生成器 `scripts/tm_budget_v2_runner.py` 给两臂 argv 都追加 `--tmr_time_alignment_mode recv`，dry-run 对真实解析结果校验 `recv`。
- `output/s6/tmr_preflight/m2v/dry_run.json`：`time_alignment_mode=recv`、`time_offset_sec=0.0`、两臂 `checks[].time_alignment_mode=recv`；`prepare.json` 两臂 train argv 均显式含该参数。与 prereg 文档命令一致。
- prereg §2 明确要求 task-local ROS master（`roscore -p 11311`、`rosnode list` 连通）及运行中 `rosparam get` 回读，未依赖 M2 参数残留。本轮未启动 ROS master，故该检查仍属运行期证据而非已执行事实。

## 5. L3：C≤5%、HIST60 运行时适用性与 stride

- prereg §5 `:162-166` 明确 `C=1−r_ON/r_OFF`、OFF 分母须 `>0`、工程线 `C≤0.05`（5%）、负值不 clamp，超线记工程线未达而非质量通过。
- `utils/tmr_boundary.py:479-489` 新增 `_hist60_applicability()`：`frozen_total` 保留 60，输出 `split_applicability={train:51,test:9}`、`required_for_contract=51`。
- checkpoint 覆盖 `:1105-1135` 对 hist60 使用 `required_for_contract` 作为期望；terminal manifest `:811` 写入同一适用性。runner 从 `identity.counts` 注入 `hist60_split_applicability`（`scripts/tm_budget_v2_runner.py:140-166`），`support_domains.json` 记录 51/9。
- 独立运行 51 个 train 身份全测量（`hist60_runtime_51.json`）：`n_measured=51`、`expected_frozen=60`、`required_for_contract=51`、`split_applicability={train:51,test:9}`、`status=observed_frozen_support`。即修复后 51/51 不再被 60 要求卡成 insufficient。
- stride：缓存记录只有 `encoding=bgr8`、`height/width`，**没有** `step`/`row_bytes` 字段；prereg §4 与实现报告 §2 明确写“不声称已从缓存独立验证 tight stride、未重扫 bag”，未捏造已核字段。生产转换 `utils/image_identity.py:29-44` 与索引 `scripts/tmr_v2_current_bag_index.py:86-95` 对 padding stride fail-closed。

身份独立重算：2929 条 RGB，test 387 / train 2542；HIST60 60 条中 51 train/9 test；old train40 40 条中 4 转 test；old test→train 0；ambiguous 0；ordinal 连续且 `ordinal%8` 基础 split 无冲突。与 revision1 冻结身份及 probe hash 一致，未重扫/重算 bag。

## 6. 补丁、交付与哈希

独立使用 tempfile 工作树 + `subprocess cwd` 执行 `git apply --check --whitespace=error-all`、实际 apply，再逐文件字节比对：

| 包 | check/apply | 文件 | 结果 |
|---|---|---|---|
| total `increment.patch`（相对原 pre-M2V dirty baseline） | 0 / 0 | 10/10 | 字节一致，含 4 个新增文件 |
| `revision2/fix.patch`（相对 revision2/baseline） | 0 / 0 | 10/10 | 字节一致 |

- total patch SHA256 `265041c10f437428ab4ea1db0e6640dd88d5e8aa843b672188373c15eb841b8a`。
- repair patch SHA256 `418afef4c138c23b0f84926b830656c08d97dd74000883e6356ba34cda54075f`。
- `patch_check.json` SHA256 `f7f20bd42f5e8f9e6f835691326577f564c405adf3e294f73661889125d4b136`；`revision2/patch_check.json` SHA256 `25e50fdffd094a34e7dfbaf27493f382a4b296ff98e1bfdf043f8336d241b5a5`。
- `delivery_manifest.json` SHA256 `3217158a23ead76ce407189a859d1a0aecc5e577e8a2cc7bd1e94b3083db4044`；826 条逐项核对 **0 缺失 / 0 大小不符 / 0 SHA 不符**。
- 明细见 `output/s6/tmr_preflight/m2v_review/revision2/patch_verify.json`。

## 7. 独立检查结果

| 检查 | 结果 |
|---|---|
| `scripts/test_tmr_v2.py --out .../m2v_review/revision2/tests` | **22/22 通过，0 failure/0 error**，rc 0（旧 R3b/R4/budget 未重跑，保留 revision1 已审结果） |
| 独立 Provider 竞态反例 | 通过，见 §3 与 `provider_race.json` |
| 独立 HIST60 51/51 运行时反例 | 通过，见 `hist60_runtime_51.json` |
| 独立身份重算 / probe list hash | 与冻结值一致 |
| 独立 patch/delivery/hash | 全部一致 |
| 旧 M2 回填/M3 | 未执行，不把旧 `D=null`/0 三元改判 |

## 8. 保留的已过项与边界

- revision1 已过的 F1（缓存重冻结身份/probe）、F2 原三 terminal 反例与合法 receipt、F3（identity/origin/hash、两臂一致、1 Hz）保留；本轮只针对 L1/L2/L3 新接口复核。
- 本轮无 measured G、`D_terminal`、C、OOM 或资源峰值；1 Hz 整卡峰仍只是采样下界。120/140 目标可达性、80 次 first/exit 加 terminal 的探针成本仍须实跑回答，不能用 CPU 证据替代。
- HIST60 train 适用性为 51，但本次未重扫 bag；stride 证据仍按“首版缓存无字段、未核”记录，不升级为已验证。
- 未启动 task-local ROS master，`rosparam get` 回读须在获授权运行中留证。
- 旧 M2/M1 原始产物与结论未改；M3 未执行；H6/Q1 不变。

## 9. 结论

M2V revision2 的 L1 锁内截止与点云写污染、L2 显式 `recv` 接线、L3 C/HIST60/stride 文本均已按 revision1 §6 的最小修法落实，且最终 patch、delivery 与哈希自洽。**限定接受该 CPU 修复与封包，可交用户审核新的 OFF→ON 两跑；不在本轮启动 GPU/ROS，也不把待测质量/资源项写成通过。**
