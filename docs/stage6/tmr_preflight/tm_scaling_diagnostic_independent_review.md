# SCALE-D `_scaling` 诊断独立复核

日期：2026-10-21  
复核对象：`docs/stage6/tmr_preflight/tm_scaling_diagnostic_report.md`、`tm_scaling_diagnostic_prereg.md`、`output/s6/tmr_preflight/scaling_diagnostic/`  
复核范围：只读旧 M2V-R 产物、当前 `scene/gaussian_model.py`、`utils/render_snapshot.py`、`utils/tmr_boundary.py`、`submodules/simple-knn/simple_knn.cu`；CPU 数值复算与补丁/哈希核验。未启动 GPU、ROS、publisher 或训练，未改代码、plan、旧 run、旧报告。

## 1. 复核结论

**代码级缺陷成立，旧 run 的实际失败谓词/值仍未观测。**

- `simple-knn` 的 `boxMeanDist` 用 3 个 `FLT_MAX` 槽位初始化，缺少邻居时不填满；`(best[0]+best[1]+best[2])/3.0f` 在 float32 下对 `N=1/2` 溢出为 `+inf`，对 `N=3` 得 `≈FLT_MAX/3≈1.134e38`（有限但异常巨大），对 `N>=4` 正常。该机制已由 kernel 源码和 CPU 数值复算独立确认。
- 旧 run 只保存了 `snapshot_missing.reason = "invalid render tensor: _scaling"`，没有保存失败快照张量、checkpoint 或 PLY。因此旧 run 只能确认“字段是 `_scaling`”，不能确认“谓词是 `finite`”或“值是 `+inf`、无 NaN”。报告开头的 `finite/+inf/no NaN` 是 CPU 反例结论，不是旧 run 事实，必须改写。
- 时间线支持“小批量 extend 是候选根因”，但不是旧 run 的已确认因果。最后一次成功快照 iteration 792（map_epoch 1191）之后、exit 失败 iteration 851 之前，确实出现了两次 `added=2`；792 与 851 之间没有成功快照。该候选强度较高，但仍缺少失败张量直接落盘。
- 修复只覆盖 `extend_xyz` 的 `n_new<4` 分支，未跳过点、未改预算、未改 `n_new>=4` 的 CUDA 路径；这部分实现可接受。仍有两个需要说明的边界：`n=2/3` 用的是“新批次内部”邻居而非 existing map 邻居；`create_from_pcd` 仍无条件调用 `distCUDA2`，bootstrap 点数 `<4` 时同类缺陷仍存在。
- 诊断补丁只在失败分支收集信息，不放宽 `validate_state`，不覆盖原异常，正常路径不增加全量同步；可接受。诊断 payload 有 `phase`、epoch、iteration，但没有单独的 `operation`/`last_map_mutation_kind` 字段；需要补字段或在报告中明确从 `events.jsonl` 连接。
- 交付哈希与 `check_apply.py` 临时树试应用通过；补丁是相对 dirty baseline 的增量，不是相对 clean HEAD 的补丁，这一点应在交付说明中保持明确。
- 预注册的“一次短 ON”方向正确，但需要明确：**要确认旧根因，应运行“仅诊断、保留旧 `extend_xyz`”的 ON 到首次失败；运行修复版最多只能验证修复，不能确认旧根因，且可能以“无失败”空结果结束。** 不应再加一套 OFF/ON；如果只允许一次，按问题二选一。

**总判定：条件接受（conditional accept）。** 修复实现和诊断实现可保留；报告必须修订证据分级与若干措辞，预注册必须明确单次 run 的版本与目的。

## 2. 证据分级

| 主张 | 直接证据 | 复核判定 |
|---|---|---|
| 旧 run 失败字段是 `_scaling` | `on_s0/model/tmr_r3/events.jsonl` 两条 `snapshot_missing.reason` | 已观测 |
| 旧 run 失败谓词是 `finite` | 旧 events 无 `failure_detail`；无失败张量 | **未观测** |
| 旧 run 失败值是 `+inf`、无 NaN | 同上 | **未观测** |
| `N=1/2` 的 `distCUDA2` 为 `+inf` | `simple_knn.cu:154-182` + float32 复算 | 代码/CPU 确认 |
| `N=3` 为巨大有限值 | 同上，`FLT_MAX/3` | 代码/CPU 确认 |
| `N>=4` 正常 | 3 个有限槽位 | 代码/CPU 确认 |
| 小批量 extend 是旧 run 候选根因 | iteration 792 成功、851 失败、两次 `added=2` 位于两者之间 | 时间线支持，未直接落盘 |
| terminal 1146 与 851 同因 | 只有相同 reason；无 terminal 张量 | 一致但未确认 |
| 并发读取不是原因 | capture 在 `map_lock` 内、失败前后 map_epoch 稳定 | 代码/事件支持，非直接张量证据 |
| 修复的 `n<4` 分支不再产生 Inf | CPU mock `extend_xyz` 与数值复算 | 分支/CPU 确认，非 GPU 实测 |

旧 run 没有 checkpoint/PLY/快照 state 文件，复核时再次确认 `on_s0` 下没有 `.pth`、`.ply` 或 snapshot 文件。报告中“旧运行没有保存张量”这一点准确；问题在于 §1 把 CPU 结论写成了旧 run 结论。

## 3. Kernel 数值复核

`submodules/simple-knn/simple_knn.cu:148-182`：

- `float best[3] = {FLT_MAX, FLT_MAX, FLT_MAX}`（第 154 行）。
- 候选只排除自身；`N<=3` 时最多只有 `N-1` 个有限候选。
- 第 182 行直接求和再除以 `3.0f`，没有把未用槽位替换成 0，也没有检查有限性。

独立 CPU 复算（`output/s6/tmr_preflight/scaling_diagnostic_review/verify_cpu_numerics.py`，结果 `verification_results.json`）：

| N | `dist2` | `_scaling=log(sqrt(max(dist2,1e-7)))` | 有限 |
|---:|---|---:|---|
| 1 | `+inf` | `+inf` | 否 |
| 2 | `+inf` | `+inf` | 否 |
| 3 | `1.1342744887950962e38` | `43.81211471557617` | 是（异常巨大） |
| 4 | `0.046666670590639114` | `-1.5323625802993774` | 是 |

因此不能概括为“`n<=3` 都 inf”。`N=3` 是有限但激活尺度约 `exp(43.8)≈1.1e19 m`，会通过 `finite` 校验但生成异常 surfel。报告 §1 附带缺陷的数值与结论正确。

需要说明模拟范围：CPU 脚本对单个点做全对 `cdist/topk`，没有模拟 Morton 排序、局部窗口、box 剪枝；对 `N<=3`，有限候选槽位数与求和溢出结论不受这些细节影响，但它是**机制级 CPU 复现**，不是 GPU kernel 实测。报告中的“精确模拟 boxMeanDist”建议改为“以 float32 复现关键求和语义”，避免被理解为逐指令 GPU 复现。

## 4. 初始化与 extend 实际路径

- `extend_xyz` 对新增点调用 `distCUDA2`（`scene/gaussian_model.py:457` 原路径；修复后在 `:441-458` 分支）。`new_xyz` 与 `pcd_new.points` 是同一批新点，`n_new` 就是 `distCUDA2` 的输入点数。
- `[EXTEND] added=` 在两处 extend 调用点都记录 `len(new_xyz)`，而 `pcd_new` 正是用该 `new_xyz` 构造：`scene/__init__.py:1270-1277,1287-1290` 与 `:1395,1402-1405`。因此就本轮代码而言，`added` **等于** `distCUDA2` 输入点数，不是仅“可能相关”。这比仅按 `added` 次数推断更强；时间线证据可以据此加强。
- 但“失败前最后一个 map writer 是 `pointcloud_extend`（iteration 850）”不等于“该次 writer 就是小批量”。两次 `added=2` 在日志中位于 792 之后、851 之前；iteration 850 的 extend 是另一次写入。报告应明确：候选是“792 之后首次 `added=2`”，最后一次 writer 只是时间线上的后继，不能单独作为小批量因果。
- `create_from_pcd` 仍在 `scene/gaussian_model.py:406` 无条件调用 `distCUDA2`。若 bootstrap 点云只有 1–3 个点，同样会产生 `_scaling=inf`/巨大值。旧 run 的 bootstrap 点数远大于 4，故“本轮不是 bootstrap”成立；但这是同类潜在路径，修复没有覆盖，报告也没有声明“bootstrap 必须 `>=4`”这一不变量。最小处理是：在报告明确该前提，或在 `create_from_pcd` 复用同一小批量保护并加 CPU 反例。二者选一，不能静默略过。
- 优化器路径没有被修复覆盖。`loss_log.csv`/R4 `finite_loss=true` 只能说明 loss 有限，不能证明 `_scaling` 在 Adam 更新后仍有限；一个 Inf surfel 可能被视锥/光栅化剔除，loss 仍可有限。报告用“optimizer 均 finite_loss”排除 optimizer 单独把 `_scaling` 推成 Inf，证据不足；应改为“本轮未观察到 optimizer 非有限 loss，不能仅凭此排除该路径”。

## 5. 时间线与持久性

可观测时间线：

1. 最后一次成功快照：iteration 792，phase `first`，map_epoch 1191，`n_gaussians=30535`。
2. `[EXTEND] added=3` 共 3 次（ROS 326.220335、326.542913、345.167495），均在 792 之前；`[EXTEND] added=2` 共 2 次（ROS 381.105686、386.825905），均在该快照之后、exit 851 之前。792 快照的 `n_gaussians=30535` 与 ROS 379.634 的 `added=55 total=30535` 对齐，随后 381.105 才出现首次 `added=2`。
3. 792 之后到 851 失败之间没有成功快照；exit 851 的 `snapshot_missing` 是下一次快照。
4. 851 前最后一次 `map_mutation` 是 iteration 850 的 `pointcloud_extend`（map_epoch 1292→1293），但这次不是 `added=2`；它只是最后一次结构写入。
5. terminal 1146 的 `snapshot_missing` 仍是 `_scaling`，其前最后一次 `map_mutation` 是 iteration 1146 的 `pointcloud_extend`（map_epoch 1753→1754，已跨 deadline）。

`added=3` 在 792 之前出现，意味着 792 的成功快照很可能已经包含 `N=3` 的巨大有限 scale；这与“`N=3` 通过 finite 校验但异常”一致。它同时也说明 `finite` 校验无法发现巨大尺度，质量风险仍存在。

terminal 的持久性有一个可补充的间接证据：`prune_log.csv` 在 iteration 900/1000/1100 的 `n_prune_world` 均为 0，主要按 opacity 剪枝；新扩展点初始化 opacity 为 0.1，高于 `min_opacity=0.05`，且 `extend_xyz` 追加的 `xyz_gradient_accum`/`denom` 为 0，`densify_and_prune` 中 `0/0` 经 `grads[grads.isnan()]=0` 后通常达不到梯度阈值，`densify_and_clone` 还要求小尺度，Inf 点也不满足。因此 851 引入的非有限点**可以**存活到 1146；但这仍不是 terminal 张量直证，建议报告写明是间接推断。注意 `densify_and_split` 的选择条件是 `max(scale) > percent_dense*extent`，大尺度点本身不会被该条件排除；不能把“大尺度”误写成“不会进入 split”。

结论：时间线足以把“小批量 extend 机制”列为**高置信候选根因**；仍不足以把旧 run 的谓词/值/terminal 同因写成“已确认”。报告 §1 的“根因判定”应降级为“候选根因 + 缺失观测”。

## 6. 修复复核

`scene/gaussian_model.py:440-458`：

- `n_new<4` 时不再调用带 `FLT_MAX` 哨兵的 `distCUDA2`；`n=2/3` 使用新批次内部 `cdist` 的 `min(3,n-1)` 个最近平方距离均值；`n=1` 使用现有地图 `get_scaling` 的有限值中位数，地图为空时用 `max(1e-6, 0.01*spatial_lr_scale)`。
- 没有跳过点、没有改地图输入、没有改预算、没有任意 clip；`n>=4` 的原 CUDA 路径保留（`:456-458`）。这部分符合“原 `>=4` 路径不应悄悄变动”。
- `n=1` 的来源/边界基本明确：`get_scaling` 是激活后的正尺度；先过滤非有限值；空地图 fallback 有下界；最后 `clamp_min(1e-6)` 后取 log 写回 `_scaling`。CPU mock 覆盖了空地图 `n=1`，但没有覆盖“非空地图 median”与 `spatial_lr_scale` 非有限/为 0 的组合；这些不是本轮主路径，可作为可选补测。
- `n=2/3` 使用的是**新批次内部**邻居，不是 existing map 邻居。报告 §3 的“对可用邻居”容易被读成 existing map；应写明“仅新批次内部”。这不是 `finite` 缺陷，但如果两个新点相距很远，尺度会很大（有限），属于质量/稳健性选择，不是本轮阻断项。
- 修复会改变 `n<4` 时的 `_scaling` 内容，因此这些路径的快照 digest 会变化；报告 §3 的“正常 hash/指标均未改”应限定为“`n>=4` 原路径未改；诊断补丁不改变正常快照 digest”。否则与修复本身矛盾。
- CPU mock 测试 `repro/test_extend_scaling_cpu.py` 直接调用 `extend_xyz`，但把 `.cuda()` 映射到 CPU、把 `distCUDA2` mock 掉；它验证的是分支选择、shape、finite 和 `n=4` 仍调用 `distCUDA2`，不是 GPU kernel 实测。报告应明确这一点。我另外用 `verify_cpu_numerics.py` 复算了 N=1..4 的 baseline 算术并调用真实 `validate_state`，结果与 Coder 的 CPU 结果一致；修复分支的 `n=2/3` 结果则来自我重跑 Coder 的 CPU mock 函数（未写文件），同样不是 GPU 实测。

## 7. 诊断复核

`utils/render_snapshot.py:44-159`、`:162-190`、`utils/tmr_boundary.py:930-988`：

- 只在谓词失败后调用 `_tensor_failure_detail`；`validate_state` 原有 shape/device/grad/dtype/finite 条件没有放宽。原 `ValueError("invalid render tensor: " + name)` 文本和类型保持不变，诊断挂在 `error.diagnostic`；写文件异常被捕获，不覆盖原异常。
- 正常路径没有新增全量 GPU 同步或文件写入；额外成本只在失败分支。符合“异常保存不能拖慢正常路径”。
- 输出包含字段、谓词、shape、dtype、device、requires_grad、finite/nonfinite 计数、NaN/+Inf/-Inf 计数、有限 min/max、最多 32 个 flat/多维索引、map_epoch、iteration、phase。`invalid_flat_indices` 与 `invalid_indices` 各截断到 32；`invalid_count` 保留完整计数。
- 失败分支的 `(~finite_mask).nonzero(as_tuple=False)` 会先物化全部非有限索引再切片；对约 3 万×2 的 `_scaling` 可接受，但“输出最多 32 行”不等于“计算严格 O(32)”。这不是阻断项；若未来张量更大，可改用 `torch.topk`/`where` 的截断实现。
- 缺少 `operation`/`last_map_mutation_kind`：payload 有 `phase`（exit/terminal）和 metadata，但没有“失败前最后一次 map writer 是 extend/densify/merge”的字段。预注册要求记录该信息，目前只能从 `events.jsonl` 的相邻 `map_mutation` 事件连接。最小修法是二选一：在 payload 增加 `last_map_mutation_kind`（若 capture 时可得），或在报告/预注册明确“operation 通过 events.jsonl 连接，不重复写入”。
- `snapshot_missing.failure_detail` 在外层 `capture` 异常路径添加；如果失败发生在 consumer 内部，内层 `except` 只设置 `failure`，不会带 `failure_detail`。`_scaling` 的 `validate_state` 失败发生在 capture 入口，走外层，故本轮目标是覆盖的。报告可注明这一路径差异，避免读者以为所有 `snapshot_missing` 都有 detail。
- `repro/diagnostic_output/` 下的 5 个 JSON 是 CPU 合成 state 的样例（iteration 851、phase exit），不是旧 run 捕获。报告已称“样例”，但建议在文件名/正文再加“CPU synthetic”，防止被误读为旧 run 证据。

## 8. 交付、哈希与补丁

复核执行了交付目录中的只读检查命令：

```text
python output/s6/tmr_preflight/scaling_diagnostic/delivery/check_apply.py
```

结果：`hash = 8d3b6461...e608`，`mismatches = []`，`temp_apply_matches_worktree = true`；未使用 `--apply`，未写入工作树。`increment.patch.sha256`、`delivery_manifest.json` 中的当前目标/基线哈希与实测一致：

- `scene/gaussian_model.py`：`0eea4120...81ca`
- `utils/render_snapshot.py`：`fc71c5a2...d38e`
- `utils/tmr_boundary.py`：`f3fb1e78...7615`
- baseline 三份分别为 `22f7db6e...2274`、`d51800f1...8521`、`383a3b83...c624`

`check_apply.py` 使用 `tempfile.TemporaryDirectory` 与 `subprocess.run(..., cwd=temp)`，没有 shell `cd`、`..` 或 `rm`；符合本轮约束。需要保留的限定是：`utils/render_snapshot.py`、`utils/tmr_boundary.py` 在 git 中是未跟踪文件，补丁以 `before/` 为基线，不是 clean HEAD 补丁；应用时必须先有 dirty baseline，不能直接套到干净 checkout。报告 §6 已写“dirty baseline”，保持即可。

## 9. 预注册复核

预注册的“一次短 ON、到首次 `_scaling` 失败即停、上限 139.869257 s”方向可执行，但当前文本把“验证修复”和“确认根因”混在一次 run 里，需要收敛：

1. **若目的是确认旧根因**：只应用诊断改动（`utils/render_snapshot.py`、`utils/tmr_boundary.py`），保留 `before/scene/gaussian_model.py` 的旧 `extend_xyz`，在独立临时树运行一次 ON；首次出现 `invalid render tensor: _scaling` 即停，保存 `failure_detail` 与诊断 JSON。这样得到的是旧路径在真实 GPU 上的实际谓词/值，才能把报告从“候选根因”升级为“确认根因”。旧 run 的 exit 851 距 common deadline 约 39.7 s，因此该失败点早于 139.869257 s 上限，不需要等到 terminal。
2. **若目的是验证修复**：运行含修复的 ON；预期不再出现该 `_scaling` 失败。这只能支持“修复有效”，不能确认旧根因；若到 deadline 都没有失败，结果就是“无复现”，不能拿空结果反推旧根因。预注册 §5 的“支持修复有效”应与此严格区分。
3. **不要两套都跑**。预注册目前“主 run 用修复版 + 可选 baseline 复现变体”实际是两个变体；如果只允许一次，应把 baseline-only（仅诊断）设为主 run（若问题是根因），或把 fixed run 设为主 run（若问题是修复）。二选一，并在预注册开头写清楚“本 run 回答哪个问题、不回答哪个问题”。
4. 停止点与采样：保留首次 `_scaling` 失败即停；记录每次 `[EXTEND] added=N` 的 iteration/ROS 时间、失败前最后一个 `map_mutation.kind`、`optimizer_completed.finite_loss`、`snapshot_missing.failure_detail`。本轮代码中 `added == len(new_xyz) == extend_xyz` 输入点数，可直接把 `added` 当作 dist 输入；但仍应记录“该次 extend 是否在失败前、是否在最后一次成功快照后”，不要只用 `added` 次数做因果。
5. 旧 run 的 terminal 1146 在 deadline 之后且跨写；短 run 到首次失败即停时不会观察 terminal，这是可接受的。不要把 terminal 的 strict/overrun 结论与 `_scaling` 修复混在一起。

## 10. 必要修订与可保留项

**必须修订（报告/预注册；第 4 项若选择加保护则涉及代码）**

1. §1/§2 明确区分：旧 run 只观测到 `_scaling` 字段；`finite`/`+inf`/无 NaN 是 CPU 反例；旧 run 根因是“高置信候选”，不是“已确认根因”。
2. 说明最后一次 map writer（iteration 850 的 extend）不是小批量本身；候选是 792 之后首次 `added=2`。给出 `added == len(new_xyz)` 的代码依据，避免把 `added` 只当间接线索，也避免把“最后 writer”直接当根因。
3. 把“正常 hash/指标均未改”限定为 `n>=4` 原路径与诊断补丁；`n<4` 修复会改变 `_scaling` 与 digest。
4. 对 `create_from_pcd` 的同类路径：要么加同样的 `<4` 保护与 CPU 反例，要么明确“bootstrap 保证 `>=4`”的前提。不能只修 extend 而不报告该边界。
5. 预注册只保留一个 run 目的：根因确认用 baseline+诊断，修复验证用 fixed；不要用 fixed run 的空结果确认根因，也不要同时跑两套 OFF/ON。

**建议修订（不阻断）**

6. 诊断 payload 增加 `operation`/`last_map_mutation_kind`，或明确从 `events.jsonl` 连接。
7. 将“精确模拟”改为“float32 机制级 CPU 复现”；明确不是 GPU 实测。
8. 写明 `n=2/3` 只用新批次内部邻居，`n=1` fallback 的来源/边界；补非空 median/重复点测试可选。
9. 把 `prune_log.csv` 的 `n_prune_world=0`、opacity 0.1 > 0.05 作为 terminal 持久性的间接证据写入报告。
10. 说明 `snapshot_missing.failure_detail` 只在外层 capture 异常路径添加；consumer 内层异常不带 detail。
11. 报告 §1 的 `N=3 _scaling≈43.7` 与精确复算 `43.81211471557617` 有小的数值差，建议统一写成 `≈43.81`。

**可保留项**

- kernel 数值结论与 `N=3` 不是 Inf 的区分；
- `extend_xyz` 小批量修复不跳过点、不改预算、`n>=4` 原路径保留；
- 诊断只在失败分支、最多 32 条输出、不放宽 finite 校验、不覆盖原异常；
- `check_apply` 的临时树/子进程实现与哈希；
- 一次短 ON + 首次失败停止 + 139.869257 s 上限；
- M3-P 影响段的结论：修复只移除测量阻断，不改变 probe 接受率、覆盖、合法三元和 deadline 跨写事实。

## 11. 复核产物

- 本文件：`docs/stage6/tmr_preflight/tm_scaling_diagnostic_independent_review.md`
- 独立 CPU 复算脚本：`output/s6/tmr_preflight/scaling_diagnostic_review/verify_cpu_numerics.py`
- 复算结果：`output/s6/tmr_preflight/scaling_diagnostic_review/verification_results.json`
- 哈希/旧 run/时间线检查摘要：`output/s6/tmr_preflight/scaling_diagnostic_review/review_checks.json`
- CPU 诊断样例：`output/s6/tmr_preflight/scaling_diagnostic_review/diagnostics/render_snapshot_invalid_851_*.json`

以上复核未修改 Coder 包内的源码、结果或旧 run；只新增 review 目录与本文件。
