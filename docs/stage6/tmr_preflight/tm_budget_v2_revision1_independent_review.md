# T-M2V revision1 独立最终定点复验

审查时点：2026-10-20 14:35 (+08:00)。只读复验；未启动 GPU、ROS、publisher 或训练，未重扫/重算大 bag，未改实现、plan、旧证据或旧 M2 结论。  
复验对象：`output/s6/tmr_preflight/m2v/` 最终 revision1 封包、`tm_budget_v2_prereg.md`、`tm_budget_v2_implementation_report.md`，以及 M2V-F1/F2/F3 的当前真实接点。  
独立产物均在 `output/s6/tmr_preflight/m2v_review/revision1/`；本报告不引用 `/tmp` 会话日志。

## 1. 最终裁定

**限定接受 M2V revision1 的 CPU 修复、定向证据与封包完整性；不接受为可直接交给用户启动新 GPU/ROS 运行的版本。**

首版三项 P1 中，HIST60 split、terminal 未知/早退/缺 receipt 假成功、R3-only backward/densify 前 guard 与 densify/reset 跨 deadline 登记，已按原反例修复并通过独立复验。封包、两套 patch、identity/probe hash 和 575 条 delivery 条目也通过独立校验。

但仍有以下具体阻断，均不需要 GPU 即可确认：

1. **Provider/point 的 deadline 检查在串行化锁之外**：cloud 在 deadline 前通过 `_measurement_closed()`，等待 `map_lock` 期间越过 deadline，随后仍进入 `_process_cloud_unchecked()` 执行 bootstrap/extend。该地图写没有 `map_mutation`/optimizer receipt，terminal 仍可给出 `strict_same_budget_quality_adopt=true`。独立 CPU 复现见 `f2_point_provider_race.json`，写入发生在 deadline 后约 101 ms。
2. **可执行 run 路径没有真正设置 `~time_alignment_mode=recv`**：`ros_bridge.py:126` 在构造时读取 ROS 私有参数，默认 `header`；v2 的 commands/dry-run/run 没有 `rosparam set`，train_slam 也没有 `set_param`。当前缓存 header 年龄约 `6.004e7 s`，远超 CameraProvider 的 4 s stale 阈值。runner 的 argv/metadata 不能证明该参数已生效；M2 报告要求的运行期 `rosparam set /slam_2dgs_train/time_alignment_mode recv` 没有进入 v2 预注册或 runner。
3. **预注册缺少 C≤5% 工程线**：`tm_budget_v2_prereg.md:133` 给了 `C = 1 − r_ON/r_OFF`，但没有 `plan.md:3976`（M2V3）要求的 `C≤5%` 判定线；因此新跑的 C 结果没有预先声明的裁决口径。

另有两点不单独构成“启动 GPU 运行”的阻断，但属于尚未收口的 F1/F3 证据缺口，建议与上述最小修一起处理：HIST60 运行时 coverage 仍按 60 要求、只计 51 个 train，且 checkpoint/terminal 不输出 51/9 split applicability；冻结 identity 缓存没有 `step`/`row_bytes` 字段，当前 converter/index 的 stride 拒绝已验证，但“索引记录 stride”在交付 manifest 中没有证据。

旧 M2 仍为 `D=null`，不回填；本轮没有新的质量、吞吐、C、OOM 或 M3 结论。

## 2. F1：HIST60 缓存重冻结、旧 holdout/test 优先与 probe hash

独立脚本 `f1_recount.py` 只读 `revision1/before/identity/identity_split.json` 与旧 sampling manifest，按规则重新计算，不调用 `refreeze_rows`，不重扫 bag。

| 项目 | 独立复算 | 封包 |
|---|---:|---:|
| RGB records | 2929 | 2929 |
| test / train | **387 / 2542** | 387 / 2542 |
| ambiguous duplicate groups | 0 | 0 |
| HIST60 rows | 60 | 60 |
| HIST60 split | **51 train / 9 test** | 51 / 9 |
| CAL21 / holdout | 21 / 21，二者同集合 | 21 / 21 |
| CAL21 test / train | 21 / 0 | 21 / 0 |
| old train40 -> new test | **4** | 4 |
| old test -> new train | **0** | 0 |
| probe selected | **40 / 40**，0 empty | 40 / 40 |
| probe selected SHA256 | **`fff5431a...f337983b`** | 同 |
| record mismatch vs 当前 manifest | **0** | — |

- 独立重算的 40 段候选分母、每段最小 `SHA256("tmrv2:{md5}:{record_index}")`、空段不补、selected 顺序和 manifest 完全一致；`selected_sha256` 与首版审查的 `fff5431a...` 相同。
- `index_summary.json` 明确 `bag_rescanned=false`，`from_cache` 指向首版缓存；没有第二次 bag 扫描。
- `bag_sha256` 与 PF1 facts 一致；`cal21 == frozen_holdout_md5s`，HIST60 不再被强制 test。静态 `support_domains.json` 已报告 `hist60.split_applicability={train:51,test:9}`。

**残留（非 D_terminal 运行阻断）**：`utils/tmr_boundary.py:1079` 只把 `split=train` 的 HIST60 计入支持域，但 `:1092` 仍把 `required_for_contract` 设为 60。独立 CPU 运行 `f1_hist60_runtime_probe.py` 得到：51 个 train 全部 measured 时，`hist60.status=insufficient`，`required_for_contract=60`，且 checkpoint coverage 不含 51/9 的 split 字段（`f1_hist60_runtime.json`）。这不是主终点 D_terminal 的阻断，但意味着“checkpoint/terminal 报告 HIST60 适用性”的 P2-4 仍未真正完成；最小修法见 §6.4。

## 3. F2：terminal 三反例、合法 receipt 与地图污染

独立脚本 `f2_probe_terminal_edges.py` 使用真实 `R3Probe.capture_terminal()`/`map_mutation()` 和受控 CPU evaluate，不导入 `test_tmr_v2.py` 的断言。

| 场景 | 独立结果 |
|---|---|
| deadline 未知 | `capture_terminal()` 返回 `None`；不写 `terminal/manifest.json`；`terminal_missing.json` reason=`deadline_unknown`，`terminal_manifest_written=false`；无 `terminal_watermark` 事件 |
| deadline 未到（提前结束） | 返回 `None`；不写成功 manifest；reason=`deadline_not_reached`，`deadline_known=true`，`deadline_reached=false` |
| deadline 已过但无 completion receipt | 写描述性 terminal manifest，但 `receipt_status=missing`，`receipt_count=0`，`n_D_terminal_non_null=0`，`quality_adopt=false`，`strict_same_budget_quality_adopt=false` |
| 正常完整合法 receipt | `receipt_status=complete`，`overrun_contaminated=false`，`n_D_terminal_non_null=1`，`D_terminal=5.0`，`G=10.0`，strict=true |
| 无 optimizer、densify map mutation 跨 deadline | `map_mutation_after_deadline=true`，`out_of_bounds_completions=[]`，`overrun_contaminated=true`，strict=false，D_terminal 不采纳 |

主循环静态接点也已核对：`train_slam.py:3983` 的 R3 stop 在 `total_loss.backward()` 前；`:4092` 在 optimizer step 前；`:4026/:4052/:4154` 的 densify/reset/dynamic prune 均由 `r3_probe.map_mutation(...)` 包裹；`:4209` 在 CUDA synchronize 后登记 completion；`:4604` 只在 deadline 已知且到达时调用 terminal，否则 `note_terminal_missing`。原 P1-3 的 train-loop 反例已修复。

### 3.1 新阻断：PointCloudProvider 的 deadline 检查与 map_lock 顺序

代码事实：

- `scene/__init__.py:1003` 在进入 `with probe.map_lock` 之前调用 `_measurement_closed()`；
- `:1012` 才获取 `probe.map_lock`，`:1019` 进入 `_process_cloud_unchecked()`；
- 生产路径 `_process_cloud_unchecked()` 在 `:1066` 获取 `self._lock`，随后 `:1072` bootstrap 或 `:1114` extend，确实会改地图；
- training loop 在 `train_slam.py:3487` 持有同一个 `gaussians_lock`，所以 ingest 线程可以在这把锁上等待越过 deadline。

独立复现 `f2_point_provider_race_probe.py`：真实 `R3Probe.offer()`、真实 `PointCloudProvider._process_cloud()` 和真实 `_process_cloud_unchecked()` 路径；仅把 ledger 固定为 current/accept、把最终 `_extend()` 换成记录器以观察地图写时间。结果（`f2_point_provider_race.json`）：

```json
{
  "write_after_deadline": true,
  "write_delay_after_deadline_ms": 100.97,
  "closed_after_deadline": "r3_common_deadline",
  "tracked_map_mutations": [],
  "map_mutation_after_deadline": false,
  "out_of_bounds_completions": [],
  "overrun_contaminated": false,
  "receipt_status": "complete",
  "quality_adopt": true,
  "strict_same_budget_quality_adopt": true
}
```

即：真实 `_process_cloud_unchecked()` 在 deadline 后约 101 ms 到达 `_extend()`（生产路径确实会追加地图点），而 terminal 只看 `_gpu_completions` 和 `_map_mutations`，没有看到这次写，仍判 strict=true。因此这是 strict terminal 的实质污染，不是“泛泛防御”。

同一 check-before-lock 模式也存在于：

- `CameraProvider`：`:506` 检查，`:588` 才获取 `probe.map_lock + _cameras_lock`，`:590` 调 `offer('rgb')`；
- OFF/R4 点云路径：`:1003` 检查，`:1066` 才获取 `self._lock`，随后 bootstrap/extend。OFF 没有 R3 probe，不能靠 `probe.offer` 的 frozen 拒绝兜底。

这是 revision1 尚未覆盖的新 P1；现有 16 项 v2 测试覆盖了 `R3Probe.map_mutation()` 的 deadline 穿越，但没有覆盖 Provider 的 check-before-lock 顺序。它直接影响两臂的 strict terminal 采纳，也违反“deadline 后停止新摄入/新地图写”的预算边界。

## 4. F3：identity/origin/hash、两臂一致、stride 与 1 Hz

独立脚本 `f3_identity_probe.py` 在临时 package 上调用真实 `prepare`/`dry_run`；未改最终包。

| 检查 | 结果 |
|---|---|
| 篡改 identity `bag_sha256` | `prepare` 拒绝：`identity bag_sha256 does not match bag_facts` |
| 篡改 identity `publication_origin_sec` | 拒绝：`identity publication_origin_sec does not match bag_facts` |
| 篡改 probe `selected_sha256` | 拒绝：`probe selected_sha256 does not match the selected list` |
| 篡改 probe selected MD5 / count | 拒绝（record mismatch / count mismatch） |
| prepare 后篡改 identity 文件 | `dry_run` 拒绝：`ON R3 identity_split_sha256 does not match the real file` |
| `SourceSplitIndex` 错误 provenance bag hash | 返回 `provenance_bag_sha256_mismatch`，不 accepted |
| 两臂 identity | 同一路径；`identity_parity=true` |
| 真实 identity 文件 hash vs probe hash | `identity_split_sha256=8b1e...`；`probe_selected_sha256=fff5...`，字段分离且分别匹配 |
| dataset live 标签 | `/home/zcyf/Project/2d-gaussian-splatting`，仓库根真实存在 |
| 共享转换 tight bgr8 | tight 与不带 step 结果一致，且等于源 RGB |
| 共享转换 padded stride | `ros_image_to_rgb(step=52)` 与 `validate_row_stride(...52)` 均拒绝 |
| 当前缓存形状 | 2929 条全部 `bgr8 320x240` |

1 Hz 整卡采样独立 CPU 模拟 `f3_monitor_probe.py`：两臂各自创建/关闭 `FlowLedger`，模拟 `nvidia-smi` 失败时两次采样、rate-limit 生效、close 强制采样；两臂 summary 均为 `sample_count=2`、`sampled_peak_bytes=null`、`status=unavailable: OSError`，并写出 `events.jsonl`/`integrity_service.json`（`f3_monitor_probe.json`）。两臂 `tmr_r4_dir` 不同且都非空；train_slam 的 construction/loop/close 入口均存在。

**残留（证据缺口）**：冻结的 identity 缓存由首版扫描产生，records 中没有 `step`/`row_bytes` 字段（`f3_identity_probe.json` 的 `step_fields_present=false`）。首版 `revision1/baseline/utils/image_identity.py:18-28` 的 `ros_image_to_rgb` 不接收 `step`，也不做 payload length / stride 校验，只用 `reshape(height, width, -1)`；因此本次实际使用的 manifest 不能从文件本身独立审计 stride，也不能证明首版扫描没有把 padded row 折进 shape。当前 `utils/image_identity.py` 与 `tmr_v2_current_bag_index.validate_row_stride` 已对 tight bgr8 作出正确结果并拒绝 padded step，当前 2929 条缓存又全部是 320x240 bgr8；若 bag 确为 tight，新旧转换 hash 一致；若不是，当前生产/索引路径会 fail-closed，而不是静默错配。但 implementation report 的“索引记录 stride”强于交付证据，未达到可独立审计的程度。

### 4.1 新阻断：`recv` ROS 参数没有进入可执行 run 路径

代码与命令事实：

- `ros_bridge.py:126`：`self.time_alignment_mode = rospy.get_param('~time_alignment_mode', 'header')`，在 `SLAMDataBridge` 构造时读取；
- `train_slam.py:2429` 才 `rospy.init_node('slam_2dgs_train')`，`:2834` 构造 `SLAMDataBridge`；train_slam 中没有 `set_param`；
- `scripts/tm_budget_v2_runner.py:411-415` 直接 `subprocess` 启动 publisher/train，没有 `rosparam set`，也没有启动/校验 ROS master；
- `commands.json` 的两臂 train argv 没有 `time_alignment` 参数，publisher argv 也没有 `rosparam`；
- v2 prereg 完全不提 `time_alignment_mode`；M2 报告明确要求外部 `rosparam set /slam_2dgs_train/time_alignment_mode recv`。

`f3_recv_probe.json` 从缓存 header 时间得到：`header_age_sec_max≈6.004e7 s`；`scene/__init__.py:229` 的 `max_keyframe_age_sec` 默认 4 s，`:530` 会按 `keyframe_age > 4 s` 丢弃。若实际 run 仍用默认 `header`，当前 bag 的帧会被 stale 过滤掉，和 M2 首次实跑前的现象同类。  
`dry_run` 只证明了 real argv/config parity；它不能证明 ROS 私有参数已生效。因此不能把 runner 的 metadata 当作 `recv` 已生效的证据。

## 5. F4：命令、endpoint、delivery 与 patch

### 5.1 两臂命令与 endpoint

独立读取 `commands.json`/`prepare.json`/`dry_run.json`/ON R3 manifest：

- 固定顺序 `off_s0` -> `on_s0`；publisher 为 `/usr/bin/python3`，train 为 `gs_env`；
- `--dataset=/home/zcyf/Project/2d-gaussian-splatting`，是存在的仓库根；
- 两臂同一 identity manifest；唯一声明的质量差异是 ON 的 `--tmr_r3_manifest`；
- common deadline offset `139.869257 s`；targets `[120,140]` 仍为附加诊断；
- ON `terminal_snapshot=true`；train list 为 probe40 的 40 个身份；`max_first_exit_renders=80`；
- `dry_run.ok=true`、`identity_parity=true`、declared differences 仅为 path/runid/R3 字段；
- `run` 无 `--execute` 返回 rc 1，拒绝启动；
- prereg 已有 `>=20` 合法三元、coverage `>=90%`、`No OOM`、`D_terminal = exit − terminal`、`G` 和 actual watermark 语义；**没有** `C≤5%` 工程线。

### 5.2 delivery、patch 与 hash

独立用 tempfile + `subprocess(cwd=...)` 重建 baseline 并 `git apply --check/apply`，不 shell `cd`、不使用 `rm`：

| 项目 | 结果 |
|---|---|
| `increment.patch` SHA256 | `6ad6c097cc6115688cd3769350fef248912ac8fe4be65162aa5feb080465e602` |
| `revision1/fix.patch` SHA256 | `67bbe44e5f108f0af4e154badacd420a2c4e6272ce74bcc2df6d9082cd29aca8` |
| total patch apply check / apply | rc 0 / 0 |
| total patch 10 文件 | 10/10 与当前工作树逐字节一致 |
| fix patch apply check / apply | rc 0 / 0 |
| fix patch 10 文件 | 10/10 逐字节一致 |
| `patch_check.json` / `revision1/patch_check.json` | `0fa97926...` / `a5eaa909...`，与报告一致 |
| `checks.json` / `revision1/summary.json` | `4eb83c48...` / `9aaedcdb...`，与报告一致 |
| `delivery_manifest.json` | `03b936a5...`，575 entries，**0 missing / 0 size / 0 SHA mismatch** |
| `identity_split.json` | `8b1e0ed6...` |
| probe selected SHA256 | `fff5431a...` |
| 当前 prereg / implementation report | `12a61db9...` / `5c0a19de...` |

`test_tmr_v2.py` 独立重跑 16/16 通过；R3b、R4、budget runner 的旧回归本轮未重跑，只核对其交付结果文件为 16/0、19/0、28/0，且这些文件在 575 条 delivery manifest 中逐字节匹配。

## 6. 最小修法（按阻断优先级）

1. **Provider/point 的 deadline 原子重检（必须先修）**  
   在 `PointCloudProvider._process_cloud()` 获取 `probe.map_lock` 后、`offer`/`_process_cloud_unchecked` 前再次检查 `_measurement_closed()`；在 `_process_cloud_unchecked()` 获取 `self._lock` 后（`:1066`）再检查一次，覆盖 OFF/R4 无 probe 路径。CameraProvider 在获取 `probe.map_lock + _cameras_lock` 后（`:588`）也要重检，再 `offer('rgb')`/接受。重检必须与 terminal capture 使用同一把锁，检查失败时 emit reason 并丢弃，不进入 bootstrap/extend。可把该检查收进 `R3Probe.offer()`（在持有 `map_lock` 时检查 `stop_requested()`）以统一 R3 路径，但 OFF 仍需自己的锁内检查。  
   建议新增一个 CPU 回归：主线程先持锁、ingest 线程已通过 `_measurement_closed()` 后阻塞，越过 deadline 再释放；断言没有 `_process_cloud_unchecked` 调用，或 terminal 被标 overrun。保留现有 terminal 三反例和 map_mutation 测试。

2. **让 `recv` 参数成为可执行路径的一部分**  
   二选一：  
   - 在 prereg 的 run 前加入 task-local ROS master 和 `rosparam set /slam_2dgs_train/time_alignment_mode recv`，并在启动 train 前用 `rosparam get` 记录实际值；或  
   - 给 train_slam 增加显式 `--tmr_time_alignment_mode recv`，在 `rospy.init_node` 之后、`SLAMDataBridge` 构造之前 `rospy.set_param`，并让两臂 argv 都带该参数；`dry_run` 校验解析后的参数值。  
   不应只依赖 `slam_cfg.json`/runner 输出，因为 bridge 不读它。修完后在运行证据中记录实际 `time_alignment_mode=recv`、`time_offset_sec=0`。

3. **补 prereg C≤5% 工程线**  
   在 `tm_budget_v2_prereg.md` §5 明确写出：`C = 1 − r_ON/r_OFF`；工程线 `C ≤ 5%`；负值照实报告、不 clamp；超过 5% 记工程线未达，而不是质量通过。该修改只影响 prereg 文本/hash，不需要 GPU；更新报告中的 prereg hash 即可。

4. **HIST60 运行时支持域（建议同批修）**  
   在 `R3Probe.checkpoint()` 的 hist60 coverage 中把 `required_for_contract` 改为 train-applicable 数（当前 51），并输出 `split_applicability={train:51,test:9}`/`n_train`/`n_test`；不要继续用 60 要求 51。这样 checkpoint/terminal 与静态 `support_domains.json` 的 51/9 口径一致。该修复不需要 GPU。

5. **stride 证据（可选，非运行阻断）**  
   若不再扫描 bag，可在 manifest/报告明确“首版缓存早于 stride 字段；旧转换不校验 `step`/payload length，当前 2929 条缓存只记录了 bgr8 320x240，不能从文件独立证明 tight”；若要满足“索引记录 stride”，需要对固定 bag 做一次受控定向扫描或补存 `stride_verified` 记录。不要声称当前 records 已含 `step`。

## 7. 已通过并建议保留的部分

- F1 缓存重冻结：2929 RGB，387 test / 2542 train，HIST60 51/9，old train40->test 4，old test->train 0，0 ambiguous，probe 40/40 且 hash `fff5431a...` 不变；未重扫 bag。
- F2 原三反例：unknown/early 不写成功 terminal；missing receipt strict/adopt false；合法完整 receipt 仍得 D_terminal/G；train-loop densify/reset 跨 deadline 已由 `map_mutation` 标污染。
- F3：identity bag/origin/probe hash 篡改均 fail-closed；SourceSplitIndex 错误 bag hash 拒绝；两臂同一 identity；真实 identity 文件 hash 与 probe hash 分离；tight bgr8 与 padded stride 行为正确；1 Hz 两臂采样/lifecycle/missing null 的 CPU 模拟通过；dataset 为仓库根。
- F4：575 条 delivery 全部匹配；total/fix patch `git apply --check/apply` rc 0/0，10/10 字节一致；v2 16/16；run guard rc 1；两臂命令/预算/targets/identity parity 正确。

## 8. 边界与结论

- 本轮没有 GPU/ROS 实跑，没有 measured G、D_terminal、C、OOM 或资源峰值；不把 CPU 结果冒充真机结果。
- 旧 M2 的 `D=null`/0 三元结论不回填；M3 不执行；不做完整 ATS 或长期验收。
- 结论：**限定接受 revision1 的 CPU 修复与封包完整性；因 Provider/point 的 deadline-lock 竞态、`recv` 参数未进入可执行路径、prereg 缺 C≤5%，不接受为可直接启动的新 GPU/ROS 运行版本。** 修完 §6.1–6.3 后只需针对这三处重新复验；§6.4/6.5 可同批修，已通过的 F1/F2/F3/F4 证据保留。
