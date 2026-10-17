# SVC-B1-R 完成对结果定点复核

**审查日期：2026-10-26。角色：独立 Reviewer。**
**快照：2026-10-26 03:46 PDT。只读复核 `off/`、`on/`、`analysis/` 当前原始产物、`validator_fix.patch` 与已完成报告（报告在 03:46 仍有更新，已补核对）；未跑 ROS/bag，未全面测试，未改源码，未重审旧准备或 A1。**
**旧 review、首次失败报告、原 OFF exit/resources/pair_stopped 均保留。**

## 结论

**成对数据可采信，`pair_valid=true`；但不是三项验收。**

- 原 OFF `exit.ok=false` 仍是事实，未被改写；仅通过绑定原 exit/resource hash 的窄 `resource_revalidation` 接受。该 revalidation 不是通用 override。
- 两臂 source 首末完全一致：`1732437229.341162` / `1732437259.2746551`，`cloud_publish_count=1185/1185`，`map_processing_count=1781/1781`，ratio=1.0。
- 人物条件球域**不一致**：`person_uid31` 主支持 279→520（**+241**），`person_uid79` 264→213（**−51**），静态哨兵 38→37（**−1**）。不能据此称地图变好。
- D5 条件域主支持 1134→604（−530）只支持条件域内的执行作用，不是独立真值。
- 定位仍**未验证**；两臂相对轨迹 p50 0.0084 m / p95 0.0242 m / max 0.0662 m 只是工程描述，不是 ATE，也不是无定位伤害。
- 时间有单对数据：前端 all p50 2.2796→2.21569 ms（−2.80%）、p95 20.5472→20.3923 ms（−0.75%）、total 8219.45→8067.96 ms（−1.84%），ON 清理动作 p50 0.1935 ms。**不能称加速或统计非劣。**

## 1. 原生代码与验证器变更

`off/code_hashes.json` 与 `on/code_hashes.json` 的 17 项中只有两项不同：

| 文件 | OFF | ON |
| --- | --- | --- |
| `tm_fast_livo_cleanup_b1_run.py` | `be65fda0…` | `157be313…` |
| `tm_fast_livo_cleanup_b1_analyze.py` | `8ded2d56…` | `695d76cc…` |

其余 15 项（FAST-LIVO2 C++、D5、calib、core、roi、命令等）相同；`validator_fix_hashes.json` 明确记录 `native_fastlivo_d5_unchanged=true`、`only_validators_changed=true`。`validator_fix.patch` 只改 runner/analyzer，reverse-apply rc=0。没有 native 代码或清理/检测语义变化；没有 C++ 重建或 70 测试重跑，符合本轮“仅验证器”变更。

## 2. 原 OFF false 的保留与窄 revalidation

原记录：

| 文件 | sha256 | 状态 |
| --- | --- | --- |
| `off/exit.json` | `1c4a4d6408…` | `ok=false, reason=FAST-LIVO2 resource samples missing` |
| `off/resource_samples.jsonl` | `5d32bb1149…` | 67 行 |
| `pair_stopped.json` | `ab62cc90da…` | 保留原停止原因 |

`off/resource_revalidation.json` 绑定：

- `original_exit_sha256 = 1c4a4d6408…`
- `resource_samples_sha256 = 5d32bb1149…`
- `original_reason = FAST-LIVO2 resource samples missing`
- `resource_gate_pass=true`、`all_other_gates_pass=true`、`accepted_for_pair=true`
- 实际计数：FAST-LIVO2 pid/rss 66/66、CPU 65；D5 pid 67、rss 66、CPU 65。

`off_revalidation_ok()` 只在 `arm=off`、schema 匹配、reason 精确、原 exit hash 与当前文件一致、resource hash 与当前文件一致、布尔标志为 true、六项计数与当前样本一致时接受；ON 没有同路径例外。`validate_pair()` 的 census 新鲜度、精确三区域、D5 errors、runtime、source 水位、处理计数 ratio 等其它门仍然执行。

**负反例**：`checks_resource_revalidation.txt` 已覆盖 actual accept、错 exit hash、错 resource hash、空资源、错计数均拒绝。我另做只读内存检查，同样得到 `actual=True`、四类错误均为 `False`。这属于必要的窄反例，没有扩展为一般性加固。

## 3. 成对 source 与 D5 覆盖

两臂直接 census：

| 项 | OFF | ON |
| --- | ---: | ---: |
| `started_lidar_stamp` | 1732437229.341162 | 1732437229.341162 |
| `last_source_stamp` | 1732437259.2746551 | 1732437259.2746551 |
| `cloud_publish_count` | 1185 | 1185 |
| `map_processing_count` | 1781 | 1781 |
| D5 `cloud_messages` | 1185 | 1185 |
| D5 `processed` | 591 | 591 |
| D5 `core_errors` / `publish_errors` | 0 / 0 | 0 / 0 |
| `confirmed_nonempty` | 487 | 480 |
| `timely` | 589 | 589 |
| `session_switches` | 1 | 1 |

source 首末差 0 s、cloud/map ratio 均为 1.0；`analysis.json`/`paired_summary.json` `valid=true`，只有“off exit accepted via exact resource revalidation”警告。两臂不是同一 D5 检测输出：confirmed 487 vs 480，因此 D5 条件域的差异只能作条件域执行描述，不能作固定检测机制消融。

## 4. 地图 census 直接复算

直接从 `off/census.json`、`on/census.json` 读取，结果与 analysis 一致：

### 4.1 人物条件球域与静态哨兵

| 区域 | 指标 | OFF | ON | 差值 |
| --- | --- | ---: | ---: | ---: |
| `person_uid31` | 主支持 | 279 | 520 | **+241** |
| | 总支持 | 546 | 677 | +131 |
| | 祖先副本 | 267 | 157 | −110 |
| | 平面中心 / 节点相交 | 39 / 93 | 39 / 99 | 0 / +6 |
| | 不可得终端/其上平面 | 64 / 64 | 56 / 54 | −8 / −10 |
| `person_uid79` | 主支持 | 264 | 213 | **−51** |
| | 总支持 | 362 | 298 | −64 |
| | 祖先副本 | 98 | 85 | −13 |
| | 平面中心 / 节点相交 | 55 / 140 | 54 / 141 | −1 / +1 |
| | 不可得终端/其上平面 | 113 / 113 | 110 / 110 | −3 / −3 |
| `static_sentinel` | 主支持 | 38 | 37 | **−1** |
| | 总支持 | 56 | 55 | −1 |
| | 平面中心 / 节点相交 | 35 / 82 | 35 / 82 | 0 / 0 |

两人物域合计主支持 543→733（+190），总支持 908→975（+67）。**不是一致减少**；`uid31` 的主支持增加不能用清理后“人物污染减少”解释。静态哨兵仅 −1，接近噪声，不能作独立静态保护证明。平面中心仅 `uid79 −1`，节点相交 `uid31 +6`、`uid79 +1`，均为节点级敏感性，不是人物点数。

### 4.2 D5 条件域

`domain cells=2562` 固定；OFF→ON 主支持 1134→604（−530），总支持 1699→758，祖先 565→154，平面中心 193→172。该域是 OFF 臂 confirmed cleanup cells 的条件集合，**不是独立真值**；减少只支持 ON 在该条件域内执行了删点，不能称地图质量改善。

### 4.3 全局

nodes 6006→6034，main support 26749→26700（−49），ancestor 8635→8135（−500），planes 3892→3887（−5），VIO VisualPoint 4191→4133。全局变化同样不能单独作为质量结论。

## 5. 时间与资源

| 项 | OFF | ON | 变化 |
| --- | ---: | ---: | ---: |
| 前端 all p50 | 2.2796 ms | 2.21569 ms | −2.80% |
| 前端 all p95 | 20.5472 ms | 20.3923 ms | −0.75% |
| 前端 all max | 32.3853 ms | 31.4407 ms | −2.92% |
| 前端 total | 8219.45 ms | 8067.96 ms | −1.84% |
| LIO p50 / p95 | 2.517 / 23.549 ms | 2.460 / 23.969 ms | p50 −2.26%，p95 +1.78% |
| VIO p50 / p95 | 1.978 / 4.619 ms | 1.984 / 4.527 ms | p50 +0.28%，p95 −1.99% |
| post-decision action p50/p95/max | 0.00015/0.00027/0.00067 ms | 0.1935/0.4017/0.7723 ms | ON 清理成本 |
| cleanup total age p50/p95/max | 53.177/74.660/98.211 ms | 53.365/75.116/96.676 ms | 近似 |
| census map/total | 6.542/30.764 ms | 6.231/30.646 ms | 近似 |
| 处理事件 | 1781 | 1781 | 一致 |

资源：

| 进程 | 指标 | OFF | ON |
| --- | --- | ---: | ---: |
| FAST-LIVO2 | CPU p50/p95/max % | 127.86 / 143.87 / 159.83 | 129.85 / 145.84 / 161.83 |
| FAST-LIVO2 | RSS p50/p95/max KB | 192536 / 230492 / 230512 | 189100 / 235464 / 235484 |
| D5 | CPU p50/p95/max % | 69.92 / 85.90 / 99.89 | 66.92 / 85.40 / 95.89 |
| D5 | RSS p50/p95/max KB | 168308 / 169056 / 169120 | 168460 / 168836 / 168908 |

前端 p50 小幅下降不构成加速或统计非劣；LIO/VIO 的 p50/p95 方向不一致，ON 清理动作本身约 0.1935 ms，p95/max 与资源也要一起看。单对 30 s 只能作描述性证据。0.5 s 采样的 CPU/RSS p95 仅指示；CPU>100% 是多线程累计。

## 6. 定位

**未验证；未计算 ATE 或漂移。**

- VRPN 前 30 s 有 8,566 个有效位姿、frame=`world`、与源 header 同钟，但仍缺 UGV→IMU/LiDAR 刚体外参和可靠的 FAST-LIVO2 source-time 轨迹/对齐。
- 两臂轨迹相对差 p50 0.0084 m / p95 0.0242 m / max 0.0662 m，共同时间 0.311–29.934 s，有限行 1185/1185；这只是工程描述，不是 ATE，也不是“无定位伤害”。
- 终点差 0.00163 m、最大平移步长 0.04353/0.04404 m 同样不能作为非劣证据。

## 7. 三项结论与可采信性

| 项 | 结论 |
| --- | --- |
| ① 人物条件球域/静态哨兵 | **有数据，但不能称改善**：uid31 主支持 +241，uid79 −51，静态 −1；不是一致减少。D5 条件域 −530 只支持条件域执行作用，不是独立真值。 |
| ② 定位 | **未验证**：无 ATE/漂移；相对轨迹只是工程描述，不能称无伤害或非劣。 |
| ③ 时间/资源 | **有单对描述性数据**：前端 p50 −2.80%、p95 −0.75%、total −1.84%，ON 清理动作 p50 0.1935 ms；不能称加速或统计非劣，也不证明长期实时。 |

**结果可采信性：高（限描述性）。** 两臂 native 代码一致，只有 runner/analyzer 验证器变化；source 水位和 1185/1781 处理计数完全配对；原 OFF false 只经精确 hash 的 revalidation 接受；census/analysis 与原始产物一致；负反例覆盖错 exit/resource hash、空资源、错计数。`completed_pair_report` 在 03:46 的最新版本已补核对：主表、三项边界与原 analysis 一致，未发现相反结论。

**不可采信/不可声称：** 三项全验收、人物污染减少、全图质量改善、定位无伤害、统计非劣或长期实时。

## 8. 新问题/范围限制

- `person_uid31` 主支持增加与 `person_uid79` 减少方向相反；固定球域/共同终点不能保证单方向变化，原因未在本轮拆分。不能把 D5 条件域 −530 迁移成人物质量结论。
- D5 confirmed 487 vs 480、未收到 14 vs 9 只是描述；不写 queue drop，不据此称传输改善或执行收益。
- 静态哨兵 −1 接近噪声；不能作独立静态保护证明。
- 前端 p50 −2.80% 不等于加速；LIO p95 反而 +1.78%，VIO p50 +0.28%；单对无统计功效。
- `rois.json` 内部 `kind=person_independent` 仍是选择器字段；当前报告/analysis 已用 `conditional_human_label_sphere`，不得把内部字段当真实 3D 人物真值。
- `completed_pair_report` 的“第 3 项未触发 +5% 关注线”只能读作描述性提醒，不是非劣或验收；报告已另句声明单对不证明，保持该边界。
- B1-L 35 条缺失仍不扩展、不修队列；本 review 不重审。

## 9. 判定

**`pair_valid=true`，结果可采信为一次 30 s 描述性 OFF→ON 对照；不是三项验收。**

- 第 1 项不显示一致人物域收益，不能称地图变好；D5 条件域只支持条件执行作用。
- 第 2 项定位未验证，无 ATE/漂移，不能称无伤害。
- 第 3 项有单对计时/资源数据，但不支持加速或统计非劣。
- 原 OFF false 与首次失败报告保留；`resource_revalidation` 的窄接受有精确 hash 绑定和必要负反例；native FAST-LIVO2/D5 两臂一致，只有 runner/analyzer 验证器变化。

无新增运行阻断；只有上述结论范围和措辞限制。
