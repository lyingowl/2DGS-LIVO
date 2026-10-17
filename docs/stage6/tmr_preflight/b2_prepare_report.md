# B2 离线准备报告：标注包与 VRPN/LIO 定位

日期：2026-10-26。本轮只读原始 `Dynamic01.bag` 和既有 B1 产物，未启动 ROS master、未 `rosbag play`、未回放、未新增实验、未改前端/清理/外参。人工标注由用户完成；本报告不宣称两个候选段已经满足“人物离开”条件。

## 交付路径

- 标注包：`output/s6/tmr_preflight/b2_prepare/annotation/`
- 定位离线：`output/s6/tmr_preflight/b2_prepare/localization/`
- 离线工具：`scripts/tm_b2_prepare.py`
- 机器自检：`output/s6/tmr_preflight/b2_prepare/b2_prepare_checks.json`
- 新增文件 patch：`output/s6/tmr_preflight/b2_prepare/task.patch`

## 1. 标注包

### 时间与分辨率

- 相对时间原点：**bag record 起点** `bag.get_start_time()` = `1732437229.399620`（不是 `/odom` 局部坐标，也不是 ROS wall time）。
- 图像：`/camera/color/image_raw/compressed`，原始 **640×480**，保存为无损 PNG，未缩放。
- `source_frames.csv` 逐帧给出：请求的源相对时间、`header.stamp` 相对值/绝对值、bag record 相对/绝对值、header−record 差、原始宽高、模板对应关系。
- 选帧规则：对每个请求时刻取 header stamp 最近的相机帧；首批 6 帧的实际 header 与请求值偏差为 −14.1～+10.7 ms，header 比 bag record 早 −77.6～−35.3 ms（相机 header 是采集时基，record 是写入时基）。这些差值均保留在 CSV 中。
- 每段 1 s 一帧：候选 A = 5–15 s，候选 B = 20–30 s。低帧率前后对照：A 的 0/2/4 s 与 16/18/20 s；B 的 before 为 15/17/19 s，after 延伸到 31/33/35/37/39/41 s，便于确认人物是否离开。

### 文件

- `annotation/images/`：35 张原分辨率 PNG（两段 1 s 扫描帧 + 前后对照）。
- `annotation/contact_sheets/candidate_A_05-15s_1fps.png`
- `annotation/contact_sheets/candidate_B_20-30s_1fps.png`
- `annotation/contact_sheets/candidate_A_context_before_after.png`
- `annotation/contact_sheets/candidate_B_context_before_after.png`
- `annotation/completed/`：回交人工 JSON 的目录（与空模板分开；已有文件保留）。
- `annotation/source_frames.csv`
- `annotation/label_schema.json`
- `annotation/README.md`

候选段是否存在“人物经过、随后离开”仍由用户看原图和前后对照确认；Coder 不判定，也不生成预测 mask。

### 首批 6 个空模板

| 段 | 请求源相对秒 | 实际 header 相对秒 | 模板（`annotation/templates/`） |
| --- | --- | --- | --- |
| A | 8 | 7.9859 | `frame_req08.00_src007.986.json` |
| A | 10 | 9.9878 | `frame_req10.00_src009.988.json` |
| A | 12 | 11.9916 | `frame_req12.00_src011.992.json` |
| B | 23 | 22.9965 | `frame_req23.00_src022.997.json` |
| B | 25 | 25.0107 | `frame_req25.00_src025.011.json` |
| B | 27 | 27.0098 | `frame_req27.00_src027.010.json` |

6 个 JSON 均为空 LabelMe polygon 模板：`shapes=[]`、`imageData=null`，`imagePath` 指向 `../images/` 对应原图。标签仅 `person` / `static` / `unknown`；未画区域一律按 `unknown` 处理。模板不是预测，未读取或复用任何旧 labels。

### 深度预览（可选材料）

- `annotation/depth_previews/` 有 6 帧 `compressedDepth` 彩色预览和有效域掩膜；`annotation/depth_stats.csv` 给出统计。
- 6 帧有效像素比例 91.0%–99.9%，raw 16-bit 值范围约 669–9675；数值范围与毫米/10 m 量级一致，但本包**未做单位标定**、未生成 3D 点云、未做反投影，也不把深度当人工标签。
- 缺 `camera_info`，因此本包不建立像素→3D 的正式坐标链。

## 2. 定位离线

### VRPN → TUM

直接从原 bag 读 `/vrpn_client_node/UGV/pose`（`geometry_msgs/PoseStamped`，`frame_id=world`），TUM 时间用消息 `header.stamp`，未做任何插值或平滑。

| 文件 | 条数 | 时长 | 严格递增 | 有限性 | 最大间隔 | >50 ms 间隔 | 1 s 桶覆盖 |
| --- | ---: | ---: | --- | --- | ---: | ---: | --- |
| `Dynamic01_vrpn_gt_full.tum` | 52134 | 175.150 s | 是 | 位置/四元数全有限 | 89.93 ms | 10 | 0 空桶；44–341 条/桶 |
| `Dynamic01_vrpn_gt_first30s.tum` | 8566 | 29.990 s | 是 | 位置/四元数全有限 | 69.94 ms | 1 | 0 空桶；255–323 条/桶 |

前 30 s 用 bag record 时间 `[start, start+30)` 选行；四元数模长最大偏差 1.4e-7。GT 自比较 APE RMSE = 0（仅作时间/格式自检，不作为精度结论）。桶定义为 `floor(header.stamp − bag起点)` 的 **1 s** 区间；此前“100 ms 桶”是列名写错，数值未变。

### source-time 与 LIO/VIO 行

- 恢复公式：`source_time = census.started_lidar_stamp + mat_out column 0`。
- 依据：OFF/ON 的 `census.started_lidar_stamp=1732437229.341162` 与最后源时间 `1732437259.274655` 能和 `mat_out` 最后相对时间 `29.9335` 对上；末端锚点误差 **6.91e-6 s**。恢复后的 LIO 源时间为 bag 起点后 **0.2528–29.8750 s**，严格递增。
- `fastlivo_mat_out.txt` 不是单一 LIO 行：它包含 1185 行，时间戳只有 593 个。按写入顺序，每个重复时间戳的**第一行是 LIO 最终状态，第二行是随后的 VIO update**；最后一个时间戳只有 LIO。
- 拆分结果：**593 行 LIO + 592 行 VIO update**。这与 runtime 的 1781 次 map-processing 调用（891 LIO + 890 VIO）一致：两类各有 298 次在无点早退时未写到 `mat_out`；`mat_pre` 也正好 1781 行。因此可以明确区分行类型，导出了两份轨迹：
  - `b1_off_lio_recovered_source.tum` / `b1_on_lio_recovered_source.tum`
  - `b1_off_vio_update_recovered_source.tum` / `b1_on_vio_update_recovered_source.tum`

### 官方协议式 SE(3) 对齐 APE

本机两套 Python 都没有 `evo`（`import evo` 失败），按任务要求未安装依赖；用 numpy 实现 evo `-a` 的 Umeyama SE(3)（旋转+平移，无尺度）等价计算。时间配对为最近邻，初始容差 50 ms，并给 20 ms 敏感性。

| 臂 | 行类型 | 匹配/覆盖（50 ms） | RMSE | 中位数 | p95 | 最大 | 匹配/覆盖（20 ms） |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| OFF | LIO | 593/593，100% | **0.1481 m** | 0.1358 m | 0.2372 m | 0.2549 m | 592/593，99.83% |
| ON | LIO | 593/593，100% | **0.1471 m** | 0.1354 m | 0.2362 m | 0.2524 m | 592/593，99.83% |
| OFF | VIO update | 592/592，100% | 0.1529 m | 0.1421 m | 0.2415 m | 0.2516 m | 591/592，99.83% |
| ON | VIO update | 592/592，100% | 0.1515 m | 0.1423 m | 0.2377 m | 0.2485 m | 591/592，99.83% |

50 ms 下时间差 p50≈3.10 ms、p95≈4.82 ms、max≈32.84 ms；20 ms 下仅丢掉 1 个 LIO 匹配，RMSE 基本不变（OFF 0.1482 m / ON 0.1472 m）。逐点匹配和误差在 `b1_*_ape_matches_50ms.csv`，完整摘要含对齐旋转/平移在 `ape_summary.json`。

**口径与限制：**

- 这是官方协议式 SE(3) 对齐后的 APE，**不是严格同一测量点的 ATE**。VRPN 是 UGV 刚体真值；UGV→IMU/LiDAR 安装外参在 bag/config/本地文档中不存在，未用假设补齐，标为“需要调研”。
- 30 s 轨迹近平面，SE(3) 对齐在部分方向约束不充分。
- OFF/ON LIO RMSE 仅差约 1 mm，不能据此判断清理收益；本批不做收益结论。
- 若后续环境有 evo，可用 `evo_ape tum Dynamic01_vrpn_gt_first30s.tum b1_off_lio_recovered_source.tum -a --t_max_diff 0.05` 复核（本批未运行）。

## 3. 检查与命令

实际命令：

```bash
/usr/bin/python3 scripts/tm_b2_prepare.py
```

检查结果（`b2_prepare_checks.json`）：

- 35 张 PNG 可读；6 个模板全部 `shapes=[]`、`imageData=null`。
- GT 全量/前 30 s 严格递增；LIO/VIO 恢复时间严格递增。
- TUM 行数：GT 52134/8566；LIO 593/593；VIO update 592/592。

本任务只新增：

- `scripts/tm_b2_prepare.py`（离线提取/转换/对齐小工具）
- `docs/stage6/tmr_preflight/b2_prepare_report.md`（本文件）
- `output/s6/tmr_preflight/b2_prepare/`（输出包，`output/` 已被 `.gitignore` 忽略）

未修改安装外参、成熟节点、清理策略、D1–D4/GS/尺度；未写 plan/review/旧报告；未创建预注册、冻结 hash、validator、withdrawal 或新审查流程；未安装依赖。

## 4. 待用户完成

1. `annotation/templates/` 保留为 **6 个空模板，不要覆盖**；标注结果另存到已创建的 `annotation/completed/`，文件名保持不变。
2. 只标 8/10/12 s 与 23/25/27 s，用 LabelMe 多边形标注 `person` / `static` / `unknown`；未标区域保持 `unknown`，不要用任何预测 mask 代填。
3. 若 LabelMe 只能原地保存，先把模板复制为 `completed/` 同名文件再标注；若已误存到 `templates/`，把人工 JSON 复制到 `completed/` 并说明，本轮不自动覆盖。不要删除/覆盖原图、空模板或任何人工 JSON。
4. 看 `contact_sheets/` 的前后对照，确认两个候选段是否真的出现“人物经过、随后离开”；若某段不满足，直接说明，不强行保留。
5. 回交整个 `annotation/completed/`（或其中 6 个 JSON）并附一句每段经过/离开时刻与保留建议。

回交后下一步才是把人工标签关联到有效深度/点云并做独立地图评分；本批不提前生成地图结论。
