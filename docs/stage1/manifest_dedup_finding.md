# run_003 manifest 重复条目与 T5/T6a 窗口错位（关键发现，2026-08-31）

## 1. 现象

复跑 T7 时发现 `ReplayCameraProvider` 的窗口选择与实际注册窗口不符：

| 注册窗口（T3/T4） | 实际 T5/T6a 训练的 replay_index | held-out 应为 | 实际 held-out |
|---|---|---|---|
| W-C = run_003 kf201–232 | **100–116** | 208, 216, 224, 232 | **104, 108, 112, 116** |
| W-D = run_003 kf440–471 | **220–235** | 447, 455, 463, 471 | **223, 227, 231, 235** |

证据：

- `output/S1_1_static_baseline/W-C_seed0/eval_ssim_lpips_iter1000.json` 的
  `test.per_cam` 名称是 `frame_000104/108/112/116`（而非 208/216/224/232）；
  `W-D_seed0` 是 `frame_000223/227/231/235`（而非 447/455/463/471）。
- `t3_register_wc_wd.py` / `t4_split_geometry.py` / `t0_run_coverage.py` 都直接
  读取 `keyframes/` 目录下的 npz 文件（按文件索引），因此**窗口注册与门控数值
  是正确的**；错位只发生在 `train_slam.py` → `ReplayCameraProvider`（按
  manifest 位置切片）。

## 2. 根因

`run_003/manifest.jsonl` 共有 **10107 行**，但磁盘上只有 609 个 keyframe 和
6913 个 pointcloud 文件。manifest 内 (idx, type) 有重复：

- keyframe 条目 1189 条（唯一 609，重复 580）
- pointcloud 条目 8918 条（唯一 6913，重复 2005）

原因是 `ReplayRecorder`（`replay_bridge.py`）以 append 模式写
`manifest.jsonl`，且录制会话被重新启动过（protocol 中的
`已删除后重录` 只清理了 npz，未清 manifest，或清得不彻底）。于是同一个
idx 的文件被第二遍覆盖，但第一遍的 manifest 条目仍保留。

`_load_manifest` 原先不做去重，`ReplayCameraProvider._load` 又按
`keyframe_records[start_keyframe:]` 做**位置切片**，导致
`--replay_start_keyframe 201` 实际取到列表第 201 个条目 ≈ kf100。

## 3. 修复

`replay_bridge.py:_load_manifest` 增加按 `(idx, type)` 去重（保留最后一次
出现的条目，即磁盘上第二遍录制的结果），再按 idx/type 排序。修复后：

```
W-C start 201 -> train 201..231, held-out [208, 216, 224, 232]
W-D start 440 -> train 440..470, held-out [447, 455, 463, 471]
```

回归测试：`scripts/test_replay_manifest_dedup.py`。**注意：该测试经
`ReplayCameraProvider` 构造 `Camera` 对象并读取 keyframes 的 `lidar_depth`
（内部调用 `.cuda()`），因此需要 CUDA；在无 GPU 机器上会抛
`RuntimeError: No CUDA GPUs are available`，不是静默 PASS。

## 4. 影响

- **T5/T6a 的 held-out PSNR/SSIM/LPIPS、seed 极差与可复现性判定全部作废**：
  它们是对错误帧（100–116 / 220–235）训练的，且这些帧未经验证是否属于
  用户确认的静态段。`summary_r2.json` 的 W-C/W-D 数字**不得**写入
  `docs/paper_evidence.md`。
- 窗口注册（T3/T4）基于 keyframe 文件索引，不受影响，仍然有效。
- 修复后必须在正确窗口上**重跑** T5/T6a/T6/T7 全部数值。

## 5. 处置

- 旧产物保留在 `output/S1_1_static_baseline/_pre_dedupfix_backup/`，
  `summary_r2.json` 备份为 `summary_r2_pre_dedupfix.json`。
- 新结果写入原位（W-C_seed{0,1,2}、W-D_seed{0,1,2,4,5}），并重算
  `summary_r2.json`。
