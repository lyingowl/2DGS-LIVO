# E-S6-R3 工作区审计（只读）

审计时间：2026-10-09 约 21:10（本机时间，CST）。HEAD = `b238d19`（2026-10-09 13:25:26）。
性质：只读事实清点。未对任何已有文件做 revert / 删除 / checkout / stash / add / commit；仅新建本文件与 `/tmp/ws_audit/` 下的临时文件。**本报告不判断是否冻结 Task-S1 预注册。**

每个结论按「事实 / 证据 / 未验证项」给出。中间产物：`/tmp/ws_audit/`（status.txt、numstat*.txt、u_mtime.txt 等）。

---

## (a) 总览表

`git status --short` 共 134 行（快照于审计开始时；不含其后新建的 `e_s6_r3_pose_chain_audit.md` 与本报告）。

| 类别 | 数量 | 说明 |
|---|---|---|
| ` M`（工作区已修改，未暂存） | 63 | 其中 52 个仅 mode 变化（100644 到 100755）；11 个有内容变化 |
| ` m`（子模块工作区有改动） | 2 | `submodules/diff-surfel-rasterization`、`submodules/simple-knn`，内层仅 mode 变化（21 个 / 8 个文件，0 增 0 删） |
| `??`（未跟踪条目） | 69 | 其中 4 条是目录（`archive/debug_scripts/`、`archive/transitional_docs/`、`docs/research/`、`third_party/`）；展开后共 93 个文件 |
| 已暂存（A/M/D 第一列） | 0 | 第一列全部为空或 `?` |
| 已删除 D | 0 | |
| 重命名 R | 0 | |

11 个有内容变化的 M 文件：`docs/paper_evidence.md`、`docs/stage0/ros_topic_tf_contract.json`、`plan.md`、`review.md`、`research/archive/legacy/review_history.md`、`scripts/mdetector_body_relay.py`、`scripts/s6_mdetector_convert_labels.py`、`scripts/s6_run_mdetector_replay.py`、`scripts/s6_run_online.py`、`scripts/s6_verify_prequential_uid_map.py`、`train_slam.py`。

**事实**：52 + 11 = 63，与 ` M` 计数一致。
**证据**：`git diff --summary | grep -c 'mode change'` = 52；`git diff --numstat` 非零行 = 11 个文本文件 + 2 个二进制（见 (b)）；`git ls-files -s` 中 100755 的只有 6 个，说明 HEAD 中这些文件原为 100644。
**未验证项**：无。

配置：`core.fileMode=true`（`.git/config`），`core.autocrlf` 未设置，无 `.gitattributes`。磁盘为 ext4。git 版本 2.25.1，支持 `--ignore-cr-at-eol`。

---

## (b) 窗口外（当前任务之前）的改动

### 时间窗口的选取

- 参照：`e_s6_r3_task_s1_masked_adam_prereg.md` 创建/修改 18:08:49；`e_s6_r3_appendix_fix_tasklist.md` 19:31:56。取更早者 18:08:49，往前推 1 小时，得到边界 **17:08:49**（实际 `find -newermt` 使用 17:08:00，更宽松一点）。
- 稳健性：边界前最后一个被改动的文件是 `research/archive/legacy/review_history.md`（15:53:44），边界后第一个是 `scene/masked_adam.py`（17:33:24）。15:54 到 17:32 之间没有任何文件被改动（`find` 全仓库，排除 `.git`），所以边界落在这个空档内任何位置结论都一样。
- 注意：mtime 只反映「最后一次写入」。窗口内的文件若在窗口前也被改过（`plan.md`、`train_slam.py` 等），其更早部分无法用 mtime 区分，见 (e)(g)。

### b1. 仅 mode 变化的 52 个 M 文件（格式噪声，非内容改动）

**事实**：这 52 个文件（含 `.gitmodules`、`LICENSE.md`、`README.md`、`arguments/__init__.py`、`convert.py`、`environment.yml`、`metrics.py`、`render.py`、`train.py`、`view.py`、`scene/cameras.py`、`scene/colmap_loader.py`、`scene/dataset_readers.py`、`utils/*.py` 共 11 个、`lpipsPyTorch/*` 4 个、`scripts/eval_dtu/*` 3 个、`scripts/eval_tnt/*` 13 个、`scene/*` 3 个、`scripts/{dtu,m360,nerf,tnt}_eval.py`、`scripts/summary.py`、`gaussian_renderer/network_gui.py`、`assets/teaser.jpg`、`assets/unbounded.gif`；按目录计数 11+4+3+13+3+2+1+15=52）改动全部是 `old mode 100644 / new mode 100755`，内容为 0 增 0 删。磁盘权限均为 0777。
**证据**：
- `git diff --numstat`：这些文件均为 `0 0`（两个二进制显示 `- -`）。
- 二进制两个文件：`git hash-object` 工作区哈希与 index 一致（`assets/teaser.jpg` = 12ee14f…，`assets/unbounded.gif` = b39e471…），内容未变。
- `.gitmodules` / `LICENSE.md` / `README.md`：`git diff` 输出只有 `old mode 100644 / new mode 100755` 两行，`--stat` 为 0 增 0 删；`git diff --ignore-cr-at-eol` 对它们的输出为空。`.gitmodules` 内容为两个子模块的 path/url，未变。
- 时间：52 个文件的 ctime 全部落在 2026-07-16 08:41（47 个）与 08:43（5 个），mtime 为 2026-07-12 17:18。即一次批量权限变更，距今约 12 周。
- 旧 run 的 `gs_git.txt`（`docs/stage6/s6_run001_raw_results/` 2026-09-17、`s6_rb_diag016/018/024_raw_results/` 2026-09-30）的 `git status --short` 已列出 `.gitmodules`、`LICENSE.md`、`README.md` 等同批文件为 M，`diff --stat` 为 0 行变化。
**未验证项**：批量改权限的具体操作者与原因（磁盘权限 0777 提示是整目录 chmod 或跨文件系统拷贝，但无日志可证）。

**子模块** ` m`：内层 `git diff --numstat` 全 0；`diff-surfel-rasterization` 21 文件、`simple-knn` 8 文件，均为 mode 变化。HEAD 记录的 gitlink 与 `git submodule status` 一致（`e0ed020` / `f155ec0`），无前缀 `+`，即子模块提交指针未变。

### b2. 窗口外、有内容变化的 4 个 M 文件

| 文件 | 规模（`git diff --numstat`） | `-w` 后 | mtime | 性质 |
|---|---|---|---|---|
| `docs/stage0/ros_topic_tf_contract.json` | +32 / -5 | 不变 | 2026-08-11 21:56 | 加入 `runtime_verified` 记录（S0.1 Dynamic01.bag 的 bgr8、320x240、实测 20 Hz 等）。实质内容，非格式噪声 |
| `docs/paper_evidence.md` | +56 / -4 | 不变 | 2026-09-17 14:38 | 修订若干表行（如「5 s TTL 门控」）并追加 2026-09-02 之后的变更日志行。实质内容 |
| `review.md` | +20 / -102 | 不变 | 2026-10-09 15:52 | Reviewer 新增「Q1-R 与遗忘分层最新复审（2026-10-09）」，并把旧内容移到 `research/archive/legacy/review_history.md`。实质内容 |
| `research/archive/legacy/review_history.md` | +78 / -0 | 不变 | 2026-10-09 15:53 | 接收 `review.md` 下沉的历史段落。实质内容 |

**证据**：`git diff -U0` 抽样；`git diff --ignore-cr-at-eol --numstat` 对这 4 个文件与默认 numstat 完全一致，说明不是换行符噪声。
**未验证项**：`review.md` / `research/archive/legacy/review_history.md` 的作者（文件头为 Reviewer 角色，时间为本会话窗口前 1 小时以上，判断为 Reviewer 工作，但无签名可证）。

### b3. 窗口外的未跟踪文件（79 个文件，55 个 status 条目）

按 mtime 分组（全部早于 17:08）：

| mtime 区间 | 内容 |
|---|---|
| 2025-12-30 | `scene/__init__（复件）.py`（见 (f)） |
| 2026-04 到 2026-07 | `config/pinhole_m3dgr.yaml`、`AGENTS.md`、`CLAUDE.md`、`scene/pose_filter_utils.py`（07-16 21:47）、`scripts/` 下 diagnose / virtual_pipeline_sim / evaluate_pose_ablation / test_camera_projection / test_depth_projection / audit_replay_timing / summarize_replay_timing / test_replay_window_selection / test_dynamic_voxel* / summarize_dynamic_experiments / test_merge_vectorized / check_replay_data / test_opacity_decay / test_replay_train_test_split / test_cameras_extent_bootstrap / audit_iteration_schedule / test_masked_adam（06-30）等，`archive/` 14 个文件 |
| 2026-08 | `docs/schedule_audit_20260729.md`、`docs/robust_loss_params.md`、`docs/research/research_notes.md`、`package.json`、`package-lock.json`、`docs/stage0/dynamic01_*`（3 个）、`scripts/audit_test_split_geometry.py`、`scripts/s1_1_*`、`scripts/s1_2_gen_contact_sheet.py` |
| 2026-09 | `research/archive/legacy/plan_next_steps.md`、`docs/stage0/s0_full_protocol_history.md`、`docs/stage1/s1_1_full_protocol_history.md`、`docs/stage3/*`（含 `.~lock.rb_pilot_report.md#`，LibreOffice 锁文件，09-02 20:39）、`scripts/extract_rb_pilot_data.py`、`scripts/plot_report_figures.py`、`bag.log`、`fastlivo.log`、`frames.gv`、`docs/research/realtime_gs_training.md`、`third_party/LRRU/` |
| 2026-10-08 到 10-09 15:37 | `docs/stage6/e_s6_r3_q1_review.md`（10-08 16:23）、`docs/stage6/e_s6_r3_q1r_f_review.md`（10-09 15:37），为 Reviewer 文档 |

**事实**：这些文件在 2026-09-30 的 `rb_diag024` `gs_git.txt` 里已出现的有：`AGENTS.md`、`CLAUDE.md`、`bag.log`、`config/`、`fastlivo.log`、`frames.gv`、`package*.json`、`research/archive/legacy/plan_next_steps.md`、`docs/research/research_notes.md`、`scene/masked_adam.py`、`scene/pose_filter_utils.py`、`scene/__init__（复件）.py`、`third_party/`、`.~lock.plan.md#`。
**证据**：`/tmp/ws_audit/u_mtime.txt`；`docs/stage6/s6_rb_diag024_raw_results/gs_git.txt`。
**未验证项**：`docs/stage3/.~lock.rb_pilot_report.md#` 是残留锁文件（09-02），无进程持有的证据未核查；`bag.log` 5.7 MB、`fastlivo.log` 6.5 MB、`docs/stage0/dynamic01_runtime_samples.csv` 1.5 MB 为较大的未跟踪日志/数据。

---

## (c) 窗口内且在已知清单里的改动

窗口 = mtime 在 2026-10-09 17:08 之后。以下逐项核对清单，全部命中。

| 项 | mtime | 规模 | 备注 |
|---|---|---|---|
| `scene/masked_adam.py`（未跟踪，旧文件） | 17:33:24 | 114 行 | 见 (e) |
| `scripts/s6_run_online.py`（M） | 17:38:59 | +8/-0 | 见 (e) |
| `scripts/s6_run_s1_pairs.sh`（??） | 17:56:56 | 3378 B | 新建 |
| `train_slam.py`（M） | 18:05:14 | +13/-0 | 见 (e) |
| `docs/stage6/e_s6_r3_task_s1_masked_adam_prereg.md` | 18:08:49 | 14841 B | 新建 |
| `scripts/test_masked_adam_parity.py` | 19:24:10 | 5043 B | 新建 |
| `docs/stage6/e_s6_r3_appendix_f0_dependency_table.md` | 19:29:26 | 19967 B | 新建 |
| `scripts/s6_analyze_s1.py` | 19:31:11 | 19629 B | 新建 |
| `docs/stage6/e_s6_r3_appendix_fix_tasklist.md` | 19:31:56 | 11468 B | 新建（`stat` 无 birth time） |
| `scripts/mdetector_body_relay.py`（M） | 19:33:31 | +75/-33（`-w --ignore-blank-lines`：+68/-26） | 差值为空行 |
| `scripts/test_mdetector_relay_transform.py` | 19:33:48 | 3911 B | 新建 |
| `scripts/s6_verify_prequential_uid_map.py`（M） | 19:34:35 | +49/-0 | |
| `scripts/s6_mdetector_convert_labels.py`（M） | 19:35:18 | +48/-5 | |
| `scripts/test_verify_uid_map.py` | 19:35:43 | 6470 B | 新建 |
| `scripts/test_convert_labels_illegal.py` | 19:35:56 | 6073 B | 新建 |
| `docs/stage6/e_s6_r3_appendix_f1_report.md` | 19:37:58 | 12813 B | 新建 |
| `docs/stage6/e_s6_r3_appendix_f3_report.md` | 19:38:22 | 11517 B | 新建 |
| `scripts/s6_run_mdetector_replay.py`（M） | 19:44:16 | +146/-14 | |
| `scripts/test_mdetector_replay_precheck.py` | 19:44:39 | 4069 B | 新建 |
| `docs/stage6/e_s6_r3_appendix_f2_report.md` | 19:51:03 | 见文件 | 新建 |
| `plan.md`（M） | 19:52:22，后续 21:06:50 再次写入 | 见 (g) | 仅 §12.8.19、§12.8.20 属本会话 |
| `output/s6/r3q1f2_mdetector_regen/` | 19:45:16 到 19:51:19 | 4414 个文件（body_clouds 1110、frames 1079、labels_frame 1107、labels_origin 1107、logs 7、analysis 2、另 2 个文件） | 被 `.gitignore:3` 的 `output` 忽略，不出现在 `git status` |
| `docs/stage6/e_s6_r3_pose_chain_audit.md` | 21:03:39 首次可见，21:05:22 再次写入 | 7626 B（21:03 时） | 另一子智能体产物，清单已预告 |
| `docs/stage6/e_s6_r3_workspace_audit.md` | 本报告 | | |

**事实**：清单中的全部文件在窗口内均有对应 mtime；清单没有遗漏窗口内的任何非忽略文件（见 (d)）。
**证据**：`find . -path ./.git -prune -path ./output -prune -o -type f -newermt '2026-10-09 17:08:00'`；`find output -type f -newermt ...` 的 4414 个结果全部在 `output/s6/r3q1f2_mdetector_regen/` 下，已有 run 目录（含 `rb_diag016/018/024/025`）内无任何文件被触碰。
**未验证项**：四个被改的 mdetector 脚本，窗口内的 mtime 只能证明最后一次写入在窗口内，无法证明所有 hunk 都是本会话写的（HEAD 之后、17:08 之前没有这些文件的 mtime 记录）。能直接证明属于本会话的标记：`s6_verify_prequential_uid_map.py` 与 `s6_mdetector_convert_labels.py` 含 "F3" 注释，`mdetector_body_relay.py` 含 `relay_transform_version: F1-2026-10-09`。其余 hunk 按清单归入本会话，未逐个核实。

---

## (d) 窗口内但不在已知清单里的"可能多余修改"

**非忽略文件：无。** 窗口内被改动的非忽略文件共 21 个（加上 `output/` 下目录与 pose_chain_audit），全部在 (c) 的清单里。

需要说明的相关项（均不是源码）：

| 文件 | 规模 | 概述 | 可能来源 |
|---|---|---|---|
| `__pycache__/train_slam.cpython-313.pyc`（18:12）、`scene/__pycache__/masked_adam.cpython-39.pyc`（18:03）与 `.cpython-313.pyc`（18:12）、`scripts/__pycache__/s6_run_online.cpython-313.pyc`（18:12）、`s6_analyze_render_breakdown.cpython-313.pyc`（19:27）、`s6_analyze_s1.cpython-313.pyc`（19:31）、`s6_analyze_timing_detail.cpython-313.pyc`（19:31）、`mdetector_body_relay.cpython-39.pyc`（19:33）与 `.cpython-313.pyc`（19:38）、`s6_verify_prequential_uid_map.cpython-313.pyc`（19:36）、`s6_run_mdetector_replay.cpython-39.pyc`（19:44）与 `.cpython-313.pyc`（19:51） | 共 12 个 `.pyc`，git 忽略（`!!`） | 编译缓存 | 本会话里运行或 `py_compile` 这些脚本的副作用 |
| `plan.md` 第二次写入（21:06:50） | 文件从 2955 行变为 2958 行，`§12.8.20.4` 标题从第 2953 行移到第 2956 行 | 在 19:52 之后又有 3 行写入 | 与 21:05 的 pose_chain_audit 同时段，来源未确认 |

**事实**：`s6_analyze_render_breakdown.py`（09-27）与 `s6_analyze_timing_detail.py`（09-29）是已跟踪且未修改的源文件，只有 `.pyc` 被重新生成。
**证据**：`find ... -name '*.pyc' -newermt`；`git ls-files --error-unmatch` 确认两个 `.py` 已跟踪，且不在 `git diff` 中。
**未验证项**：谁在 19:27/19:31 导入了这两个脚本（`grep` 在 `s6_analyze_s1.py` 里没找到常规 import 语句，可能是动态导入）；`plan.md` 21:06 那 3 行的作者与内容（我没有对比 19:52 的版本，因为那个版本没有留存）。

---

## (e) 三个混合文件：本会话新增行范围

### e1. `train_slam.py`

**事实**：相对 HEAD（`b238d19`）的未提交改动只有一个 hunk：`@@ -3766,0 +3767,13 @@`，即新增第 **3767 到 3779 行**（+13/-0），位于 `training()` 内训练循环结束之后、`metrics_logger.stop()` 之前，紧接在 `screenspace_buffer_stats.json` 写入块之后。内容：`from scene.masked_adam import MaskedAdam`；若 `gaussians.optimizer` 是 MaskedAdam，则把 `optimizer.stats` 加上 `iterations_completed` 写入 `<model_path>/masked_adam_stats.json` 并 `rospy.logwarn`。该块位于 reuse-buffer 分支之外（该分支最后一行是第 3766 行的 `'cached_bytes'` 日志，3767 为空行）。文件 mode 与 HEAD 相同（100755），无 mode 变化。
**证据**：`git diff -U0 train_slam.py` 仅输出该 hunk；`git diff --numstat` = `13 0`；`sed -n 3758,3782p train_slam.py` 看到该块。
**"此前已有他人改动"部分**：相对 HEAD，**没有**未提交的非本会话改动。用户描述里的"此前改动"在 git 里已全部提交：`c1a5b1c..HEAD` 共 +327/-1 行（20 个 hunk），其中 `2d99072..HEAD`（O4c 之后）为 +286/-0、15 个 hunk，新行号范围（HEAD 版本）：1596-1620、1637-1638、1640-1643、1687-1708、1759-1785、2104-2116、2214-2240、2275、2557、2562-2645、2779-2785、3467-3474、3631-3632、3788-3801、3844-3892（以上行号为 HEAD 版本；工作区因本会话在 3767 处插入 13 行，3788 之后的行号需 +13），主题是 T-S6-R3 的帧标识探针（Q0）、序贯评测 prequential（Q1）、遗忘分层评测（F）及其命令行参数与 `training_report` 参数透传。提交为 `6bfe7d4`、`2a62990`、`021f06a`、`7b5e6d3`、`3d0e1db`。
**未验证项**：这些已提交 hunk 的行为是否与基线完全等价（标注为 gated 默认 OFF 的部分在 diff 里能看到 `bool(getattr(slam_args, '...', False))` 门控；我没有逐个验证每个门控的默认值与旁路）。

### e2. `scripts/s6_run_online.py`

**事实**：相对 HEAD 只有本会话改动，+8/-0，共 4 个 hunk：

| 行号（当前文件） | 内容 |
|---|---|
| 347 到 348 | `ap.add_argument('--use-masked-adam', ...)` |
| 397 | cfg 字典新增 `'use_masked_adam': args.use_masked_adam` |
| 494 | 命令行拼接 `+ (' --use_masked_adam' if args.use_masked_adam else '')` |
| 606 到 609 | 若 `model_dir/masked_adam_stats.json` 存在则 `shutil.copy2` 到 `raw_dir` |

**证据**：`git diff -U0 scripts/s6_run_online.py`；2+1+1+4 = 8 行。
**未验证项**：无。此文件没有"此前的未提交改动"。

### e3. `scene/masked_adam.py`（未跟踪，git 无法给出 diff）

**事实**：文件共 114 行，mtime 17:33:24（窗口内），在 `rb_diag016/018/024` 的 `gs_git.txt` 里已列为未跟踪（`?? scene/masked_adam.py`），所以会话前就存在。含关键词 `self.stats` 的本会话新增行（按关键词推断）：

| 行号 | 内容 |
|---|---|
| 21 到 27 | 注释与 `self.stats = {masked_steps, empty_mask_steps, fallback_full_tensor_steps, no_mask_steps}` 初始化（在 `__init__` 末尾） |
| 70 | `self.stats['empty_mask_steps'] += 1`（mask 为空时 `continue` 之前） |
| 73 | `self.stats['masked_steps'] += 1` |
| 95 到 100 | fallback 分支：有 mask 但形状不匹配则 `fallback_full_tensor_steps += 1`，无 mask 则 `no_mask_steps += 1`（含 2 行注释） |

共四个计数键、四处自增，与用户描述一致。其余 100 行左右（`step()` 的更新数学）按推断为会话前原有内容。
**证据**：`grep -n 'self.stats' scene/masked_adam.py`；`scene/__pycache__/masked_adam.cpython-38.pyc`（2026-06-30）的名字表里没有 `stats`，`cpython-39.pyc`（18:03）里有。
**未验证项**：会话前该文件的原始源码没有留存（未跟踪、无备份），所以"除上述行以外均为原有内容"是推断，不是 diff 结果。特别是 95 到 100 行的 `if/else` 结构是计数器带来的新增，还是替换了原有的单一 `else` 注释，我无法确认。06-30 的 pyc 只能证明当时没有 `stats`，不能证明 06-30 到本会话之间没有其它修改。

---

## (f) `scene/__init__（复件）.py`

**事实**：
- 路径含全角括号与中文，实际文件名 `scene/__init__（复件）.py`（`??` 未跟踪，未被 `.gitignore` 忽略）。92 行，4058 B，mtime **2025-12-30 15:25:58**。
- 内容与 `scene/__init__.py@fcb39b3`（初始提交 `init code base`，2024-05-03）逐字节一致，即上游原版 `Scene` 类入口。
- 与当前 `scene/__init__.py`（1273 行，与 HEAD 一致、无未提交改动）的差异：当前文件在版权头之后加了 SLAM 改写说明，把 `Scene` 的实现移到 `scene/offline_scene.py`（已跟踪，`class Scene:`）并在 `scene/__init__.py:69` 里 `from scene.offline_scene import Scene`，再加上 `CameraProvider`（第 172 行）和 `PointCloudProvider`（第 503 行）。`diff` 还显示版权头第 6 行有一个行尾空格差异。
- 该文件在 `rb_diag016/018/024` 的 `gs_git.txt` 里已是未跟踪，因此早于所有基线 run。
- 引用：`grep -rIn '复件'`（排除 `.git`、`output`）只命中 `AGENTS.md:125` 与 `CLAUDE.md:57` 的说明文字；没有任何 `.py`/`.sh` 引用。`scene/__pycache__` 中没有它对应的 `.pyc`（只有 `__init__.cpython-{38,39,313}.pyc`）。
- 误导入可能性：模块名 `__init__（复件）` 不是合法标识符（`str.isidentifier()` 为 False），不能出现在 `import` 语句里；`pkgutil.iter_modules(['scene'])` 会把它列为模块名 `__init__（复件）`，但对仓库 `grep` `pkgutil|walk_packages|import_module` 没有与 `scene` 相关的命中。因此不会被正常 import 或包初始化误当成包内模块。

**证据**：`stat`、`diff`、`git show <commit>:scene/__init__.py | diff - 复件`（`fcb39b3` 一致）、`grep`、`python3 -I -c "import pkgutil..."`。
**未验证项**：外部工具（IDE 索引、`python -m compileall scene`、pytest 收集）是否会处理它；仓库内未配置 pytest。本审计没有删除或修改该文件。

---

## (g) `plan.md` 分段归属

**事实**：
- HEAD 版本 1880 行，当前 2958 行；`git diff --numstat plan.md` = `1078 0`，单个 hunk `@@ -1880,0 +1881,1078 @@`，即在原第 1880 行之后插入 1078 行，无删除、无修改。
- 新增的 1078 行分两段：

| 行号（当前文件） | 章节 | 行数 | 归属 |
|---|---|---|---|
| 1881 到 2874 | 第 1881 行空行、1882 行 `---`、1884 行起 `### 12.8 路径 C：速度 + 动态质量双轴重注册（E-S6-R3）`，到 `#### 12.8.18.7 状态`（2867）及其后的分隔线（2873 行 `---`、2874 行空行） | 994 | **会话前的未提交内容**。包含 §12.8、§12.8.1 到 §12.8.18 |
| 2875 到 2958 | `### 12.8.19`（2875 到 2915，含 12.8.19.1 到 12.8.19.4）与 `### 12.8.20`（2916 到 2958，含 12.8.20.1 到 12.8.20.4，状态小节从 2956 起） | 84 | **本会话** |

- 994 + 84 = 1078，与 numstat 一致。
- 2874 以前（含 §12.8.18）的内容里 `grep` 不到 `appendix_f0..f3`、`task_s1_masked`、`fix_tasklist`、`附录修复`、`Task-S1` 任何一个会话产物名。
- `plan.md` 在窗口内被写了两次：19:52:22（当时 2955 行、+1075）和 21:06:50（现 2958 行、+1078）；两次之间多出 3 行，位于 §12.8.20 内（`§12.8.20.4` 标题由 2953 移到 2956）。

**证据**：`git diff -U0 plan.md | grep '^@@'`；`grep -nE '^### 12\.8\.(18|19|20) |^#### 12\.8\.(18\.7|19\.4|20\.[1-9])' plan.md`；对 `awk 'NR<2875'` 的关键词搜索无命中；`stat -c %y plan.md`。
**未验证项**：
1. §12.8.18 的写入时间无法从 mtime 判断（`plan.md` 的 mtime 被窗口内写入覆盖）。它引用 `review.md`（mtime 15:52）的 "Q1-R 与遗忘分层最新复审（2026-10-09）"，所以应在 15:52 之后写成；归入"会话前"依据是用户给出的范围描述与内容中不含会话产物名，不是时间证据。
2. 1881 到 2874 行内 §12.8.1 到 §12.8.17 的写作日期在正文里为 2026-10-05 到 2026-10-09，我没有逐节核对它们是否与对应提交（`6bfe7d4`、`a2d29a6`、`2a62990`、`021f06a`、`7b5e6d3`、`3d0e1db`、`b238d19`）的时间一致。
3. 那多出来的 3 行（21:06）的作者和内容。

---

## (h) 问题 7：基线 run 之后，训练关键路径是否有新的未提交改动

**结论性语句：基线 run 之后训练关键路径是否有新的未提交改动：是（仅两处，均为本会话的审计性改动）；同时存在基线之后已提交的关键路径变更；rb_diag016/018 的精确基线代码无法确认。**

### h1. 基线 run 记录了什么

**事实**：
- `rb_diag016`、`rb_diag018`、`rb_diag024` 的 `slam_cfg.json` 均含 `git_commit_hash = c1a5b1c1d7402195dedd2efaf0897551aeb38f28`（2026-09-30 10:57:19），且 `use_masked_adam=False`；无 `dirty` 键。
- 三个 run 的 `docs/stage6/s6_rb_diag0{16,18,24}_raw_results/gs_git.txt` 另存了 `git rev-parse HEAD`、`git status --short`、`git diff --stat`（只有统计，**没有 diff 正文**，也没有代码快照）。其中关键路径文件的未提交状态为：

| run | `gaussian_renderer/__init__.py` | `train_slam.py` | `scene/__init__.py` | `scene/gaussian_model.py` | 其他 |
|---|---|---|---|---|---|
| rb_diag016 | M，+55 | M，+27 | 不在 M 列表（与 c1a5b1c 一致） | 不在 M 列表 | `arguments/__init__.py`、`utils/loss_utils.py` 仅 mode；`scene/masked_adam.py` 未跟踪 |
| rb_diag018 | M，+55 | M，+27 | 同上 | 同上 | 同上 |
| rb_diag024 | M，+77 | M，+42 | 同上 | 同上 | 同上 |

- 提交 `2d99072`（2026-09-30 14:13:00，O4c 消融，晚于三个 run 的结束时间 13:44/13:50/14:08）相对 `c1a5b1c` 的改动为 `gaussian_renderer/__init__.py` +76/-1、`train_slam.py` +41/-1，与 rb_diag024 `gs_git.txt` 的 77 行 / 42 行变更量一致（+76+1=77，+41+1=42）。

**证据**：`jq`/`python` 读取三个 `slam_cfg.json`；`grep` 三份 `gs_git.txt`；`git diff --numstat c1a5b1c 2d99072`。
**未验证项**：
1. rb_diag016/018 当时工作区相对 c1a5b1c 的 `gaussian_renderer` +55、`train_slam` +27 是 O4c 提交前的**中间工作态**，不等于任何已提交版本，且只留下了行数统计，**无法还原**。因此"rb_diag016/018 的代码与某个提交一致"无法确认。
2. rb_diag024 的 +77/+42 与 `2d99072` 变更量吻合，**推断**其工作区等同 `2d99072` 的这两个文件，但行数吻合不构成内容一致的证明，未做内容比对（当时的 diff 正文没保存）。
3. 基线时的 `scene/masked_adam.py` 是未跟踪文件，版本无法还原；但三个基线 run 的 `use_masked_adam=False`，不会走 MaskedAdam 路径。

### h2. 当前工作区相对 HEAD 的未提交改动（训练关键路径）

| 路径 | 相对 HEAD 的未提交改动 | 是否触及 optimizer step / densify-prune / 渲染 / ingest 路径 |
|---|---|---|
| `scene/gaussian_model.py` | 无（`git diff HEAD` 为空） | 否 |
| `scene/__init__.py` | 无 | 否 |
| `gaussian_renderer/` | 仅 `network_gui.py` 的 mode 变化；`__init__.py` 无改动 | 否 |
| `arguments/__init__.py`、`utils/loss_utils.py` | 仅 mode（numstat 0/0） | 否 |
| `train_slam.py` | 第 3767 到 3779 行，+13：训练结束后写 `masked_adam_stats.json` | 否：位于训练循环结束之后，不在 step/densify/渲染/ingest 路径上；仅当优化器是 MaskedAdam 才执行 |
| `scene/masked_adam.py`（未跟踪） | 本会话新增 `self.stats` 与四处计数器自增（第 21 到 27、70、73、95 到 100 行） | **是**，在 MaskedAdam 的 `step()` 内；纯 Python 整数自增，无 GPU 张量、无同步；只影响 `--use_masked_adam` 的 masked 臂，基线臂使用 `torch.optim.Adam`（`use_masked_adam=False`），不执行这段代码 |
| `scripts/s6_run_online.py` | `--use-masked-adam` 透传与统计归档 | 否（启动器，不进训练循环） |
| 其余 `scripts/*`、`docs/*`、`plan.md`、`review*.md` | 与训练路径无关 | 否 |

**事实**：训练关键路径内的未提交改动只有 `scene/masked_adam.py` 的计数器；`train_slam.py` 的 +13 行在训练结束之后。两处都是本会话的改动（见 (e)）。**不存在会话之前遗留的、对 optimizer step / densify-prune / 渲染 / ingest 路径的未提交源码改动。**
**证据**：`git diff HEAD --quiet -- scene/gaussian_model.py scene/__init__.py gaussian_renderer/__init__.py` 返回 0；`git diff -U0 train_slam.py` 仅一个 hunk；`git diff --numstat` 对 `arguments/__init__.py`、`utils/loss_utils.py` 为 0 0。
**未验证项**：`MaskedAdam.step()` 里的计数器是否会改变数值行为——文件中没有改变更新公式的行，但未保存会话前的原始版本，无法做 diff（见 (e3)）；`scripts/test_masked_adam_parity.py` 的存在表明有 parity 测试，我没有运行它。

### h3. 基线之后已提交的关键路径变更（不属"未提交"，但会使 HEAD 与基线 run 的代码不同）

**事实**：以 `c1a5b1c` 为基线提交，`c1a5b1c..HEAD` 在关键路径上有已提交改动：
- `gaussian_renderer/__init__.py`：+76/-1（即 `2d99072` 的 O4c screenspace buffer 复用门控；rb_diag024 已包含；`2d99072..HEAD` 无新增）。
- `scene/gaussian_model.py`：`c1a5b1c..HEAD` **无改动**。
- `scene/__init__.py`：`2d99072..HEAD` 有两次提交（`6bfe7d4`、`a2d29a6`），+70/-37，全部在 `CameraProvider`（第 172 行起的类，hunk 位于 220 到 495 行）。内容：帧标识探针钩子（`_probe`，`None` 时保持原行为）、队列 flush 处理、位姿过滤分支重构（引入 `pose_drop_reason`，把"位姿跳变则 `continue`"改为 `if pose_drop_reason is None:` 才累加 `_total_ingested`、更新 `_prev_*` 并追加 train/test 相机）。这属于 **ingest 路径**。`test_every` 的取模判定仍是 `_total_ingested % _test_every == 0`（默认 `--test_every 8`，`train_slam.py:3948`）。
- `train_slam.py`：`2d99072..HEAD` +286/-0（见 (e1)），主要是 prequential / 遗忘分层 / 帧标识探针，提交信息均声明"门控默认 OFF"。训练主循环里新增的片段包括 `prequential_eval.run(...)`、`note_outcome(...)`（均受 `prequential_eval is not None` 保护），以及 `training_report` 新增两个 kwarg 的透传。我没有看到对 optimizer step 与 densify/prune 代码行本身的修改；hunk 位于 3467 到 3474（`note_outcome` 之后）和 3631 到 3632。
- 这些提交（`6bfe7d4` 2026-10-05 起到 `3d0e1db` 2026-10-09 11:05）都晚于三个基线 run（2026-09-30）。

**证据**：`git diff --stat c1a5b1c HEAD -- ...`；`git diff -U0 2d99072 HEAD -- train_slam.py scene/__init__.py` 及保存在 `/tmp/ws_audit/scene_init_post_o4c.diff`、`train_slam_post_o4c.diff` 的上下文 diff；`git log 2d99072..HEAD -- <file>`。
**未验证项**：
1. `CameraProvider` 重构在默认配置（无探针、位姿不跳变）下是否与基线行为完全等价，我只读了 diff，**没有做行为等价测试**，不下结论。位姿跳变被丢弃时的计数与 test/train 归属是 diff 里被改动的部分。
2. `train_slam.py` 中 `2d99072..HEAD` 的 15 个 hunk 我只读了约一半（序贯评测初始化、`note_outcome`、`training_report` 透传、命令行参数），其余（1596 到 1785 行的 `training_report` 与 CSV 辅助函数、2214 到 2240 行的 mask 目录相关逻辑）未逐行读完，是否对默认路径有副作用未验证。
3. S1 的配对基线 `rb_diag026/028/030` 尚未运行（`output/s6/` 最大编号为 `rb_diag025`）。预注册 `e_s6_r3_task_s1_masked_adam_prereg.md` 第 76 行写明 O4c 基线 rb_diag016/018 只作"口径参照"、不做主对照，主对照是同会话 B-A-B-A 配对基线。这是文档里的设计陈述，不是我对可比性的判断。

---

## (i) 无法确认的项

1. **rb_diag016/018 的精确代码**：`gs_git.txt` 只有 `diff --stat`，工作区当时的未提交改动（`gaussian_renderer` +55、`train_slam` +27）无 diff 正文、无快照，无法还原，也无法与 HEAD 逐行对比。写"无法确认基线与当前代码是否一致"。
2. **rb_diag024 的精确代码**：变更量（+77/+42）与 `2d99072` 吻合，但内容一致只是推断。
3. **`scene/masked_adam.py` 会话前原文**：未跟踪、无备份。"仅加了计数器"这一点只能靠关键词与结构推断（见 (e3)）；06-30 的 `cpython-38.pyc` 名字表无 `stats`。
4. **52 个 mode 变化的起因**：ctime 全在 2026-07-16 08:41 到 08:43，说明是同一次批量操作，但操作者、命令与原因没有日志。
5. **四个 mdetector 脚本里哪些 hunk 是本会话写的**：mtime 全在窗口内，但会话前是否已有未提交改动无法区分（这些文件在 HEAD 已存在于 `021f06a`/`7b5e6d3`，工作区相对 HEAD 的 +75/-33、+48/-5、+146/-14、+49/-0 是否全部来自本会话，只能靠清单与"F1/F3"标记推断）。
6. **`plan.md` §12.8.1 到 §12.8.18（1884 到 2874 行）的确切写入时间**：见 (g)。
7. **`plan.md` 21:06 多出的 3 行**的作者与内容。
8. **`CameraProvider` 重构的默认路径等价性**、**`train_slam.py` 其余已提交 hunk 的默认路径副作用**：见 (h3)。
9. **`bag.log`、`fastlivo.log`、`.~lock.rb_pilot_report.md#` 等未跟踪大文件/锁文件**是否仍被进程占用：未检查。
10. **`.git` 本身**：`.git/index` mtime 为 2026-10-09 13:25:26（与 HEAD 提交时间一致），本会话窗口内没有 git 写操作（无 stash、无 ORIG_HEAD）；这是 `stat` 的结果，不排除不修改 index 的只读操作。

## 附：审计动作自查

- 未执行 revert / delete / checkout / stash / add / commit。
- `git status --short` 在审计开始时 134 行；审计结束时为 136 行，新增的 2 行为 `docs/stage6/e_s6_r3_pose_chain_audit.md`（另一子智能体）和本报告。
- 临时文件仅在 `/tmp/ws_audit/`。
