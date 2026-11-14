# GS-B1 审查证据

本目录只包含独立 Reviewer 的只读 CPU 复算，不修改 `output/s6/gs_budget_b1/` 的原始产物。

- `recompute_b1.json`：从现有 R4 `events.jsonl`、`endpoint_eval/per_image.csv`、`inputs/frozen_eval_manifest.json`、Q4 `per_camera.csv`/`camera_manifest.json`、fixed-40 manifest、`identity_split.json`、`pair_live.jsonl`、S4 `ctl_s0` 账本和 `SHA256SUMS.txt` 独立聚合的关键计数、每帧更新、末段预算、质量配对、冻结身份、split/泄漏检查和重跑记录；`closeout` 字段记录 2026-11-02 文档返修关闭时的当前 hash、368/368 SHA、354 个旧 raw 条目 0 changed/0 missing 和残余说明。
- `recompute_b1.py`：独立 CPU 复算脚本（未使用 torch/CUDA/ROS/bag，未调用 `torch.load`）；只读现有产物，重跑会重写 `recompute_b1.json`，不写 `output/s6/gs_budget_b1/`。

裁定与需修正项见 [`../gs_budget_b1_review.md`](../gs_budget_b1_review.md)。
