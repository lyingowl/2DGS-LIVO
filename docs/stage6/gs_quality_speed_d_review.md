# GS-Q6-D 独立审查（2026-11-02，只读 CPU）

**裁定：实现与读数复算通过（有限定）；机制解释需窄化；文档需同轮修正；不新增 GPU/重跑，正式质量与速度结论不变。** 本轮只审 §12.8.49 的 D1/D2/D3 现成结果。唯一 CPU 复算脚本与机器可读结果见 [recompute_q6d.json](gs_quality_speed_d_review_evidence/recompute_q6d.json)（脚本同目录 `recompute_q6d.py`）。

- **证据链**：`SHA256SUMS.txt` **382/382 OK**；`task.diff`=`task.patch` sha256 **`ed945f05…7959`**；报告 sha256 **`26b0c421…e2fd`**，三个 task-local 脚本哈希与 `provenance.json` 一致；diff 仅报告/README/STATUS/analysis README 与三个脚本，无生产源码。D1 一次前向 exit 0；D2 两目录（A/B 完成 + C 第 0 步失败后单独重试）；D3 一次在线 exit 0、handshake 11,190/11,190。未启动 GPU/CUDA 作业、未重跑训练/渲染/ROS、未改原始产物。
- **实现、读数、机制分开裁定**：D1 实现与公式通过，读数通过，旧/新协议差必须保留；D2 协议实现通过，读数通过，B/C 机制解释必须窄化；D3 启动/计数实现通过，读数通过，速度归因与“接收/接纳”口径必须修正。

## 1. D1：同包 40 帧终点前向

**实现与身份。** 40/40 包 PNG 与 replay keyframe 像素 md5 相同；新旧 40 行的 `image_md5`/`ts` 差异 **0**；逐 uid 的 static/dynamic/unknown/total 像素数差异 **0**；总量 **2,731,183 / 340,817 / 0 / 3,072,000**（dynamic 11.0943%），dynamic 仅 18 帧有像素。12 张与 S4 train 完全同图帧的 w2c 最大差 **2.36e-7**；20 张同 uid 不同帧、8 张不在 S4 train；**D1 不是严格 heldout**。旧 mask 的 `mask_source` 是包目录下的 `mdetector3:` 路径，不是人工手绘 mask；新 summary 只写 `r3q1_acceptance_pack`，需补来源。

**公式。** 新逐图 `PSNR=-10log10(max(SSE/n,1e-12))` 复算最大差 **0**；`full_sse=static_sse+dynamic_sse` 最大差 **7.3e-12**。旧 CSV 无逐域 SSE，但用旧逐帧 PSNR 反推 `SSE=3N·10^(-PSNR/10)` 后，`full≈static+dynamic` 的相对误差仅 **4.56e-7/2.88e-7**，说明旧值同样以 3×像素为分母、domain 口径一致；旧实现用 float32 `subset_psnr`，新用 float64，数学等价，精度差不影响本轮结论。

**读数（复算一致）。** 新终点 static mean/median **14.839/14.535**、full **14.509/14.081**、dynamic **12.499/12.283**；旧 r3q1c s0/s1 static median **17.140/17.253**、full **16.267/16.192**、dynamic **12.007/12.145**。配对差（新−旧）：static s0 **−2.656/−2.434**（6 改善/34 下降）、s1 **−2.542/−3.052**（9/31）；full s0 **−1.924/−1.727**（7/33）、s1 **−1.874/−2.041**（10/30）；dynamic s0 **+0.472/+0.519**（10/8）、s1 **+0.565/+0.190**（10/8）。static 最大下降 **−8.28 dB（uid 383）**、最大上升 **+4.33 dB（uid 455）**，均为 s0 具体值，s1 为 −8.02/+4.03。报告“2.4–3.0 / 1.7–2.0”实际对应**配对均值**；新终点与旧中位的差约为 static 2.6–2.7 dB、full 2.1–2.2 dB，不能混写。

**协议差（必须保留）。** 旧值是 **5,000 iter、reset@3000、120k–248k 点**的 r3q1c 流式首评，40 帧首评跨 iteration 138–3855，其中 **10/40 在 reset 后**；S4 终点是 **iteration 2359、68,476 点、reset 前**的单模型前向。两者不仅“首评 vs 终点”不同，还混有训练预算、地图规模、reset 前后和不同 run。12 个同图帧只能核对坐标约定，另 28 帧没有独立 S4 pose 对照。**结论应窄化为：同包终点读数明显低于旧流式首评，且协议不可完全对齐；不能归因于纯口径，也不能归因于欠拟合/预算，不能称质量回退。** 报告“与欠拟合/预算候选方向一致”建议改为“不矛盾，但被上述混杂限制”。

## 2. D2：A/B/C 三臂 RGB 续训

**实现核对。** 三臂独立 `torch.load` 同一 checkpoint；初始 Gaussian digest 相同（`6d5a76f6…`）；序列 hash **`ace3324b…d3827e`** 在 A/B 与 C retry 的 `train_sequence.csv` 逐字节相同，3,000 行、索引 0–393、global 2360–5359、394 个 uid。step 0 全 434 行对 Q4 的 PSNR/SSE/SSIM 最大差均为 **0.0**，mismatch 0。C 首轮在 `_eval(0)` 前因 `torch` 作用域 `NameError` 失败，`completed_steps=0`、无 eval CSV、无训练更新；只重试 C，未重跑 A/B。C 只训练 394 个 train 相机，eval 曝光由相邻 train 参数线性插值（39 行插值 + 1 行区间外取首个 train，权重 0–0.933），不读 eval GT；train/eval 图像 md5 交集 **0**。C 曝光文件 394 组 3×3+3，锚点 I/0、全 finite，均值/最大值与报告一致。

**更新次数（强于日志标志）。** 原 checkpoint Adam step=**2340**；终点 A **5340**、B/C **5310**，即实际增量 **3000/2970/2970**；终点 iteration 5359、active SH=2、点数 68,476/760,881/733,892。该计数独立证明 A 不是“每臂一样”，也证明 B/C 的 30 个 densify 步整步没有 Adam 前进。**机制措辞需改**：不是“新参数无梯度”，而是 densify 在 `optimizer.step` 前替换了六组参数张量，使该步全部梯度丢失；S4 在线同一路径也留下 18 次 densify + 1 次 terminal 的空步（Adam 2340 vs iteration 2359），所以 B/C 的 2970 是路径一致的结果，不是 D2 重置优化器。日志 `gaussian_grad_present`/`finite_grad` 只证明梯度张量存在且有限，不等于每个参数真实变化；参数值只有每 500 步 digest，不能称逐步已核实。

**读数。** A eval **14.592→18.524**（+3.931，37/3 改善/下降），train **14.3996→18.0931**（+3.694，369/25）；B eval **14.976**（+0.383，22/18），train 15.148（+0.748，267/127）；C raw **14.859**、corrected **14.939**（补偿 +0.0805），corrected 仍比 B 低 **0.0367 dB**。B 拓扑 30 次（2400–5300）：clone 511,671、split 590,812、split 父点移除 295,406、opacity prune 73,776、world prune 41,067、screen 0、union prune 114,672（opacity/world 掩膜有重叠，不能相加）；C 为 494,396/570,920/285,460、opacity 73,762/world 40,823/screen 0/union 114,440；逐事件 `n_before+clone+split−parents−union=n_after` 全部闭合。报告只列 clone/split/prune，未列 split 父点移除，读者无法从点数闭合到 760,881/733,892。

**机制边界。** B/C 只开 densify/prune，**未开 S4 在线实际存在的 merge（1000/1500/2000）与 opacity reset@3000**；extent 固定 **1.0**，而 S4 在线日志为 **1.0–1.1642**；采样是 394 帧全量有放回，不是在线滑窗/深度/normal 配置。因此：A 清楚支持“固定拓扑追加 RGB 拟合”，可作为预算/准入候选的正面依据；B/C 不支持本次具体拓扑或光度方案，但**不能排除所有拓扑/光度方法**，也不能把过致密化（760k/733k）称为纯容量因果。A 的 18.524 是离线 RGB-only、全量 394 帧、每帧 7.614 次尝试的结果，18/16 dB 是用户诊断参照，不是正式质量通过线；不能据此单独证明“原在线预算不足”是主因。

## 3. D3：生产参数速度对照

**启动与计数。** 唯一 attempt，publisher/train rc=0，handshake complete 11,190/11,190、release 11,190；140 s 输入、ready+160 s、hard 170 s、margin 0.5 s。实际配置 R4 off、`lockfree_dedup=true`、`use_exact_vectorized_dedup=true`、`use_vectorized_dedup=false`、priority=1、window 32、reset 0.1、size prune 3000；与 S4 相比，**exact 在 S4 已经是 true，唯一变化的去重项是 lockfree**，不能写“R4-off 与 lockfree/exact 同时改变”。W=**155.0 s**（S4 为 154.627 s），R3 `optimizer_completed` 总 2,063、W 内 2,012、unique step 2,012，代理 **12.9806 iter/s**；循环 **13.013 iter/s**。

**同窗口 loop-vs-loop（独立复算，可用）。** 两臂都用 fps 首行末（ready+5 s）到末行（terminal/run end）的 `n_iters_total` 差：
- D3：首行 iteration 52 / n=51 / wall 1793587291.112，末行 2063 / n=2063 / wall 1793587445.726；dn **2012**，dt **154.614 s**，**13.0131**。
- S4：首行 71 / n=70 / wall 1793455821.480，末行 2359 / n=2358 / wall 1793455976.110；dn **2288**，dt **154.630 s**，**14.7966**。
- 差 **−1.7836 iter/s**、ratio **0.8795**、**−12.05%**。边界取法：首行是 ready 后第一个 5 s 桶，其 `n_iters_total` 正好等于 warm-up 计数（51/70）；末行是 terminal/run end；未做跨 run epoch 映射，只用各 run 内部首末差。近似：5 s 桶、S4 早 0.373 s 结束、S4 loop 含 18 个无 receipt 的 iteration 而 D3 `skipped=0`、不同 boot/不同 R4 配置。该数支持“慢的方向和量级”，不构成严格同口径回退证明。报告“整体慢约 1.70/11.6%”应改为“**S4 有效 receipt vs D3 R3 完成代理：−1.70/11.6%；独立 loop-vs-loop：−1.784/12.05%**；仅生产配置组合，不拆 R4/lockfree/priority”。

**阶段差。** D3/S4 各取自身 W 内 loss_log（每 10 步）的算术均值：`render_loss` **0.044982 vs 0.033055（+11.93 ms）**、`iter_total` **0.077555 vs 0.066556（+11.00 ms）**、`optimizer_step` **0.026686 vs 0.027694（−1.01 ms）**、`backward` −1.9e-5、`densify_merge` +9.9e-5、data_wait 0；D3 201 行、S4 228 行，iteration 窗 52–2063 与 71–2358 不同，均值未配对。+11.9 ms 只是观测差，不能拆 raster/CPU prep/异步/争用，也不能唯一归因。

**水位与插桩。** pair_live：received_rgb **2,797**、received_odom 2,798、pairs 2,789、accepted **471**、rejected **2,245**、flushed **73**；identity probe：frame 471、drop 2,245；lifecycle：entry **394（train）**、exit 362、holdout 77、selected/optimized 各 **2,063 次更新事件**、in_window_at_end 32；frame_lifecycle 共 **471 帧（394 train + 77 test）**、total updates 2,063。最大源进度 received/selected/optimized 均为 **139.918805 s**，dropped 139.898663 s。**471 是接纳侧（394 train+77 test）的 identity/decision 计数，不是“RGB received”；真正 received_rgb 是 2,797。最大水位可以相同，但分母不能混。** d3_summary 的 `watermarks.rgb_received.n=471` 标签应改，报告必须分列 2,797/471/394/2,063。

**显存与插桩性质。** GPU 173 个 1 Hz 样本，device-wide memory max **3,107.193 MB**、mean 2,089.763 MB，util max 53%/mean 30.9%；这是设备级外部采样，不是进程峰值，不能与 D2 的 PyTorch `max_memory_allocated`（218/1,333/1,295 MB）直接比较。R4 off 只是关闭 R4；**R3 逐事件、stop gate、lifecycle CSV、pair_live、submit ledger 仍在**，所以这是“生产参数配置的带 R3/生命周期/pair_live 测量运行”，不是无插桩生产上限。train.log 还有一条关键行为差：`provider priority requested without R4` → N=1 lifetime attempt cap、之后走 legacy selector，统计 attempted 32/completed 0；这是 R4-off 接线的实际行为，S4 主运行是 R4-on，故“旧 R4-off 接线未被 S4 主运行验证”的限制必须保留，并说明 D3 是首次主运行验证该分支。stop gate 终点 `valid=true`、`active_at_cutoff=0`、`completion_after_d=0`、`completion_after_c=1`（另有 rejected=2）；terminal iteration **2,063**、**63,065** 点；extend lock 15,949.257 ms/2,768 次、NVML None。

**D3 结论。** 本次生产参数运行比 S4 慢，方向在 loop-vs-loop 与代理两种算法下一致（约 −12%），但仍是两次运行、不同 boot、R4-on vs R4-off+lockfree+priority fallback 的组合差；没有每步有效梯度 receipt，不能称“生产速度回退 11.6%”已证明，也不能拆单因子。报告应保留“生产配置组合慢”的观察，不写严格同口径回退结论。

## 4. 结论与下一候选

- **A 清楚支持“固定拓扑下追加 RGB 优化可继续拟合”**，预算/准入可列首要候选；B/C 不支持本轮的具体拓扑适应或曝光方案，但不排除所有拓扑/光度方向。
- **对用户已预授权的 ≤0.7 train frame/s 单点准入候选：没有实质阻塞。** A 的 18.524 与 step0 精确复现支持“增加更新预算仍能改善拟合”；D1 因旧 run 的 reset/点量/预算混杂，不能作为正面或反面证据；D3 不是该候选的干净服务基线（R4-off priority fallback、带插桩、无 R4-on 同预算臂），候选必须自带固定40/冻结末段 train 与逐帧更新分布/服务测量。本轮不执行该分支、不替 Planner 设新运行预算。
- **不新增实验**；D2 不为补 merge/reset/extent 或逐参数变更证据加 GPU；D3 不为补 R4 receipt 或 R4-on 同预算臂加跑；D1 不因旧协议差加跑。旧正式质量 `quality_adopt=false`、阶段 6 关闭未通过、主因未定均不变；未写 `paper_evidence.md`。

## 5. 文档修正清单（Coder 同轮修，只核受影响文字/哈希）

**D1（报告 §1.1/§1.3）**
1. 把“mask 源为人工包 masks”改为“包目录下 `mdetector3:` 生成的 masks（旧 CSV `mask_source` 路径）”；补逐 uid 像素数 0 差异。
2. 补旧 run 的混杂：5,000 iter、reset@3000、120k–248k 点、**10/40 首评在 reset 后**；S4 2,359 iter、68,476 点、reset 前；仅 12 个同图帧有 w2c 交叉核对，另 28 帧没有独立 S4 pose 对照。
3. 区分“新终点中位 vs 旧中位”的差（static ≈2.6–2.7、full ≈2.1–2.2 dB）与“配对均值”（−2.66/−2.54、−1.92/−1.87）；“2.4–3.0/1.7–2.0”不要挂在“中位”上；static 下降写 s0 34/40、s1 31/40，最大 −8.28/+4.33 标注为 s0。
4. 把“与欠拟合/预算候选方向一致”改为“不矛盾，但受旧 run 的 reset/点量/预算与流式协议混杂，不能作欠拟合或预算证据”；保留“同包终点低于旧流式首评、协议不可完全对齐”，不称质量回退/纯口径。

**D2（报告 §2.1–§2.3）**
5. 改“30 个 densify 步的新参数无梯度”：densify 在 step 前替换六组参数张量，整步梯度丢失、Adam 不前进；S4 同路径 18 densify + terminal 使 Adam 2340 vs iteration 2359；B/C 2970 与 A 3000 的差由此而来。`finite_grad`/`grad_present` 只证明“存在且有限”，不证明每参数真实变化；digest 仅每 500 步，不能称逐步核实。
6. 拓扑总量补 split 父点移除（B 295,406、C 285,460）与 screen prune 0，使点数算术闭合；C 补 actual exposure updates 2,996（锚点 uid 1 被采样 4 次时没有曝光更新）。
7. “同一步数”改为“同 3,000 次采样尝试，A 3,000 次 / B/C 2,970 次 Adam 更新”；B/C 未开 merge/reset、extent 固定 1.0（S4 1.0–1.1642）、394 帧全量采样，不能称完整在线拓扑复刻或纯容量因果。
8. A 的 18.524 补“离线 RGB-only、全量 394 帧、用户 18/16 仅为诊断参照，不是正式质量通过线”；支持“追加拟合”，不单独证明在线预算为主因。
9. 补 eval 的 `uid=ordinal`（与 Q4 一致）而非原始 uid；train/eval 图像 md5 交集 0、无 eval 泄漏；peak GPU 是 PyTorch `max_memory_allocated`，不是设备峰值（若表格仍写“显存”）。

**D3（报告 §3.1–§3.4、§4）**
10. “R4-off 与 lockfree/exact 同时改变”改为“R4-off 与 lockfree 改变；exact 在 S4 已开，不构成变化”。
11. 把“整体慢约 1.70/11.6%”降级并补独立 loop-vs-loop：S4 14.7966 vs D3 13.0131、−1.784/12.05%；注明 S4 W 154.627 vs D3 155.0、5 s 桶/不同 boot/S4 含 18 个无 receipt iteration；只称生产配置组合差，不称严格同口径回退，不拆单因子。
12. 水位分列：pair_live received_rgb **2,797**、accepted **471**（394 train+77 test）、rejected 2,245、flushed 73；identity frame 471/drop 2,245；lifecycle entry 394 train、selected/optimized 2,063 次更新事件、frame_lifecycle 共 471 帧；**471 是接纳侧，不是 received**；`d3_summary.watermarks.rgb_received.n=471` 标签改为 accepted/identity frames，最大源进度 139.918805 可相同但分母不能混。
13. 明确保留的插桩：R3 逐事件、stop gate、lifecycle CSV、pair_live、submit ledger；称“生产参数配置的带 R3 测量运行”，不是无插桩生产上限。
14. 补 train.log 的 `provider priority requested without R4` → N=1 lifetime attempt cap / legacy selector（attempted 32、completed 0）；保留“旧 R4-off 接线未被 S4 主运行验证、D3 首次主运行验证该分支”的限制；S4 为 R4-on，不能把 D3 当纯 R4 单变量。
15. 补 GPU 1 Hz 为 device-wide 外部采样，非进程峰值；不能与 D2 PyTorch 峰值直接比较。
16. 阶段差补“各 run 自身 W 内、每 10 步、未配对算术均值；D3 201 行 vs S4 228 行、iteration 窗不同”；+11.9 ms 仅是观测差，不唯一归因。
17. 可选：stop gate 补 rejected=2；README/STATUS 同步上述口径。修后只需重算受影响文档哈希/SHA 清单，不重审全轮、不补跑。

## 6. 审查限制

本轮只做 CPU 只读复算（脚本与 JSON 已生成），收口后未再重跑或新增读取；未启动 GPU 训练/渲染/ROS/bag 作业（早前仅一次 CUDA 可用性查询，不构成作业）；未修改 plan、生产源码、Coder 报告/输出原始文件、`paper_evidence.md`。D1 旧值无逐域 SSE、只有逐帧 PSNR；D2 参数值只有 500 步 digest，Adam step 计数用于更新次数而非逐参数轨迹；D3 无 R4 有效梯度/逐步 finite-loss/step_token，loop-vs-loop 是 5 s 桶近似。以上限制均已写入裁定，不用未来实验补齐本轮证据。

## 7. 同轮返修关闭（2026-11-02，定点核对）

**关闭：§5 的 17 项全部按要求修正，未发现新的实质错误；本轮只核对返修文字/派生标签与当前哈希，未重读原始 CSV/log/checkpoint/PNG、未重跑复算或 CUDA。** 当前 `SHA256SUMS.txt` **391/391 OK**；当前关键哈希与 `provenance.json.task_files` 一致：报告 `287c1230…6ad2`、README `8463b468…8ef2`、STATUS `d41c3824…cdb3`、analysis README `7351544d…c9d47`、包级 `d3_summary.json` `698a48db…53bf`、provenance `e16fbcde…660a`、`task.diff`=`task.patch` `977450f5…0385`；D3 脚本 `92813d91…968d`，D1/D2 脚本仍为 `9feccfbe…72c9`/`566d4279…454b`。当前 diff 为 8 个文件：报告、README、STATUS、analysis README、包级 `d3_summary.json`、3 个 task-local 脚本；`legacy_v1_20261102/` 存有旧报告/README/STATUS/patch/provenance/SHA 与旧 `d3_summary.json`（旧哈希 `0d3e6e77…e172`）。

- **§5 1–4（D1）关闭**：mask 改为包目录 `mdetector3:`；补 5,000 iter/reset@3000/120k–248k 点/10-of-40、S4 2,359 iter/68,476/reset 前；median 差与配对均值分列；结论改为“协议不可完全对齐、不能归因纯口径或欠拟合/预算”。
- **§5 5–9（D2）关闭**：30 步机制改为“六组参数张量在 step 前替换、整步梯度丢失、Adam 3000/2970”，并给出 S4 18 densify + terminal；补 split 父点移除与 C exposure 2,996；同 3,000 次尝试 vs 同更新数分列；A 的非正式通过线/离线 RGB-only 限定；eval `uid=ordinal`、md5 交集 0、PyTorch `max_memory_allocated` 标签。
- **§5 10–17（D3）关闭**：exact 在 S4 已开、只 lockfree 变化；慢结论降级并补 loop-vs-loop 14.7966 vs 13.0131（−1.7836/−12.05%）；水位分列 received_rgb 2,797 / accepted 471（394 train+77 test）/ rejected 2,245 / flushed 73，lifecycle entry 394 / selected-optimized 2,063 / frame_lifecycle 471；插桩列表与 R4-off priority fallback（N=1 lifetime cap、attempted 32/completed 0）保留；旧 R4-off 未由 S4 主运行验证的限制保留；GPU device-wide、阶段差未配对、stop gate rejected=2、README/STATUS 同步。
- **派生标签归档**：包级 `analysis/d3_summary.json` 已把 `watermarks.rgb_received.n=471` 改为 `accepted_identity_frames.n=471`（note 明确 394 train+77 test、非 received），新增 `watermarks.pair_live.received_rgb=2797` 与 `correction`/`provenance`；`correction.original_attempt_summary_unchanged=true`，原 attempt 的 `analysis/summary.json` 未改，旧副本在 `legacy_v1_20261102/analysis/d3_summary.json`。符合“原 attempt 不改、旧标签归档/勘误”的要求。
- **非阻断残余（不要求再开轮）**：① 报告 §1.1 写“40/40 `np.array_equal`”，实际入口自检用 RGB md5 相等（40/40，等价于本包逐像素身份；数值/身份结论不变）；② 报告 §2.2 “远高于 S4 在线同阶段约 6.8 万”中的“同阶段”应为“S4 终点/2,359 iter”，D2 已到 5,359 global，仅措辞歧义；③ README 第 13 行 diff 说明未列 `analysis/README.md` 与包级 `d3_summary.json`，当前 `task.diff` 实际包含它们。以上均为文字/元数据限定，不影响哈希、读数或关闭；如 Coder 做最终打包可顺手改，不改也不阻塞。
- **收口状态**：本轮审查关闭；未新增 GPU/训练/渲染/ROS/bag/attempt；A 预算候选“无实质阻塞”的裁定不变；下一 GS-B1 不在本轮审查范围，不要求为未来问题补实验。旧正式质量 `quality_adopt=false`、阶段 6 关闭未通过、主因未定不变。
