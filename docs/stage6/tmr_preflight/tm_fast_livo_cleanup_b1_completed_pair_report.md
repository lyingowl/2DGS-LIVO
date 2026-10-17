# SVC-B1-R 完成报告：OFF + ON 一对（原 OFF false 保留，窄 revalidation）

**日期：2026-10-26。角色：opencode Coder。**
**状态：一对 OFF→ON 已具备可分析数据；OFF 原 `exit.ok=false` 保持不变，经独立复核的窄 `resource_revalidation` 接受；ON 为原定补做一次且成功。未重跑 OFF、未跑 `--arm both`、未补第二对、未换段/延长、未改队列/检测/清理/ROI。**
**本报告为新增，不覆盖首次 `tm_fast_livo_cleanup_b1_run_report.md`。**

> **最新勘误（2026-10-26，覆盖本报告原轨迹差值表述）：** `trajectory_engineering(off,off)` 同臂自比较非 0（max 0.0399855 m），证明真实 OFF/ON 的 `position_difference_m` 块不满足自一致性。依据 `tm_fast_livo_cleanup_b1_trajectory_metric_note.md`（sha256 `35bd5d555ffe658307cfc42f6f4e8bb657c8af368e80fab9353b24fc558657a4`），本报告撤回 `position_difference_m` 的 p50/p95/max/mean 与 endpoint 相对差异值，**不以任何去重值替换**。定位仍为未验证；地图 census、耗时、pair source 水位与 OFF revalidation 结论不变。更早 `completed_pair_review` 中把该块当工程描述的措辞由该 note 覆盖；本报告不改 review。证据见 `output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/trajectory_metric_withdrawal.json`。

## 1. 结论

- **成对有效性：通过。** analyzer `valid=true`；两臂 source 水位完全相同（起点/末点差 0 s，cloud 1185/1185，map processing 1781/1781，ratio 1.0）；ROI 对齐 p95 0.0986 m ≤0.2 m。
- **第 1 项：人物条件球域不是一致减少。** `person_uid31` 主支持 279→520（+241），`person_uid79` 主支持 264→213（−51）；两人物域合计主支持 543→733（+190）。静态哨兵主支持 38→37（−1）。因此不能用人物球域宣称“清理后人物污染减少”；D5 条件域主支持 1134→604（−530，−46.7%），只支持检测器条件域内的执行作用，不是独立质量真值。
- **第 2 项：定位仍未验证。** 未计算 ATE/漂移；VRPN 流有效且同源时基，但缺 UGV→IMU/LiDAR 外参与可靠前端 source-time 轨迹。原两臂 `position_difference_m`（p50/p95/max/mean）及 endpoint 相对差异因同臂自比较非 0（max 0.0399855 m）已撤回，不引用、不替换；定位保留“未验证”，不是无伤害结论。
- **第 3 项：本次一对未触发 +5% 关注线。** 前端处理 p50 2.2796→2.21569 ms（−2.80%），p95 20.5472→20.3923 ms（−0.75%），total 8219.45→8067.96 ms（−1.84%）；ON 清理动作 p50 0.1935 ms。单对运行不构成统计非劣或长期实时结论。
- **原 OFF false 的证据边界：** 原 `off/exit.json` 仍为 `ok=false, reason=FAST-LIVO2 resource samples missing`；独立复核确认是 runner 写-读顺序假阴性，67 行资源真实存在且其它冻结门通过。`off/resource_revalidation.json` 只绑定原 exit hash `1c4a4d64…` 与资源 hash `5d32bb11…`，其它门不豁免。

## 2. 实际命令与退出

OFF（首次，原样保留，未重跑）：

```bash
source /opt/ros/noetic/setup.bash
cd /home/zcyf/Project/2d-gaussian-splatting
python3 scripts/tm_fast_livo_cleanup_b1_run.py --arm both --duration 30.0 --exit-timeout 30.0
```

ON（本次补做，仅 ON）：

```bash
source /opt/ros/noetic/setup.bash
cd /home/zcyf/Project/2d-gaussian-splatting
python3 scripts/tm_fast_livo_cleanup_b1_run.py --arm on --duration 30.0 --exit-timeout 30.0
```

| 臂 | bag | D5 | FAST-LIVO2 | census | 成功门 | wall |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| OFF | 0 | 0 | 0 | 存在 | 原 `ok=false`（resource 假阴性） | 37.33 s |
| ON | 0 | 0 | 0 | 存在 | `ok=true` | 37.84 s |

OFF 原失败记录：`off/exit.json`、`off/resource_samples.jsonl`、`pair_stopped.json` 均未回写。

## 3. 冻结与窄勘误 hash

| 项 | 值 |
| --- | --- |
| bag | `a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0` |
| D5 core | `62a07b18b84a9181ea3892fcac01c809719fcb26ffc999231e72cc677b430817` |
| D5 calib | `8c8cfa871ce461778e0aa6a2745b5621186b68835973472731b21ab87126c87f` |
| ROI | `996161381c801d7281892df901594d0ed0a0038576807fe126d6427eab5a0c86` |
| 原预注册 | `33d2ed3ad5041368782ee2b4734e9f70bad49716e5a12a4e13f0e2dac5064e63` |
| 原 addendum | `2275c9974c9196c759226fb311081b2f30cb8edfed2e2c85eab6c81ab229e378` |
| validator errata | `f8fc32fe0b27eaf78a5773623d7a3591e2ea9007ccf0075f3fbf3bad409cc14f` |
| 原 OFF exit | `1c4a4d6408ea42123e7c20eb414d5db21938f314960b9ca0340b08f5b3f5e156` |
| 原 OFF resource | `5d32bb1149af9c7ff387402311de5e4ea9bf8c24b8bc008b4bfe66cd72d97d11` |
| runner before→after | `be65fda0…` → `157be313…` |
| analyzer before→after | `8ded2d56…` → `695d76cc…` |

17 项运行代码中 15 项完全不变；只有 runner/analyzer 两个 validator 变化，native FAST-LIVO2/D5、bag、calib、core、命令、清理/检测语义与 ROI 不变（`prepare/validator_fix_hashes.json`）。未重建 C++、未重跑 70 测试。

## 4. 第 1 项：地图 census（OFF → ON）

### 4.1 全局

| 项 | OFF | ON | 差值 | 相对 |
| --- | ---: | ---: | ---: | ---: |
| nodes | 6,006 | 6,034 | +28 | +0.47% |
| support entries（总） | 35,384 | 34,835 | −549 | −1.55% |
| main support（主指标） | 26,749 | 26,700 | −49 | −0.18% |
| ancestor copy | 8,635 | 8,135 | −500 | −5.79% |
| incomplete support | 0 | 0 | 0 | — |
| planes | 3,892 | 3,887 | −5 | −0.13% |
| VIO VisualPoint | 4,191 | 4,133 | −58 | −1.38% |

### 4.2 人物条件球域与静态哨兵

| 区域 | 指标 | OFF | ON | 差值 | 相对 |
| --- | --- | ---: | ---: | ---: | ---: |
| `person_uid31` | 主支持 | 279 | 520 | **+241** | +86.4% |
| | 总支持 | 546 | 677 | +131 | +24.0% |
| | 祖先副本 | 267 | 157 | −110 | −41.2% |
| | 平面中心 / 节点相交 | 39 / 93 | 39 / 99 | 0 / +6 | 0 / +6.5% |
| | 不可得终端节点/其上平面 | 64 / 64 | 56 / 54 | −8 / −10 | — |
| | VIO 点 | 133 | 106 | −27 | −20.3% |
| `person_uid79` | 主支持 | 264 | 213 | **−51** | −19.3% |
| | 总支持 | 362 | 298 | −64 | −17.7% |
| | 祖先副本 | 98 | 85 | −13 | −13.3% |
| | 平面中心 / 节点相交 | 55 / 140 | 54 / 141 | −1 / +1 | −1.8% / +0.7% |
| | 不可得终端节点/其上平面 | 113 / 113 | 110 / 110 | −3 / −3 | — |
| | VIO 点 | 53 | 46 | −7 | −13.2% |
| `static_sentinel` | 主支持 | 38 | 37 | −1 | −2.6% |
| | 总支持 | 56 | 55 | −1 | −1.8% |
| | 祖先副本 | 18 | 18 | 0 | 0 |
| | 平面中心 / 节点相交 | 35 / 82 | 35 / 82 | 0 / 0 | 0 / 0 |
| | 不可得终端节点/其上平面 | 69 / 69 | 69 / 69 | 0 / 0 | — |
| | VIO 点 | 0 | 0 | 0 | — |

两人物域合计主支持：543→733（+190，+35.0%）；合计总支持：908→975（+67，+7.4%）。**不是一致减少**。

### 4.3 D5 条件域（检测器条件，不是独立真值）

| 项 | OFF | ON | 差值 | 相对 |
| --- | ---: | ---: | ---: | ---: |
| domain cells | 2,562 | 2,562 | 0 | 0 |
| cells with support | 360 | 169 | −191 | −53.1% |
| main entries | 1,134 | 604 | −530 | −46.7% |
| ancestor entries | 565 | 154 | −411 | −72.7% |
| support entries | 1,699 | 758 | −941 | −55.4% |
| plane centers in domain | 193 | 172 | −21 | −10.9% |

该域减少只支持“ON 在 D5 confirmed 条件域内执行了删点”；不能当作独立人物精度或全图质量改善。`person_uid31` 终点净值增加说明固定球域/共同终点不能保证单方向减少；原因未在本轮拆分。

### 4.4 ROI 有效性

B1 OFF 对 r3q0 对齐：n=94，p50 0.0699 m、p95 0.0986 m、max 0.1196 m，p95 ≤0.2 m，**pass**。人物域仍为 `conditional_human_label_sphere`，不是真实 3D 人物真值，只覆盖 uid31/uid79 两个参考时刻。

## 5. 第 2 项：定位

**未验证；未计算 ATE/漂移。**

| 工程指标 | 值 |
| --- | ---: |
| 两臂有限轨迹行 | 1,185 / 1,185 |
| 非有限行 | 0 / 0 |
| 共同相对时间 | 0.311–29.934 s |
| 最大平移步长 OFF / ON（单臂原始步长，不用于定位精度） | 0.04353 / 0.04404 m |

**已撤回：** 原 `position_difference_m` 的 p50/p95/max/mean 与 endpoint 相对差异不再作为有效工程描述。依据 `tm_fast_livo_cleanup_b1_trajectory_metric_note.md`（sha256 `35bd5d555ffe658307cfc42f6f4e8bb657c8af368e80fab9353b24fc558657a4`）：同臂 `trajectory_engineering(off,off)` 复现 max 0.0399855 m、p95 0.0217830 m，根因是轨迹日志重复时间戳与 `np.interp` 重复点取后一行；OFF/ON 原 p50/p95/max/mean 与 endpoint 数值不唯一，已撤回且不用去重值替换，本报告不再复写这些数值。保留的有限行数、非有限行数、共同时间与单臂步长仅是原始计数/单臂指示，不是两臂差异或精度结论。撤回记录见 `analysis/trajectory_metric_withdrawal.json`。

引用 `prepare/localization_metadata_review.json` 与 `tm_fast_livo_cleanup_b1_localization_metadata_note.md`：VRPN 前 30 s 有 8,566 个有效位姿、frame=`world`、与传感器源 header 同钟；真正缺 **UGV→IMU/LiDAR 刚体外参本地未查到** 与 **可靠 FAST-LIVO2 source-time 轨迹/对齐**。因此不能说真值流不可用，也不能伪造 ATE 或“无定位伤害”。任何轨迹接近都不构成非劣证据。

## 6. 第 3 项：耗时与资源

### 6.1 处理时间

| 口径 | OFF | ON | 变化 |
| --- | ---: | ---: | ---: |
| 前端 all p50 | 2.2796 ms | 2.21569 ms | −2.80% |
| 前端 all p95 | 20.5472 ms | 20.3923 ms | −0.75% |
| 前端 all max | 32.3853 ms | 31.4407 ms | −2.92% |
| 前端 total | 8,219.45 ms | 8,067.96 ms | −1.84% |
| LIO p50 / p95 | 2.517 / 23.549 ms | 2.460 / 23.969 ms | — |
| VIO p50 / p95 | 1.978 / 4.619 ms | 1.984 / 4.527 ms | — |
| ON 清理动作 p50/p95/max | — | 0.1935 / 0.4017 / 0.7723 ms | — |
| OFF 分支动作 p50/p95/max | 0.00015 / 0.00027 / 0.00067 ms | — | — |
| cleanup total age p50/p95/max | 53.177 / 74.660 / 98.211 ms | 53.365 / 75.116 / 96.676 ms | — |
| publish→action p50/p95 | 1.300 / 3.021 ms | 1.524 / 3.162 ms | — |
| census map / total | 6.542 / 30.764 ms | 6.231 / 30.646 ms | — |

前端 p50 未触发 +5% 关注线；这是单对描述性结果，不证明统计非劣或长期实时。p95/max 与处理覆盖均报告；两臂 `map_processing_count=1781`。

### 6.2 CPU/RSS

| 进程 | 指标 | OFF | ON |
| --- | --- | ---: | ---: |
| FAST-LIVO2 | CPU p50/p95/max % | 127.86 / 143.87 / 159.83 | 129.85 / 145.84 / 161.83 |
| FAST-LIVO2 | RSS p50/p95/max KB | 192,536 / 230,492 / 230,512 | 189,100 / 235,464 / 235,484 |
| D5 | CPU p50/p95/max % | 69.92 / 85.90 / 99.89 | 66.92 / 85.40 / 95.89 |
| D5 | RSS p50/p95/max KB | 168,308 / 169,056 / 169,120 | 168,460 / 168,836 / 168,908 |

CPU>100% 为多线程累计；0.5 s 采样，p95/max 仅指示。

## 7. D5 与账本

| 项 | OFF | ON |
| --- | ---: | ---: |
| cloud messages | 1,185 | 1,185 |
| LIO accepted / VIO rejected | 593 / 592 | 593 / 592 |
| processed / core errors | 591 / 0 | 591 / 0 |
| confirmed nonempty / timely | 487 / 487 | 480 / 480 |
| publish errors | 0 | 0 |
| session messages / switches | 34 / 1 | 34 / 1 |
| stale clears / late / pending replaced | 271 / 2 / 2 | 269 / 2 / 2 |
| status 发布 confirmed | 487 | 480 |
| 收到 confirmed events | 473 | 471 |
| executed / would-execute | 0 / 472 | 470 / 470 |
| skipped | 376（375 not_confirmed + 1 stale） | 381（380 not_confirmed + 1 stale） |
| unconsumed | 0 | 0 |
| 未收到 confirmed | 14 | 9 |

未收到数只作描述；原因未证实，不写 queue drop。ON 实际执行 470 次，OFF 未执行地图修改（`off_skipped=472`）。

## 8. source 配对

| 项 | OFF | ON | 差 |
| --- | --- | --- | ---: |
| `started_lidar_stamp` | 1732437229.341162 | 1732437229.341162 | 0 s |
| `last_source_stamp` | 1732437259.2746551 | 1732437259.2746551 | 0 s |
| `cloud_publish_count` | 1,185 | 1,185 | ratio 1.0 |
| `map_processing_count` | 1,781 | 1,781 | ratio 1.0 |
| census session | `fastlivo-18e20d7119a13b4b-57d36` | `fastlivo-18e20e205e02b689-5923b` | 各自与 D5 active 一致 |

## 9. 原 OFF false 与 revalidation

- 原 `off/exit.json` 仍为 `ok=false`、`reason=FAST-LIVO2 resource samples missing`；未改回 true。
- `off/resource_samples.jsonl` 67 行：FAST-LIVO2 pid/rss 66/66、有限 CPU 65；D5 pid 67、rss 66、有限 CPU 65。
- `off/resource_revalidation.json` 绑定原 exit hash `1c4a4d64…`、资源 hash `5d32bb11…`，`resource_gate_pass=true`、`all_other_gates_pass=true`、`accepted_for_pair=true`。
- CPU 负反例：错 exit hash、错 resource hash、空资源、错计数均拒绝（`prepare/checks_resource_revalidation.txt`）。
- analyzer 只对本次 OFF 的这两个 hash 做窄接受；其它门（census 新鲜度、精确三区域、D5 errors、runtime、source 水位、处理计数 ratio、ON 正常 exit）全部保持。

## 10. B1-L

B1-L 已由独立诊断收口，本报告不再诊断、不修队列、不新增回放。引用：

- `docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_missing_feedback_independent_note.md`
- `docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_localization_metadata_note.md` 的时间原点勘误

## 11. 三项结论边界

| 项 | 本次状态 |
| --- | --- |
| ① 人物 LIO 支持/平面 | 有一对数据；人物条件球域 **不一致**（uid31 主支持增加、uid79 减少），D5 条件域明显减少；不能宣称人物域/全图质量改善 |
| ② 合格 ATE/漂移 | **未验证**；VRPN 流有效且同源时基，缺 UGV→IMU 外参与可靠前端 source-time 轨迹；原 `position_difference_m` 块已因自一致性反例撤回，不伪造 ATE/无伤害 |
| ③ 运行时间 | 有一对数据；前端 p50 −2.80%、p95 −0.75%，未触发 +5% 关注线；单对不证明统计非劣或长期实时 |

不能声称三项均验收；一次 30 s 对运行只支持该片段的描述性工程证据。

## 12. 产物

- 本报告：`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_completed_pair_report.md`
- 首次失败报告（保留）：`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_run_report.md`
- 验证器勘误：`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_validator_errata.md`
- 成对分析（历史自动结果保留原样）：`output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/analysis.json`、`summary.md`、`paired_summary.json`
- 轨迹指标撤回记录：`output/s6/tmr_preflight/fast_livo_cleanup_b1/analysis/trajectory_metric_withdrawal.json`
- 自一致性反例 note：`docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_trajectory_metric_note.md`
- OFF 原目录：`output/s6/tmr_preflight/fast_livo_cleanup_b1/off/`（原 exit/resource/pair_stopped 保留）
- OFF revalidation：`output/s6/tmr_preflight/fast_livo_cleanup_b1/off/resource_revalidation.json`
- ON 目录：`output/s6/tmr_preflight/fast_livo_cleanup_b1/on/`（exit ok=true，资源 68 行）
- ON console：`output/s6/tmr_preflight/fast_livo_cleanup_b1/on_console.log`
- 验证器 before/after：`output/s6/tmr_preflight/fast_livo_cleanup_b1/prepare/validator_fix_hashes.json`
- 验证器 diff：`output/s6/tmr_preflight/fast_livo_cleanup_b1/diffs/validator_fix.patch`
- 本次运行资产清单：`output/s6/tmr_preflight/fast_livo_cleanup_b1/diffs/run_assets_manifest.json`
- 本报告任务 diff：`output/s6/tmr_preflight/fast_livo_cleanup_b1/diffs/completed_pair_2dgs.patch`
- 生产源码 diff：仅 runner/analyzer 两个 validator；native FAST-LIVO2/D5 无 diff。`plan.md` 由 Planner 正常更新，不属于 Coder 修改；`review.md` 未改；Coder 未 commit/push。

## 13. 交独立 Reviewer

请重点核对：

1. 原 OFF false 与 revalidation 是否只绑定本次 exit/resource hash；
2. 两臂 source 水位与 ROI 对齐是否满足原冻结门；
3. 人物球域不一致、D5 条件域减少、静态哨兵近零变化是否被如实表述；
4. 定位未验证、未伪造 ATE/无伤害；原 `position_difference_m` 块是否已按 note 撤回且未被去重值替换；
5. 只改两个 validator、native 15/15 不变、未重跑 OFF/未补第二对；历史 `analysis.json`/`summary.md`/`paired_summary.json` 是否保持原样。
