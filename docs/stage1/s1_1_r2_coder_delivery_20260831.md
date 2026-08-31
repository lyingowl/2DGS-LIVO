# S1.1-R2 Coder 交付文档（T5 重跑/T6a/T6/T7/T8/T9 与 T10/T11/T12）

> 本文档是 Coder（Implementer）的独立交付物，供 Reviewer/Planner 审阅。
> 依据 §0 协议，Coder 不直接修改 `plan.md`/`review.md`（Planner/Reviewer 账本），
> 全部执行反馈与证据索引集中在此处。
> 对应代码/脚本/回归测试均已提交 git（commit `df403a6`、`f932c14`），
> 实验产物位于 `output/S1_1_static_baseline/`。

---

## 1. 关键数据完整性发现：run_003 manifest 重复条目 → 窗口错位

### 现象
复跑 T7 时发现 `ReplayCameraProvider` 的窗口选择与实际注册窗口不符：

| 注册窗口（T3/T4） | 实际 T5/T6a 训练的 replay_index | held-out 应为 | 实际 held-out |
|---|---|---|---|
| W-C = run_003 kf201–232 | **100–116** | 208, 216, 224, 232 | **104, 108, 112, 116** |
| W-D = run_003 kf440–471 | **220–235** | 447, 455, 463, 471 | **223, 227, 231, 235** |

证据：
- `output/S1_1_static_baseline/W-C_seed0/eval_ssim_lpips_iter1000.json` 的
  `test.per_cam` 名称为 `frame_000104/108/112/116`（非 208/216/224/232）；
  `W-D_seed0` 为 `frame_000223/227/231/235`（非 447/455/463/471）。
- 窗口注册（`t3_register_wc_wd.py`/`t4_split_geometry.py`/`t0_run_coverage.py`）
  直接读 keyframes 目录 npz 文件，**不受影响、仍然有效**；错位只发生在
  `train_slam.py → ReplayCameraProvider`（按 manifest 位置切片）。

### 根因
`run_003/manifest.jsonl` 共 10107 行，但磁盘只有 609 keyframe + 6913 pointcloud 文件。
`ReplayRecorder` 以 append 模式写 manifest，录制会话被重启动过（protocol 的
"已删除后重录"未清 manifest，或清得不彻底），同一 idx 的条目重复
（keyframe 1189 条 / 唯一 609；pointcloud 8918 条 / 唯一 6913）。
`_load_manifest` 原先不去重，`ReplayCameraProvider._load` 按 `start_keyframe` 位置切片，
`start=201` 落到列表第 201 个条目 ≈ kf100。

### 修复
`replay_bridge.py:_load_manifest` 按 `(idx, type)` 去重（保留最后一次出现，即磁盘上
第二遍录制的结果），再按 idx/type 排序。修复后核验：

```
W-C start 201 -> train 201..231, held-out [208, 216, 224, 232]
W-D start 440 -> train 440..470, held-out [447, 455, 463, 471]
```

回归测试：`scripts/test_replay_manifest_dedup.py`（CUDA 依赖，见 §4）。

### 影响与处置
- **T5/T6a 初版 held-out 数值作废**（在错误帧 kf100-116 / kf220-235 上训练/评估），
  不得引用；旧产物备份于 `output/S1_1_static_baseline/_pre_dedupfix_backup/`。
- 已在正确窗口上重跑 T5（6 次）+ T6a（W-D seed4/5 2 次），见 §2。
- 详细文档：`docs/stage1/manifest_dedup_finding.md`。

---

## 2. T5 重跑 + T6a（正确窗口，主结果）

固定协议（唯一变量 seed）：`train_slam.py --offline_replay_dir run_003
--replay_start_keyframe <201|440> --replay_max_keyframes 32 --img 320x240
--iterations 1000 --test_every 8 --replay_ingest_every_n_iters 0
--test_iterations 100..1000(每100) --save_iterations 500 1000
--checkpoint_iterations 1000`。启动器：`scripts/t5_run_baseline.py`。

| 窗口 | seed 数 | held-out PSNR@1000 | 极差 | 判定（≤0.5 dB） |
|---|---|---|---|---|
| W-C (kf201-232) | 0,1,2 | 20.251 / 20.167 / 20.288 | **0.121 dB** | **可复现** |
| W-D (kf440-471) | 0,1,2,4,5 | 17.301 / 17.227 / 17.094 / 17.107 / 17.316 | **0.221 dB** | **可复现** |

- 8/8 训练完成，无 OOM / NaN / 中断；峰值显存 1159–1373 MiB（RTX 3060 Laptop 6 GB）；
  iter P50/P95 ≈ 10–11 / 14–16 ms。
- T6a 结论：W-D 5-seed 极差 0.221 dB ≤ 0.5 → 可复现。
- 机器可读：`output/S1_1_static_baseline/summary_r2.json`
  （含 manifest_dedup / t6 / t7 块）。

---

## 3. T6 held-out 退化归因（强制阻塞项，已交付）

**结论：已定位主因 = 首轮 `densify_and_prune` 拓扑突变（iter600）。**

- 现象（正确窗口复现）：held-out PSNR iter500 见峰、iter600 突降
  （W-C −1.5~−2.3 dB，W-D ≈−1.2 dB），之后缓慢回升但回不到峰值。
- 对照实验（唯一变量 `--densify_until_iter 500`，即 500 后不再 densify）：
  - W-C：单调上升 **20.87 → 21.04 → 21.28**，跳变消失；
  - W-D：平台 **17.87 → 17.95 → 17.86**，跳变消失；
  - 点数全程不变（64978 / 65095），无 densify。
- 判据对照（Planner §7.11.12 已裁定措辞）：
  - H1 densification 过拟合 → **已定位（主因）**；
  - H2 单帧主导 / H3 LR 相位错配 → **已排除**（论证各自独立于 densify 开关）；
  - H4 初始化几何不足 → **未获支持/无法证实**（≠已排除：单变量 densify 对照
    无法把初始化几何因素与 densify 拓扑突变解耦）。
- 产物：`docs/stage1/heldout_degradation_analysis.md`、
  `output/S1_1_static_baseline/t6_densify_ablation.json`、
  `t6_existing_evidence.json`。

---

## 4. T7 held-out/初始化点云同刻泄漏

- 预注册选择：**RGB-only 泛化路径（option 1）**，实现 `exclude`（丢点云）与
  `neutral`（RGB 置灰）两种模式；因果切分（option 2）因窗口为交错 held-out 静态
  快照而拒绝。
- 新增 CLI：`--replay_holdout_cloud_mode {none,exclude,neutral}` + margin。
- 回归测试：`scripts/test_holdout_cloud_isolation.py`（纯函数，CPU）。
- 重跑对照（W-C/W-D seed0，唯一变量隔离模式）：
  - 隔离生效：exclude 每窗排除 64-66 个点云（18.6-19.1 万点）；neutral 同数量置灰。
  - held-out PSNR@1000：W-C 20.251 → exclude 20.388 (+0.14) / neutral 20.274 (+0.02)；
    W-D 17.301 → exclude 17.171 (−0.13) / neutral 17.268 (−0.03)。
  - **差异 ≤0.14 dB**：静态窗口的 held-out 帧对同刻点云敏感度低。
- 产物：`scripts/t7_run_holdout_rerun.py`、`output/S1_1_static_baseline/t7_holdout_rerun.json`。
- 范围声明：该证据只支持"两个 seed0 对照中同刻点云敏感度较低"，不能把 T5
  `mode=none` 的全部 seed 结果升级为 RGB-only 泛化；结论仍属**多传感器同窗辅助渲染**
  口径。

---

## 5. T8 离线 Scene API 恢复

- `scene/offline_scene.py` 保留原离线 `Scene`（getTrainCameras/getTestCameras/save/
  loaded_iter）；`scene/__init__.py` 同时导出 `Scene` + `CameraProvider` +
  `PointCloudProvider`。
- 回归：`scripts/test_offline_scene_api.py` —— 合成 Blender 数据集上 Scene 实例化 →
  train.py 10 iter → render.py 出图，全链路可用；SLAM 路径导入核验通过。
- [T10] 该测试已显式传 `--data_device cuda`，消除 `Custom device None` 警告。

---

## 6. T9 extend 优化器状态保留

- `GaussianModel.extend_xyz` 改为 `cat_tensors_to_optimizer` 就地追加：旧行
  exp_avg/exp_avg_sq 保留、新行零初始化、optimizer 对象与 LR 调度器连续、
  MaskedAdam 类保留；`PointCloudProvider._extend` 传入合并 training args。
- 回归：`scripts/test_extend_optimizer_state.py`。阶段 2 在线扩图前置条件满足。

---

## 7. T10/T11/T12（Planner 登记的非阻塞修正，均已交付）

- **T10**：`scripts/test_replay_manifest_dedup.py` docstring 与
  `docs/stage1/manifest_dedup_finding.md` §3 的 CUDA 依赖声明已修正（原"CPU 级，
  不依赖 CUDA"与实测不符；该测试经 `ReplayCameraProvider`/`Camera` 实际调用
  `.cuda()`）；`scripts/test_offline_scene_api.py` 显式 `--data_device cuda`
  消除警告。回归：`test_replay_manifest_dedup.py`、`test_offline_scene_api.py` PASS。
- **T11**：`docs/stage1/heldout_degradation_analysis.md` §1/§6 与
  `summary_r2.json` t6 块的 H4 措辞统一为"未获支持/无法证实（≠已排除）"并补充
  解耦性说明。H1 仍为已定位主因，H2/H3 仍为已排除。
- **T12**：`replay_bridge.py:ReplayRecorder` 新增 `fresh_session=True` 写侧保护
  （新会话截断旧 manifest）+ `_append_manifest` 会话内 `(type,idx)` 去重防御；
  新增 CPU 回归 `scripts/test_recorder_manifest_dedup.py`（PASS）。
  **下一次新录制会话启动的阻塞已解除。**

---

## 8. 回归测试汇总

| 测试 | 覆盖 | 状态 |
|---|---|---|
| `test_replay_manifest_dedup.py` | manifest 去重 + 窗口映射（CUDA 依赖） | PASS |
| `test_recorder_manifest_dedup.py` | T12 写侧去重保护（CPU） | PASS |
| `test_holdout_cloud_isolation.py` | T7 排除/中性化逻辑（CPU） | PASS |
| `test_extend_optimizer_state.py` | T9 optimizer state 连续性（CUDA） | PASS |
| `test_offline_scene_api.py` | T8 离线 train-render-view（CUDA） | PASS |
| `test_masked_adam.py` / `test_slam_cfg_persistence.py` / `test_recording_counters.py` | 既有回归 | PASS |

全部在本机（有 CUDA）执行 exit 0。无 GPU 环境下 `test_replay_manifest_dedup.py`
会抛 `RuntimeError`（已按 T10 声明，不再静默 PASS）；其余 CUDA 测试打印 SKIP。

---

## 9. 边界条件与剩余风险

1. **多传感器同窗辅助口径**：T5/T6a/T6/T7 的 held-out 数字未消除初始化点云同刻
   泄漏（T7 已量化其影响 ≤0.14 dB）；写入论文证据时只能作为"LiDAR/RGB-assisted
   online rendering"，不能作为纯 RGB 新视角泛化。
2. **manifest 去重策略**：读侧保留"最后一次出现"；写侧（T12）新会话截断旧 manifest，
   与现录制协议一致。
3. **T6 机制解释为推断**：iter600 跳变与 densify 首轮时间重合 + 开关对照是强证据，
   未做逐 Gaussian 可视化；H4 无法从该对照单独排除。
4. **环境**：RTX 3060 Laptop 6 GB；`run_003` 为公共 M3DGR Dynamic01.bag 的同 rig 录制。

---

## 10. 主要产物清单

```
docs/stage1/manifest_dedup_finding.md         # 关键发现
docs/stage1/heldout_degradation_analysis.md   # T6 归因
docs/stage1/s1_1_r2_summary_20260831.md       # 上一轮交付总结（保留）
scripts/test_replay_manifest_dedup.py         # manifest 去重 + 窗口映射
scripts/test_recorder_manifest_dedup.py       # T12 写侧去重
scripts/test_holdout_cloud_isolation.py       # T7 回归
scripts/test_extend_optimizer_state.py        # T9 回归
scripts/test_offline_scene_api.py             # T8 回归
scripts/t5_run_baseline.py / t6a_run_wd_seeds.py / t6_densify_ablation.py
scripts/t6_extract_t5_evidence.py / t7_run_holdout_rerun.py
scene/offline_scene.py                        # T8
output/S1_1_static_baseline/summary_r2.json   # 汇总（含 t6/t7/manifest 块）
output/S1_1_static_baseline/_pre_dedupfix_backup/  # 错位窗口旧产物（审计用）
```

git 提交：`df403a6`（T5 重跑/T6a/T6/T7/T8/T9 + manifest 去重）、`f932c14`（T10/T11/T12）。
