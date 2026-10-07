# E-S6-R3 T-S6-R3-Q1 序贯评测实现交付（代码/工具就绪，正式 run 未执行）

**状态**：实现完成（2026-10-07），门控默认 OFF；**正式 run 未执行**（待用户执行
calibration 标注与 M-detector 安装/校准；见 §6）。
**依据**：plan.md §12.8.12（Q1 预注册，Planner 冻结 2026-10-07）+ §12.8.11.3 拆分路线 +
§12.8.11.4 标注范围 + review 点名的四项（顺序 / uid 映射 / 检查点 / 预算）。
**性质**：只新增门控评测代码与工具，**不改训练语义 / loss / densify / 相机几何 /
采样分布 / `test_every`**；不改判 H6、不重开阶段 6、不解锁阶段 7、不入 `paper_evidence.md`。

## 0. 交付物

| 交付物 | 路径 | 状态 |
|---|---|---|
| 序贯评测核心（tracker + 归档 + 掩膜契约） | `utils/prequential_eval.py` | 完成 |
| 主循环挂点 + 门控 + uid 映射归档 | `train_slam.py`（`--prequential_*`） | 完成 |
| 在线 runner 透传/归档 | `scripts/s6_run_online.py` | 完成 |
| 顺序 + 唯一性验收测试（验收 1/2 唯一依据） | `scripts/test_prequential_order.py` | 通过 |
| M-detector 六项接口冻结（文档） | `docs/stage6/s6_r3q1_mdetector_interface.md` | 完成 |
| 六项接口冻结版掩膜生成脚本 | `scripts/s6_mdetector_mask_pack.py`（`--selftest` 通过） | 完成 |
| calibration 子集标注工具（export/convert/validate + 模板） | `scripts/s6_calibration_annotation.py` | 完成 |
| calibration 标注包（21 帧，用户执行标注） | `docs/stage6/s6_r3q1_calibration_pack/` | 已生成 |
| uid 映射完整性校验脚本（验收 3） | `scripts/s6_verify_prequential_uid_map.py` | 完成 |
| smoke 原始产物 + 开销对照 | `docs/stage6/s6_r3q1_smoke_raw_results/` | 已归档 |
| 正式报告（run 后填写） | `docs/stage6/e_s6_r3_q1_report.md` | **未创建**（无 run 数据） |

---

## 1. 序贯评测实现（顺序 / 唯一性 / 键 / 检查点 / 预算）

### 1.1 挂点与顺序（review 第 1 项）

- 挂点：`train_slam.py` 主循环，`viewpoint_cam = viewpoint_stack.pop(...)` 之后、
  训练 `render(viewpoint_cam, gaussians, pipe, background, ...)` 之前，且与采样逻辑
  完全解耦（`test_prequential_order.py::test_hook_placement_static` 逐行断言：
  hook 唯一出现、位于最近一次 `pop` 之后、训练 render 之前、hook 行不含 `pop`）。
- 语义：帧**第一次**被选为训练视角时，**先评测、后训练**；帧随后照常进入本次训练迭代。
- 实现：`PrequentialEvaluator.run(cam, iteration)` 每次选择都调用；内部
  `PrequentialTracker.needs_evaluation(uid)` 保证只评测一次，重复选择只记 train 事件。
- **采样分布不变**：hook 不读写 `viewpoint_stack`，不消耗 RNG；评测 render 在
  `torch.no_grad()` + `gaussians_lock` 内只读地图。

### 1.2 键与 uid 映射（review 第 2 项）

- 键 = 当次 run 的 `cam.uid`（不依赖跨 run 稳定）。
- 归档 `prequential_uid_map.csv`：`uid, split, header_ts, ts, lidar_cloud_ts,
  replay_index, image_md5, image_name, first_eval_iteration, first_eval_seq`。
  `image_md5` 由 `cam.original_image` 重算 uint8 后取 MD5（与 Q0 探针 `kf['image']`
  同构）；live run 可与 `frame_identity_probe.jsonl` 逐帧核对
  （`scripts/s6_verify_prequential_uid_map.py`，smoke 已在 replay manifest 上验证
  28/28 一致）。

### 1.3 检查点与预算（review 第 3/4 项）

- 帧级：每次触发一行 `prequential_eval.csv`，含 `iteration / seq / window_index /
  uid / header_ts / lidar_cloud_ts / image_md5 / psnr_full / l1_full /
  psnr_static / psnr_dynamic / n_dynamic_pixels / n_unknown_pixels /
  n_total_pixels / n_static_pixels / mask_source / mask_found / eval_ms`。
- 窗口级：每 `--prequential_window_size`（默认 **32** = 训练窗口大小，冻结）输出
  `prequential_window_summary.csv`：`psnr_full_median/p10/min/max`、static/dynamic 中位、
  动态/未知像素合计、`complete`（残窗 0）。
- 预算：`prequential_uid_map_summary.json` 记 `iterations_budget`（`opt.iterations`）、
  `completed_iterations`、`per_keyframe_budget`（每关键帧 1 次 render 评测）、
  `n_evaluated / n_trained / order_violations / duplicate_evaluations`。
- **既有 `test_iterations` 永久留出评测保持不变**（诊断口径），序贯表独立 CSV。

### 1.4 门控与默认 OFF 回归（验收 8）

- CLI：`--prequential_eval`（store_true，默认 **False**）、`--prequential_window_size`、
  `--prequential_csv`、`--prequential_uid_map_csv`、`--prequential_window_csv`、
  `--prequential_mask_dir`、`--prequential_run_id`。
- 默认路径：不构造 evaluator、不创建任何文件、不额外 render；AST 测试断言默认 False
  （`test_prequential_order.py`）。
- 回归证据：配对 smoke 的 OFF 臂（`train_control.log`）与既有离线 replay 训练一致
  （`Training complete`、无新增日志/文件）。

---

## 2. 拆分路线落地（§12.8.11.3）

| 指标 | 路径 | 实现 |
|---|---|---|
| `PSNR_full`（序贯） | live（`--prequential_eval`，无 mask_dir） | `mask_found=0`，static/dynamic 留空，只出 `psnr_full` |
| `PSNR_static` / `PSNR_dynamic` / `PSNR_full` | 固定 replay（`--prequential_mask_dir`） | 三列 + `n_unknown_pixels` 单列 |

三列定义（冻结）：
- `PSNR_static`：仅 mask=0 像素（动态与未知**均排除**）；
- `PSNR_dynamic`：仅 mask=1 像素；
- `PSNR_full`：全帧；
- `n_unknown_pixels / n_total_pixels` 单独输出，**绝不计入 static 分母**
  （`scripts/test_prequential_order.py::test_three_column_math` 断言 static=inf /
  dynamic=0 dB 的构造例，未知像素不污染 static）。

---

## 3. M-detector 六项接口冻结（§12.8.12.4）

- 文档：`docs/stage6/s6_r3q1_mdetector_interface.md`——逐项给出冻结值：
  motion 定义（commit `0645dabe` + MID-360 config，不改写标签）、时间对齐
  （最近 LiDAR 帧，`|dt| ≤ 0.05 s`，超限整幅 unknown）、坐标变换
  （`T_lidar_camera` from `config/pinhole_m3dgr.yaml`，z>0.3 m）、z-buffer
  （最近点胜出；同像素标签不同且 `|Δz| ≤ 0.10 m` → unknown）、缺失像素有效域
  （无投影 → unknown，不进 static 分母）、body frame 对齐（FAST-LIVO2 HEAD
  `b145cbdd…`；无 `/cloud_registered_body` 时由 world+odom 派生并归档）。
- 脚本：`scripts/s6_mdetector_mask_pack.py`——输入 M-detector 逐 LiDAR 帧
  `{stamp, xyz(body), labels}`，输出 3 类掩膜包 `masks/kf{uid:06d}.png` +
  `per_frame/*.json` + `mask_pack_meta.json`（含 calib SHA256、逐帧掩膜 SHA256、
  unknown 占比）；`--selftest` 覆盖 dynamic/static/遮挡歧义/未覆盖像素与
  no_lidar_frame 五种情形，已通过。
- **非循环性**：掩膜来源仅 M-detector（+人工 calibration 校准），无系统自产掩膜。
- **边界**：M-detector 本体未安装/未运行；六项接口仅冻结「输出→3 类掩膜」后处理契约。

---

## 4. calibration 标注工具与包（§12.8.12.5 / W-4）

- 工具：`scripts/s6_calibration_annotation.py`
  - `export`：从 W-1 候选 CSV 取 `role_proposed=calibration` 帧，导出 PNG
    （240×320）+ `frames_manifest.csv` + `annotation_record_template.csv` + `README.md`；
  - `convert`：labelme JSON → 3 类掩膜（`dynamic/dynamic_human`→1，`unknown`→2，其余 0），
    校验取值 ⊆ {0,1,2}，输出 `converted_records.csv` 与 SHA256；
  - `validate`：完整性/尺寸/取值/SHA256 复核，输出 `validation.json`。
- 已生成：`docs/stage6/s6_r3q1_calibration_pack/`——**21 帧**（incremental
  calibration 子集：uid 7,31,…,487），用户按包内 `README.md` 用 labelme 标注；
  acceptance 帧（40 帧）**延后**，不得与 calibration 混用。
- 记录模板字段：annotator / date / labelme_json / mask_path / dynamic_pixels /
  unknown_pixels / mask_sha256 / notes。

---

## 5. 验证结果（本次交付已获得）

| 验收项 | 证据 | 结果 |
|---|---|---|
| 1 顺序正确性 | `scripts/test_prequential_order.py`：tracker 契约 + 真实 evaluator 模拟循环 + train_slam 挂点逐行检查 | ✅ |
| 2 唯一性 | 同上：`n_evaluated == n_frames_seen`、重复评测/先训后评抛错；smoke 28/28 | ✅ |
| 3 映射完整性 | `s6_verify_prequential_uid_map.py`：smoke uid map vs replay manifest 28/28（header_ts 原值 + image_md5） | ✅（replay 路径；live 待 run） |
| 4 三列产出 | 三列数学测试通过；smoke 为 full-only（无掩膜）；三列真实产出待校准后 replay run | ⏳ |
| 8 门控默认 OFF | AST 默认 False + OFF 臂配对 run 正常 | ✅ |
| 6 开销合规 | smoke 配对：Δiter_ms **+0.7 ms** ✓、Δwall **+0.13 s** ✓、ΔFPS **−2.55 Hz ✗（短程超线，待 ≥60 s 稳态重测）** | ⏳ 待正式 run |
| 7 多 run / 5 非循环 / 9 停止条件 | 待正式 run 与检测器校准 | ⏳ |

**smoke 摘要**（`docs/stage6/s6_r3q1_smoke_raw_results/`）：200 iters、32 关键帧、
seed=0、full-only；`evaluated=28 trained=28`、事件 228、`order_violations=[]`、
`duplicate_evaluations=[]`；eval_ms 中位 2.54 ms（首帧 32.8 ms 冷启动）；
窗口汇总 3 完整 + 1 残窗；开销对照见 `overhead_comparison.json`。

---

## 6. 未完成项与用户动作（正式 run 前置）

1. **用户标注 calibration 包**（21 帧，`s6_r3q1_calibration_pack/`；预估 10–20 min）→
   agent 运行 `convert`/`validate` 生成掩膜包。
2. **M-detector 安装/运行/校准**（决策 3 已裁定为首选，但仍是未安装候选）：按六项
   冻结接口运行 `s6_mdetector_mask_pack.py`，与人工 calibration 掩膜做 P/R/IoU 校准；
   未覆盖像素保持 unknown。
3. **正式 run（≥2 独立 run）**：
   - live：`scripts/s6_run_online.py --prequential-eval ...`（`PSNR_full`；建议同时
     `--frame-identity-probe` 以便验收 3 的 uid 映射与探针交叉核对）；
   - replay：`--derived-bag output/s6_iso/derived_w1.bag --no-livo --prequential-eval
     --prequential-mask-dir <校准后掩膜包>`（三列 + unknown；只能称「固定前端输出下的
     后端动态质量」）；
   - 两路径训练配置/seed 集合/窗口/触发规则一致；`test_iterations` 诊断口径保留。
4. 正式 run 后创建 `docs/stage6/e_s6_r3_q1_report.md`，报告：
   - 序贯 vs 永久留出差异（反事实 7/8：差异小 → 停止把口径当解释；差异不足 → 另行归因）；
   - 开销三项按 §O4b 口径（本 smoke 的 ΔFPS 短程超线**不得**外推）；
   - seed 间相对差 >10% → 按停止条件降级描述性；
   - 三列 + unknown 单列 + 训练预算三要素（迭代数/每帧预算/评测迭代号）。

---

## 7. 边界与状态

- 本交付不含正式 run 结果，不声称任何质量/遗忘/开销结论；smoke 仅为机制验证。
- 不改训练语义/采样分布/`test_every`；不新增逐迭代 synchronize/CUDA event；
  不改 FAST-LIVO2 前端；M-detector 未安装。
- 本交付不改变 H6（NOT PASSED）/阶段 6（已关闭未通过）/阶段 7（不解锁）；
  不入 `paper_evidence.md`。

## 8. 文件哈希（本交付关键文件）

| 文件 | sha256 |
|---|---|
| `utils/prequential_eval.py` | `82e29077a05d8f2c8c9075cd8a525c6db20712e739939332c1df956f5c166bdb` |
| `scripts/test_prequential_order.py` | `a92f7302b2bb556f5fd1953923e39d8ed06d6bffdd1a582bb4bc48be2a1702dc` |
| `scripts/s6_mdetector_mask_pack.py` | `d9192207563933fb02350a3b07ff56c7f6328a113392719f1fdc5df5ce359e3c` |
| `scripts/s6_calibration_annotation.py` | `be7f49e2b2ba01c2345c4710a473df902389a4f241cb32c7c8f541406aab6922` |
| `scripts/s6_verify_prequential_uid_map.py` | `ddface1cd190e5b3125a905c151b0b9739fd3d1561de2042d2f4bbb0e0c0a149` |
| `docs/stage6/s6_r3q1_mdetector_interface.md` | `0295fe17d315b72c807d4977280b148f697b4875cbf60bb10e7284d3e1b61200` |
| calibration pack export meta | `5ee8feab145e695173e0f36b54ec85694c04e953a04f03b8406b4757930a77ea` |
| smoke 文件哈希 | 见 `s6_r3q1_smoke_raw_results/overhead_comparison.json` 的 `sha256` 字段 |
