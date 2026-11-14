# B2-R7：现有 R6 清理与固定 181 格评分区域的重叠（只读 CPU）

日期：2026-10-29。实际路由：`opencode-go/deepseek-v4.1-flash`。范围：只读现有 `b2_r6/{off1,on1}` 与 M3 固定 181 格参考；未启动 ROS/GPU/bag 回放，未采集新日志，未修改检测/清理/评分参数或标签，未补跑 R6 后两对。`ancestor` 删除记录单列，不计入 `main`。

## 输入、命令与口径

```bash
python3 scripts/tm_b2_r7_overlap.py
```

输入为 `output/s6/tmr_preflight/b2_r6/geometry/alignment.json`（v2 源时间截止口径）、`b2_r6/on1/dyn_cleanup.jsonl`、`b2_r6/on1/dyn_cleanup.jsonl.removed.jsonl`、两臂 `census.json.points.jsonl` 与 `b2_m3/tables/per_cell.csv`；各文件路径、大小与 SHA-256 记录在 `overlap_summary.json`。先用 v2 的 `rotation_est_to_ref`/`translation` 把每个 run 的 `camera_init` 点变换到共同参考系，再按 `floor((R@XYZ+t)/0.1)` 量化；ON/OFF 的最终占据均由终图 `role=main` 点独立重建，不复制 R6 表值，得到 OFF `R=24`、ON `R=30`，共同 15、仅 ON 15、仅 OFF 9。

请求格是 ON 帧内的地图格索引，只能按格中心 `(key+0.5)*0.1` 过同一 v2 变换后量化；这是格级中心近似，**不与实际删除点 XYZ 等价混计**。实际删除列只用 `removed.jsonl` 的逐点 `point` XYZ。

## 重叠表

| 集合 | 集合大小 | 请求格事件 | 请求唯一格（中心近似） | 实际 main 删除点 | 实际 main 唯一格 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 181 固定空场格 | 181 | 123 | 45 | **156**（5.607% of 2782） | **24**（4.81% of 499） |
| ON 最终占据 30 | 30 | 3 | 2 | 14 | 2 |
| OFF 最终占据 24 | 24 | 24 | 10 | 68 | 10 |
| 共同 ON/OFF 15 | 15 | 2 | 1 | 11 | 1 |
| 仅 ON 15 | 15 | 1 | 1 | 3 | 1 |
| 仅 OFF 9 | 9 | 22 | 9 | 57 | 9 |

## 逐点审计完整性

ON 臂有 **371** 个 `status_executed` 事件，其中 **220** 个有逐点记录、**151** 个记录数为 0（这 151 个事件贡献 871 个请求格事件，但 `executed_cells` 为 0）。逐点文件共 **3148** 行：`main` **2782**、`ancestor` **366**；事件内声明合计 `removed_audit_records=3148`、`lio_points_removed=3148`，与逐点文件逐项一致，且每个事件均满足“审计记录数 = LIO 删除数 = main + ancestor”；所有事件的 `removed_audit_complete=true`，逐 `header_seq` 计数匹配且无孤立序号。2782 条 main 记录对应 2782 个唯一坐标（无精确重复组）。因此本任务所需的 main 逐点 XYZ 审计是完整的，`main=2782` 不需要用请求量或 ancestor 补齐；OFF 臂 0 个执行事件、无删除文件。请求粒度合计 **4237** 个格事件（去重 **2100** 格），执行粒度合计 **737** 个 `executed_cells`（事件和，非去重）；实际 main 删除为 **2782** 点、变换量化后 **499** 个唯一格。三者分列，未互相替代。

## 结果说明

在 2782 条实际 main 删除点中，**156 条（5.607%）落在固定 181 格内**，对应 **24 个唯一格**，即 181 格中有 24 格（13.26%）收到过 main 删除；其余 2626 条落在 181 格之外。ON 终图在这 24 个格中仍有 2 个 main 占据格：`(41,2,22)`（共同格，11 个删除点）与 `(34,0,16)`（仅 ON 格，3 个删除点），合计 14 个删除点；另外 22 个被删格在 ON 终图不再有 main 占据（142 个删除点）。OFF 终图对应为 10 个格、68 个删除点仍有 main 占据（共同 11 + 仅 OFF 57）。请求格层面在 181 内有 45 个唯一格，但实际 main 删除只发生在其中 24 个，说明请求覆盖不能当作实际删除覆盖。

因此，现有 R6 清理**确实进入了固定评分区域，但只覆盖 181 格中的 24 格**；它没有覆盖全部 181 格，也不覆盖 ON 最终 30 个占据格中的 28 个（只有 2 个同时有 main 删除）。这里的“有删除但仍占据”只记为重叠现象，不能据此推断重插入、曾被清空或唯一失败原因；终图占据也不能反推为动态真实新增。结论仅限单 bag、30 s、单个固定 181 格区域，不宣称全局静态安全。

## 产物与限制

- 脚本：`scripts/tm_b2_r7_overlap.py`（含输入哈希、独立重建 24/30 与 15/15/9、审计完整性和分粒度断言）。
- 结果：`output/s6/tmr_preflight/b2_r7/overlap_summary.json`、`overlap_table.csv`、`deleted_main_cells.csv`；控制台 `analysis_console.log`；命令 `commands.txt`。
- 基线/增量：`output/s6/tmr_preflight/b2_r7/baseline/`、`output/s6/tmr_preflight/b2_r7/task.patch`（相对开工 dirty 基线，排除既有 dirty 改动）。
- 限制：无逐点 XYZ 缺失，故本任务可判；但仍不新增观测、不补回放、不重跑实验。格级请求按中心近似；逐点删除只覆盖 LIO 审计，VIO 删除（92 点）不在本表；重叠不等于因果归因。
