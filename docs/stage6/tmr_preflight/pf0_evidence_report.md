# PF0 只读证据盘点报告（TMR preflight，2026-10-18）

结论：**现有证据仅足以支撑“有限离线/回放 + 发布进度边界”的诊断，不足以支撑 PF1–PF4 所需的严格在线测量。** 真实派生 bag、R3 schema、train40/CAL21/HIST60 冻结身份与初始 checkpoint 的字节均可核验；但外部发布前 ready 握手、冻结发布原点/话题映射、source→receive 逐 occurrence 账本、ATS 去向、近期/累计完整留出支持域与初始 checkpoint 信息水位均缺失或不可恢复。**没有为凑结论新造数据；缺少项保留 unknown/insufficient。** 本报告不升级任何已通过阶段，不启动 R5/pilot。

本报告范围依据 plan.md §12.8.24.16–18。开工记录：HEAD `630f0f9ca334084647d4ec5207d41896f2e9f18a`，分支 `code-advice-priority-implementation`，工作树 185 项 dirty（预先存在）。两个允许输出路径 `docs/stage6/tmr_preflight/` 与 `output/s6/tmr_preflight/pf0/` 在本轮前均不存在。本轮只读盘点与新增限定文件，未改 plan/review/源码/旧报告/数据，未训练、未 ROS、未 GPU、未新录制、未联网、未 commit/push、未委派。

## 1. 真实输入与 hash 核验

以下 hash 均由本轮实际 `sha256sum` 重算，并与既有 `bag_sha256.txt`/sidecar 继承值逐一吻合：

| 输入 | 绝对路径 | SHA256（本轮重算） | 大小 | 来源引用 |
|---|---|---|---|---|
| 真实源 bag | `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets/Dynamic01.bag` | `a32001be0f59e04b1822a3b57b2a082141525d45ce0653e2c091badf4363d7f0` | 2296577132 | `docs/stage6/s6_iso_w1_raw_results/bag_sha256.txt` 等多处一致 |
| 真实派生 bag | `/home/zcyf/Project/2d-gaussian-splatting/output/s6_iso/derived_w1.bag` | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` | 1501674370 | `docs/stage6/s6_iso_w1_raw_results/bag_sha256.txt`；`s6_r3q0_ctl001_raw_results/s6_run_meta.json` |
| 初始 checkpoint | `/home/zcyf/Project/2d-gaussian-splatting/output/s6/tm1_meas_s0/chkpnt5000.pth` | `4ee700bd0ffe970e9d25aa4da2f8434e0f953452fe986f2a19213fc3eb5997d4` | 206103605 | `output/s6/tmr_r4_delivery/a2_gpu_approved/render_sidecar.json` |
| 地图 PLY | `/home/zcyf/Project/2d-gaussian-splatting/output/s6/tm1_meas_s0/point_cloud/iteration_5000/point_cloud.ply` | `c0192f022f2dfc9b972446ee2968ea261a18846eaa772d8dcbede8401b925d1e` | 71028444 | 同上 sidecar |

外部 `Dynamic01.bag` 仅按证据明确引用只读查看路径元信息与重算 hash，未修改。

## 2. 逐项盘点（与 `evidence_inventory.json` 一致）

- **真实源 bag（PF0-C1，verified）**：175 s、30 Hz RGB + 10 Hz Mid-360 + VRPN 位姿候选。它是“原料”，本身不含三个派生话题；派生话题只在 FAST-LIVO2 运行时生成。外部前端启动属未授权动作。
- **真实派生 bag（PF0-C2，verified）**：iso_w1（livo-on）实时录制，话题 `/rgb_img`（bgr8 320×240）、`/aft_mapped_to_init`、`/cloud_registered`，`source_bag=Dynamic01.bag`，derived 时长约 146.0 s（`r3q0_ctl001` meta）。字节与 hash 可核验，可作**回放输入**。
- **派生 bag 组成/发布原点（PF0-C3，unknown）**：`manifest_template_unknown.json` 冻结 `publication_origin_sec=null`、`topic_offsets_sec={}`，`provenance_status=NEEDS_REAL_FROZEN_BAG_MAPPING`。旧 replay 与 bridge 均无组成级发布来源。**不能从消息 header 反推发布原点。** 直接阻塞 PF1/PF2/PF3。
- **发布入口/ready 握手（PF0-C4，insufficient）**：生产 `ready` 在首云/首相机和训练初始化之后于进程内计算，无外部发布器在 ready 前等待；pause/ack 接口明确“需要调研”。固定 sleep 不被允许。PF1 核心阻塞。
- **source→receive 账本与 ATS 去向（PF0-C5，unknown）**：`flow_latency_schema.json` 标 `source_published` 为“仅在外部可得，真实 bridge 缺失”；`message_filters` 无 timeout 回调。未知不得记为同步失败。
- **R3 manifest/schema（PF0-C6，incomplete）**：`schema.json`（`tmr-r3b-v1`）字段完整可复用；唯一实例模板原点为 null、映射为空。
- **R3 覆盖产物真伪（PF0-C7，fixture_not_real）**：`artifact_index.json` 明确 `fixture_scope=CPU redirected device only ... no real ROS publication metadata`；覆盖行（train40 有效 1–2/40，cal21/hist60/recent/cumulative 全 0）来自受控 CPU fixture，**不得当作真实支持域覆盖**。
- **train40（PF0-C8，verified）**：40 个 MD5，规则 `SHA256('tmr-probe-v1:'+MD5)` 升序，源自 `docs/stage6/s6_tm1_uid_freeze.json`（pool_size 427，`source_run=output/s6/tm1_meas_s0`）。
- **CAL21（PF0-C9，verified）**：21 帧，`s6_r3q1_calibration_pack`（uid 7…487 步长 24，21 张 PNG 实到；export_meta 记 `replay_dir=output/s6/r3q0_ctl001/replay`）。
- **HIST60（PF0-C10，verified）**：`s6_tm1_uid_freeze.json` 的 HIST-FROZEN，60 uid，规则“按 uid 升序等距取 60”。
- **近期 10s / 累计留出（PF0-C11，insufficient）**：`schema.json` 与 `sampling_manifest.json` 均标注当前近期/累计冻结池**仅 CAL21**，原 R3 完整支持域未交付，属明确缩窄。CAL21 不得被提升为完整域。
- **初始 checkpoint（PF0-C12，present_unverified）**：来自 T-M1 离线 replay（单序列 Dynamic01、320×240、5000 迭代、测量门控 ON），**非 live bootstrap**；信息历史 unknown（R3/R4 均登记）。仅可作离线诊断；新 pilot 初始化须另冻结。
- **地图 PLY + render sidecar（PF0-C13，verified）**：291094 点；sidecar 记录 active/max SH=3、背景、renderer/scaling/screenspace 与 config/replay hash。A2 的整卡 751/6144 MiB 等是只读双模型负载的采样下界，非生产 6GB 证明。
- **回放归档（PF0-C14，incomplete）**：`output/s6/r3q0_ctl001/replay/manifest.jsonl` 提供离线关键帧/点云；旧归档缺 `odom_header_ts/sync_delta_sec`（按预注册回退 NaN），故同步/水位不可引用。
- **历史信息水位（PF0-C15，unknown）**：无组成级 source 因果映射；`strict_sensor_boundary=unverified`。
- **R1 默认资源（PF0-C16，insufficient）**：`test_every=8` + 测量 OFF 的 20000 帧检查保留 2500 holdout Camera，暖机 RSS 增 48660480 字节（46.40625 MiB），超 32 MiB 线。PF4 阻塞。

## 3. 推荐现存可用输入及限定范围

- **可限定使用**：`output/s6_iso/derived_w1.bag`（回放，发布进度边界范围）+ 冻结身份清单（train40/CAL21/HIST60）+ 初始 checkpoint/PLY（仅离线只读诊断）。这些此前已支撑 r3q0/r3q1 的离线覆盖，可继续作**离线诊断**。
- **不可当作真实来源**：`artifact_index.json` 的覆盖数字（CPU fixture）。
- **不可恢复项**：既有派生 bag 的冻结发布原点/话题偏移、真实 ATS 超时/丢弃去向、原完整近期/累计留出域、历史组成级因果映射。
- **没有合格的严格在线测量输入**：如实登记不足，不以现有 CAL21 / 现有 bag 填充 40/60，不为凑结论新录制。PF1–PF4 需要新的发布握手、来源映射与支持域定义（另注册并确认执行范围）。

## 4. 对 PF1–PF4 的影响

| 任务 | 现有可用 | 阻塞缺口 | 备注 |
|---|---|---|---|
| PF1 发布握手 | 源/派生 bag（仅回放） | C3 发布原点、C4 ready 握手、C12 bootstrap | 外部 ready 与 pause/ack 尚未实现 |
| PF2 来源审计 | R3 schema 骨架 | C3、C5、C15 | ATS 去向不可观测 |
| PF3 支持域 | train40/CAL21/HIST60、PLY/sidecar、replay 帧 | C7、C11、C12、C15 | 完整近期/累计域与初始水位缺 |
| PF4 资源 | A2 只读下界 | C16 | R1 默认长程有界不足 |

## 5. 缺口映射与后续动作

所有判据的绝对路径、证据定位、存在性、hash 及获取方式、source/ROS/bag/monotonic 含义、已知截止、可恢复性、理由与 next_action 见 `output/s6/tmr_preflight/pf0/evidence_inventory.json`。实际命令与退出码见 `commands.json` 与 `_raw_commands.log`。协议边界保持：未知不补齐，虚例不当真实来源，旧历史不明仅保留离线诊断用途。

## 6. 交付与补丁

本轮新增：本报告、`evidence_inventory.json`、`commands.json`、`baseline_manifest.json`、`delivery_manifest.json`、`pf0.patch`、`_raw_commands.log`。补丁仅含本轮新文件，不递归包含自身，且不把 dirty 工作树 `git diff HEAD` 当本轮补丁。patch SHA256 与 whitespace 校验记录于 `delivery_manifest.json`。报告与机器 JSON 一致；缺证保留 unknown。
