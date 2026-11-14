# GS-S1 报告（返修版）：评测相机链、学习趋势、同窗服务、候选边界

日期：2026-10-30（同轮只读返修，对应 `gs_service_s1_review.md` F1–F13 的 Planner 边界）。本轮未训练、未渲染、未探测 GPU、未访问 ROS/bag；未改生产代码、`plan.md`、`review.md`/审查报告、原始数据。以下计数沿用上版并可复算，撤回的表述在 §3/§4 说明。

## 0. 结论

1. **同一源记录的相机链一致**：40/40 评测相机与生产 ATS 记录的同一 RGB/odom 对在 w2c、四键缩放内参、记录号、header 时间、图像身份上一致；两次运行训练侧各 7 个同身份相机逐字段一致（浮点存储差 ≤1e-7）。这只证明"同一源记录 → 两侧共用构造路径"，不证明物理标定正确。
2. **主点遗漏是两侧共有的模型误差**：投影只用 FoV、主点固定图心，相对记录内参偏移 `+4.3989/+2.7666 px`（320×240）；训练与评测同向，因此不构成两侧错位，但两侧都偏离标定 K，影响未量化，不能因"两侧一致"排除。
3. **学习：误差有改善，收敛未验证**：同视图 4 对（循环序号，不是完成更新数）loss 下降、训练 PSNR 上升；样本太少，不能证明收敛，也不能排除地图增量与采样变化的影响。14.58 dB 不能判"未学习"或"已达上限"。
4. **服务**：表内计数闭合（465 完成、1413 选择、945 次 aux skip 循环）；**59.21 s 是对应 skip 的循环 wall，含锁等待与通用循环开销，不是门控耗时，也不能称可回收**。当前模块级计时不足以把 render/锁/IO/densify 精确排序。
5. **单点提案已撤回为待定**，不实施；下一方向按用户选择：**仅 CPU 主点投影支持核实**，不做渲染。

## 1. 评测相机链（结论不变，符号与内参汇总修正）

已通过项直接引用：PSNR 换算、固定 40 身份、同终点关联（GS-Q1 复算）；本轮不重做，也未重算 14.5808 dB。

| 检查 | 主运行 `service_runtime_r1` | 交叉 `kf_stop_gate` |
|---|---|---|
| 40 相机 vs 生产 ATS 对 max\|Δw2c\| | 8.88e-16 | 同（同一参考包） |
| 四键缩放内参 fx/fy/cx/cy 最大\|Δ\| | **0.0（四键取最大）** | 0.0 |
| RGB / odom 记录号不一致 | 0/40、0/40 | 0/40、0/40 |
| image_md5 / header 时间不一致 | 0/40、0.0 s | 0/40、0.0 s |
| 训练侧同身份相机可对照 | 7/40 | 7/40 |
| 该 7 台 max\|ΔR\| / max\|ΔT\| | 2.76e-8 / 9.70e-8 | 2.95e-8 / 2.74e-8 |
| fx/fy/cx/cy 差、尺寸、解码像素 | 0.0，320×240 一致，7/7 逐像素相等 | 同 |
| header_ts / odom_header_ts 差 | 0.0 / 0.0 s | 0.0 / 0.0 s |

- **符号约定（F1）**：manifest 存 `odom_header − rgb_header`，训练相机存 `sync_delta_sec = rgb_header − odom_header`（`utils/image_identity.py:95`）。同一例 ordinal 0：manifest `+0.020117759704589844 s`，训练 `−0.020117759704589844 s`；odom 记录号与 `odom_header_ts` 相同（本运行 7 例均满足 `manifest = −training`，含 2 例双方为 0）。上版把训练侧负号写成 manifest 值，已更正；配对本身未变，`slop=0.05 s`。
- **内参汇总（F2）**：`camera_chain.json` 已用当前脚本重新生成，删除旧的 raw-vs-scaled 混算字段（曾报 303.9 = 直接把 640×480 的 fy 与 320×240 相减），改为 `max_abs_intrinsic_4key_diff` 与 `per_key_intrinsic_max`（四键都进最大），并断言 `calib/scaled = 2.0` 不被混算。脚本与产物同源。
- **共有主点遗漏（F3）**：`utils/graphics_utils.py:51-71` 的投影左右/上下对称，`scene/cameras.py` 与光栅化设置均无主点字段；训练与评测共用该路径，故两侧同向偏离标定 K。**影响未量化**，不引用任何"平移 GT 的 PSNR"作为可达上界或扣分（那只是图像平移敏感性诊断，不是模型可达量）；不新增渲染来量化。0.5 px 像素中心/角点约定歧义留给下一轮 CPU 核实。
- **本轮未知**：33/40 身份没有该次运行的训练侧相机可比（只比到生产 ATS 对）；绝对 PSNR 对主点的敏感度未知。

## 2. 学习趋势（F9）

- 同视图 4 对（`view_uid` 相同，`loss_log` 抽样）：loss `−0.0152/−0.0273/−0.0221/−0.0152`，train PSNR `+0.53/+1.69/+1.75/+0.71 dB`。
- 这些 `iteration` 是**循环序号**（`train_slam.py:4333` 在门控之前自增，skip 周期也占号），不是有效完成更新数；因此只能说明"同视图重复采样时误差有改善"，不能证明收敛，也不能排除地图增量/采样变化的影响。
- 混合随机视角的逐迭代 loss 无单调趋势（前 100 均值 0.2114 vs 末 100 0.2126），不作为趋势或收敛依据。

## 3. 同窗服务与计时边界（F7/F8/F10/F11）

W 与分母沿用 GS-Q1：`[ready+5 s, finish)`，主运行 W=134.4512 s（短 0.418 s），有效完成 465（3.4585 iter/s），成熟 337、1 s 内首更新 6；交叉 W=134.4180 s，419（3.1171 iter/s），成熟 338、及时 7。

| 循环类别（主运行） | n | wall s | 占 W | mean ms | p50 | p90 | sel→terminal | terminal→next sel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 有效完成 | 464 | 74.47 | 55.4% | 160.5 | 143.5 | 243.8 | 101.8 | 58.7 |
| skip: aux unknown/future | 945 | 59.21 | 44.0% | 62.7 | 48.8 | 107.3 | 34.4 | 28.2 |
| skip: no_parameter_change | 3 | 0.59 | 0.4% | 196.0 | 169.5 | 237.9 | 118.8 | 77.3 |
| 未终结（窗口结束） | 1 | 0.11 | 0.1% | 113.9 | – | – | 113.9 | 0.0 |
| 无 selected 边界残留 | – | 0.065 | 0.05% | – | – | – | – | – |

交叉运行同构：有效完成 418/67.93 s（50.5%）；aux skip 958/65.53 s（48.8%）。表的加总闭合到 W。

- **口径（F7）**：skip 行是"终止事件为 skip"的循环。`sel→skip` 半段含 `gaussians_lock` 获取等待与内存门控，`skip→next sel` 半段含循环后续（`iteration+=1`、poll、resources、deadline 检查等，完成周期同样支付）。三段都**未单独计时**（本运行 `enable_render_breakdown=false`，无 `[LOCK_PROFILE]`/`[TIMING_SUB]`），所以 59.21 s 不能称为门控自身耗时，也不能称为可回收时间。
- **撤回的覆盖率数字（F8/F10）**：上版"iter_time 39.84 s = 29.6% of W"的分子是整次运行样本、未按 step 对齐 W，已撤回；"loss_log 抽样 113.1 ms × 464 ≈ 52.60 s = 39.1% of W / 未覆盖 60.9%"是把抽样外推为 W 精确值，已撤回（`loss_log` 为全运行抽样、只在完成时写入）。`fps_log` 的 140 s 窗口与 W 不同，仅作整次运行独立参考，不与 W 比较，也不除以 W。**当前结论只到：模块级计时不足，无法在 render/锁/IO/densify 之间精确排序。**
- **组件均值（抽样，非 W 总量）**：`render_loss 61.5 ms`、`optimizer_step 44.5 ms`、`backward 5.1 ms`、`densify 1.9 ms`、`iter_total 113.1 ms`（40 行）。`optimizer_step_sec` 覆盖到 `cuda_event_synchronize` 之后，含 GPU 等待，不能称纯 GPU 耗时；这些是抽样均值，不外推为 W 覆盖。
- **465 vs 464（F11）**：事件级确认，主运行有且仅有 1 个完成周期其 `selected` 落在 W 之前——`rgb:180`，selected 早于 t0 `106.090 ms`，完成晚于 t0 `15.012 ms`；该完成计入 465，但不产生 W 内的 selected 边界，故周期表为 464。交叉运行为 `rgb:172`（完成晚于 t0 `78.307 ms`）。
- **skip 损失规模**：945 次 skip 对应 218 个不同帧；215 个成熟未完成中 205 个是"被选后全部 aux skip"（881 次），10 个 A 类全部在窗口最后 8.1 s 接纳（机会不足）。465 个完成落在 126 个不同帧上。这说明书面上有较多整步 skip 损失，但**门控自身耗时与可恢复量未知**。

## 4. 单点候选的边界（F6/F12/F13；本轮不实施、不定案）

- **状态**：`drop_depth_continue_rgb` 仍是**候选**，未获准实施。代码路径存在（`train_slam.py` `_aux_depth_call_decision` 509–546、调用 4567–4600、开关 6280–6284，默认 `skip`），但收益与服务效果**未知**：启用后耗时、完整耗时结构和选帧序列都会改变，旧 `first_selected`/接收时延不能当新策略的反事实；不给出任何精确收益或"上界"，也不宣称能或不能达到 95% 服务门。
- **验证设计（若日后重启）**：必须是同代码、同输入、同预算的 OFF/ON 一对，并在同一窗口内比较；历史 14.58 dB 只是旧 OFF 读数，不能作为新 ON 的控制。
- **深度消费点未闭合（F13）**：主训练路径使用 call-local 视图（`train_slam.py:4749-4756`、`:4904`），但 `_dynamic_order_live_render`（约 `:3996-4035`）读取共享 `camera.lidar_depth`/`lidar_depth_dt`；该路径仅在 `--dynamic_order_live` 打开时生效，N0 当前未开启（`slam_cfg.json` 无该键）。这是**其他组合**的风险，不是本次 N0 已消费 unknown 证据；恢复提案前应先隔离或修正该共享读取（fail-fast 或改局部视图），本轮不改生产守卫。
- **原因表述（F12）**：R4 事件记录的 cloud 原因是 `unknown_provenance` / `source_association_status=unknown`（1538 条）；`missing bag record provenance` 是 `utils/tmr_boundary.py` 分类器的返回文本，未落盘，属代码推断。重复 header（cloud 5859 条 / 4113 唯一 / 1432 组 / 3178 条）到 skip 的链条仍是机制级推断；本轮不重算旧 KF-D 数字。

## 5. 下一方向（用户已选，仅 CPU）

**主点投影支持核实（CPU，无渲染）**：确认光栅化内核的 `ndc2pix`/`compute_transmat` 能否消费非对称投影（left/right/top/bottom 由 `cx,cy,fx,fy,W,H` 推出），以及 `tanfovx/tanfovy` 的其他用途是否依赖对称假设；顺带确认 0.5 px 像素中心/角点约定。仅用 numpy/已存字段做单点断言，不跑 GPU、不渲染、不改生产代码。

与本方向相关的既有事实：`service_runtime_r1` 旧终点**没有 checkpoint**（GS-Q1 已复核），因此不能用"该现有 checkpoint 做 40 图配对渲染"；131.1 s 诊断 checkpoint 也不是 139.2 s 旧终点。具体实现计划由 Planner 写入 `plan.md`，本报告不排运行。

## 6. 未知与边界

- 评测：33/40 无训练侧对照；主点共有偏离的影响未量化；SSIM 与同终点渲染仍缺。
- 服务：门控与锁等待不可分离；计时为模块级抽样，不能精确排序；两次窗口都不完整（短 0.418/0.451 s）。
- 结论仅限 Dynamic01 N0 该在线配置；未训练、未渲染、未探测 GPU；未 stage/commit/reset/checkout。

## 7. 产物

- 本报告；脚本 `scripts/gs_s1_check_cameras.py`、`scripts/gs_s1_service_window.py`（两者产物本轮重新生成）。
- `output/s6/gs_service_s1/analysis/{camera_chain.json,service_window.json,cycle_table.md}`；表由 `revision1/make_cycle_table.py` 生成。
- 返修前副本 `output/s6/gs_service_s1/revision1/before/`；上一版补丁 `first_task.patch`；本轮增量 `revision1/fix.patch`；最终 `task.patch` 仍相对最初 dirty 基线。
