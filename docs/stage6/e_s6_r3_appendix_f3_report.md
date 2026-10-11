# E-S6-R3 附录任务 F3 报告：uid verifier LiDAR 两端比较与 M-detector 非法标签

日期：2026-10-09。性质：附录。不进主表，不改 H6，不解锁阶段 7，不入 `paper_evidence.md`。未 commit，未跑 GPU / ROS。

修改文件：
- `scripts/s6_verify_prequential_uid_map.py`（+49 行，纯新增；新增行区间 11-16、66-86、132-135、152-157、176-187，按改动后文件行号，已用 diff 核对）
- `scripts/s6_mdetector_convert_labels.py`（+97/-5 合计两文件；本文件改动区间按改动后行号：15-21、50-52、57（原 out.mkdir 前移删除）、59、76-100、118-123、128、131、134、145-147，已用 diff 核对）
- 新建：`scripts/test_verify_uid_map.py`、`scripts/test_convert_labels_illegal.py`、本报告。
改动前副本：`/tmp/f3_verify_orig.py`、`/tmp/f3_convert_orig.py`（供测试和对比用，非交付物）。

## 1. verifier：LiDAR 两端比较（新增字段）

事实：
- probe 分支新增 `lidar_checked: true`、`n_lidar_mismatches`、`lidar_mismatches`（每项 `uid/field/map/source`，不截断）、`lidar_complete`。
- replay 分支输出 `lidar_checked: false`，`lidar_complete`、`lidar_mismatches`、`n_lidar_mismatches` 均为 `null`（不是 true，不是空列表）。
- 比较规则：浮点精确相等；两端皆 NaN 一致；一端 NaN 另一端有限不一致。映射表单元格为空串或 probe 中 `null` 都按 NaN 处理。
- 既有 `mismatches`、`complete`、退出码逻辑、`header_ts` / `image_md5` / missing 判定的代码行均未改动（diff 仅有新增行，无修改行）。

证据：见 §3 基线对比、§4 测试输出。

未验证项：
- 映射表 LiDAR 单元格为非数字字符串（既非空也非数值）时按 NaN 处理，未测此情形。
- `lidar_cloud_ts` 在 probe 中为 JSON `null` 时按 NaN 处理，与映射表 `nan` 视为一致；这符合"都是 NaN 不算不一致"，但未单独区分"probe 缺字段"与"probe 显式 NaN"。

## 2. 已归档真实数据上的 lidar_complete

事实：
- live run001（313 行）：`lidar_checked=true`，`lidar_complete=true`，`n_lidar_mismatches=0`。
- live run002（308 行）：`lidar_checked=true`，`lidar_complete=true`，`n_lidar_mismatches=0`。该 run 的 `n_lidar_ts_missing_or_nan=1`（既有字段，源侧 NaN 一帧），映射表对应行也为 NaN，被判一致，所以没有产生 LiDAR 不一致。
- replay mdet_s1、mdet_s0（各 427 行）：`lidar_checked=false`。LiDAR 一致性在 replay 口径下未检查，不应读成通过。

证据：输入对为
- `docs/stage6/s6_r3q1_live_run00{1,2}_raw_results/{prequential_uid_map.csv, frame_identity_probe.jsonl}`
- replay：`output/s6/r3q1_replay_mdet_s1/prequential_uid_map.csv`、`output/s6/r3q1_replay_mdet_s0/prequential_uid_map.csv`，均对 `output/s6/r3q0_ctl001/replay`（`slam_cfg.json` 的 `offline_replay_dir`）。
- 输出：`/tmp/f3_before_*.json`、`/tmp/f3_after_*.json`。

未验证项：
- 仓库另有 `output/s6/r3q1_live_run001/`、`run002/` 的同名文件，未使用。
- 归档的 `uid_map_consistency.json` 与我在 `/tmp` 重跑的 before 结果是否逐字相同，未比较（`uid_map` 路径字符串可能不同）。
- human_s0/human_s1 的映射表无对应 probe，replay 目录对应关系未核实，未作为基线。

## 3. 既有 complete 语义未变：基线对比

事实：改动前后，在四组真实输入上，既有字段逐字段一致；仅多出 4 个新字段。

证据（改动前先跑原脚本存 `/tmp/f3_before_*.json`，改动后重跑存 `/tmp/f3_after_*.json`，按键比较）：

```
live_run001    probe   existing fields identical: True | top-level equal: True | new: lidar_checked=True,  lidar_complete=True, n_lidar_mismatches=0
live_run002    probe   existing fields identical: True | top-level equal: True | new: lidar_checked=True,  lidar_complete=True, n_lidar_mismatches=0
replay_mdet_s1 replay  existing fields identical: True | top-level equal: True | new: lidar_checked=False, lidar_complete=None
replay_mdet_s0 replay  existing fields identical: True | top-level equal: True | new: lidar_checked=False, lidar_complete=None
```
四次改动前和四次改动后的进程退出码均为 0。"top-level" 包含 `uid_map`、`uid_map_sha256`、`n_rows`、`complete`。比较时排除键集合为 `{lidar_checked, n_lidar_mismatches, lidar_mismatches, lidar_complete}`，且断言了顶层键集合前后相同。

未验证项：这些真实数据全部 complete=true，因此本对比没有覆盖"改动前后在 complete=false 输入上一致"的情形；该情形只由合成测试覆盖（§4，header_ts 不一致用例）。

## 4. verifier 测试

事实：`python3 scripts/test_verify_uid_map.py` 退出 0，20 项 PASS，0 FAIL。
证据（真实输出摘录）：

```
PASS consistent: lidar_complete=True
PASS +100s: lidar_complete=False
PASS +100s: uid 2 in lidar_mismatches
PASS +100s: existing complete unchanged (True)
PASS +100s: existing mismatches unchanged (empty)
PASS map NaN vs probe finite: mismatch uid 1
PASS map finite vs probe NaN: mismatch uid 3
PASS NaN vs NaN: lidar_complete=True, no mismatch
PASS NaN vs NaN: pre-existing n_lidar_ts_missing_or_nan still counts 1
PASS header_ts mismatch -> existing complete False
PASS header_ts mismatch -> lidar_complete still True
PASS replay: lidar_checked=False
PASS replay: lidar_complete is None (not True)
PASS replay: existing complete True
PASS exit code 0 despite lidar mismatch (retains old semantics)
ALL PASSED 0
```
（其余 5 项为同类断言，见脚本。）
未验证项：测试为合成数据；任务单 §4.2.3 要求的"真实数据对不误报"已由 §2/§3 的真实运行代替（live run001/002 lidar_complete=true、既有 complete=true）。

## 5. convert_labels：合法取值核实

事实：
- 脚本 `s6_mdetector_convert_labels.py` 原行为（已亲自读全文）：`x == 251` 记 moving，其余任何值记 static；`np.where(lab == 251, 1, 0)` 把非法值写成 0（static）。F0 转述属实。
- M-detector 源码在 `/home/zcyf/Project/mdetector_ws/src/M-detector`。`src/DynObjFilter.cpp:476-540`：三条写路径（`cluster_coupled` 的 `out` 与 `out_origin`，及非 coupled 的 `out`）只写 `tmp = 251` 或 `tmp = 9` 两种值，每个输入点恰好写一个 int。故合法取值为 {9, 251}，与 docstring 一致。
- `src/cal_recall_multi.cpp` 等评估程序也读写 `.label`，含 ground-truth/semantic 标签，取值集合未核实；那不是 M-detector 在线输出，不在本脚本输入范围。
- 已归档真实标签（对全部 `.label` 文件做 `np.unique`）：`output/s6/r3q1_mdetector/labels_frame` 4089 个文件，仅有 `{9: 14541469, 251: 13832}`；`output/s6/r3q1_mdetector_dense/labels_frame` 5077 个文件，仅有 `{9: 32620432, 251: 74556}`。即归档数据没有非法值。

证据：上述命令输出；源码行号如上。
未验证项：源码里 `is_rec` 为 false（文件打不开）时不写标签，会表现为标签数不等于点数，该情形由脚本既有的 `len(lab) != len(xyz)` 断言处理，未改动。

## 6. convert_labels：非法标签处理与 unknown 的最终方案

事实：
- 现有输出编码：converter 写入 npz 的 `labels` 只有 0（static）/1（dynamic），这是 `s6_mdetector_mask_pack.py:95,130` 的输入契约（`astype(np.uint8)` 后直接写入 mask）。mask_pack 的 unknown（值 2）仅来自"该像素没有被任何点覆盖"或"同像素深度相近且标签冲突"（`:119-157`）。npz 里没有 unknown 码，写 2 会被 mask_pack 原样当作 mask 值 2 写进去，但那改变了契约，故不这样做。
- **我选择的方案（最小方案）**：放行时非法标签点被"丢弃"（与既有的 invalid 点相同的处理），不写入 npz，因此不进 static；并单独计数。该点所在像素若没有别的点覆盖，在下游即为 unknown；若同像素还有别的合法点，则该像素按那些点的标签决定。**所以放行时"进 unknown"是通过"丢弃使其不贡献"实现的，并非逐点打 unknown 码，不是严格等价。**
- 行为：
  - 逐个 label 文件在写任何输出前预扫描全部点（包含会被有效性过滤丢弃的点），统计非 {9,251} 值的出现次数。
  - 有非法值且未给开关：打印 `illegal_label_counts`，stderr 报错，**退出码 2，不创建输出目录，不写任何帧**。
  - 给 `--allow-illegal-as-unknown`：继续；summary 增加 `illegal_label_counts`（全量预扫描计数）、`n_illegal_points_dropped`（仅统计通过有效性过滤、因非法标签被丢弃的点数，因此可能小于计数总和）、`allow_illegal_as_unknown`；`n_static_points` 不含非法点；manifest 每帧 `n_points` 为保留点数。
  - 只含合法值：行为不变，仅 summary 多三个键（空/0/false）。

证据：§7。
未验证项：
- 放行下"同像素有合法点则不是 unknown"的下游效应未用 mask_pack 做端到端验证。
- 非法值的出现是否意味着流错位而非孤立坏点，无法从数据判断；默认拒绝是保守选择。
- 预扫描对每个标签文件读两次（预扫一次、转换一次），4000+ 文件的真实运行耗时未测。

## 7. convert_labels 测试

事实：`python3 scripts/test_convert_labels_illegal.py` 退出 0，20 项 PASS，0 FAIL，无 SKIP。
证据（真实输出摘录）：

```
--- default run stdout ---
{ "illegal_label_counts": { "-1": 1, "0": 2, "7": 2 }, "legal_labels": [9, 251], "status": "blocked_illegal_labels" }
--- default run stderr ---
ERROR: labels outside {9, 251} found; nothing written. Re-run with --allow-illegal-as-unknown to drop them as unknown.
returncode = 2
PASS default: non-zero exit
PASS default: counts printed
PASS default: nothing written
PASS allow: exit 0
PASS allow: illegal_label_counts == {-1:1, 0:2, 7:2}
PASS allow: n_illegal_points_dropped == 5 (all inside validity filter)
PASS allow: n_static_points == 7 (illegal not static)
PASS allow: npz points == legal points only (illegal dropped)
PASS allow: label==0 in npz equals legal static count only
PASS legal-only: 000000.npz byte-identical
PASS legal-only: 000001.npz byte-identical
PASS legal-only: manifest frames byte-equal as data
PASS legal-only: manifest summary equal after dropping the 3 new keys
PASS legal-only: new keys are empty/zero/false
ALL PASSED 0
```

此外在真实归档数据上做了改动前后对比（输出到 /tmp，随后已删除）：`output/s6/r3q1_mdetector/body_clouds/clouds` + `labels_frame`，旧、新脚本均退出 0，4026 个 npz 文件逐字节比较 0 个不同；manifest 的 `frames` 相等，`summary` 去掉 3 个新键后相等；新键为 `{}` / 0 / false。

未验证项：
- "逐字节一致"指 npz 文件；`manifest.json` 因 summary 多 3 个键而不逐字节一致（有意）。
- 该真实对比用的是 `r3q1_mdetector`，`r3q1_mdetector_dense` 未做 converter 对比（仅做了标签值统计）。

## 8. 边界与范围

- 未改动：`train_slam.py`、`replay_bridge.py`、`utils/`、`plan.md`、`review.md`、`scripts/mdetector_body_relay.py`、`scripts/s6_run_mdetector_replay.py`、`scripts/s6_mdetector_mask_pack.py`。
- 注意：使用本 converter 的 F2 run 链（`s6_run_mdetector_replay.py`）此后会因非法标签以退出码 2 停止；是否透传 `--allow-illegal-as-unknown` 属 F2 决定，我没有改它。
- 本任务所有结论只写附录，不进主表。
