# PAIR-LIVE-2 参考相机包独立 Review

日期：2026-10-22  
范围：只读 CPU 复核 `reference_r1` 实际采集、原 bag、`bag_index`、frozen/split/calib 与 `reference_package`；未启动 ROS/回放/GPU/训练，未改源码、plan、旧报告或旧数据，未复审 PAIR-LIVE 核心与 RUN-END。  
机器结果：`output/s6/tmr_preflight/pair_live_prepare/reference_r1/review/reference_review_verification.json`（复跑脚本同目录 `verify_reference.py`）。包未被改动。

## 裁定

| 项 | 裁定 |
|---|---|
| `reference_package_pass` | **true**（仅指 40/40 实际 ATS 配对参考包及哈希/CPU 复算） |
| `reference_contract_complete` | **true**（实际 40/40 来源与资产合同已闭环） |
| `geometry_truth_unknown` | **true**（不声称位姿真值或物理对齐） |
| Provider 接纳 | **false**：0/2789，全部 `rejected/stale`，原样保留 |
| 训练接纳 / 实时 / 质量 | **未通过/未评估**，不能由本包推导 |
| 接回 KF-E 准备 | **允许**；主位姿=本次真实参考 run 实际选中的固定相机；不声称每臂运行时选同一 odom，也不是位姿真值 |
| 正式 GPU 放行 | **未授予**；另需 AUX/terminal/完整命令审查 |

旧 38/40 阻断的实质是“无法确定实际选择”，不是要求独立几何真值。4131/8228 的实际选择已可追溯，该缺实际来源的依据已由本次合同补齐；不能把“bag 内仍有另一条合法 odom、且该选择不是几何真值”重新作为旧 38/40 主资产阻断。

## 独立核对（全部通过）

- 固定 40：40/40 唯一 pair；每帧恰好一条选中 pair；RGB/odom `source_candidate` 唯一；runtime object 存在；`runtime_odom_conflict=false`；全部 `split=test`；missing=0。
- 图像：40/40 从原 bag 重解 RGB，`image_md5` 与 frozen/pair/index 一致；PNG 逐像素一致；`.bgr8` 与 bag payload 逐字节一致；payload MD5/SHA256 全对；`sha256sum -c` 通过。
- 位姿/内参：从原 bag odom + `T_lidar_camera` 独立重算 `w2c`，与 pair/package 最大差 <1e-9；`R/T`（生产 Camera 约定 `R=w2c[:3,:3].T`、`T=w2c[:3,3]`）与缩放内参（640×480→320×240，sx=sy=0.5）一致；40/40 SE(3) 有效。
- 水位：固定 40 的 RGB/odom 最大 header 均为 `1732437367880181729`；全 2789 pair 的 RGB 最大为 `1732437369661658242`（= `capture_meta` 诊断值）。包使用的是固定 40 值，不是全 pair 水位。
- 原 bag 索引：bag 共 11718 条（cloud 5859、odom 2930、rgb 2929）；index 的 5859 条 rgb/odom 已逐条回读原 bag 匹配。`record_index` 是全 topic 全局序号，不是过滤后的 topic 序号（首帧 RGB：global 3 / topic-local 0；40/40 均不相等）。
- 包 hash：manifest `da954a…`、npz `049246…`、verification `7eeb7e…`、bundle `f42ae8…`、sha256sums `ef98aa…` 与报告一致；bundle aggregate `22c0b394…` 重算通过；84 个文件。
- patch 隔离：`task_export.patch` 仅新增 `scripts/tm_pair_live_reference_export.py`（单 hunk 1001 行），patch 可逐字重建当前脚本，未触及其他文件。
- 终态：`bag.return_code=0`；shutdown 四项全 true；`capture_error=null`；recorder `closed/evidence_valid=true`；缺省零计数键按 0 处理；post-bag tail 3.824 s ≤10 s。

## 4131/8228 的实际选择与几何未知

- 实际 ATS 选择：4131→4132，8228→8225；runtime 2065/2066、4113/4114；按 payload fingerprint 的 source candidate 各唯一。
- 但 bag 内存在同 header 的另一条 odom：4131 的 4136、8228 的 8224；与选中位姿的相机平移差约 **3.77 cm / 4.27 cm**，旋转 Fro 约 **0.00845 / 0.01177**（本轮由已回读验证的 bag index 位姿重算）。
- 这只是几何准确性未知与 4 cm 敏感性风险，不否定已确定的实际选择：主位姿合同固定为本次真实 ROS 参考 run 实际输出的相机。按既定计划，两张图可保留替代 pose 的敏感性诊断；若替代 pose 使采纳判断翻转，则按 `pose_sensitive` 拒绝采纳，不事后切换主位姿。
- 因而本包满足“实际来源可追溯、固定主位姿”的参考合同；几何真值/物理对齐仍未证明，但不能据此重新要求独立位姿真值或重开旧 38/40 主资产阻断。

## 时钟初始化解释的证据

- 代码顺序属实：capture `init_node` 在 528 行，`set_param('/use_sim_time', True)` 在 529 行；Provider 在 `scene/__init__.py` 604–605 行按 `/use_sim_time` 选择 `rospy.Time.now()`。
- rospy 语义支持解释：`init_node` 只调用一次 `init_simtime()`；当时参数未设置，故不订阅 `/clock`，随后 `_rostime_initialized=True`；后置 `set_param` 不会重建订阅；`get_rostime()` 在 `_rostime_current is None` 时回退 wall time。
- 观测一致：`recv_ts` 为 2026-10-22，bag/header 为 2024-11-24；决策 age `60,216,733.7039–60,216,733.7575 s`，recv_age `0.00125–0.03482 s`，2789/2789 stale，provider snapshot 为空。
- 结论：解释有充分证据（代码顺序 + rospy 实现 + 时间戳），但属代码/时间戳推断；没有直接打印 effective clock 或 `/clock` 订阅状态的日志。正式时钟合同仍应显式验证，不能只看 `capture_meta.use_sim_time=true`。

## 最小阻断（与保留风险）

1. **训练/接纳**：先修时钟合同（在 `init_node` 前设置 `/use_sim_time`，或显式使用 bag 时钟），重采集/回放并取得 Provider 接纳；当前 0/2789 是硬阻断。
2. **GPU 放行**：AUX、terminal、完整命令审查不在本 review 范围；本包无 GPU/AUX 证据。
3. **保留风险（非主资产阻断）**：4131/8228 的几何真值/物理对齐不可判，4 cm 级替代 pose 敏感性仍在。按既定计划做替代 pose 敏感性诊断；若采纳判断翻转，则拒绝采纳（`pose_sensitive`），不换主位姿。这不新增门禁，也不要求独立位姿真值。

## 备注

- `capture_meta.pair_evidence.max_selected_odom_header_nsec_key` 实际是 frozen-40 范围（`1732437367880181729`），不是全 2789 pair 的 odom 最大（`1732437369671724271`）；报告/包使用固定 40 值是正确的，仅字段名/语义易误读。
- 包状态仍为 `exported_with_provider_stale_limitation`，limitations 保留 0/2789 stale，未改写成训练接纳、实时或质量通过。
