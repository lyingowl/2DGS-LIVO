# E-S6-R3 附录修复任务单：M-detector 变换链 / runner 透传 / uid verifier

日期：2026-10-09。来源：`plan.md §12.8.18.6` 第 1–3 项。

## 0. 性质与边界

- **性质**：附录工作。依 `plan.md §12.8.19.2`，三项**不阻塞 Q1**；M-detector 结论只进附录，不进主表，不作为在线动态质量结论。
- **不做**：不改训练路径（含 `ros_bridge.py` 的位姿链）；不追加 GPU 训练 run；不据旧 71.5% 召回安装 SAM；不推进 acceptance 标注；不扫参数。
- **旧产物**：`output/s6/r3q1_mdetector*`、`r3q1_replay_*` 中由旧 relay 生成的 mask 产物**不得**再作为修复证据，修复后须重新生成。
- **不 commit**。工作区已有大量未跟踪/已修改文件，只改本单列出的文件。

## 1. 任务 F0（先做，其余的前置）：主线/附录依赖拆分

`§12.8.19.2` 明示：uid verifier 中哪些检查同时服务人工掩膜的帧身份映射**尚未核实**，降级不得放松人工口径依赖的映射。

- **读代码即可得出的事实**（`scripts/s6_verify_prequential_uid_map.py:105-124`）：
  - 现有两端比较只涉及 `header_ts` 与 `image_md5`（映射表 vs probe/replay）。**这两项是人工掩膜帧身份映射的依赖，属主线，不得放松、不得改语义。**
  - `lidar_cloud_ts` 只检查 **source 一侧**自身是否有限、`lidar_depth_bound` 是否为 False；循环里**从未读取映射表行的 `lidar_cloud_ts`**，所以映射表与 probe 的 LiDAR 值不一致时不会被发现（即 §12.8.18.6 第 3 项缺陷）。
- **F0 要产出**：一页表，逐项列出 verifier 的每个检查，标注 `主线(人工掩膜)` / `附录(M-detector/深度绑定)` / `两者`，并给出依据（谁读取该列）。F0 未完成不得动 verifier。

## 2. 任务 F1：M-detector 变换链

### 2.1 已有证据（源码，**未用 bag 数据验证**）

| 事实 | 位置 |
| --- | --- |
| 世界点 = `rot_end * (extR * p_lidar + extT) + pos_end`，即 `(rot_end,pos_end)` 是 **IMU** 位姿 | `FAST-LIVO2/src/LIVMapper.cpp:705,732` |
| 里程计发布的正是 `pos_end` / `geoQuat` | `LIVMapper.cpp:1426-1435` |
| relay 把该位姿当 `T_world_lidar`，先求 `p_lidar = R^T(p_w - t)`，再施加 `R_imu_lidar @ p + t_imu_lidar` | `scripts/mdetector_body_relay.py:12,172-179` |
| 因此 `R^T(p_w - t)` 实际已是 `p_imu`，外参被**施加了两次** | 推导自上两行 |
| `extrinsic_R = I`，`extrinsic_T = [-0.011,-0.02329,0.04412]`，`|t| = 0.051088 m`，与 review 反例一致 | `config/m3dgr_mid360.yaml:10-11` |

### 2.2 要做的

1. **用实际 bag 数据确认坐标系**（`§12.8.18.6` 第 1 项要求）：取 derived bag 中一帧原始 LiDAR 与其对应 `/cloud_registered` 及里程计，分别按「位姿=IMU」「位姿=LiDAR」两个假设把原始点变换到世界系，报告各自对 registered 点云的中位最近邻残差及其差值。若差值小于点云自身分辨率、数据无法裁决，**必须如实写"数据未能裁决，仅有源码证据 + 单元测试"**，不得写成已由数据证实。
2. 据 1 的结论修 relay：若位姿为 IMU 位姿，则 `p_body = R_wi^T (p_w - t_wi)`，**不再**施加外参。把变换抽成无 `rospy` 依赖的纯函数，便于离线测试；同步修正 relay 文件头与 `cloud_cb` 里「pose is T_world_lidar」的文字。
3. **回归测试**（新增 `scripts/test_mdetector_relay_transform.py`）：
   - 用 FAST-LIVO2 的前向公式由已知 `p_lidar`、随机位姿生成世界点，断言修复后的函数还原 `R_il p_lidar + t_il`（或按 1 的结论所定义的 body 点），float64 误差 ≤1e-6；
   - 用 `extrinsic_R = I` 断言**旧公式**与正确值的差恒为 0.051088 m（反例固化）；
   - 再用非单位 `R_imu_lidar` 的构造外参重复，防止只对 R=I 成立。
4. **下游一致性核查（只报告，不改）**：
   - `scripts/s6_mdetector_mask_pack.py` 的 body→camera 链需要 `T_imu_lidar`，缺失时回退单位阵。已 grep `config/pinhole_m3dgr.yaml` 无 `T_imu_lidar` 匹配，**这意味着 mask_pack 目前走回退**。报告实际使用的 calib 是否含该项；若缺失，说明回退造成的投影偏差量级（≈0.05 m 平移）。
   - `ros_bridge.py:108-113` 同样把里程计当 `T_world_lidar` 再左乘 `T_lidar_camera`。**待核实、未验证**：训练相机位姿链是否存在同类 5 cm 平移遗漏，取决于 `T_lidar_camera` 的标定参考系。只写核查结论与证据，**不得改动训练路径**，交 Planner 裁定。
   - relay 用 `max-dt=0.1` 最近邻配对位姿与点云，而里程计 header 时间戳是 `ros::Time::now()`（`LIVMapper.cpp:1440`）。从已归档的 `manifest.jsonl` 报告 `odom_dt` 的中位/p90/p99/max，作为配对误差的量级依据（0.1 s 内的运动可能远大于 5 cm）。

### 2.3 验收（F1）

- (a) 坐标系结论附实测残差或"数据未能裁决"的明确声明；(b) 回归测试三组用例通过且旧公式 0.051088 m 反例被固化；(c) relay 文件头、`cloud_cb` 注释与实现一致；(d) 下游三项核查各有"事实/证据/未验证项"三栏；(e) 用修复后的 relay **重新生成** body 点云与 mask 产物，写明新旧产物目录，旧目录不删除。

## 3. 任务 F2：runner 参数透传

### 3.1 已有证据

- `scripts/mdetector_body_relay.py:234-235` 把 `--fast-livo2-config` 设为 `required=True`。
- `scripts/s6_run_mdetector_replay.py:148-152` 启动 relay 时只传 `--out-clouds {cloud_dir}`，缺必填参数。argparse 缺必填参数会以 exit=2 退出，与 review 报告的 `exit=2` 吻合。**我没有复现该 exit code**；`output/s6/r3q1_mdetector*/logs/relay.log` 里记录的是 `KeyboardInterrupt`，说明这些旧产物不是由当前入口跑出来的。
- 同一脚本默认 `--livo-launch /tmp/opencode/mdet_dense_mapping.launch`（`:82`），指向 `/tmp`，重启后可能不存在。

### 3.2 要做的

1. 给 `s6_run_mdetector_replay.py` 新增 `--fast-livo2-config`，默认 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml`（该文件已确认存在），并透传给 relay。路径含空格或特殊字符时用 `shlex.quote`。
2. **核对 relay 使用的 config 是否与 `--livo-launch` 实际加载的是同一份**。若 launch 加载另一份配置，外参可能不同，须在报告写明并让两者一致，不能默认假设相同。
3. 启动前做前置检查：config 文件、launch 文件、bag 文件不存在时立刻报错退出，信息写明缺哪一个；`/tmp` 下的 launch 缺失时给出生成或替换指引，不要静默继续。
4. 把实际执行的 relay 命令行与 `extrinsic_provenance.json`（relay 已会写）路径记入 run 元数据。
5. **端到端演示**：用官方入口在一个短 bag 窗口上跑通到产出 mask 包，退出码 0。这是验收的硬证据，只"能解析参数"不算。

### 3.3 验收（F2）

- (a) 官方入口端到端 exit=0，并附日志；(b) relay 日志里的外参来源路径等于传入路径；(c) 缺文件时的失败用例有输出；(d) 修复后重新生成的 mask 产物与旧产物目录分开。

## 4. 任务 F3：uid verifier 两端值比较与非法标签处理

### 4.1 已有证据

- `s6_verify_prequential_uid_map.py:105-124`：循环里只比较 `header_ts` 与 `image_md5`。`lidar_cloud_ts` 只检查 **source 一侧**是否有限、`lidar_depth_bound` 是否为 False，**从不读取映射表行的 `lidar_cloud_ts`**。映射表 CSV 确有该列（`output/s6/r3q1_replay_mdet_s1/prequential_uid_map.csv` 表头已核对）。
- `s6_mdetector_convert_labels.py:83-88`：`x == 251` 记 moving，**其余任何值都记 static**，且 `np.where(lab == 251, 1, 0)` 同样把非法值写成 0（static）。这与"非法值不得静默转 static"相冲突。docstring 声明合法值为 251（moving）与 9（static）。

### 4.2 要做的

1. **LiDAR 两端比较**：对 probe 源，逐 uid 比较映射表 `lidar_cloud_ts` 与 probe `lidar_cloud_ts`。比较口径与 `header_ts` 一致（浮点精确相等）；一端为 NaN 另一端有限算不一致，**两端都是 NaN 不算不一致**（已归档数据里有此类行，见 F0 §4）。
   **【2026-10-09 修订，依据 F0 报告】** 结果写入**新增的独立字段** `lidar_mismatches` 与 `lidar_complete`，**不并入既有 `mismatches` 与 `complete`**。理由：F0 指出并入会改变已归档 live run001/002 的 probe `complete`，进而影响 Q1 其他验收，而这一影响未经 Planner 裁定；人工口径依赖的 `complete` 语义必须保持不变。退出码仍只由既有 `complete` 决定。
2. replay 源不带 LiDAR 字段：必须在报告里显式写 `lidar_checked: false`，**不得**静默视为通过。
3. **反例固化**（新增 `scripts/test_verify_uid_map.py`）：
   - 把映射表某行 `lidar_cloud_ts` 人为加 100 s，期望 `complete=false` 且该 uid 出现在 mismatches；
   - NaN 对有限值、有限值对 NaN 各一例；
   - 未改动的真实数据对（`r3q1_replay_mdet_s1` 的映射表与其 probe，若 probe 文件存在）应仍 `complete=true`，证明没有误报。若找不到 probe，说明并只用合成数据。
4. **非法标签**：先在 M-detector 源码里确认其输出标签的全部合法取值，**不要只信 docstring**。然后 `convert_labels` 对 {9, 251} 之外的值：统计各值出现次数，写入 summary 的 `illegal_label_counts`，默认以非零码退出；提供显式开关（如 `--allow-illegal-as-unknown`）时才放行，且这些点必须进 **unknown**，不进 static。
5. **主线保护**：F0 表中标为主线的检查（`header_ts`、`image_md5`、missing 判定）语义保持不变。用改动前后对同一真实映射表输出的 JSON 对比证明这一点。

### 4.3 验收（F3）

- (a) 100 s 反例判 `complete=false`；(b) 未改动数据不误报；(c) 非法标签有计数、默认报错、放行时进 unknown；(d) 改动前后主线检查输出逐字段一致；(e) 本任务的所有结论只写附录，不进主表。

## 5. 执行顺序与交付物

顺序：F0 → F1（含坐标系实测）→ F2 → F3。F2 依赖 F1 的 relay 修复才有意义，F3 与 F1/F2 互不依赖但必须晚于 F0。

| 文件 | 内容 |
| --- | --- |
| `docs/stage6/e_s6_r3_appendix_f0_dependency_table.md` | F0 检查项依赖表 |
| `scripts/mdetector_body_relay.py` | 变换修复，纯函数抽取 |
| `scripts/test_mdetector_relay_transform.py` | 回归测试 |
| `scripts/s6_run_mdetector_replay.py` | 参数透传与前置检查 |
| `scripts/s6_verify_prequential_uid_map.py`、`scripts/s6_mdetector_convert_labels.py` | F3 修复 |
| `scripts/test_verify_uid_map.py` | 反例测试 |
| `docs/stage6/e_s6_r3_appendix_fix_report.md` | 三项的事实、证据、未验证项 |

## 6. 报告口径

- 只写已执行并有输出的内容。坐标系若只有源码证据，写"源码推断"。
- 不改 H6、不解锁阶段 7、不写入 `paper_evidence.md`。
- 修复后若 recall 数值变化，只记入附录，并说明它不替代 human pilot 口径（`§12.8.19.1`）。

## 7. 本任务单未覆盖

- `§12.8.18.6` 第 4 项（统一撤回口径、Planner 重新冻结遗忘量）与第 5 项（114/113 缺口分类）不在附录范围。
- `ros_bridge.py` 的位姿链是否同样遗漏 5 cm 外参：只核查、不改，交 Planner。
