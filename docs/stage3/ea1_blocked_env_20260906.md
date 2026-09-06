# E-A1 实验状态记录（2026-09-06）

**任务**：plan.md §9.15 阶段 2 + §9.13.1 例外裁定 → E-A1（YOLOv8 语义路径完整实验）
**协议**：`docs/stage3/ea1_protocol.md`（已预注册提交，判定线冻结代码 `e362eda`）
**状态**：**BLOCKED（环境）** —— GPU 系统级挂死，等待用户重启/驱动卸载重载后恢复执行

## 1. 已完成

- 预注册协议（含强制项 1--4、通过线 P≥0.3∧R≥0.5∧voxelP≥0.15、失败线 P<0.25∨R<0.3）
- `scripts/ea1_run.py`（150 帧 YOLO → bbox→mask 双变体（dil5/dil0）→ S3_D01_train
  iter1000 残差 → combined → 2D/edge 评估 → 强制项 1-3）
- `scripts/ea1_run_voxel.py`（combined_d5 → DynamicVoxelMap(0.1/3hits/max_age1.0/
  unordered) → LRRU dense 反投影（E-B1 遗留产物只读复用）→ t4_eval_voxel_pr）
- `scripts/eb1_eval_edge.py`（R1 口径恢复；内容与 C-B1-3-R1 一致）

## 2. 阻塞根因（证据）

- `nvidia-smi` 正常；`torch.cuda.is_available()=False`、`device_count()=1`、
  cudaInit 抛 `RuntimeError: CUDA unknown error`（gs_env torch 2.7.1+cu118 与 lrru
  torch 1.7.1 均复现，排除单个环境问题）
- `dmesg`：`NVRM: Xid (PCI:0000:01:00): 31 ... MMU Fault: ENGINE HOST2
  HUBCLIENT_ESC faulted`（约 2026-09-05 产生；`up 6 days`, Xid 31 为 MMU 错误页，
  计算上下文被挂死并被驱动遗留）
- 无 root：`sudo` 需密码；agent 无法自愈

## 3. 恢复步骤（用户执行其一）

1. 重启笔记本（推荐）；或
2. root 下 `sudo rmmod nvidia_uvm && sudo modprobe nvidia_uvm`
   （如仍有残留 rmmod nvidia_drm nvidia_modeset nvidia 后重新 modprobe）

## 4. 恢复后验证与执行命令

```bash
conda run -n gs_env python -u -c "import torch; print(torch.cuda.is_available())"   # 期望 True
conda run --no-capture-output -n gs_env python -B scripts/ea1_run.py                 # 主流水线 (~5 min)
conda run --no-capture-output -n gs_env python -B scripts/ea1_run_voxel.py          # 体素 (~1 min)
conda run -n gs_env python -B scripts/t4_eval_voxel_pr.py \
  --voxel_map output/ea1/voxel_map_ea1.pkl \
  --labels output/stage3_annotation/frames --out output/ea1/voxel_pr_ea1.json
# 若 CUDA 仍不可用：重复步骤 2 或重启
```

## 5. 约束提醒

- 判定线冻结于 `e362eda`，不得因结果调整；
- R-A1-PILOT 仍是"字面失败"记录（例外的是一次性放行本实验，不改判）；
- 失败线（P<0.25 ∨ R<0.3）触发即转 R-A2-PILOT 光流，无二次例外。
