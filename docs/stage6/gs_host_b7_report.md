# GS-B7 主机侧吞吐提升：B7-1 剖析、证据覆盖与停止判定（勘误版）

- 计划：`plan.md` §12.8.56（已批准）。本轮只执行 B7-1 的一次 60 s 在线剖析；
  B7-2/B7-3 未启动。**本版修正 4 项决定性问题（省时换算、计时覆盖、等价判据、
  路由事实），不新增在线/微实验，不改 `plan.md`/`review.md`/`docs/paper_evidence.md`，
  不重写原始 profile 与源码运行副本，不再新增哈希。**
- 产物根：`output/s6/gs_host_b7/`；进度：`output/s6/gs_host_b7/progress.md`。
- 一句话结论：**已归类项中最大的是高斯写锁等待（账本实测 14.967 ms/次，所在
  `select_lock` 17.100）与 R4 收据参数摘要（10.463 ms/次，`r4` 合计 11.498）；
  但未归类的闭合余项 `other=14.173 ms` 大于第 2 名，分类不完备，真实前 2 未确立。
  批准的两类候选（C++ 光栅工作缓冲、`.item()`/统计读回延后）在本轮**没有各自的
  直接计时**，0.106 ms 只是 Python screenspace `zeros_like`、5.028 ms 只是两个宿主
  跨度，二者都不是该类别的硬上界。因此“现证据不足以选定批准修复”是停止四跑的理由；
  这是覆盖/证据性停止，不是“两类已被证明低于 25%”。**
- 审查状态：**Haiku 四项审查在 15 分钟上限内超时，无结论、无产物；本轮未获独立
  审核通过。** 本报告与勘误不替代 Haiku 的独立裁定，状态记为“待审（超时）”。
- 数字来源：全部来自本轮唯一一次剖析 run、既有 R4 账本与既有离线等价原始 JSON 的
  重新派生；没有把计划值/模拟值/旧实验读数写成 B7 实测。

## 1. 路由、范围与既有状态

| 项 | 记录 |
|---|---|
| DeepSeek 免费会话 | `ses_e5f63dac9ffecS2hYNMF5ifpen`；ECONNRESET 退出，未产出本轮输出/训练进程 |
| GLM 免费会话 | **新会话 `ses_e5f50d34fffetFMtmJhe0G3xPl`**：完成了阅读（`AGENTS.md`/`plan.md`/B6 产物与 runner 等）后返回 `provider.free-limit 429`，未进入实现/实验 |
| Go 会话 | `opencode-go/deepseek-v4.1-flash` **接续 GLM 会话 `ses_e5f50d34fffetFMtmJhe0G3xPl`**，完成实现、剖析与报告 |
| 本轮勘误 | 同一 Coder 线，仅修正报告/进度/派生分析逻辑与机器 JSON；未新增在线或微实验 |
| 起点检查 | 本轮开始时 `output/s6/gs_host_b7/` 不存在，无残留 B7 进程/输出；从 B6 收口状态接续 |
| 未改文件 | `plan.md`、`review.md`、`docs/paper_evidence.md` 未改动；未 git 提交/推送；未更新子模块 |
| 基线 | 改动前工作树 = B6 冻结拷贝 `output/s6/gs_budget_b6/source/repo`（记录哈希 `c6af2b44…`）；被改 4 个文件的改前副本在 `baseline/` |
| 预算 | 1 次 60 s 剖析（已用）+ 4 次正式在线（**未用**）；无额外 probe/profile/参数扫描 |

## 2. B7-1 方法与窗口（实测）

- 入口：复用 `scripts/gs_b6_runner.py` 的 prepare/run，源结构化 argv 取
  **B6 OFF** `output/s6/gs_budget_b6/runs/pair0_off/attempts/attempt_20261103T013708Z_p0_off/commands.json`；
  仅改运行/attempt 路径、seed、预算与 `--b7_profile`。B1 合同由 `gs_b7_runner.py`
  逐项断言（0.7 帧/s、window32、首更 n=1、exact 开/vectorized 关/lockfree 关、
  R4 开、K32 回放关、reset0.10、size_prune3000、AUX skip、margin0.5、K 标定）。
- 预算：publisher `--target-progress 60.0 --deadline-offset-sec 60.0 --hard-limit 70.0`；
  `release_plan.json` 同步为 60/60/70；训练侧 `--tmr_stop_margin_sec 0.500000000`。
- 剖析器：`utils/b7_profile.py`（默认 OFF）。宿主区间用 `time.monotonic_ns`；
  raster/backward 每 attempt 各一对 CUDA event，异步记录，**finalize 时一次
  `torch.cuda.synchronize` 后统一读取**；行数据驻留内存，最后一次批量写 CSV；
  无逐步同步。R4 digest 用嵌套计时（不作为父项重复相加）。
- 窗口与保留量（`profile_summary.json`）：
  - attempts **200 / 200**（complete=true），有效完成 **200**，incomplete=0；
  - 窗口 ready+**20.009 s** → ready+**32.696 s**（未延长、未补跑）；
  - 点数 24,016 → 28,451；源进度：publisher 释放 **4,796/4,796**（60 s 目标，
    `handshake phase=complete`）；bag sha `e2934eac…`；
  - 资源峰值：device 2452 MB、进程 1584 MB、RSS 1457 MB（attempt `resources.csv`）。

## 3. B7-1 结果：已归类项排名（n=200，单位 ms；分类不完整）

| 已归类项 | mean | p50 | p95 | 占周期 |
|---|---:|---:|---:|---:|
| **select_lock（选帧+高斯写锁等待）** | **17.100** | 16.940 | 30.902 | 27.0% |
| **r4（收据+参数摘要）** | **11.498** | 10.888 | 15.125 | 18.2% |
| render_prep（render() 宿主跨度） | 7.553 | 7.694 | 10.040 | 11.9% |
| loss | 4.584 | 3.996 | 8.238 | 7.2% |
| backward_host（autograd 提交） | 4.132 | 3.846 | 6.888 | 6.5% |
| tail | 2.715 | 0.494 | 10.905 | 4.3% |
| maintenance（densify/prune/reset/merge） | 0.634 | 0.494 | 1.390 | 1.0% |
| optimizer（Adam step + zero_grad，不含摘要） | 0.498 | 0.429 | 0.865 | 0.8% |
| 周期 | **63.332** | 63.040 | 77.448 | 100% |
| **未归类闭合余项 `other`** | **14.173** | 14.993 | 18.041 | 22.4% |

- 已归类项的前 2 是 `select_lock` 与 `r4`；但 **`other=14.173 > r4=11.498`**，
  说明分类不完备，**不能把“已归类前 2”当作真实前 2**。本报告不再声称“前 2 类别
  已严格完成”。
- 嵌套（描述项，不入闭合和）：`prep_zeros_alloc` **0.106 / 0.099 / 0.169**；
  `r4_digest` **10.463 / 10.007 / 13.669**；r4 中纯收据部分 **1.035 / 0.758 / 2.412**
  （r4 行 = 收据 + digest，百分位按逐 attempt 求和后重算）。
- GPU event（异步一次读取）：raster **5.920 / 5.850 / 7.858**；backward
  **17.334 / 18.144 / 21.604**。GPU 事件与宿主跨度分开，不入宿主闭合和。
- `other` 的构成**未知**：它按构造包含 `_t1`（loss 结束）到 backward 锚点、
  backward 事件记录到 maintenance 锚点之间的代码（含 EMA `loss/dist/normal` 的
  `.item()`）、以及 optimizer 后到锁释放的少量分支。**不能**由源码顺序推断其中
  “GPU 等待=17.334 ms”或“全部是 EMA 读回”；backward GPU event 是另一项独立测量，
  不能直接搬进 `other` 的归属。需下一轮定位。

**select_lock 的实证拆分**（R4 提交账本同轮、同窗口 n=200）：

| ledger 字段 | mean | p50 | p95 |
|---|---:|---:|---:|
| `lock_request_to_acquire_ns`（高斯写锁等待） | **14.967** | 15.850 | 28.055 |
| `lock_request_to_submit_ns`（请求→optimizer 提交） | 46.234 | 47.365 | 60.836 |
| `submit_to_completion_ns`（提交→GPU 完成同步） | 11.965 | 11.306 | 15.763 |

即 select_lock = 锁等待 14.967 + 选帧/记录 2.133 ms（两项均为实测）。锁等待的
**归因**仍属推断：代码路径显示 `PointCloudProvider` 在锁内做 `map_epoch` 复核重去重，
整个 run（~70 s）`[EXTEND]` 818 次、`ext_lock_ms` 累计 8746.8 ms，但没有逐次
“锁持有—训练等待”配对测量。

## 4. 省时换算与停止判定（修正版）

- **吞吐 +25% 的省时换算是 `T − T/1.25 = 0.2·T`，不是 `0.25·T`。**
  - 本窗口（实测周期均值 63.332393405 ms）：需省 **12.666478681 ms/步**
    （= 0.2 × 63.332393405）。
  - 正式规模参照（计划给出的 12.8 iter/s ≈ 78.125 ms/步）：需省 **15.625 ms/步**。
    该 78.125 ms 是计划参照值，**不是**本轮测量值。
- **计时覆盖（按已跑源码核对）**：
  - `prep_zeros_alloc_ms` 只覆盖 `gaussian_renderer.render` 的第①步：Python
    `torch.zeros_like(get_xyz, ...) + 0` 与 `retain_grad()`（实测 0.106 ms）。
    **不覆盖** C++ `RasterizeGaussiansCUDA` 内的 `torch::full`（`out_color`/
    `out_others`/`radii`）、`torch::empty({0})` 的 `geom/binning/img` workspace、
    以及 `resizeFunctional` 的 `resize_()`/`contiguous()` 增长；也不覆盖
    rasterizer 调用的宿主时间与 render 后处理。C++ workspace 在本轮**没有任何
    直接测量**，只能确定它位于 `render_prep` 外层 7.553 ms 之内。
  - Python 渲染前处理合计（`render_prep_wall`）实测 0.449 ms；`render_prep`
    外层 7.553 ms 减去它得到 **7.104 ms** 的“rasterizer 调用宿主 + post 宿主”
    未拆分区间（`render_post_wall` 未进入本轮 CSV）。
  - `post_render + loss = 5.028 ms` 只是含 `.item()`/`bool(tensor)` 读回的**两个
    宿主跨度**；其中还包含与 GPU 相关的入队/分支工作，读回本身的停顿**没有被单独
    计时**，因此 5.028 ms 不能当作“全部可回收 readback”的硬上界。
- **因此**：
  - 不能用 0.106 ms 断言“C++ 工作缓冲已证伪/不足 25%”，也不能用 5.028 ms 断言
    “读回类不足 25%”。这两类在本轮的**可回收量未被定位**。
  - 已归类前 2 中，锁等待不属于批准的两类候选；R4 摘要虽然形式上也是“读回”，
    但它承载 `changed`/`map_epoch`/有效完成语义，**不属于**“无训练分支语义”的
    读回类，本轮也按 R4 语义冻结处理。它们是否就是真实前 2 同样不能确立
    （`other` 更大）。**现证据不足以选定任一批准修复。**
  - 按 §12.8.56 的停止决定**保持**：不启动 B7-3 四臂，不降门、不改 R4 语义、
    不删必要同步、不重试 O4c 变体；这是覆盖/证据性停止，不是“两类已被证明低于门槛”。

## 5. 唯一候选修复与逐量等价证据（已实现、未激活）

- 开关：`--b7_defer_readbacks`（独立、默认 OFF）。内容：把无训练分支语义的标量
  读回（重复的 `visibility_filter.sum()`、EMA `loss/dist/normal` 标量、常量
  `dynamic_mask_abs_threshold` 的 `.item()`）合并到当步已有的 GPU 完成同步点
  一次性读取；张量保留。
- **判据修正**：原 `b7_defer_equiv.json` 的 `ok` 用的是每步全局最大差，会被
  rotation 量级主导，**不能**证明逐量 ON ≤ OFF。现按“每个量/每张量各自比较其
  OFF 自身重复误差”重算（脚本 `scripts/gs_b7_defer_equiv.py --from-json`，仅对
  既有原始 JSON 派生，未重跑 GPU）：

| 步 | 失败量数 | 代表失败（ON / OFF 自身 / 比值） |
|---|---:|---|
| 1 | 1 | grads `_opacity`：3.492e-10 / 2.328e-10 / 1.50× |
| 2 | 10 | image：1.951e-04 / 1.473e-04 / 1.32×；grads `_xyz`：6.439e-07 / 2.274e-07 / 2.83×；grads `_opacity`：3.847e-08 / 9.372e-09 / 4.11×；params `_xyz`：1.365e-05 / 8.410e-07 / 16.2×；params `_features_dc` 4.78×；params `_opacity` 1.49×；params `_scaling` 1.68×；grads `_features_dc` 1.63×；grads `_scaling` 1.01×；grads `_rotation` 1.00007× |

- 结论（收窄）：**逐量判据失败（11 个量），不能称“等价通过”**。可见点数完全一致
  （900/900、960/960）是唯一可直接确认的强一致项；image 标量、xyz/opacity/scaling
  等多项 ON 差超过其自身 OFF 重复误差。该微测试只覆盖 `render`/`DeferredScalars`/
  `GaussianModel` 优化器/`extend_xyz`，**不覆盖 `train_slam.py` 主循环**，即使逐量
  通过也不足以验收训练接线。原始反例保留在 `b7_defer_equiv.json`，未删除。
- 该修复**未进入正式四臂**：既因为类别未被定位，也因为逐量判据未通过。

## 6. 已测 / 推断 / 需要调研（分层）

**已测（本报告直接读数）**
- 周期 63.332 ms、已归类类别表、`other=14.173`；
- ledger 锁等待 14.967、请求→提交 46.234、提交→完成 11.965；
- R4 摘要 10.463、纯收据 1.035、r4 合计 11.498；
- Python screenspace zeros 0.106、Python 渲染前处理 0.449、render_prep 外层 7.553；
- raster GPU 5.920、backward GPU 17.334；
- 等价原始逐量差（含 11 个失败量）、可见点数完全一致；
- 200/200 尝试、200 有效、点数 24,016→28,451、publisher 4,796/4,796、资源峰值。

**推断（有代码/时标依据，但未直接测量）**
- `other` 中至少有一部分是 EMA 标量读回等待，且与 backward 的 GPU 忙碌区间重叠；
  但 `other` 的具体构成与各项占比未知。
- 锁等待由摄取线程在 `gaussians_lock` 内的 epoch 复核/提交造成（代码路径 +
  `ext_lock_ms` 累计 + ledger），但无逐次配对测量。
- R4 摘要随点数增长：本窗口内仅弱相关（r=0.273；首 10/末 10 次
  10.014/10.896 ms），140 k 规模未测。

**需要下一轮调研/定位（不自行加跑）**
1. `other=14.173` 的构成：给 EMA 读回、backward 事件记录到 maintenance 锚点、
   optimizer 后分支分别加锚点，确认哪些是可回收宿主等待。
2. C++ workspace 在 7.104 ms 未拆分区间中的占比：需要在 C++ 扩展内或调用边界
   增加计时（属于新任务/新预算）。
3. 各 readback 点（gtprep/postgt/lidarprep/loss/depthloss）的单独停顿，而不是
   用两个宿主跨度代替。
4. 锁等待与 `extend` 的锁持有逐次配对（provider 已有 `extend_lock_hold_ms`，
   但未与每次 train 请求配对）。
5. 正式规模（~140 k 点）下上述各项的行为；“25% 需要 15.625 ms”只是参照。

## 7. 替代方案与证据合同边界（仍待决策，未执行；收益/等价性均未验证）

以下是讨论过的方向，**不是已验证方案**，不得据本报告执行。

1. **R4 收据参数摘要**（已测 10.463 ms/次）
   - 现状证据合同：receipt 的 before/after digest 是 CPU 侧参数的**原始字节**
     SHA-256（`tensor.numpy().tobytes()`）；`changed`、`map_epoch` 递增、
     `no_parameter_change` skip 与 ledger 字段都建立在该字节语义上。
   - **需要调研**：GPU 侧“原始字节视图逐字节差异归约”是否可行，至少包括
     (i) 从设备张量取得**原始字节**视图并逐字节比较——**不能用 float `!=`**：
     NaN payload、±0、非规范编码等使 float 比较与字节语义不等价；
     (ii) 逐字节差异归约的成本（显存/带宽/归约次数）；
     (iii) receipt 消费者（`changed`、`map_epoch`、skip 事件、ledger 字段）的兼容性。
   - **不能称已有等价方案**。**不得**用 xxHash/Murmur 等无碰撞证明的非加密 hash
     替代 SHA 证据：那会降低证据强度，不能与原 SHA 摘要并称等价。
2. **高斯写锁等待**（已测 14.967 ms/次）
   - 曾讨论“以拓扑是否变化（而非任一参数是否变化）触发锁内复核”——**该替代破坏
     现合同**：xyz 的梯度更新会改变点间距离，即使点数/拓扑不变，精确去重仍必须
     对当前 xyz 复核。**Planner 不采纳**该替代。
   - “锁外快照”方向仍须在版本变化后做**精确复核**；任何省略/弱化一致性复核的
     做法都属于暗减一致性，不采纳。
   - 结论：该方向需要新的、保持 exact 去重与 R4 语义的设计与审批；现无候选。
3. **覆盖先行（Planner 决定）**：先补 `other`、C++ workspace、锁配对的测量覆盖。
   该新 profile **需要用户/Planner 审批**，不能当成“无需审批即可加跑”；本轮不启动。
4. **Gemini 纯推理猜想**已返回；Planner 采纳其中“先补覆盖”的方向，**不采纳**
   “无需用户审批即可加新 profile / 主动逐步 synchronize / 换非加密 hash”的建议。
5. 在上述覆盖完成并选定方案之前，**不启动四臂**；P1（K32 回放）复测仍留到吞吐
   提升成立之后。

## 8. 冻结来源、argv 与完整性（本版未重写、未续哈希）

- frozen source copy：`output/s6/gs_host_b7/source/repo`（as-run 副本，含 860 项
  `SHA256SUMS.txt`；其记录的 sha256 与 `analysis/freeze.json` 保持本轮已交付状态）。
  **本勘误版不重写该副本、不新增哈希**；更正后的分析逻辑放在仓库
  `scripts/gs_b7_profile_ledger.py`、`scripts/gs_b7_defer_equiv.py`（分析代码，
  训练不导入）。副本里的这两个分析脚本是冻结时写入的**勘误前**版本（剖析运行时
  尚不存在），副本中的训练代码保持运行当时状态。
- profile 运行时 11 个关键文件哈希见 attempt 的 `runtime_source_sha.json`，与
  as-run 副本一致（`train_slam.py` = `39fbfc64…`）。
- 实际加载扩展（未重建）：`diff_surfel_rasterization` CUDA `.so` `8362436a…`、
  包 `__init__.py` `046c1c81…`、`simple_knn/_C…so` `902e2af6…`（`analysis/freeze.json`）。
  本轮未改任何 C++/CUDA/构建文件。
- argv/预算/检查：`runs/profile/attempts/attempt_20261103T092839Z_b7_profile/` 下
  `commands.json`、`actual_commands.txt`、`prepare.json`、`runtime_source_sha.json`、
  `environment.json`、`run_result.json`。训练解释器
  `/home/zcyf/anaconda3/envs/gs_env/bin/python`；publisher `/usr/bin/python3`
  + `/opt/ros/noetic`；任务本地 roscore 先启动后传环境；输入
  `output/s6_iso/derived_w1.bag`。

## 9. 失败与重试账

| 项 | 记录 |
|---|---|
| 优化步前失败 | **1 次**：profile prepare 首次调用因 `--seed 0` 被 argparse 真值判断误判（0 子进程/0 帧/0 优化步），修正 runner 后重跑 prepare；未重跑任何已优化臂（本轮无正式臂） |
| 已优化失败臂 | 0（B7-3 未启动） |
| 额外在线 probe/profile | 无；仅一次 60 s 剖析 |
| 勘误轮新增实验 | 无；等价逐量结论由既有原始 JSON 重新派生（`--from-json`，无 GPU 运行） |
| 无关进程 | 未终止任何无关进程；roscore 为 runner 本轮自启并已随 run 结束清理 |

## 10. 改动清单（本轮勘误新增；此前实现全部默认 OFF）

| 文件 | 改动 | 默认路径影响 |
|---|---|---|
| `utils/b7_profile.py` | `B7Profile`/`RenderTimer`/`DeferredScalars`（此前实现） | 仅被显式开关实例化 |
| `train_slam.py` | `--b7_profile`/`--b7_defer_readbacks`、剖析锚点、延后读回分支、finalize | OFF 时仅多出分支判断 |
| `gaussian_renderer/__init__.py` | prep 子计时可选 `monotonic_clock`（profiler 专用） | 旧 `TimingDetail` 仍用 `time.time` |
| `scene/gaussian_model.py` | 可选嵌套 `r4_digest` 计时钩子 | 无钩子时无行为变化 |
| `scripts/gs_b6_runner.py` | `prepare()` 可选 `expected_source_name` | 默认行为不变 |
| `scripts/gs_b7_runner.py` | B7 prepare/run（复用 B6） | 新入口 |
| `scripts/gs_b7_profile_analyze.py` | 剖析排序/百分位/闭合 | 离线分析 |
| `scripts/gs_b7_profile_ledger.py` | **勘误**：0.2·T 门槛、覆盖说明、`other` 大于第 2 名、decision 精度 | 离线分析 |
| `scripts/gs_b7_defer_equiv.py` | **勘误**：逐量判据、`--from-json` 无 GPU 派生 | 离线分析 |

未改：loss、准入、拓扑、SH、reset/3000 日程、投影 K、数据身份、R4 语义、C++/CUDA、
`plan.md`/`review.md`/`paper_evidence.md`、as-run 源码副本、原始 profile 文件。

## 11. 未完成项与恢复条件

- 未执行：B7-2 正式接入、B7-3 四臂、四臂速度/质量机器表、尾 43 质量诊断。
  原因：现证据不足以选定批准修复（§4、§6），不是静默降门。
- 恢复条件（任一）：
  1. 新一次剖析任务定位 §6 的“需要调研”项（`other` 构成、C++ workspace、
     逐 readback、锁配对）→ 再选修复 → 四臂；
  2. §7.1/§7.2 的**调研项**经批准并完成（含原始字节语义、receipt 消费者兼容、
     exact 去重不被弱化），再用新剖析确认对应收益与副作用；
  3. Planner 指定新的可回收接点，并按新预注册执行。
- 保留：profile 60 s 终点模型与全部 R4/WAL/账本
  （`runs/profile/attempts/attempt_20261103T092839Z_b7_profile/`），本报告不据此
  给任何质量结论。
- 分母声明：本轮只有剖析窗口（ready+20.0→+32.7 s，200/200 尝试、200 有效），
  未做 140 s 正式 run，故不存在 W 分母、每帧有效更新分布或 40/98 质量读数；
  质量门与速度门均未被使用或放宽。

## 12. 审查状态

- Haiku 四项审查：**在 15 分钟上限内超时，无结论、无产物**。本轮**未获**独立
  审核通过；不得写成“已独立审核通过”。
- 本轮勘误只修正事实/派生逻辑，不替代 Haiku 的独立裁定；四项独立审查仍需
  Planner 重新安排。
- 审查状态：**待审（Haiku 超时）**；本报告的全部主张按 §6 分层标注为
  已测/推断/需要调研。

## 13. 证据路径

- 剖析原始（未重写）：`output/s6/gs_host_b7/runs/profile/profile_out/`
  （`profile_attempts.csv` 200 行、`profile_summary.json`、`profile_analysis.json`、
  `profile_categories.csv`）。
- 合并分解（勘误后，含 0.2·T 门槛、覆盖说明、`other` 与分类完备性）：
  `output/s6/gs_host_b7/analysis/b7_profile_decomposition.json`。
- 等价原始（未重写）：`output/s6/gs_host_b7/analysis/b7_defer_equiv.json`；
  逐量派生（勘误后，无新运行）：`output/s6/gs_host_b7/analysis/b7_defer_equiv_revised.json`。
- 冻结/argv/扩展身份：`output/s6/gs_host_b7/analysis/freeze.json`、
  `output/s6/gs_host_b7/source/SHA256SUMS.txt`。
- 复算命令：`output/s6/gs_host_b7/commands/reproduce.sh`（分析步骤指向仓库内
  勘误后的脚本；prepare/run 仍指向 as-run 副本）。
- run 级：attempt 下 `run_result.json`、`resources.csv`、`train.log`、`publisher.log`、
  `b7_profile/r4/events.sqlite3`、`b7_profile/handshake_report.json`。
