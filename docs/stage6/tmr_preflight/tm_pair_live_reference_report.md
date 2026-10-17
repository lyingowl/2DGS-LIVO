# PAIR-LIVE-2 参考相机包报告

日期：2026-10-22  
范围：只消费已完成的 `reference_r1` 真实采集；未重新回放、未启动 ROS/GPU/训练、未修改生产接线、plan 或旧证据。

## 结论

固定 test 40 帧的**配对级参考包通过 40/40**：每帧有且只有一个生产 ATS pair，RGB/odom 来源唯一，无缺失、无 runtime conflict，全部属于 `split=test`。参考包已导出并完成 CPU 图像、payload、SE(3)、内参和来源复算。

但本次采集的 Provider 接纳结果为 **0/2789，全部 `rejected/stale`**。这是参考采集的时钟初始化缺陷，不是 bag 丢失或 ATS 配对失败。因此本包只能作为“一次真实运行实际配对输出”的固定参考相机，不能证明训练接纳、实时性或任何 GPU/AUX 结果。如果验收要求 Provider 接纳 40 帧，则本次仍未满足该附加条件，不能把本报告写成生产接纳通过。

## 固定输入与真实采集

真实采集已执行一次，退出码 0；`bag.return_code=0`，`requested_duration_sec=140`，`rate=1.0`，bag 播放到 `139.910471 / 139.928871`，`Done.`。任务本地 master 为 `http://127.0.0.1:11311`；`shutdown.errors=[]`，`capture_error=null`，gate/provider/recorder/terminal 收尾标志均为 true。`bag.log` 最后写入到 `capture_meta.json` 写入的时间差为 **3.824 s**，满足 ≤10 s。

| 输入 | SHA256 |
|---|---|
| `capture_meta.json` | `f831dd756628fe7ac45150e28604b002d7abcad1d9b896812658a5e708eb10a8` |
| `pair_live.jsonl` | `05a4482db6ed20343dc56222dbf2a4c4de2e70c7c17ff235e018be571e08d250` |
| `pair_live.jsonl.summary.json` | `1ecf6903ec5c08daa0c2e3e28a7e69efba977e728dfec489a5e1ed6dfd3ebc2a` |
| bag | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| `bag_index.json` | `c3ee8d709f6688cdee47d42cf2210a233a8f3dd015a8565d88aa24bec154d90f` |
| `frozen_test40.json` | `38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4` |
| `identity_split.json` | `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| `pinhole_m3dgr.yaml` | `a97e2b0af0a967b0873f9bbdf999593e75832f33f841e612752151193f8c1a0d` |

采集计数：2789 pair rows；RGB 接收 2797、odom 接收 2798、总接收 5595；`pair_missing_runtime=0`，`runtime_odom_conflicts=0`，`conflict_map_size=2789`、`evicted=0`。`write_errors`、`write_after_close`、`observe_after_close`、`recorder_errors`、`conflict_map_evicted` 在 recorder summary 中未出现；按 recorder 的零计数省略语义显式归一为 **0**，不是仅采信 `evidence_valid`。

## 固定 40 与两张歧义图

`frozen_identities_seen=40`、`missing=[]`、`runtime_odom_conflicts=0`。40 个 frozen record 全部在 split 中为 `test`，每个只有一条选中 pair，且 RGB/odom 的 source candidate 各唯一、runtime object 均存在、`runtime_odom_conflict=false`。固定 40 的选中源水位相同：

- RGB 最大 header：`1732437367880181729`
- 选中 odom 最大 header：`1732437367880181729`

`capture_meta` 的 `max_selected_rgb_header_nsec_key=1732437369661658242` 是**全部 2789 pair** 的诊断值，不是固定 40 的水位；本报告与导出包使用上面固定 40 的值。

两张歧义图的实际选中记录：

- RGB `4131` → odom `4132`；runtime RGB `2065` / odom `2066`；source candidate 各自唯一。
- RGB `8228` → odom `8225`；runtime RGB `4113` / odom `4114`；两记录 header 相同，source candidate 各自唯一；`odom_delta=0.0`。

## Provider stale 原因

2789 条决策全部为 `rejected/stale`；`provider_snapshot={train_window:0,test_cameras:0,has_cameras:false}`；决策 age 约 `60,216,733.70–60,216,733.76 s`，`recv_age` 约 `0.0013–0.0348 s`，stale limit 为 4 s；pair 的 wall time 与 chosen/header time 差同为约 `60,216,733.70–60,216,733.74 s`。

代码路径与现象一致：`scripts/tm_pair_live_capture.py` 在 `528` 行先 `rospy.init_node`，在 `529` 行才 `set_param('/use_sim_time', True)`；`scene/__init__.py` 的 CameraProvider 在 `604–605` 行按 `rospy.get_param('/use_sim_time')` 选择时钟。`init_node` 当时读到未设置的 sim-time 参数，未建立 `/clock` 订阅；后置 `set_param` 不会重新初始化 rospy，`_rostime_current` 保持为空，`rospy.Time.now()` 回退到 2026 wall time，bag/header 是 2024；年龄约 1.9 年，全部超过 4 s。`capture_meta.use_sim_time=true` 只表示请求的参数值，不等于生效的 rospy 时钟。

该问题发生在 ATS 配对之后，故 40 个实际同步选择仍可回溯；但它使 Provider 接纳和训练路径不可用于本次参考 run。后续正式四臂必须修正/验证时钟合同，不能放宽 stale 阈值或把本包当作接纳证据。

## 导出与 CPU 复算

导出脚本：`scripts/tm_pair_live_reference_export.py`（CPU-only，读取既有 capture、bag index、bag 和 frozen/split/calib；不启动 ROS/训练/GPU/AUX；SHA256 `2b5e7365c4e6008ccafa7d11abb388409619951a824f267a7d5b180d00f3ff3f`）。任务增量 patch：`reference_r1/task_export.patch`（SHA256 `c2ea4ef3454e73ada0220590fea25db7557bd6c1bf0e56ba1ee4876f6b4ea495`）。导出目录：

`output/s6/tmr_preflight/pair_live_prepare/reference_r1/reference_package/`

包含 `reference_cameras.json`、`cameras.npz`、40 张原图 PNG + 对应原始 `.bgr8` payload、`verification.json`、`sha256sums.txt`、`bundle_sha256.json`。

| 包文件 | SHA256 |
|---|---|
| `reference_cameras.json` | `da954ac8fc52acfb0af70a0e54ac9b97eda518cfa458a582d52b15788f2c05a0` |
| `cameras.npz` | `049246eb8d2c6290dafc44e416a5f8693addca7a47e9c72a273c8f5b795d6450` |
| `verification.json` | `7eeb7e3962c8dd543707f29e2f1efcb4f970dfa34841bea88f11b869b9d9827a` |
| `bundle_sha256.json` | `f42ae8c77f7c4bf6b1c29ca2b65aa2ee60c5a0b8a23c6be8ca2da5fb8e031cf6` |
| `sha256sums.txt` | `ef98aa5533e8eb26a504451393a2014d0149cd8c0f26248c47a91a3052295c23` |
| bundle aggregate | `22c0b394e543b579fa73edeab4965a45ab6b13b4e3eb72765c87603180a29f24` |

CPU 独立复算通过：40/40 图像 `image_md5` 与原始 bag payload 一致；40/40 payload md5/sha256 一致；40/40 从 odom position/quaternion + `T_lidar_camera` 重算 `w2c`，与记录值最大差 <1e-9；`R/T` 与缩放内参一致；全部 `split=test`；4131→4132、8228→8225。`sha256sum -c sha256sums.txt` 全部通过。

本阶段限制：无 GPU、无训练负载、无辅助深度绑定；Provider 0 接纳；不能据此声称实时性、端到端质量或 AUX 收益。下一步应先由独立 Reviewer 复核参考包资产，再交 PAIR-LIVE-3；正式质量臂仍需使用各臂自己的实际配对并单独报告时钟、接纳、延迟和丢弃。
