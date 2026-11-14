# P2：D01 CPU 时基协议与正式 APE 结论

状态：**正式位置 APE = NA（不可合法计算）**。  
范围：CPU 时基溯源/冲突审计/有效窗口冻结；0 GPU、0 ROS 重放、0 前端、0 新轨迹拟合。  
产物：`output/graduation/p2/`

| 文件 | 内容 |
|---|---|
| `window.json` | 冻结的 140 s 源窗口与 GT 交集 |
| `D01_window_conflicts.csv` | 窗内 111 个同 header 不同位姿冲突组 |
| `D01_odom_messages_window.csv` | 窗内 2,798 条 `/aft_mapped_to_init` 消息 |
| `timebase_audit.json` | 时基链、合法性、正式 APE/诊断状态 |

## 1. 冻结窗口

- 源原点：`1732437229.7428532`，沿用 §2/现有 D01 manifest 的同一 bag-record 原点。
- 有效窗口：`[1732437229.7428532, 1732437369.7428532]`，即前 140 s。
- GT：`output/stage_sota/dyn_v1/ate/D01_GT.tum`；窗内 **41,767** 行，首/末 `1732437229.746546` / `1732437369.736598`。
- 窗内估计消息：**2,798** 条；唯一 header stamp **2,687** 个；冲突组 **111** 个，额外行 **111** 条；完全重复组 **0**。全流共 114 个冲突，其中 3 个在 140 s 窗后；`D01_conflicts_full.csv` 保留全流。
- 只做稳定排序；同 stamp 不同位姿不算完全重复，不删除、不取 first/last、不平均。

窗内冲突幅度：

- 同组位置最大差中位数 **0.028512 m**，最大 **0.061119 m**。
- 同组 bag record 时间差中位数 **0.0 s**，最大 **0.010068 s**；即多数是同一发布时刻连续写出的两条消息。
- 无一条完全八字段重复；因此“完全重复去重”不会消除冲突。

## 2. 时基链证据

1. `/aft_mapped_to_init` 的 `header.stamp` 由 `LIVMapper::publish_odometry` 中的 `ros::Time::now()` 产生（FAST-LIVO2 `src/LIVMapper.cpp:1460–1477`），不是传感器源时间。
2. `docs/system_contract.md §7.4`：派生话题时间差不是传感器源同步证据；FAST-LIVO2 用 `ros::Time::now()` 重写消息时间。
3. `output/stage_sota/dyn_v1/config/cross_c1_replay.launch` 的 `/use_sim_time=true` 只是**另一回放配置线索**（DYN-V1/D02 配置）；不能证明 D01 历史派生流实际使用过该配置，也不能据此断言它就是 111 个冲突的成因。保守 NA 不因此撤销。
4. bag manifest 明确：headers 仅供诊断；record order 是发布顺序。record 时间也不能证明哪条位姿对应传感器源时刻。
5. 没有独立字段/元数据给出 source image/IMU 时间到该条 odom 的唯一映射。

因此：

- 同 stamp 不同位姿不是“完全重复”，也不是可任意择一的发布重复；
- 不能用 first、last、平均、加 epsilon、拟合时延来构造唯一轨迹；
- `cloud1746` 不能推导 `odom114` 的原因；`img_offset.1` 不自动当位姿 offset；
- 现有 111 个窗内冲突无法在合同内消解。

## 3. 正式 APE

- **状态：NA**。没有合法唯一估计轨迹，故不运行 evo，也不报 RMSE/mean/median。
- evo 1.38.1 可用，但“可用工具”不等于“有合法输入”。
- 正式协议（若未来合法）：TUM、SE(3) `trans_part`、scale 1、offset 0、maxdt 0.020；匹配分母与覆盖率必须同时报告。
- 未知 UGV→IMU 外参仍禁止称为严格同点 ATE；官方位置 APE 也只能叫数据集协议位置指标。
- 既有 DYN-V1 的 raw/first/last 数值（如 0.129905/0.129854 m）是合同外诊断，**不追认、不复用为正式结果**。

## 4. 时基诊断

- **状态：NOT_RUN**。τ∈[-0.25,0.25] s、步长 0.005 的 101 点诊断，前提是先有合法唯一估计轨迹；当前不满足。
- 在冲突未解时做 τ 扫描，等于用拟合/择优掩盖 first/last 选择，违反本轮禁令。
- 本轮只交缺口：缺少独立可信的 source↔pose 时间映射；缺该映射时正式 APE 与 τ 诊断都不可识别。

## 5. 结论与 C3.2 写法

- D01 正式位置 APE：**NA/不可计算**；原因是同 header 不同位姿的 111 个窗内冲突无法由现有元数据唯一消解。D02 launch 只作另一配置线索，不证明 D01 历史实际 `use_sim_time` 或冲突成因；111 冲突与 NA 保留。
- 不写“ATE 已测得”“0.13 m 是正式成绩”；不写“时基偏差上界”。
- C3.2 负结果写法：写协议边界、时间链缺口与不可识别性，不捏造 ATE。
- 未改 DYN-V1 诊断、未改旧冻结产物、未新增 GPU/ROS 运行。
