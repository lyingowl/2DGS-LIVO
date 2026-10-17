# T-M2V 独立审查

审查时点：2026-10-20 14:16 (+08:00)，只读审查；未启动 GPU/ROS/训练，未重扫大 bag，未重算 bag hash，未改源码、plan 或旧 M2 证据。  
审查对象：`output/s6/tmr_preflight/m2v/` 最终封包、`tm_budget_v2_prereg.md`、`tm_budget_v2_implementation_report.md`，以及 M2V1–M2V4 的新增真实接点。  
本报告只对上述时点读取到的最终封包负责；审查初期见到的中间 patch/hash 不作为最终结论。

独立复算产物：

- `output/s6/tmr_preflight/m2v_review/identity_recount.json`
- `output/s6/tmr_preflight/m2v_review/terminal_deadline_unknown.json`
- `output/s6/tmr_preflight/m2v_review/terminal_early_capture.json`
- `output/s6/tmr_preflight/m2v_review/terminal_missing_receipt.json`
- `output/s6/tmr_preflight/m2v_review/runner_identity_hash_probe.json`
- `output/s6/tmr_preflight/m2v_review/source_split_hash_probe.json`
- `output/s6/tmr_preflight/m2v_review/package_check.json`

## 1. 最终裁定

**限定接受 M2V 的 CPU 准备结构和最终封包，但不接受其进入新的 GPU/ROS 运行。**

接受的部分：

- Provider 已真正接入 `--tmr_identity_split`，缺身份/记录不匹配/歧义不退回到达计数；test 帧的 RGB 优化更新会被 ledger 拒绝。
- probe40 的 `[5,105)`、40×2.5 s、UTF-8 `tmrv2:{md5}:{record_index}` 最小 hash、空段不补、运行时 accepted+train 才评分，均与 plan 一致；实际 40/40，选定集 SHA256 仍为 `fff5431a...f337983b`。
- runner 两臂真实 argv 除 R3/path/runid 外一致；两臂使用同一 identity manifest；publisher 为系统 ROS Python，train 为 `gs_env`；R4 两臂均有 1 Hz 整卡采样入口。
- terminal 的目录/kind/lease、`poll_checkpoint` 在 missing finalize 前捕获、幂等、overrun 路径和独立于 120/140 target 的结构已经存在。
- 最终封包 223 个条目逐个校验 0 missing/0 size mismatch/0 SHA mismatch；`increment.patch` 对 dirty baseline 的 `git apply --check`/`apply` 均为 rc 0，10/10 文件与当前实现逐字节一致。

不接受为可运行版本的原因：

1. **HIST60 被整体强制为 test**，违反 plan 只要求“既有冻结 holdout 一律 test”的边界，并使 HIST60 支持域结构性归零。
2. **terminal 在 deadline 未知、提前结束、缺失完成 receipt 时会假成功**，给出 `strict_same_budget_quality_adopt=true`，甚至 `quality_adopt=true`。
3. **R3-only 停止检查过晚**：mid-iteration 越过 deadline 时，backward 和 densify/opacity reset 仍可修改地图，而当前 overrun 只跟踪 optimizer completion，可能漏标污染。

以上三项是进入新 GPU 运行前的阻断项；本轮没有新的质量/吞吐结论，不回填旧 M2，不启动 M3。

## 2. P1-1：HIST60 被无依据地整体转为 test

### 事实

`sampling_manifest.json` 中：

- `cal21` 与 `frozen_holdout_md5s` 完全相同（21/21）；
- `hist60` 与 holdout **不相交**，不是 holdout 子集；
- `hist60` 与 `train40` 有 6 个交集。

plan M2V2 只要求“既有冻结 holdout 身份一律 test”；HIST60 是旧历史身份，要求保留其身份并报告新 split 适用性，不能无依据整体转 test。

但实现中：

- `scripts/tmr_v2_current_bag_index.py:89` 把 `hist60` 放进 `old_test_domain`；
- `scripts/tmr_v2_current_bag_index.py:192` 又把 `hist60` 放进 `old_test_names`；
- `/home/zcyf/Project/2d-gaussian-splatting/docs/stage6/tmr_preflight/tm_budget_v2_prereg.md:76` 与 implementation report 第 70 行也把“holdout/CAL21/HIST60 一律 test”写成了策略。

### 实际影响（从缓存 metadata 复算，不重扫 bag）

当前 identity manifest：

| 项目 | 当前 |
|---|---:|
| RGB records | 2929 |
| test / train | 438 / 2491 |
| HIST60 base=train 但被强制 test | **51** |
| 其中与 old train40 重合 | **6** |
| old train40 -> new test | **10** |
| old test -> new train | 0 |

只保留 holdout/CAL21（二者同集合）的 test 优先后：

| 项目 | 修正后 |
|---|---:|
| test / train | **387 / 2542** |
| HIST60 base=train -> test | **0** |
| HIST60 split | 51 train / 9 test |
| old train40 -> new test | **4** |
| old test -> new train | 0 |
| probe selected | 40，选定集不变 |

独立复算见 `identity_recount.json`。由于当前 40 个 probe 选中身份都不属于旧 CAL21/HIST60/train40，**修正 hist60 后 probe 的选中集合与 `fff5431a...` 不变**，但不能保留旧的 identity 计数和策略文本。

此外，`utils/tmr_boundary.py:917` 的 HIST60 支持域要求 `split == 'train'`。当前把全部 60 个 HIST60 强制 test 后，HIST60 支持域在结构上只可能是 0；这不是“本轮没采到”，而是被 split 实现提前排除。

### 最小修法

1. 把 `old_test_domain` 改为只包含 `holdout`、`cal21`（若保留 cal21 作为 holdout 的显式别名也可，但二者当前同集合）。
2. 把 `old_test_names` 改为只包含 `holdout`、`cal21`；否则修正 split 后 `old_test_to_new_train` 会错误地变成 51。
3. 从缓存 `identity_split.json` 的 records 重冻结 split/count/index_summary，不重扫 1.5 GB bag；增加 `--from-cache` 或等价 re-split 入口。
4. 更新 prereg §4、implementation report 的 438/2491、10 个 old train40→test、以及“HIST60 一律 test”表述。
5. 对 HIST60 支持域明确报告 51 train / 9 test 的适用性；不要把 9 个新 test 身份静默当作“未采到”。

## 3. P1-2：terminal 在 deadline 未知/提前结束/缺失 receipt 时假成功

### 事实

`utils/tmr_boundary.py:526` 的 `capture_terminal()`：

- 只检查 `_terminal`、`terminal_enabled`、`_closed`；
- 不要求 `common_deadline_ns` 已知；
- 不要求实际到达 deadline；
- `strict_same_budget_quality_adopt` 仅等于 `not overrun`（`utils/tmr_boundary.py:624`），不要求 receipt 存在；
- `quality_adopt` 仅要求有 D（`:623`），也不要求 deadline 已知或 receipt 完整。

`train_slam.py:4588` 在训练循环结束后**无条件**调用 terminal，包括 ROS 提前结束、收敛提前退出、provider 提前结束等未到 deadline 的路径。

独立 CPU 反例（用真实 `R3Probe.capture_terminal` 和受控 CPU evaluate，不改源码）：

| 场景 | 结果 |
|---|---|
| `common_deadline_ns=None` | `strict=true`，`quality=true`，`n_D=1`，`completion_evidence=null` |
| deadline 在 1 s 后，提前调用 | `strict=true`，`deadline_detected=null`，`n_D=1` |
| deadline 已过，但从未调用 `note_gpu_completion` | `strict=true`，`receipt_count=0`，`n_D=1`，`overrun=false` |

产物：`terminal_deadline_unknown.json`、`terminal_early_capture.json`、`terminal_missing_receipt.json`。

这正是审查要求中“deadline 未知/receipt 缺不能假成功”的反例。它不会在正常完整运行中必然发生，但设计上允许多种真实提前结束/异常路径把非 deadline 地图标成严格同预算 terminal。

### 最小修法

1. `capture_terminal()` 只有在 `common_deadline_ns is not None` 且 deadline 已到达（`stop_requested()` 为真）时才允许写 terminal；否则写 `terminal_missing`/`not_reached` 并返回 `None`，不要写 `terminal/manifest.json` 的成功结构。
2. `train_slam.py:4588` 改成条件调用：仅 deadline 到达时调用；提前退出时记录 terminal 缺测原因，仍继续原 final_reeval/missing 流程。
3. manifest 增加显式 `deadline_known`、`deadline_reached`、`receipt_status`；`strict_same_budget_quality_adopt` 和 `quality_adopt` 必须同时要求 deadline known、receipt mapping 非空、terminal 行非空、无 overrun。
4. 把上述 3 个反例加入 `test_tmr_v2.py`；当前 10/10 测试没有覆盖它们。

## 4. P1-3：R3-only 检查过晚，deadline 后的 densify 可污染地图而不被 overrun 标记

### 事实

当前训练循环中：

- `train_slam.py:3980` 在 backward 前检查 R4 `expired()`；
- `train_slam.py:3986` 执行 `total_loss.backward()`；
- `train_slam.py:4018` 执行 `densify_and_prune`，`:4041` 可执行 `reset_opacity`；
- R3 的 `stop_requested()` 检查在 `train_slam.py:4081`，位于 backward/densify 之后、optimizer step 之前。

因此 deadline 落在一次 iteration 中间时，R3 路径仍可完成 backward 和 densify/opacity reset，修改地图；而 `note_gpu_completion()` 只记录 optimizer step 的 completion，不记录 densify/opacity reset。随后 terminal 可能得到 `overrun_contaminated=false` 和 `strict_same_budget_quality_adopt=true`，地图实际已包含 deadline 后的 densify 修改。

这不满足“首个 deadline 停新优化/摄入”和“GPU>=deadline 污染如实记录”的边界；报告里“R3 same pre-step point as R4”的说法也不准确，R4 在 backward 前还有一次检查，R3 没有。

### 最小修法

优先在 `train_slam.py:3980` 旁增加：

```python
if r3_probe is not None and r3_probe.stop_requested():
    break
```

即在 backward 和 densify 前终止当前 iteration；保留 `:4081` 作为第二道防线。若出于其他原因不能提前退出，则必须在 `:4081` 触发时记录 `map_mutation_after_deadline=true`，并强制 terminal `overrun_contaminated=true`、strict adoption false；不能只检查 optimizer completion。

## 5. P2：需要修但不单独构成当前运行阻断

### P2-1 identity bag/origin 未校验，`identity_split_sha256` 字段写错

实际当前包的值是一致的：identity `bag_sha256` 与 facts 相同，`publication_origin_sec` 与 facts 相同，40 个 probe 身份均为 train/eligible/nonambiguous。独立复算也确认 `probe40.selected_sha256` = `fff5431a...`。

但 runner 没有校验：

- `load_frozen_inputs()`/`prepare()` 不检查 identity 的 `bag_sha256`/`publication_origin_sec` 与 `bag_facts.json` 一致；把 identity 的 `bag_sha256` 和 origin 改错后，`prepare` 仍然 rc 0（`runner_identity_hash_probe.json`）。
- `SourceSplitIndex.resolve()` 不检查 provenance 的 `bag_sha256`；构造不同 hash 的 provenance 仍返回 accepted（`source_split_hash_probe.json`）。生产 reader 有 gate，但索引层应 fail-closed。
- `scripts/tm_budget_v2_runner.py:116` 的 `identity_split_sha256=probe.get('selected_sha256')` 实际存的是 probe 选中集 hash；当前 identity manifest 文件 hash 为 `16930de6...be2`，不是该字段值。

最小修法：`prepare`/`dry-run` 断言 identity 的 bag hash、origin、probe selected hash 与 facts/manifest 一致；`SourceSplitIndex` 构造或 resolve 时校验 provenance bag hash；字段改名为 `probe_selected_sha256`，另存真正的 `identity_split_sha256`。

### P2-2 dataset live 标签仍是不存在的路径

`scripts/tm_budget_runner.py:44` 默认 `ROOT / 'data/m3dgr'`，该目录不存在；v2 的 `prepare`/`commands.json`/prereg 仍使用 `data/m3dgr`。当前 `source_path` 主要作为 live 入口/network_gui 标签，不读取该目录，所以这不是已证的硬崩溃；但不符合“使用存在仓库目录作 live 标签”的要求，也使 prereg 命令不自洽。

最小修法：v2 默认 `--dataset` 设为仓库根目录（M2 已使用 `/home/zcyf/Project/2d-gaussian-splatting`），重新 `prepare` 并更新 prereg 命令；或在 prereg 中显式传存在的目录。

### P2-3 修正 HIST60 后不应重扫 bag

index 脚本目前只有整 bag 扫描入口。修正 HIST60 只需按缓存 records 重算 split；本审查已用 `identity_recount.py` 从缓存重冻结并确认 probe 集合不变。建议给 index 脚本增加 `--from-cache`/`--rebuild-split`，避免下一次修正触发 1.5 GB bag 重扫。

### P2-4 HIST60 支持域的 split 适用性仍需报告

即使修正 P1-1，`utils/tmr_boundary.py:917` 仍只把 `hist60` 的 train 部分计入支持域；9 个 base-test 的 HIST60 会被排除。若要保持旧身份的可审查性，应在 checkpoint/terminal 输出中分别报告 HIST60 的 train/test 适用性，而不是只给一个会受 split 影响的 measured 数。

### P2-5 dry-run 的 identity parity 与 terminal 边界测试覆盖不足

`dry_run` 把 `tmr_identity_split` 放进 `IGNORED_PARITY_KEYS`，只单独检查有效 argv 等于 arm cfg，不检查两臂 identity 是否是同一文件；当前实际一致，但应补一个跨臂 identity equality 断言。terminal 的 deadline unknown/early exit/missing receipt 三个反例当前均无测试。

### P2-6 转换函数未处理 ROS row stride

`ros_image_to_rgb()` 只用 `height/width/data/encoding`，未使用 `msg.step`。当前 bag 的 2929 个 RGB 记录均为 `bgr8 320×240`，index 与生产共用同一函数，故当前身份一致；但带行 padding 的编码会同时算错 payload 语义。至少应在 index 中记录/拒绝 `step != width*channels`。

## 6. 已核通过的部分（不因上述问题回退）

- 封包最终 hash 校验：`delivery_manifest.json` 223 条，0 missing/0 mismatch；`patch_check.json` 与当前 `increment.patch` 对应；独立 tempfile + `subprocess` cwd 的 `git apply` 10/10 文件逐字节一致。
- Provider：`scene/__init__.py` 构造时加载 `SourceSplitIndex`，`_resolve_frame_split()` 只用 record index + image MD5；无 identity 时不使用 `_total_ingested`；test 的 `note_rgb_update` 抛错。包内 R3b 16 与 budget runner 28 的回归记录覆盖 drop/reorder/duplicate header 的 fail-closed 方向；本轮没有重复跑这两套旧回归。
- probe40：规则、左闭右开区间、每段最多 1、空段不补、无质量筛选；实际 40/40；最多 80 次 first/exit + 1 次 terminal 负载已登记。
- runner：独立解析两臂真实 argv，差异仅为声明的 path/runid/R3 字段；两臂同一 identity，recv/采样/预算相同；`run` 仍拒绝无 `--execute`。
- 1 Hz 整卡采样：两臂均有 R4 目录；`resource()` 在训练循环入口调用，close 强制采样；缺样标 unavailable，峰值语义为 sampled lower bound。
- terminal 结构本身：独立 `terminal/`、独立 kind、slot lease 下 `torch.cuda.synchronize()`、`poll_checkpoint()` 在 missing finalize 之前、重复调用幂等；包内 `checks.json` 记录 v2 10/0、R3b 16/0、R4 19/0、budget 28/0 均通过，本轮只独立复跑了 terminal 三个边界反例，未重复整套回归。
- 最终封包关键 hash（本报告时点）：
  - `delivery_manifest.json` `0de8ae956f33e00a59120064d6a93b32b4f146914ea2a2050a0cd377bd1496d3`
  - `increment.patch` `accdc125f3b76952a91503bd798955eae6d2a497710e6fac7e734dc19355db77`
  - `patch_check.json` `1f36e49df1edde4c0b0ff653ce7c7913d92b008bb49e1f6b9bca17512c2560a5`
  - `identity_split.json` `16930de686fa0ae1d9e56e546f6a641623a3dfbf233f50706e93f19bbb933be2`
  - `probe40.json` `87389a130e60b2c59792dc6b8071c4ca15dd13fe07c0edc92740dca8b75cf3f2`
  - prereg `bd9429e87c9a4b2ed345fb6e47d969942e46a302231ac7516b1c67bcac7b13e3`
  - implementation report `d2249066df48002c341bfbf8a2c244d7ed537dc4b00775ce8ee369ed3a118793`

## 7. 建议修复顺序

1. 修 HIST60 split（P1-1），从缓存重冻结 identity/count，不改 probe 选中集；更新 prereg/report/support 文本。
2. 修 terminal 的 deadline/receipt 门控（P1-2），把三个 CPU 反例加入测试。
3. 把 R3 deadline 检查前移到 backward/densify 前（P1-3）；至少确保 terminal 能标记任何 deadline 后地图修改。
4. 补 identity bag/origin/hash 校验与真实 `identity_split_sha256`，修 dataset live 标签（P2-1/P2-2）。
5. 重新跑定向 CPU 检查、重新生成封包并重新独立复验；在 P1 修完并重新封包前，不启动新 GPU/ROS 运行。

## 8. 结论

M2V 的 CPU 接线方向正确，Provider 固定 split、probe40、runner 两臂对齐和 terminal 的基本结构均可保留；最终封包与补丁完整性也通过独立校验。但 HIST60 身份规则、terminal 的假成功路径、以及 R3 deadline 检查位置这三项会直接影响新 split/terminal 结论，属于运行前必须修的最小集。

因此：**限定接受 M2V CPU 准备与封包完整性；不接受为可直接启动的新 GPU/ROS 运行版本。** 旧 M2 的 `D=null`/`0` 三元结论不回填；本轮没有新的质量、吞吐或 M3 结论。
