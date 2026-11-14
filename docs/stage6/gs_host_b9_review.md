# GS-B9 独立审查（Haiku 5.5，safe-mode，四项范围）

- 审查对象：`docs/stage6/gs_host_b9_report.md`、`output/s6/gs_host_b9/`（两 ON）、复用 B8 OFF。
- 审查范围：仅四项——数值复算、OFF 等价/复用条件、数据泄漏、分母检查。不审旧阶段，不扩审。
- 手段：只读 CPU 分析。未 GPU、未训练、未渲染、未新 profile、未安装、未联网、未新增 hash 设施、
  未 Git 操作、未另派代理；5892 文件冻结 hash 未重算，复用既有 `runtime_source_sha.json`。
- 复算文件：`output/s6/gs_host_b9/review/b9_recompute.json`（本文件全部数值由原始
  `r4/events.jsonl`、`endpoint_eval/per_image.csv`、`model/slam_cfg.json`、`prune_log.csv`、
  `merge_log.csv` 独立重算，未读 `b9_analysis.json` 的结论字段作为输入）。

## 0. 总裁定

| 项 | 裁定 | 依据 |
|---|---|---|
| 速度（≥35%，逐 seed） | **通过** | 复算 19.284865/12.643000 = +52.5339%；19.093033/12.596688 = +51.5718% |
| 规模（12–17 万，逐 seed） | **通过** | 终点 135,519（iter 3089）、124,358（iter 3058） |
| 质量（四项 Δ ≥ −2s 门，逐 seed） | **未通过** | seed0 fixed40 SSIM 退化；seed1 fixed40 PSNR+SSIM 退化 |
| 三类全满足 | **不成立** | 质量类逐 seed 未全过 → 不登记可用高速候选，B1 与生产默认不改 |

四项审查（数值复算 / OFF 等价与复用 / 数据泄漏 / 分母）本身**未发现阻断性错误**；报告中有 3 处
需澄清/收窄的表述（见 §5），均不改变上述裁定。速度与规模成功保留，质量失败不改判。

## 1. 数值复算

### 1.1 速度：W 分子/分母逐臂重算

W = ready+5 s 至 min(deadline, run_end, measurement_stop)；分子 = W 内唯一 `step_token`，
且 `completion_evidence=cuda_event_synchronize`、`finite_loss=true`、`effective_gradient=true`。
我用与 `gs_b8_analyze._common_completion` 相同语义**从事件流独立实现**，未调用其函数。

| 臂 | ready→finish | W 秒 | 分子（唯一完成） | iter/s | 全程 common 完成数（含 W 外） |
|---|---|---:|---:|---:|---:|
| seed0 ON | 1 ready / 1 deadline / 1 stop | 154.629033028 | 2982 | 19.284864825223497 | 3072 |
| seed0 OFF | 同上 | 154.551930369 | 1954 | 12.642999639892775 | 2033 |
| seed1 ON | 同上 | 154.611374541 | 2952 | 19.09303250659081 | 3041 |
| seed1 OFF | 同上 | 154.643822935 | 1948 | 12.596688073462750 | 2028 |

- 四臂 `window_complete=false`：finish 由 `measurement_stop` 早于 `common_deadline_ns`
  （154.55–154.64 s vs deadline 160 s），与 plan 的 margin 0.5 s 及 W 定义一致；不是截断错误，
  但不能把 W 外推成 160 s。
- 相对增益：seed0 +0.5253393，seed1 +0.5157184，均 ≥ 0.35，与报告 +52.53%/+51.57% 一致（四位小数内）。
- ON 的 `parameter_change_verified=false`、`audit_mode=light`、`changed=None`（3,072/3,072 行），
  即 light **不证明参数 byte 改变**；OFF 仍为 `strict_byte_digest`。报告未混淆，此项正确。
- OFF 计数分三层，不可混称：
  1. **W 内 credited（`changed=True`）** = 1954/1948 —— 这是 rate 的分子；
  2. **全程 credited（`changed=True`）** = 2033/2028（含 W 外）；
  3. **strict receipt 总数** = 2048/2043 = 全程 credited 2033/2028 **+ 15 次
     `no_parameter_change`（`changed=False`、`effective_gradient=false`）**。
  2048/2043 **不是** `changed=True` 的次数，也不进 rate 分子。B8 review 的 2048/2043 与本层一致，不重算。

### 1.2 质量：逐图配对重算（不重定门）

输入为各臂 `endpoint_eval/per_image.csv`，键 `image_md5 + round(source_time,6)`；
逐图 Δ=ON−OFF，取集合均值；门取 `b4_noise_gate.json` 全精度。

| seed | 集合 | ΔPSNR | ΔSSIM | PSNR 门 | SSIM 门 | 判定 |
|---|---|---:|---:|---:|---:|---|
| 0 | fixed40 | −0.181877094629 | **−0.016129162908** | 0.446203 | 0.010494 | PSNR 门内 / **SSIM 退化** |
| 0 | 末段98 | −0.504764435420 | −0.016300201720 | 1.358365 | 0.041235 | 均门内 |
| 1 | fixed40 | **−0.948294385844** | **−0.045332175493** | 0.446203 | 0.010494 | **PSNR+SSIM 均退化** |
| 1 | 末段98 | −0.875483366519 | −0.037280125886 | 1.358365 | 0.041235 | 均门内 |
| 0 | 尾43（诊断） | −0.08672 | −0.010737 | 0.698864 | 0.033281 | 诊断门内 |
| 1 | 尾43（诊断） | −0.369233 | −0.023162 | 0.698864 | 0.033281 | 诊断门内 |

- 与报告 8 个 Δ 全部一致（末位差 ≤1e-12，仅浮点求和顺序差）。
- 无任何指标超正门 → 无质量收益可登记，与报告一致。
- 附加核对：各臂 138 行的 `psnr` 与由 `sse_rgb/n_elements` 重算的
  −10·log10(max(sse/n,1e-12)) 完全一致（最大误差 0）；四臂 138 个身份键集合彼此相同；
  40/98 身份集合与冻结清单逐条相同（40 与 98 交叠 0）。度量链（clamp→RGB 全元素 MSE→PSNR→集合均值）
  在产出的 CSV 内自洽。
- seed0 fixed40 SSIM 单指标超门、seed1 双指标超门，即"质量未全过"；不能因速度成立而改判，
  也不把只有 SSIM 超门说成"整体质量崩塌"——末段 98 四项均在门内，报告的"质量类失败"表述粒度合适。

### 1.3 规模

| seed | checkpoint | iter | n_gaussians | 允许 | 判定 |
|---|---|---:|---:|---|---|
| 0 | terminal_003089.pth | 3089 | 135,519 | 120k–170k | 通过 |
| 1 | terminal_003058.pth | 3058 | 124,358 | 120k–170k | 通过 |

n 取自 `endpoint_eval/summary.json.checkpoint.n_gaussians`，来源为 `gs_b1_eval_render.py:242`
的 `gaussians.get_xyz.shape[0]`（恢复后的终点模型），非 `fps_log` 采样，来源正确。
seed1 低于 13 万目标但仍在批准范围，不构成失败，报告未扫档、未另选时点，符合 §12.8.58。

## 2. OFF 等价/复用条件

### 2.1 源码同源

两 seed 的 ON/OFF `runtime_source_sha.json` 11 个文件哈希**完全相同**，
`repo_root`、`pythonpath`、`import_resolution` 亦相同（均为 `output/s6/gs_host_b8/source/repo`）。
ON attempt 的 `prepare.json.train_script_sha256 = 2995a7be…007199` 与该冻结 `train_slam.py` 一致。
`gs_b9_runner.py` 直接 `sys.path` 指向冻结副本、`import gs_b8_runner`，ON 未改动训练源，
OFF 路径未被本轮写入（B8 OFF 文件 mtime 全为 2026-11-03 05:01–05:15，早于本轮 11-04 01:21 启动）。

### 2.2 配置差异：逐键全量比对

我按 `slam_cfg.json` **全量扁平键**做差（不止 `CONTROL_KEYS`），两 seed 均为同一组差异：

| 键 | ON | OFF | 类别 |
|---|---|---|---|
| `b8_unlock_lockfree_r4` | True | False | 批准开关 |
| `b8_light_r4_audit` | True | False | 批准开关 |
| `lockfree_dedup` | True | False | 批准开关 |
| `densification_interval`（含 `optimization.` 同名键） | 160 | 100 | 批准变量 |
| `model_path`、`bag_provenance_file`、`pair_live_record_path`、`tmr_handshake_dir`、`tmr_r4_dir`、`tmr_r3_manifest`、`tmr_release_plan`、`tmr_terminal_checkpoint_dir`、`tmr_terminal_eval_dir` | b9_* 路径 | b8_* 路径 | 运行/输出路径 |
| `frame_identity_probe_run_id`、`frame_lifecycle_run_id`、`pair_live_run_id`、`tmr_handshake_run_id` | b9_* | b8_* | 运行 id |

- 无第五个实质控制项。`optimization.*` 内除 `densification_interval` 外全部相同
  （`densify_from_iter=500`、`densify_until_iter=15000`、`opacity_reset_interval=3000`、
  `position_lr_max_steps=30000`、`iterations=30000`）。
- 关键 B1 项一致：`opacity_reset_value=0.1`、`opacity_cull=0.05`、`size_prune_from_iter=3000`、
  `densify_grad_threshold=0.0002`、`sh_degree=3`、`use_exact_vectorized_dedup=True`、
  `use_vectorized_dedup=False`、rate `1.4285714286`、`window_size=32`、`priority_n=1`、
  `recent_sampling_window=12`、`sample_recent_prob=0.8`、`mixed_batch=False`、
  `history_replay_enabled=False`、`b7_profile=""`、`b7_defer_readbacks=False`、`slam_densify_defaults=False`。
- `environment.json` 差异仅路径/运行 id/时间戳/`cwd`（ON 为仓库根、OFF 为冻结副本根）。
  `cwd` 不同不改变被导入代码：`PYTHONPATH` 与 `import_resolution` 相同、`sys.path` 以冻结副本优先，
  且 `b6_runner` 的 `_launch` 对子进程固定 `cwd=ROOT`（冻结副本）。判为可解释，非控制项。
- 预算/输入一致：两臂 `budget` 的 `bag_path`、`bag_sha256=e2934eac…f3a7f1`、
  `target_progress_sec=140.0`、`deadline_offset_sec=160.0`、`hard_limit_sec=170.0`、
  `first_remaining_index=8`、`prefix_last_index=7`、`publication_origin_sec` 全同；
  GPU 均为 RTX 3060 Laptop、CUDA 11.8。

### 2.3 复用成立性

- 同源哈希 + 只差批准的三开关/一参数 + OFF 未被写入 → 满足 §12.8.58 B9-2 的"只跑 2 次 ON"优先路线。
  本轮未先跑 2 次再追加整轮，也未切换 4 跑；本轮**不是**同轮四跑，报告 §2 表述正确。
- 收窄：跨轮复用使两臂相隔约 20 小时（B8 2026-11-03 05:05，B9 2026-11-04 01:21），
  主机热状态/后台负载未受控，且 OFF 的 `runtime_source_sha` 生成于 11-03 05:05。
  这不否定复用，但"仅 2 次 ON"的代价是：B9 的任何差异都同时含跨轮环境差，不能把
  35% 门超额部分全部归给开关/间隔；报告已在 §1.7、§12 限定，未越过此边界。
- 未验证项（报未测）：本次没有重跑 OFF 的命令回放，也没有对 OFF 事件流做二次 GPU 复算——
  按用户指示沿用 B8 已审结果，故 OFF 侧数值只在"读取既有文件并重算聚合"层面被复核。

## 3. 数据泄漏

方法：只用原始 `accept_train`/`accept_test` 事件，经 `occurrence_id → rgb_received.source_time`
（6 位小数）→ 冻结清单身份 join；不用 `per_image.run_accepted` 布尔字段。

| 臂 | accept_train | accept_test | fixed40∩train | fixed40∩test | 末段98∩train | 末段98∩test |
|---|---:|---:|---:|---:|---:|---:|
| seed0 ON | 82 | 235 | 0 | 25 | 3 | 0 |
| seed0 OFF | 82 | 236 | 0 | 25 | 3 | 0 |
| seed1 ON | 82 | 236 | 0 | 25 | 3 | 0 |
| seed1 OFF | 82 | 236 | 0 | 25 | 3 | 0 |

- **fixed40 训练参与为 0**（两 ON、两 OFF 一致）。25/40 只出现在 `accept_test`，属评测侧准入，
  不是训练暴露。与 B8 独立审查结论一致。
- 末段98 的 3 帧 train 命中是冻结清单定义使然（98 本就是 train 参考集，含未准入帧），
  两臂对称、非按 ON 效果挑选。
- `run_accepted=True` 在两 ON 的分布为 25 test + 3 固定 train 参考 = 28，与报告 §7 的 28 一致；
  该字段只表示"准入"，不能读成 accept_train，未再犯上一轮字段误读。
- 身份是否被按效果重选：四臂 `per_image.csv` 的 138 个键集合完全相同，且 40/98 与冻结清单
  逐条相同 → 未重选、未因本轮读数改图。
- 附加：`rgb_received` 在四臂均 2797 条、`source_time` 无重复（dups=0），join 无歧义。
- 边界（如实标未证）：训练/评测时间流重叠不等于身份泄漏，本轮只能证"评测身份未被训练消费"，
  不能据此断言 fixed40 读数"必然偏高"或"必然无偏"；报告未作此断言。

## 4. 分母检查

### 4.1 W 分母与每帧分母

- 四臂 `accept_train` 总数均 82，W 内均 79；0 更新帧均 0；无 `run_accepted` 替代计数的用法。
- 每帧更新（统一用同一个 common 完成定义，两臂同口径重算）：

| 臂 | 82 帧均值 | 中位 | min | max | W 内 79 帧均值 | W 内中位 |
|---|---:|---:|---:|---:|---:|---:|
| seed0 ON | 37.463 | 35 | 11 | 128 | 34.886 | 35 |
| seed0 OFF | 24.793 | 21 | 5 | 110 | 22.342 | 21 |
| seed1 ON | 37.085 | 34 | 12 | 128 | 34.544 | 34 |
| seed1 OFF | 24.732 | 20.5 | 5 | 111 | 22.253 | 20 |

  与报告 §8 的 37.463/24.793/37.085/24.732 及中位/极值全部一致。
  （报告只列 82 帧均值；W 内均值另列在此，便于核对"W 分子 ÷ 帧数"不矛盾：seed0 ON 2756 次跨 79 帧。）

- 源覆盖四臂均为 0.704–138.831 s、n=82，一致。
- 分子来源：两 ON 的 `step_token` 均无重复（3072/3041 唯一），W 内计数不是循环次数或 tqdm 数。

### 4.2 OFF 计数复用是否重新审

- OFF 的 1954/1948 与 B8 已审 `b8_recompute.json`（`p0_off`/`p1_off`，strict changed、W 内）一致；
  我以事件流重算亦得同值。未发现 OFF 计数被本轮改写（OFF 文件 mtime 未变）。
- OFF 的 15 次 `no_parameter_change` skip 行 `changed=False` 且 `effective_gradient=false`，按 common
  定义不计入 credited；两臂同口径，未把 receipt 总 2048/2043 混入 rate 或当成 changed 计数。
  报告 §5 的三行（W 内 credited / 全程 credited / 严格 receipt 总）区分正确，但见 §5 澄清 3。

## 5. 需澄清或收窄的表述（不构成阻断）

1. **全程数 vs W 内数**：报告 §5 只给 W 内数；全程 common 完成 3072/3041/2033/2028 未列。
   全程数不得除以 W 冒充吞吐，应在表旁注明"全程另计"，避免后续引用误用。
2. **W 右端**：四臂 `window_complete=false`（finish=measurement_stop）。
   报告 §12 已写"不是 155 s 外推"，建议在 §5 表脚注同样标注，减少被读成"完整 160 s 窗口"的风险。
3. **OFF 计数三层**：1954/1948（W 内 credited，`changed=True`）、2033/2028（全程 credited，
   含 W 外）、2048/2043（strict receipt 总数 = 全程 credited + 15 次 `no_parameter_change`
   的 `changed=False` 验证）。三者语义不同，2048/2043 **不得写成 `changed=True`**。
   报告 §5 文字已分别命名，但同一小节并列，易被摘成"OFF 有 2048 次 changed"。
   建议只把 1954/1948 标为 rate 分子，另两层明确标"全程 credited"/"receipt 总数，不含 credited 语义"。
4. **seed1 ON `accept_test` 比 OFF 少/多 1 帧（本处 ON 236 vs OFF 236，seed0 ON 235 vs OFF 236）**：
   seed0 ON 少 1 帧 `accept_test`（source_time 1732437279.449985，非 fixed40/98 身份）。
   属准入节拍抖动，不影响 40/98 身份与质量比较，未被报告提及；作为记录项，不是错误。
5. **"间隔 160 生效"的证据链**：cfg=160、`merge_log` interval=160、
   `prune_log` densify 迭代 640…3040（步长 160）、OFF 600…2000（步长 100）——四条互证成立。
   但没有任何实验可以把它与"触发器次数"线性挂钩；报告 §9 已正确写明非线性，
   不应在后续引用中把 16 次 vs 15 次读成"分裂减半"。
6. **因果**：ON 为四因素联合（两 B8 开关 + lockfree + 间隔 160），且 seed0 端点比 OFF 少 11,124 点、
   seed1 少 21,017 点，同时跨过 iter 3000 的 opacity reset 与 3040 的 size prune（OFF 均未到）。
   因此"质量退化由 densify 间隔导致"**未证**，报告 §1.7、§12 的限定正确，保留不动。
   同理不能反过来说"点数在范围内就说明质量应达标"。

## 6. 未测 / 无证据项（不宣称通过）

- light 审计下**逐步参数 byte 变化未被验证**（`parameter_change_verified=false`，`changed=None`）；
  只能证"有限 loss + 有效梯度 + optimizer 被调用 + GPU `cuda_event_synchronize` 真实完成"。
- 未做 CPU/GPU 精度对齐检查，未对 OFF 做二次事件回放。
- 未定位质量退化根因；未做点数/拓扑与 ΔPSNR/ΔSSIM 的相关性剖析（本轮零剖面）。
- 未验证主机热状态/后台负载在两轮间是否等价（跨轮复用的固有缺口，见 §2.3）。
- 显存峰值（2717/2373/2709/2303 MiB）与进程峰值 (1730/1532/1730/1462 MiB) 仅按
  `resources.csv` 采样值转述，未独立核对采样频率或覆盖；不作为任何判定依据。

## 7. 最终裁定

- **速度：通过**（两 seed 均 ≥35%，+52.53%/+51.57%，W 与分子分母经独立重算一致）。
- **规模：通过**（135,519 / 124,358，均在 120k–170k，未改日程、未扫档）。
- **质量：未通过**（seed0 fixed40 SSIM −0.016129 超 −0.010494 门；seed1 fixed40 PSNR −0.948294、
  SSIM −0.045332 双超门；末段98 与尾43 均在各自门内）。
- **三类逐 seed 全满足：不成立** → 不登记可用高速候选，不宣称目标达成，B1 与生产默认不变，
  不改 35%/12–17 万/四质量门，不以速度或规模成功冲抵质量失败。
- 报告可用：主要读数、身份 join、配置差异、复用依据均可复核；建议按 §5 的 1/2/3 条做表格级澄清
  （不改结论、不新增实验）。四项审查未发现阻断性缺陷，本轮不启动后续任务。
