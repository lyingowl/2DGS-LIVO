# B2-R 同 30 s 重复 OFF/ON 与真实主支持几何（最终）

日期：2026-10-28。原始 `Dynamic01.bag` 前 30 s、1×；D5 两臂均开，仅切换 FAST-LIVO2 清理；OFF1/ON1/OFF2/ON2/OFF3/ON3 六次真实回放全部完成。未扩 175 s、未换 bag、未补跑、未改清理策略。

## 命令与输入

```bash
source /opt/ros/noetic/setup.bash
source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
python3 scripts/tm_b2_r30_run.py --duration 30 --exit-timeout 30
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_b2_r30_analyze.py
```

runner RC=0、六次均 `ok:true`（单次 wall 37.2–37.7 s），分析 RC=0。日志：`output/s6/tmr_preflight/b2_r30/runner_console.log`、`analysis_console.log`。**prefix：** OFF1/ON1/OFF3/ON3 为 `started_lidar_stamp=1732437229.341162`、1185 发布；OFF2/ON2 为 `…229.441298`（晚 0.100136 s）、1181 发布。六次 `last_source_stamp=1732437259.274655`。三对各自匹配，但严格同 prefix 的重复只有 pair1 和 pair3；pair2 不与另两对混为“三次完全同输入”。

## 方法

共同参考为 M3 的 B1 OFF `camera_init`；固定使用 M3 的 181 个共同空场格、327 个静态格/390 个背景端点，未按结果挑 ROI 或改阈值。每 run 只读终点 census 的真实 main 支持 XYZ；用首次真实删点前的同源 LIO 位姿估计 `camera_init` 间 SE(3)（姿态平均+平移平均，无尺度，不用人物/终图 ICP）。off1/off3 恒等；on1/on3 约 7e-5 m；off2/on2 约 2.2 cm / 0.44°，前删除段残差 p95 7.3 mm。位置-only Umeyama 在近直线短段有约 25° 绕行方向退化，不用于评分。

main 点转到共同 frame 后重新落 0.1 m 格；plane 用 M3 的 0.1 m 中心口径。静态主表只使用 `static_common_valid.json` 的共同 **312 端点**：以现有 plane normal+center 和包含端点的 node AABB 计算点到平面距离（不外推无限平面，不用 plane-centre NN 代替表面距离）；0.05/0.1/0.2 m 并列。390 总端点中其余 78 个不进入主质量比较；各 run 有 footprint 的 320/321 端点、缺 69/70 个，只留在 CSV 辅助。实际 main XYZ 还重投影到 5/6/13/4 s 见证深度：5×5 patch ≥23 有效点、`背景近端−点深度≥0.2 m` 才算点级空闲证据。几何导出在测量窗后执行，单列 `support_points_ms=83.6–87.2 ms`，不计入 frontend timing。

## 六次核心表

`main pts/cells` 为共同 181 格内真实主支持点数/占据格；`plane` 为 0.1 m 平面中心覆盖格；静态列为共同 312 端点的覆盖数（.05/.10/.20）及点到平面距离 median/p95；`front` 为 LIO 处理墙钟 p50/p95；`cleanup` 为动作 p50/p95。

| run | source s | cloud/map | main pts/cells | plane | static plane cov .05/.10/.20 | static med/p95 m | ATE RMSE m | front p50/p95 ms | cleanup p50/p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| OFF1 | 0.253–29.875 | 1185/1783 | 78 / 29 | 29 | 96/163/240 | 0.0951 / 0.4129 | 0.1481 | 2.278 / 21.172 | – |
| ON1 | 0.253–29.875 | 1185/1783 | 53 / 25 | 19 | 97/162/241 | 0.0957 / 0.4116 | 0.1474 | 2.267 / 20.048 | 0.197 / 0.442 |
| OFF2 | 0.353–29.875 | 1181/1775 | 119 / 40 | 30 | 95/164/241 | 0.0952 / 0.3970 | 0.1475 | 2.207 / 20.191 | – |
| ON2 | 0.353–29.875 | 1181/1775 | 33 / 16 | 12 | 94/164/240 | 0.0969 / 0.4003 | 0.1469 | 2.260 / 20.198 | 0.186 / 0.404 |
| OFF3 | 0.253–29.875 | 1185/1781 | 64 / 24 | 29 | 96/162/241 | 0.0957 / 0.4115 | 0.1491 | 2.284 / 20.523 | – |
| ON3 | 0.253–29.875 | 1185/1781 | 60 / 28 | 25 | 96/163/243 | 0.0951 / 0.4107 | 0.1471 | 2.257 / 19.988 | 0.188 / 0.407 |

## 结果

1. **空场主支持。** 三对 main 点均减少：78→53、119→33、64→60；plane-centre 覆盖 29→19、30→12、29→25；occupied 格 29→25、40→16、24→28，两降一升。降幅不稳定：pair2 main 少 86，已大于 OFF 的 run 间 range 55；pair1/3 的降幅落在或接近同配置波动，且严格同 prefix 只有这两对。pair3 点数少 4 但 occupied 格反增 4。因此不能据此认定空间残留稳定减少；支持点减少也不等于占据格被清空。ON 仍保留 16–28 个 ROI 占据格、33–60 个点级空闲证据主支持点；这些点均至少在 5/6/13/4 s 之一重投影到空场见证（最小 margin 2.19 m）。

2. **静态表面。** 共同 312 端点下，0.1 m plane 覆盖 162–164，median 0.095–0.097 m、p95 0.397–0.413 m；support 0.1 m 覆盖仅 16–20。两臂没有方向一致的差异，约 52% 的端点在 0.1 m 内找到受 footprint 约束的平面；其余 78/390 端点不在共同分母，单 run 69/70 个缺 footprint。故这是“未观察到静态损伤”，不是静态保留通过。

3. **定位与时延。** ATE 为 B2-L 同口径（源时间，50 ms 最近邻，NumPy SE(3) 无尺度）：OFF RMSE 0.1475–0.1491、ON 0.1469–0.1474；三对 ON 低 0.0006–0.0020 m，OFF/ON 同配置 range 分别 0.0016/0.0004 m，不作有效性或显著性结论。frontend p95 OFF 20.19–21.17、ON 19.99–20.20 ms；清理动作 p50 0.186–0.197、p95 0.404–0.442 ms。OFF1 ATE 0.1481 与已接受 B2-L 一致。

## 0–6 s 无人阶段的早期清理

`alignment.json` 的 `first_deletion_rel_s≈1.28–1.54` 是 **wall/playback 相对秒**：由 D5 `publish_unix`（或 cleanup 日志 `header_ts`）减 `run_window.bag_start_unix` 得到，不是 bag 源时间戳；bag 源时间约早 60.7 M s，1× 播放时两者对应。因此首次删点确实落在用户确认的 0–6 s 无人段。

| run | 0–6 s executed | executed cells | LIO 删除总数 | 其中 ancestor | 差=main | VIO 删除 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ON1 | 71 | 151 | 538 | 15 | 523 | 0 |
| ON2 | 70 | 128 | 467 | 16 | 451 | 2 |
| ON3 | 73 | 146 | 527 | 16 | 511 | 0 |

这些是聚合删除量，不是动态删除正确率。`lio_points_removed` 本身是 LIO 总数且包含 ancestor copy，但同一事件另有 `lio_ancestor_copy_points_removed`，可相减得到主支持删除的聚合值；现有日志仍不能给出逐点来源、被删点是否属于静态结构，或 D5 为何在该段确认。因此不把无人段删除总数当作动态命中，也不无依据地称其为静态主支持损伤；归因保持未知。

## 缺口与产物

缺口：静态 78/390 端点无共同 plane footprint、support 覆盖低；静态结论不完整；pair2 非严格同 prefix；off2/on2 有 2.2 cm/0.44° 初始化差；0–6 s 早期清理只能给聚合删除数，逐点归因未知。未为此新增回放或修改清理。

- 报告：本文件。
- 原始：`output/s6/tmr_preflight/b2_r30/{off1,on1,off2,on2,off3,on3}/`。
- 分析：`output/s6/tmr_preflight/b2_r30/analysis/`（`per_run.csv`、`summary.json`、`static_common_valid.json`、`sets.json`、`early_cleanup_0_6s.json`）；几何：`geometry/alignment.json`、`geometry/static_endpoints.csv`；命令/日志/退出状态：`commands.txt`、`runner_console.log`、`analysis_console.log`、`runs.json`、`prepare/checks_*`。
- 代码与增量：`scripts/tm_b2_r30_run.py`、`tm_b2_r30_check.py`、`tm_b2_r30_analyze.py`；native/报告/M3 文字增量在 `output/s6/tmr_preflight/b2_r30/task.patch`（未 stage）。
