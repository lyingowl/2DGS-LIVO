# SVC-B1-R 运行报告：OFF→ON 一对真实短验证

**日期：2026-10-26。角色：opencode Coder。**
**状态：B1-R 已执行一次；OFF 按冻结成功门失败，ON 未启动；未补跑、未换段、未延长、未修传输、未改生产源码/预注册。**
**原始目录：`output/s6/tmr_preflight/fast_livo_cleanup_b1/off/`、`pair_stopped.json`、`analysis/`。ON 目录不存在。**

## 1. 实际运行命令与退出

实际执行（与冻结命令一致）：

```bash
source /opt/ros/noetic/setup.bash
cd /home/zcyf/Project/2d-gaussian-splatting
python3 scripts/tm_fast_livo_cleanup_b1_run.py --arm both --duration 30.0 --exit-timeout 30.0
```

| 项 | 值 |
| --- | --- |
| 开始/结束 unix | `1793010379.499` / `1793010416.828` |
| wall time | 37.33 s |
| bag 退出 | `bag_exit_code=0`，`bag_timeout=false` |
| OFF FAST-LIVO2 退出 | `fastlivo_exit_code=0` |
| OFF D5 退出 | `d5_exit_code=0` |
| OFF census | 存在 |
| OFF 成功门 | **false**：`FAST-LIVO2 resource samples missing` |
| ON | **未启动**；`pair_stopped.json` 记录 `OFF failed; ON was not started` |
| 重试/换段/延长 | 无 |

冻结门失败后按 §12.8.30.2 停止，未启动 ON。`off/` 作为失败 attempt 完整保留。

## 2. 输入/代码 hash（运行前核对一致）

| 项 | 值 |
| --- | --- |
| bag sha256 | `a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0` |
| D5 core | `62a07b18b84a9181ea3892fcac01c809719fcb26ffc999231e72cc677b430817` |
| D5 calib | `8c8cfa871ce461778e0aa6a2745b5621186b68835973472731b21ab87126c87f` |
| ROI | `996161381c801d7281892df901594d0ed0a0038576807fe126d6427eab5a0c86` |
| 预注册 | `33d2ed3ad5041368782ee2b4734e9f70bad49716e5a12a4e13f0e2dac5064e63` |
| addendum | `2275c9974c9196c759226fb311081b2f30cb8edfed2e2c85eab6c81ab229e378` |
| code hashes | 运行前 17/17 与 `prepare/code_hashes.json` 一致；运行后源码未改，仍一致 |
| task patches | `task_2dgs.patch` `70b977a0…`、`task_fastlivo.patch` `1127a012…`（运行前 reverse-apply rc=0） |

## 3. 失败样本（冻结门）

`off/exit.json`：

```json
{
  "ok": false,
  "reason": "FAST-LIVO2 resource samples missing",
  "fastlivo_exit_code": 0,
  "d5_exit_code": 0,
  "bag_exit_code": 0,
  "census_exists": true
}
```

观察到的原始事实：

- `off/resource_samples.jsonl` **实际有 67 行**，其中 65 行含 `fastlivo_cpu_pct`、66 行含 `fastlivo_rss_kb`；D5 也有 66 行 RSS、65 行 CPU。
- 冻结 runner 的资源采样文件在 `finally` 中 `sampler.finish()` 才落盘；成功门在 `finally` 之前读取该文件，因此本次读取时文件尚未完成写入，判为 `FAST-LIVO2 resource samples missing`。
- 这是**运行器采样落盘顺序导致的成功门失败**，不是原始资源数据完全缺失；但按冻结门，OFF 仍是失败 attempt，未用事后数据把它改判为成功，也未启动 ON。

保留原始失败：`off/exit.json`、`off/resource_samples.jsonl`、`pair_stopped.json`、`run_console.log`。

## 4. 第 1 项：人物区域实际 LIO 支持/平面（仅 OFF）

OFF 终点 census 在最后一个输入后、`savePCD()` 前冻结；`apply=false`，未执行 LIO/VIO 清理。以下均为 OFF 原值，**没有 ON 值，不能计算清理减量**。

### 4.1 全局

| 项 | OFF |
| --- | ---: |
| LIO map nodes | 6,006 |
| support entries（含祖先副本/不完整） | 35,384 |
| main support entries（主指标） | 26,749 |
| ancestor copy entries | 8,635 |
| incomplete support entries | 0 |
| planes | 3,892 |
| VIO VisualPoint（附表） | 4,191 |
| VIO buckets | 323 |

### 4.2 人物条件球域与静态哨兵

| 区域 | 类型 | 支持总条目 | 主支持 | 祖先副本 | 不完整 | 平面中心 | 平面节点相交 | 不可得终端节点（保守上限） | 其上平面 | VIO 点 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `person_uid31` | conditional_human_label_sphere | 546 | 279 | 267 | 0 | 39 | 93 | 64 | 64 | 133 |
| `person_uid79` | conditional_human_label_sphere | 362 | 264 | 98 | 0 | 55 | 140 | 113 | 113 | 53 |
| `static_sentinel` | 固定盒 | 56 | 38 | 18 | 0 | 35 | 82 | 69 | 69 | 0 |

解释边界：

- 主指标是 `main_support_entries`；`support_entries` 含祖先副本，不是主支持删除量。
- 平面中心是节点平面计数，不是人物点数；平面节点相交是 AABB 敏感性。
- `unavailable_terminal_nodes` 是“终端 cube 与区域相交但没有可证区域内支持”的保守上限并集，不是成熟节点数，也不是 0 点。
- 静态哨兵只是粗哨兵，不是语义静态分割。
- D5 条件域需要 OFF confirmed cells 与 ON cell 导出；本次 ON 未运行，未计算。

### 4.3 ROI 有效性（B1 OFF 对 r3q0 对齐）

| 项 | 值 |
| --- | ---: |
| n keyframes | 94 |
| p50 | 0.0699 m |
| p95 | 0.0986 m |
| max | 0.1196 m |
| 阈值 | p95 ≤ 0.2 m |
| 结论 | **pass**（OFF 与 r3q0 世界位置一致） |

因此本次 OFF 的人物条件球域在坐标上可用；但它仍不是真实 3D 人物真值，只是两个参考时刻的 pose-transferred 球域。

## 5. 第 2 项：定位

**未验证；未计算 ATE/漂移。**

- OFF 轨迹：1,185 行有限、0 行非有限；相对时间 0.311–29.934 s；最大平移步长 0.0435 m；步长 p50 0.0145 m、p95 0.0328 m；路径长 17.62 m；起终点位移 4.02 m。
- 这些只是 OFF 工程轨迹统计，不是 ATE，也不是“无定位伤害”。
- 无 ON 轨迹，不能做两臂轨迹差。
- 引用 `output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/localization_metadata_review.json` 与 `docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_localization_metadata_note.md`：VRPN 位姿流本身有效、有限、与前 30 s 同源时基；真正缺的是 **UGV→IMU/LiDAR 刚体外参** 和 **可靠的 FAST-LIVO2 source-time 轨迹/对齐**，因此不能算可信 ATE，也不能说真值流本身不可用。

## 6. 第 3 项：耗时与资源（仅 OFF）

| 口径 | n | p50 | p95 | max | 备注 |
| --- | ---: | ---: | ---: | ---: | --- |
| 前端 `stateEstimationAndMapping` all | 1,781 | 2.280 ms | 20.547 ms | 32.385 ms | 总 8,219.45 ms |
| 前端 LIO | 891 | 2.517 ms | 23.549 ms | 32.385 ms | |
| 前端 VIO | 890 | 1.978 ms | 4.619 ms | 7.809 ms | |
| `post_decision_action_ms`（OFF） | 472 | 0.00015 ms | 0.00027 ms | 0.00067 ms | 只含 OFF 分支+日志 |
| cleanup total age | 472 | 53.177 ms | 74.660 ms | 98.211 ms | |
| publish→action | 472 | 1.300 ms | 3.021 ms | 27.251 ms | |
| census map / total | 1 | 6.542 ms | — | — | total 30.764 ms |

资源（`/proc` 0.5 s 采样）：

| 进程 | n CPU/RSS | CPU p50/p95/max | RSS p50/p95/max |
| --- | --- | --- | --- |
| FAST-LIVO2 | 65 / 66 | 127.86 / 143.87 / 159.83 % | 192,536 / 230,492 / 230,512 KB |
| D5 | 65 / 66 | 69.92 / 85.90 / 99.89 % | 168,308 / 169,056 / 169,120 KB |

没有 ON 数据，不能比较清理附加成本或 p50 +5% 关注线；OFF 的 `post_decision_action_ms` 接近 0 是“跳过地图修改”的结果，不代表 ON 的清理成本。

## 7. D5 / 账本（仅 OFF）

| 项 | OFF |
| --- | ---: |
| cloud messages | 1,185 |
| LIO accepted / VIO rejected | 593 / 592 |
| processed / core errors | 591 / 0 |
| confirmed nonempty / timely | 487 / 487 |
| publish errors | 0 |
| session messages / switches | 34 / 1 |
| status 发布 confirmed | 487 |
| 收到 confirmed events | 473 |
| OFF would-execute | 472 |
| skipped | 376（375 not_confirmed + 1 stale） |
| unconsumed | 0 |
| 未收到 confirmed | 14（描述性；原因未证实，不写 queue drop） |

source 水位：`started_lidar_stamp=1732437229.341162`，`last_source_stamp=1732437259.2746551`，`cloud_publish_count=1185`，`map_processing_count=1781`；census session `fastlivo-18e20d7119a13b4b-57d36` 与 D5 active session 一致。

## 8. B1-L

B1-L 已由独立诊断收口，本报告不再诊断、不修队列、不新增回放。引用：

- `docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_missing_feedback_independent_note.md`
- `docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_localization_metadata_note.md` 的时间原点勘误
- 本任务早期只读关联：`output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/b1l_missing_correlation.json`

## 9. 三项结论边界

| 项 | 本次状态 |
| --- | --- |
| ① 人物区域 LIO 支持/平面 | OFF 原值已获得；ON 未运行，**无 OFF/ON 差值，不能判清理效果** |
| ② 合格 ATE/漂移 | **未验证**；VRPN 流有效且同源时基，但缺 UGV→IMU 外参和可靠前端 source-time 轨迹；不伪造 ATE/无伤害 |
| ③ 运行时间 | OFF 原值与资源已获得；ON 未运行，**无成对比较** |

B1-R 本次未完成一对 OFF→ON；只保留一个失败 OFF attempt。不能声称三项验收，也不能据此判断清理有效或无效。

## 10. 产物与本次运行资产

原始目录：

- `output/s6/tmr_preflight/fast_livo_cleanup_b1/off/`（完整失败 attempt）
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/pair_stopped.json`
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/run_console.log`
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/analysis.json`（冻结 analyzer 判 `valid=false`）
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/summary.md`（“不可分析”）
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/off_only_metrics.json`
- `output/s6/tmr_preflight/fast_livo_cleanup_b1/off_trajectory_stats.json`

OFF 关键文件：

- `off/commands.json`、`off/code_hashes.json`、`off/input_hashes.json`
- `off/exit.json`、`off/resource_samples.jsonl`
- `off/census.json`、`off/census.json.cells.jsonl`、`off/census.json.planes.jsonl`、`off/census.json.vio_cells.jsonl`
- `off/dyn_cleanup.jsonl`、`off/node_frames.jsonl`、`off/node_summary.json`、`off/runtime.jsonl`
- `off/fastlivo_mat_out.txt`、`off/fastlivo_mat_pre.txt`、`off/fastlivo_imu.txt`
- `off/fastlivo.log`、`off/d5.log`、`off/bag.log`、`off/roscore.log`

本次运行资产清单与 hash：`output/s6/tmr_preflight/fast_livo_cleanup_b1/diffs/run_assets_manifest.json`。
本报告任务 diff：`output/s6/tmr_preflight/fast_livo_cleanup_b1/diffs/run_2dgs_report.patch`。
生产源码 diff：**无**（运行前后 `code_hashes.json` 17/17 一致；`plan.md`/`review.md` 未改）。

## 11. 建议下一步（交 Planner）

本次失败是冻结 runner 的资源采样落盘顺序，不是清理代码或 D5 失败。按用户指令未补跑。是否允许“仅修 runner 采样 flush 顺序后重新执行一对”应由 Planner/用户决定；Coder 不自行重跑、不改生产源码、不改预注册。
