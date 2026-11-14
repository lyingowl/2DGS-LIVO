# B2-M 小区域独立地图评分样例（最终）

日期：2026-10-27。离线只读原始 `Dynamic01.bag`、6 帧人工 JSON、既有 B1 census 和缓存；未 ROS/GPU 回放、未装依赖、未启动 B2-R。人工标注与 B1 原始数据未改。

## 实际命令

```bash
source /opt/ros/noetic/setup.bash
/usr/bin/python3 scripts/tm_b2_map_pilot.py --extract-labeled-depth

/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_b2_map_pilot.py --no-extract
```

最终 run6 退出码 0，约 34.4 s。`gs_env` 仅复用已有 `scipy cKDTree`；无 scipy 时脚本保留精确 BLAS 回退。

## 坐标链

```text
p_cam = Rcl @ (R_wi^T @ (p_world - p_wi) - extrinsic_T) + Pcl
p_world = p_wi + R_wi @ (Rcl^T @ (p_cam - Pcl) + extrinsic_T)
```

| 项 | 值/依据 |
| --- | --- |
| 内参 fx/fy/cx/cy | 607.7977 / 607.8353 / 328.7977 / 245.5332；`config/pinhole_m3dgr.yaml` |
| `T_lidar_camera` Rcl/Pcl | `config/pinhole_m3dgr.yaml`；与 `FAST-LIVO2/config/m3dgr_mid360.yaml` 一致 |
| `extrinsic_T`（LiDAR→IMU） | `[-0.011,-0.02329,0.04412]`，`extrinsic_R=I`；`m3dgr_mid360.yaml` |
| 图像时间 | header + 0.1 s；`m3dgr_mid360.yaml`，`LIVMapper.cpp:913` |
| 位姿 | B1 LIO 最终状态 TUM；`b2_prepare/localization/b1_{off,on}_lio_recovered_source.tum` |
| 地图快照 | bag 起点后 29.875 s（LIO 起点后 29.9335 s）；`census.json`、`fastlivo_mat_out.txt` |
| 深度单位 | 16-bit raw × 0.001 m；按 `compressedDepth` 编码与量级采用 |

深度尺度 0.0005/0.002 是假物理单位反例，不作为合法敏感性。地图为 `camera_init` 下 0.1 m 聚合 cell 计数 + plane centres，**不含支持点 XYZ**，候选不是逐点 ghost 真值。

## 共同有效域

- person 用 8/10/12/25 s，static 用 23/25/27 s，背景用 14/16/18/20/22/24 s；27 s 静止人体未标 person，不当 ghost。
- 5 cm 去重参考：person 1,388、static 41,130、background 35,327。
- static+background 的 0.1 m 唯一格 20,584，其中 20,132 在 B1 地图 bbox 内（97.8%）。
- 地图→参考先限制在 bbox；可见性门控为“投影到参考图、该像素深度有效、且与地图点深度差 ≤0.5 m”。该门控只筛可见地图点，不是配准精度证明。

## 0.1 m 结果

| 指标 | OFF | ON |
| --- | ---: | ---: |
| 人物候选 cell 残差/命中 | **46 / 93** | **44 / 80** |
| 人物候选 plane 残差/命中 | **9 / 26** | **6 / 25** |
| 静态 cell 覆盖 | **1,744 / 20,132** | **1,630 / 20,132** |
| 可见地图→参考 cell 中位/p95 | **6.85 / 25.9 cm** | **6.76 / 26.2 cm** |
| 可见地图→参考 plane 中位/p95 | 5.41 / 19.7 cm | 5.45 / 19.9 cm |

cell 中位/p95 精确值：OFF `0.0685070 / 0.2589677 m`；ON `0.0676056 / 0.2615178 m`。该 5–7 cm 只描述通过 0.5 m 门控后保留的可见点，不能单独证明整体无粗配准失败。

OFF/ON 差异很小：cell 残差少 2、gross 少 13；plane 残差少 3、gross 少 1；静态 cell 覆盖 ON 反而低 114 格。**不能声称清理收益。**

## 容差变化

| tau (m) | 候选 cell OFF/ON | 候选 plane OFF/ON |
| ---: | ---: | ---: |
| 0.05 | 23 / 20 | 4 / 4 |
| 0.10 | 46 / 44 | 9 / 6 |
| 0.20 | 49 / 48 | 4 / 4 |

run6 没有排序反转；只是差异随容差缩小或平手。没有一致地图收益，不能把单容差差异当结论。

## 可视核对与限制

- 10 s 人物经过区的 OFF/ON 叠图、map-only 叠图见 `overlays/`；地图点与人物/背景同链投影，未见整体偏移。
- 14/16/18 s 无人背景看不到画面内候选；20/22/24 s 仅 1/2/2 个可见候选，落在墙面/三脚架附近，数量少且部分贴静态边缘。
- 背景帧与 7–12 s 人物原位置共视不足，无法用少数投影区分人物残留与静态/稀疏地图点；候选**不是已经确认的 ghost**。
- 静态覆盖在 0.1 m 仅 8% 左右，0.2 m 才约 25%；不同视角帧覆盖 3.4–17.5%。主要限制是导出粒度、支持点稀疏和共视/遮挡，不是可调 tau。

## 下一步（仅建议，未执行）

先离线从用户确认无人的 0–6 s、13–24 s 中寻找覆盖 7–12 s 人物原位置的空场观测；按像素射线、有效深度和遮挡划出共同可评区域，区域外 unknown；静止人体仍在场的位置保留 unknown。先检查现有 0.1 m 占据格样例能否解释，再决定是否确实需要逐点导出或新增运行。

## 产物

`output/s6/tmr_preflight/b2_map_pilot/`：`summary.json`、`scores.json`、`tables/`、`refs/`、`overlays/`、`logs/run6.log`、`task.patch`。
