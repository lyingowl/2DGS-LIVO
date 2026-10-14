# E-S6-R3 Q1 未关闭项①结果：未来辅助初始化（序贯点云）

日期：2026-10-14。依据 `e_s6_r3_q1_future_aux_prereg.md`；汇总 `s6_r3q1b_three_columns_future_aux.json`、`s6_r3q1b_vs_r3q1a.json`；原始产物 `s6_r3q1b_human_s{0,1}_raw_results/`。不改判 H6，不入 `paper_evidence.md`。

## 1. 有效性（§3）
- 两 run exit 0；masked 行各 40，uid 集合与 acceptance 包一致，每帧评测一次，无重复。
- 日志 `prequential_mode=True`：bootstrap 2 个点云，pending 2433 个；`advance` 355 次，每次都有 extend。
- slam_cfg 与 `r3q1a_human_s0` 只差 `prequential_point_cloud_ingest`、run_id、model_path、seed、git_commit_hash。
- seed 间 PSNR_full 中位相对差 3.27%，≤ 10%。

## 2. 三列中位（两 seed 平均）

| 列 | r3q1a（全时段 bootstrap） | r3q1b（序贯点云） | Δ | |Δ|<0.5 dB |
|---|---|---|---|---|
| PSNR_static | 16.53（16.53/16.53） | 16.40（16.29/16.50） | −0.135 | 是 |
| PSNR_dynamic（18 帧） | 11.89（11.79/12.00） | 12.94（13.11/12.77） | **+1.046** | **否** |
| PSNR_full | 15.61（15.48/15.75） | 15.79（15.54/16.05） | +0.180 | 是 |

## 3. 判定（§4）
- **PSNR_static、PSNR_full：未来辅助初始化影响小**（|Δ| < 0.5 dB）。
- **PSNR_dynamic：影响不可忽略**（+1.05 dB），按预注册该列以 r3q1b 为准登记：**12.94 dB**。
- 方向：去掉未来点云后动态列反而更高。一种解释（未验证）是全时段 bootstrap 把动态物体在其他时刻的位置也种进地图，在评测帧的动态区域留下错位几何。

## 4. 混杂（事前登记，§2）
- 增量 extend 用的是 `_simple_deduplicate`（floor、只查同一体素），比 `--loop_dedup` 的 3×3×3 邻域宽松。评测时高斯数中位：r3q1a 144K，r3q1b 165–170K（早期帧 r3q1b 少：最小 15–22K 对 58–70K）。
- 所以 Δ 同时含"去掉未来点云"和"地图更大/去重更松"两个因素，**不能把 +1.05 dB 全部归因于未来信息**。

## 5. 结论范围
- 关闭的只是"未来辅助初始化是否显著影响三列"这一问：静态与全图列不显著，动态列显著且方向为正。
- 三列仍只能称"固定前端输出下的后端动态质量"。Q1 是否通过由用户裁定。
