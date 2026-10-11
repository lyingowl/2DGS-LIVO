# E-S6-R3 附录任务 F0：uid verifier 主线/附录依赖表

日期：2026-10-09。任务来源：`docs/stage6/e_s6_r3_appendix_fix_tasklist.md` §0、§1；`plan.md §12.8.19.2`（"uid verifier 中哪些检查同时服务人工掩膜的帧身份映射——未核实"）。

性质：只读调研。未修改任何已有文件，未运行 verifier、未跑 GPU、未 commit。下文"依据"一律写 `文件:行号`；只写实际读到的内容，没读到的写"未核实"。行号取自 2026-10-09 工作区当前内容（工作区含未提交改动，行号随之变动）。

术语：
- 主线 = 人工掩膜（human pilot）链路：`s6_gen_annotation_candidates.py` → `s6_calibration_annotation.py export/convert/validate` → `train_slam.py --prequential_mask_dir` → `utils/prequential_eval.py` → `s6_analyze_prequential_three_columns.py`。
- 附录 = M-detector / LiDAR 深度绑定链路。
- 本文"人工链路 uid 约定"：掩膜文件名 `kf{uid:06d}.png`，uid 同时 = replay manifest 的 `idx` = 运行时 `cam.uid`。

## 0. 人工掩膜如何与帧身份对位（读到的链路）

1. 候选清单：`scripts/s6_gen_annotation_candidates.py` 以 replay manifest 的 `idx` 作 `frame_uid`（`:68` `cam.frame_uid = int(replay_index)`，`:130` 写入 CSV `frame_uid`），同时写 `header_ts` 与 `npz_sha256`（`:124,133,136`）。
2. 标注包导出：`scripts/s6_calibration_annotation.py cmd_export` 按 `frame_uid` 在 manifest 中取 keyframe npz（`:92-103` `_load_keyframe` 比较 `rec['idx'] == uid`），把 `data['image']` 存成 `frames/kf{uid:06d}.png`，在 `frames_manifest.csv` 记 `uid/header_ts/png_sha256/npz_sha256`（`:106-134`，`cmd_export`）。
3. 掩膜转换：`cmd_convert` 输出 `masks/kf{uid:06d}.png`，值域限定 {0,1,2}，违规即 `SystemExit`（`cmd_convert` `:183`，值域检查 `:211`，输出路径 `:212`）；`cmd_validate`（`:253`）按 `kf{uid:06d}.png` 检查缺失/值域/尺寸（`:260-271`）。
4. 在线评测挂载：`train_slam.py:2594-2602` 用 `viewpoint_cam.uid` 拼 `os.path.join(_pq_mask_dir, f'kf{_uid:06d}.png')`（`:2598`），读取只依赖 uid，不查 `header_ts` / `lidar_cloud_ts` / `image_md5`。
5. uid 的来源：`replay_bridge.py:227` `uid=cam_id`，`:309` `cam_id` 是 `enumerate(keyframe_records)` 的序号（`start_keyframe` 切片之后），而 `replay_index` 取 manifest `idx`（`:295`、`:232`）。因此 **uid == manifest idx 仅在 `replay_start_keyframe=0` 时成立**。我核对了三份已归档映射表（`docs/stage6/s6_r3q1_replay_raw_results/{human_s0,human_s1,mdet_s0}/prequential_uid_map.csv`）：三份全部 `uid == replay_index`（488/488/427 行）。这是我另行只读脚本得到的，不是 verifier 输出。
6. 映射表落盘：`utils/prequential_eval.py:394-407` 对每个被评测帧写一行（列见 §2），`image_md5` 由 `camera_image_md5(cam)`（`:149-158`，`original_image` 反推 uint8 再 MD5）得出。
7. holdout 排除分支也依赖同一约定：`train_slam.py:2220-2237` 在 `--test_every 0` 时列出掩膜目录里的 `kf*.png`，把文件名数字当 uid，到 `keyframes/{uid:06d}.npz` 读 `header_ts` 作为排除时间。
8. 计划层面的描述：`plan.md:2204`（掩膜按当次 run 内的 `uid` 挂载，需归档 `uid→header_ts` 表供事后核对与人工标注对位）；`plan.md:2313`（须归档 `uid → header_ts / lidar_cloud_ts / image_md5` 映射表，供人工标注对位与事后核对）；`plan.md:2258-2259`（live 的 `PSNR_full` 无需掩膜、不需要帧对位；三列走固定 replay，"掩膜可对位"）。

**对位链条的闭环点**：标注包的图像来自 keyframe npz（步骤 2），映射表的 `image_md5` 来自运行时相机图像（步骤 6），verifier 的 replay 分支把映射表行与 manifest 的 npz 图像 MD5 及 `header_ts` 逐行比较（`s6_verify_prequential_uid_map.py:60-79,111-118`）。这是人工口径"掩膜 uid 对应的就是被标注的那张图"的唯一机器核对。

**未核实**：对 human_s0 / human_s1 这两个人工口径 run，仓库内没有找到对应的 `uid_map_consistency.json`（`find docs output -name "uid_map_consistency*.json"` 只在 `s6_r3q1_smoke_raw_results`、`s6_r3q1_live_run001/002_raw_results`、`s6_r3q1_replay_raw_results/mdet_s0` 下找到四份；`docs/stage6/s6_r3q1_replay_raw_results/human_s0/` 目录列表里没有该文件）。即 verifier 是否曾对人工 run 运行过，我没有找到证据；这不等于没跑过（也可能输出在别处）。作为补充，我另行比较了 human_s0/human_s1 映射表中 21 个标注帧的 `header_ts` 与 `frames_manifest.csv` 的 `header_ts`：21/21 在 1e-5 内一致（标注包为 `.6f` 文本，所以不是精确相等比较）。`image_md5` 未与标注包比较。

## 1. 检查项依赖表

verifier 文件：`scripts/s6_verify_prequential_uid_map.py`（共 162 行）。

| 检查项 | 位置 | 读取该项的代码 | 服务对象 | 依据 | 备注 |
|---|---|---|---|---|---|
| header_ts 逐行精确相等（映射表 vs 源） | `:111-114`；源侧 probe `:43`、replay `:75-76` | 仅 verifier 本身；映射表该列另被 `s6_analyze_prequential_coverage.py:97-98` 读取 | **主线** | 人工 run 是 replay 运行（`e_s6_r3_q1_report.md:90`），走 replay 分支；§0 步骤 2、7 的标注/排除均以 header_ts 为身份旁证 | 浮点用 `!=` 精确比较；映射表 CSV 由 `float()` 写出（`prequential_eval.py:399`）。不得放松、不得改容差、不得改语义 |
| image_md5 逐行相等 | `:115-118`；源侧 probe `:44`、replay `:77` | 仅 verifier | **主线** | §0 闭环点：标注图来自 npz，MD5 比较是"被标注图 = 被评测图"的唯一机器核对 | replay 源的 MD5 取 npz `image` 的 `ascontiguousarray(...).tobytes()`（`:73,77`），与 `prequential_eval.py:149-158` 口径配对 |
| missing 判定（映射表行在源中找不到） | `:107-110`，`'missing_uids'` `:128` 仅留前 20 个 | 仅 verifier | **主线** | uid 在源里不存在 = 掩膜文件名无法对到 keyframe | 方向性：只遍历映射表行（`:105`）；**源里有而映射表里没有的帧不会被报告**（只给 `n_source_frames` 与 `n_rows` 各一个数，verifier 内不比较二者）。这是现状，不是我加的判断 |
| replay 源键 = manifest `idx` | `:69-74`（`type=='keyframe'`，`out[int(rec['idx'])]`） | 仅 verifier | **主线（隐含依赖）** | 与 §0 步骤 5 一致：uid==idx 的约定在此被当作前提 | `replay_start_keyframe>0` 时 `cam.uid`（枚举序）≠ manifest idx，此处会错配；现有三份已归档表均 uid==replay_index，故未暴露。F3 不要改键 |
| replay 源 header_ts 回退到 `ts` | `:75-76` | verifier；同款回退也写在 `s6_mdetector_mask_pack.py:180` | 两者 | `s6_gen_annotation_candidates.py:124,224` 与 `s6_calibration_annotation.py` 亦读 `header_ts`（主线）；mask_pack:180（附录） | 不改 |
| `mismatches` 列表（含 `uid/field/map/source`，截断前 20） | `:98,113,116,129-130` | 仅 verifier；消费方为人读 JSON | **主线** | 由上两项产生 | 截断为 `[:20]`，`n_mismatches` 是全量计数 |
| 条目级 `complete` = 无 missing 且无 mismatches | `:131` | 仅 verifier（汇总到 `:141`） | **主线** | 仅由 header_ts / image_md5 / missing 三项决定，LiDAR 项**不参与** | F3 若把 `lidar_cloud_ts` 纳入 `mismatches`，则会改变 probe 分支的 `complete`；replay 分支不受影响（replay 源无 LiDAR 字段，见下） |
| 报告级 `complete` = 各源 `complete` 的 `all` | `:141` | 仅 verifier | 两者 | 汇总；主线/附录共用 | 不改语义 |
| 进程退出码 = `complete` 为真则 0 否则 1 | `:158` | 调用方 shell 的 `$?`（谁依赖该退出码：未核实） | 两者 | — | 未在脚本/文档里找到依赖该退出码的自动化；仅文档中以 JSON 为证据 |
| `n_lidar_ts_missing_or_nan` / `lidar_ts_missing_uids`（源侧 `lidar_cloud_ts` 非有限） | `:103,119-122,135-136`；仅 probe 分支写出（`:133`） | 仅 verifier | **附录** | 仅 probe 分支；probe 来自 live 运行（`utils/frame_identity_probe.py:101`）；人工 run 为 replay，replay 源不含该字段（`load_replay` `:74-78` 只填 `header_ts`/`image_md5`），故 `:120` 的条件对 replay 恒假 | 不参与 `complete`（`:131`）；`lidar_ts_missing_uids` 不截断（对比 `:128,130,138` 均截断到 20） |
| `n_uncovered_depth_frames` / `uncovered_depth_uids`（`lidar_depth_bound is False`） | `:104,123-124,137-138` | 仅 verifier | **附录** | 同上；`lidar_depth_bound` 由 `utils/frame_identity_probe.py:103` 写入 probe | `is False` 判定：probe 缺该键（`None`）不计入 |
| `load_probe` 读入 `split` | `:47` | 读入后 verifier 内未使用（全文无 `['split']` 读取） | 无法判定 | — | 仅属性存储，不参与任何比较；缺的信息：外部是否通过 JSON 间接依赖——verifier 输出 JSON 里无 `split`，故无 |
| 报告元数据 `uid_map`、`uid_map_sha256`、`n_rows`、`n_source_frames` | `:92-94,126` | 仅人读 | 两者 | `uid_map_sha256` 把核对结果绑定到具体映射表 | 不改 |
| 输入契约：CLI `--uid-map --probe --replay-dir --out` | `:145-158` | 文档中的调用命令（`:11-15`） | 两者 | — | 不改参数名 |

## 2. 映射表 CSV 逐列：谁读、读来做什么

列定义：`utils/prequential_eval.py:266-270`（`UID_FIELDS`）；写入：`:394-407`。检索范围：`grep -rn "uid_map"` 于 `*.py`（排除 `archive/`、`output/`）以及对 `lidar_cloud_ts|lidar_depth_bound` 的全仓 `*.py` 文件名检索。

| 列 | 读取者（读到的） | 用途 | 服务对象 |
|---|---|---|---|
| `uid` | verifier `:106`；`s6_analyze_prequential_coverage.py:48-52`（`load_evaluated_uids`）；掩膜挂载不读 CSV，而读运行时 `cam.uid`（`train_slam.py:2595`） | 键 | 两者；人工掩膜本身不读此 CSV，但 CSV 的 uid 与掩膜文件名 uid 同源 |
| `header_ts` | verifier `:111`；coverage `:97-98` | 身份比较；覆盖时间水位线 | verifier：**主线**；coverage：覆盖率项（`plan.md:2879-2890` 称覆盖率逐帧原因分类在人工口径下仍适用），故"两者" |
| `image_md5` | verifier `:115` | 身份比较 | **主线** |
| `lidar_cloud_ts` | **映射表该列没有找到任何读取代码**（verifier 的 `:121` 读的是 *源* 侧 `ref['lidar_cloud_ts']`，不是映射表行；`row['lidar_cloud_ts']` 全仓未出现于 verifier；coverage 脚本也未读该列） | — | 无读取者；协议层面被要求归档（`plan.md:2313`） |
| `schema`、`run_id`、`split`、`ts`、`replay_index`、`image_name`、`first_eval_iteration`、`first_eval_seq` | verifier 与 coverage 均未读取。`scripts/test_prequential_order.py:148-152` 读取 `uid_map.csv`（测试，按 `uid` 建索引；其余列读取**未核实**）；`scripts/s6_run_online.py:589-591` 只是归档该文件名 | — | 无法判定（仅发现测试/归档对其引用） |

补充：同样含 `header_ts` / `lidar_cloud_ts` / `image_md5` 的 `prequential_eval.csv`（`FRAME_FIELDS`，`prequential_eval.py:254`）由 `s6_analyze_prequential_three_columns.py` 读取；该脚本里 `header_ts|lidar|image_md5|uid_map` 无命中（仅 `mask_found` 与 PSNR 列，`:46-52`），即三列汇总不读取任何身份列。

`lidar_cloud_ts` / `lidar_depth_bound` 在其他代码中的读取（全仓 `*.py` 检索，行为未逐处细读，只列 grep 命中）：
- 生产相机属性：`scene/__init__.py:155,382`（在线 CameraProvider 绑定时设置）；`replay_bridge.py:71,249`（录制/回放该属性）。
- 训练内：`train_slam.py:3069`（`observation_ts = ... viewpoint_cam.lidar_cloud_ts`）、`:3537`（写入某日志）、`:2433`（列名）。用途**未细读**，属训练/诊断路径，不是掩膜对位。
- 写入映射表与 probe：`prequential_eval.py:373,401`；`utils/frame_identity_probe.py:101,103`。
- 诊断读取：`scripts/s6_compare_frame_identity.py:10,107`（把它当作 LiDAR 绑定代理量）。
- 明确不读：`utils/forgetting_strata.py:27,184`（docstring 写明只读 `header_ts`，不读 `lidar_cloud_ts`；代码内容我只读了 grep 命中行）。

## 3. 第 4 点：`lidar_cloud_ts` 列与 `lidar_depth_bound` 字段，人工掩膜链路是否读取

**结论：人工掩膜链路不读取，我没有找到任何依赖点。**

依据（均为读到的）：
- 掩膜挂载只使用 `cam.uid`（`train_slam.py:2595,2598`），`prequential_eval.py` 的评测函数里未引用 `lidar_*`（该文件对 `lidar_cloud_ts` 只出现在 `:254,267,373,401` 四处，均为"写出列"）。
- 标注工具链（`s6_gen_annotation_candidates.py`、`s6_calibration_annotation.py`）在全仓 `lidar_cloud_ts|lidar_depth_bound` 文件检索中不出现；它们只用 `uid/frame_uid/header_ts/ts/npz_sha256`（§0）。
- 三列汇总脚本不读任何身份列（§2 补充）。
- verifier 的 replay 分支（人工 run 所用）对 LiDAR 字段是空操作：`load_replay` 返回的字典不含 `lidar_cloud_ts`（`:74-78`），故 `:120` 条件不成立；`lidar_depth_bound` 只存在于 probe 分支（`:44-46`、`:133-139`）。

因此：**F3 加强 `lidar_cloud_ts` 两端比较在 probe 分支内是纯附录工作**，前提是不改 replay 分支的行为、不改 `complete` 在 replay 分支上的构成。

必须保留的细节与风险（读到的，不是推测）：
1. 协议层面把 `lidar_cloud_ts` 列为映射表必须归档的列（`plan.md:2313`），故**不要从 `UID_FIELDS` 删除或改名该列**；虽然没有人工代码读它，但历史归档表和计划文本都含此列。
2. NaN 对 NaN：已归档数据里确有 `lidar_cloud_ts = NaN` 的行——`docs/stage6/s6_r3q1r_deviations.md:32` 记 `r3q1_live_run002` 一帧（uid 325）NaN 且 `lidar_depth_bound=false`；我另行读到 human_s0 / human_s1 / mdet_s0 三份 replay 映射表各有 2 行 `lidar_cloud_ts` 为 `nan`。若 F3 用 `!=` 直接比较浮点，**NaN != NaN 会把"两端都是 NaN"误报为不一致**。这是 `float` 语义的常识，不是我在代码里看到的实现；实现 F3 时需要单独处理两端皆 NaN。
3. 若 F3 把 LiDAR 不一致写入 `mismatches`（任务单 §4.2 第 1 点），它会改变 **probe 分支** 的 `complete`（live run001/002 的 `uid_map_consistency.json` 当前 `complete: true`）。这些 live 运行产物不属于人工掩膜链路（`plan.md:2258` live 只出 `PSNR_full`，无需对位），但它们是 Q1 其他验收项的证据。是否接受 live 证据因此被重判，属 Planner 裁定，我无法判定。

## 4. 第 5 点：`convert_labels` 与 `mask_pack` 是否被人工口径链路消费

**结论：没有。人工口径链路不 import 也不调用这两个脚本。**

依据：
- 对 `train_slam.py replay_bridge.py utils/prequential_eval.py scripts/s6_calibration_annotation.py scripts/s6_analyze_prequential_three_columns.py scripts/s6_run_online.py scripts/s6_analyze_prequential_coverage.py scripts/s6_gen_annotation_candidates.py` 检索 `convert_labels|mask_pack|mdetector`，仅两处命中：`train_slam.py:2600`（字符串字面量 `mask_source = f'mdetector3:{_pq_mask_dir}'`）与 `utils/prequential_eval.py:11`（docstring 指向接口文档 `s6_r3q1_mdetector_interface.md`）。两处都不是 import 或调用。
- 全仓 `*.py|*.sh|*.md|*.launch`（排除 `output/`、`archive/`、`plan.md`、`review*`）检索脚本名 `s6_mdetector_convert_labels|s6_mdetector_mask_pack|s6_verify_prequential_uid_map|mdetector_body_relay`：`.py` 内的命中均为各脚本自身的 docstring/用法行与注释（`s6_run_mdetector_replay.py:8` 仅是 docstring 文字；该文件内未再出现 convert_labels 脚本名，即未见其以脚本名调用）。没有任何 `import s6_mdetector_*` 语句。
- `mask_pack` 自身只 import 标准库与 numpy/PIL（`s6_mdetector_mask_pack.py:21-29`），不 import 人工链路模块；`convert_labels` 同理（`:25-30`）。

**需要注意的共享点**（不是代码依赖，而是约定共享）：
1. 消费端共用：`train_slam.py:2594-2602` 对人工包与 M-detector 包走同一段代码，由 `--prequential_mask_dir` 指向不同目录；`utils/prequential_eval.py:161-181` 的 `load_three_class_mask` 对两种来源执行同一份值域/尺寸校验。
2. `mask_source` 字符串在两种来源下都写成 `mdetector3:<dir>`（`train_slam.py:2600`），即**人工 run 的 `prequential_eval.csv` 的 `mask_source` 列也带 "mdetector3" 字样**。我检索到的下游脚本只用 `mask_found`，未见按 `mask_source` 过滤，但不能排除未检索文件。这是命名遗留，F3 不涉及。
3. `mask_pack` 以 manifest `idx` 作 uid 输出 `kf{uid:06d}.png`（`:178-180,211`），与人工包同一 uid 约定；它的输出被 `s6_eval_mdetector_vs_human.py` 与人工掩膜比较（附录脚本，读两边掩膜目录，import 仅 numpy/PIL/csv）。
4. `s6_mdetector_convert_labels.py:83-88` 的非法标签行为来自任务单 §4.1 的转述；该行号的代码我**没有亲自读**（只读了文件头 `:1-30`），故这条为"未核实"。

## 5. F3 动手时必须保持不变的检查项清单

以下以现状行为为准，修改前后应对同一份真实映射表输出的 JSON 逐字段对比（任务单 §4.2 第 5 点）：

1. `header_ts` 映射表行 vs 源的**精确相等**比较，及其 `mismatches` 条目格式（`uid/field/map/source`）。`:111-114`。
2. `image_md5` 字符串相等比较。`:115-118`。
3. missing 判定：映射表行的 uid 不在源中即记 missing，且遍历方向（映射表 → 源）。`:105-110`。
4. replay 分支键 = manifest `idx`，`header_ts` 缺失时回退 `ts`，`image_md5` 取 npz `image` 的 `tobytes()` MD5。`:60-79`。
5. 条目级 `complete = not missing and not mismatches`（`:131`），报告级 `complete = all(...)`（`:141`），退出码约定（`:158`）。replay 分支的 `complete` 不得因 LiDAR 项变化。
6. 输出 JSON 的既有键：`uid_map`、`uid_map_sha256`、`n_rows`、`sources.{probe,replay}.{n_source_frames, n_missing_in_source, missing_uids, n_mismatches, mismatches, complete}`、`complete`；probe 分支的 `n_lidar_ts_missing_or_nan`、`lidar_ts_missing_uids`、`n_uncovered_depth_frames`、`uncovered_depth_uids`（既有键保持，新增键另加，不要替换）。
7. 截断规则：`missing_uids[:20]`、`mismatches[:20]`、`uncovered_depth_uids[:20]`；`lidar_ts_missing_uids` 不截断。（若改动需另行说明。）
8. CLI 参数名：`--uid-map --probe --replay-dir --out`。
9. `utils/prequential_eval.py` 的 `UID_FIELDS`（含 `lidar_cloud_ts` 列）和 `camera_image_md5` 的算法（`:149-158`）：它们是 verifier 的对手方，F3 不应改动。
10. replay 分支新增 LiDAR 相关字段时，应按任务单 §4.2 第 2 点写明 `lidar_checked: false`，且不得影响上面第 5 项。

## 6. 无法判定 / 未核实汇总

- 对人工 run（human_s0/human_s1）是否曾运行过 verifier：仓库内未找到输出文件；是否在别处运行：未核实。
- `image_md5` 与标注包图像的直接比较：未做（只做了 21 帧 `header_ts` 的 1e-5 比较）。
- `train_slam.py:3069,3537,2433` 对 `lidar_cloud_ts` 的具体用途：未细读。
- `scripts/test_prequential_order.py:148` 读取映射表的列：未核实。
- `s6_mdetector_convert_labels.py:83-88` 的非法标签处理：只看了任务单转述，代码未亲读。
- verifier 退出码是否被任何自动化依赖：未核实。
- 若 F3 使 live run001/002 的 probe 分支 `complete` 变化，是否影响 Q1 其他验收结论：属 Planner 裁定，无法判定。
- 其他非 `.py` 文件（notebook、shell 脚本里直接读 CSV 的 awk/pandas 等）对映射表的读取：只检索了 `*.py`（`s6_run_s1_pairs.sh` 等未读），未核实。
