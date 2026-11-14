# GS-B8 独立审查（Sonnet 5.5，四项）

**总裁定：数值复算通过；OFF 等价通过（含两处口径收窄，非阻断）；数据泄漏通过（暴露对称）；分母通过。速度读数成立但不登记“工程提速成立”——fixed40 PSNR/SSIM 两 seed 均超负门，按预注册规则阻断。不改 B1、不启动下一轮。**

- 审查对象：`docs/stage6/gs_host_b8_report.md`、`plan.md` §12.5–12.7 / §12.8.57、B8 增量 patch
  （`output/s6/gs_host_b8/analysis/b8_code_diff.patch`，446 行/21 hunk）、四臂原始事件流与端点评测 CSV、必要源码切片。
- 审查者：Claude Sonnet 5.5（Claude Code，safe mode，无项目插件/MCP）。会话因 CLI 工具轮数上限中断一次，
  按用户指令续审；未重开审查、未重跑实验。审查以只读方式完成，未查询/初始化 CUDA、未训练/渲染/ROS/bag、
  未读 checkpoint 张量、未改 `plan.md`/源码/原始产物/`paper_evidence`、未联网、未安装、未做 Git 操作、未派代理。
- 复算证据：`output/s6/gs_host_b8/review/b8_recompute.json`（本审查新生成，仅读原始产物）。

## 0. 四项裁定

| 项 | 裁定 | 一句话 |
|---|---|---|
| 1 数值复算 | **通过** | 速度分子/分母/W 秒数、40/98 集合均值与四条 Δ 全精度复算一致；身份 40/98 与 manifest 逐项相同且互不相交 |
| 2 OFF 等价 | **通过（两处口径收窄）** | OFF 路径默认行为未变、共同计数与旧 byte 计数对称；ON 的“锁内 epoch 精确复核”在线**未被证据触及**，只能作为已测单测性质，不能称在线已验证 |
| 3 数据泄漏 | **通过** | fixed40 与 accepted train 交集 **0**（B6 合同保持）；25/40 是 `accept_test`，非训练参与 |
| 4 分母检查 | **通过** | 每帧分母 82 全含 0 更新、W 与全程分列；共同完成数为唯一 token 且无重复；OFF 15 次 nochange 均在 W 内且无有效梯度 |

速度/质量结论：**+42.61% / +40.82% 复算成立**；fixed40 PSNR −0.626547/−0.446668、SSIM −0.038014/−0.027436，
四项全部超负门（0.446203/0.010494），末段 98 四项在门内。**按预注册规则“工程提速成立”不成立**，
任何质量收益亦不成立（无指标超正门）。报告此结论方向正确，本审查维持该强度。

## 1. 数值复算（独立重算，非引用分析 JSON）

W 定义按 §12.7：`ready+5 s` 至 `min(deadline, run_end, measurement_stop)`，由各臂 `events.jsonl` 的
`ready`/`measurement_stop` 时间戳独立求边界，不取分析脚本字段。

| 臂 | W 内唯一完成 | W 秒 | 复算 iter/s | 分析 JSON | 全程完成 | 严格 byte |
|---|---:|---:|---:|---:|---:|---:|
| p0 ON | 2790 | 154.738448 | 18.030425 | 18.030425 | 2879 | —（light） |
| p0 OFF | 1954 | 154.551930 | 12.6429996 | 12.6429996 | 2033 | 2048 receipt / 1954 credited |
| p1 ON | 2743 | 154.632796 | 17.738798 | 17.738798 | 2834 | —（light） |
| p1 OFF | 1948 | 154.643823 | 12.596688 | 12.596688 | 2028 | 2043 receipt / 1948 credited |

增益：p0 +42.6119%、p1 +40.8211%（门 25%）。`step_token` 四臂重复数均 0（2879/2033/2834/2028 个唯一 token）。

质量：由 `endpoint_eval/per_image.csv` 逐图取 PSNR/SSIM 集合均值后再作 ON−OFF，与报告逐值一致（6 位小数）：

| 集合/seed | 复算 Δ PSNR | 复算 Δ SSIM | 门 | 判定 |
|---|---:|---:|---:|---|
| fixed40 / p0 | −0.626547 | −0.038014 | 0.446203 / 0.010494 | 退化 |
| fixed40 / p1 | −0.446668 | −0.027436 | 同上 | 退化（超门 0.000465，按全精度不四舍五入） |
| 末段 98 / p0 | −0.150789 | −0.018561 | 1.358365 / 0.041235 | 门内 |
| 末段 98 / p1 | +0.126290 | −0.008967 | 同上 | 门内 |

身份：四臂 `per_image.csv` 的 fixed40 40 个 `image_md5`、98 个 `last_train` md5 与
`output/s6/gs_budget_b6/inputs/frozen_eval_manifest.json` **集合逐一相等**；fixed40 与 98 按 md5 与
`source_time` 均 0 交集。四臂均无缺图（40/98 完整）。**未用末段数字替代 fixed40，未用尾 43 作主判据。**

## 2. OFF 等价与两新开关的 ON 合同边界

### 2.1 OFF（默认关）等价：通过

- `train_slam.py`：两开关默认 False；`--lockfree_dedup` + R4 的原 `ValueError` 仅在 `--b8_unlock_lockfree_r4`
  为真时放行，其余保持；`--b7_profile`/`--b7_defer_readbacks`/history replay 在 runner 内强制关，
  `run_result.json.b8.forbidden` 三项均 false，四臂一致。
- strict 路径：`optimizer_step` 非 light 分支逐句保持 before/after digest、`changed=before!=after`、
  `map_epoch` 仅在 changed 时推进；OFF 实测 2048/2043 个 `optimizer_step_verified` 全带
  `before_digest`/`after_digest`，`changed` 字段存在，`audit_mode` 缺省未写出——与旧 B6 同形。
- 唯一的 OFF 事件字段新增：`skip(reason=no_parameter_change)` 增加 `finite_loss`/`effective_gradient`
  （两 seed 各 15 次，全部 `finite_loss=True, effective_gradient=False`，**全部落在 W 内**）。
  该字段只增不减，skip 的原因字符串与不再计入 `rgb_update_seq` 的语义未变，故 OFF 的更新计数不变。
- 云账：OFF 无 `extended`/`dedup_no_novel`/`recheck_no_novel` 任一新理由，理由集合仍是
  `bootstrap/pending_aggregate/tiny/loss_gate/stop_gate_draining`，与 B6 一致；**默认路径行为未变**。

### 2.2 ON（两开关同开）：合同按字面成立，但“锁内 epoch 精确复核”未被在线触及

- light 合同：四臂 ON 的 2903/2857 个 `optimizer_step_verified` 全部为
  `audit_mode='light'、parameter_change_verified=False、changed=None` 且 **无 before/after digest**；
  `optimizer_completed` 同标 light。`flow_integrity` 对 light 显式禁止伪造 digest/`changed=True`，
  构成合同的可检验面；测试 `test_light_fabricated_change_is_invalid` 覆盖。**没有伪造，没有把 light 当严格验证。**
- 共同口径对称：ON 计入 = 有限 loss + 有效梯度 + GPU `cuda_event_synchronize` 完成 + 唯一 token；
  OFF 的 15 次 nochange 因 `effective_gradient=False` 同样不计。两侧同规则，**不是“OFF 排除而 ON 计入”**。
  ON 的 24/23 次未计完成来自 `nonfinite_or_no_effective_gradient`，与 OFF 的 nochange skip 属同类不入账。
- `map_epoch`：light 每完成步保守 +1，观测到 ON 终点 4995/4951 vs OFF 3568/3557，逐事件 distinct=完成数，
  确认每步推进；未以 `topology_epoch`/`_xyz_epoch` 替代。

**收窄（重要，非阻断但不许写成“已验证”）：** `_commit_lockfree_batch` 相位 3 的
`epoch_now != epoch0` 与量化 basis 比较，在四臂 ON 的 **1986/1992 次 `extended` 中 `recheck_n` 全为 0**。
进一步核查 1969/1969 个“首步之后”的 extended 窗口内，`cloud_received`→`cloud_outcome` 时间区间**都包含**
至少一次完整 `optimizer_lock_acquired→step_verified`。表面矛盾来自事件时间戳：相位 3 在 `with self._lock`
退出后才返回，`cloud_outcome` 由调用方在锁外发射，因此该区间包含提交之后的训练步，**窗口被高估**，
不能据此判定“复核被跳过”。结论应写成：

- 生产调用的 epoch/basis 比较逻辑本身正确（相位 1 与相位 3 均持同一 `gaussians_lock`=RLock，
  `self._lock = gaussians_lock`，`scene/__init__.py:1201`；无锁外读取），且 `epoch0` 与快照在同一临界区抓取；
- 但**在线四跑未能区分“窗口天然无并发”与“复核确实执行”**，因为 `recheck_n=0` 既不记跳过也不记比较次数。
  该性质目前只有 CPU 单测覆盖（同/跨体素位移、epoch 追加、跨 provider 追加，4 例），
  **未在在线数据中出现过一次 recheck 触发**。不得把“测试通过”直接写成“生产等价已验证”。
- 最小修法（不进本轮，不改行为）：在相位 3 已持锁处增加**只读**计数/字段——`recheck_reason`
  （`epoch` / `basis` / `both` / `none`）与 `basis_compared_n`，随 `extended` outcome 输出；
  或直接输出 `epoch0`、`epoch_now` 供离线判定窗口是否真的无并发。零行为影响，仅观测。

**第二处收窄（文档级）：** `_dedup_basis_keys` 用 `astype(np.int32)`（截断），而 `_deduplicate` 的
`use_vectorized_dedup=True` 分支用 `np.floor`（`scene/__init__.py:2019`）。当前 B1 配置为
`use_exact_vectorized_dedup=True, use_vectorized_dedup=False`，实际走 `_neighbourhood_novel_mask`（截断），
故**本轮结论成立**；但 `scene/__init__.py:1835` 的注释“same truncation as both dedup paths”对 floor 路径不成立。
最小修法：把该注释改为“与 exact/loop 路径一致；floor 路径未参与 basis 等价”，或让 basis 键随所选路径切换。

### 2.3 cloud_outcome 与漏账

四臂每 occurrence 至多一条（`duplicate_occurrences=0`），ON 的 `extended` 1986/1992 与训练日志
`[EXTEND]` 行数一致。终止类理由（`stop_gate_draining` 168/162、`stop_gate_pre_bound` 2/2）未被写成
`extended`；OFF 的 `stop_gate_draining` 41/358 保持原语义。

未出 outcome 的 occurrence：ON 2162、OFF 3120，其中 **2099/2751 是既有 `drop_full`（队列满丢弃）**，
属 B6 已存在的行为，不是本轮新增漏账；其余 63/369 为其他早退路径。**OFF 与 ON 的差 958 条来自 ON 多了
`dedup_no_novel` 14/28 与锁内批次的 `extended`，方向正确**。此账“每 occurrence 至多一条”成立，
“全覆盖”不成立且本轮未声称。`status=partial`、`errors=0`、`conservation_residual=0` 与 B6 同源，
**不计为行为正确性的证明**，只当作自洽性检查。

## 3. 数据泄漏

- 清单：`frozen_eval_manifest.json`（fixed40 `eval` 40 帧、末段 98 为源进度 [105,140) 的 train 参考集）。
  四臂用的 md5 集合与之逐项相等，无重选、无按接纳结果换清单。
- **训练参与（按事件级 join 判定，不用布尔字段命名推断）**：从四臂 `r4/events.jsonl` 仅取
  `stage ∈ {accept_train, accept_test}`，经同 `occurrence_id` 的 `rgb_received.source_time` 取真实身份，
  再与 manifest 的 `source_time`（6 位小数）精确 join。每臂 `rgb_received` 2797 条、`source_time` 重复数 0，
  82 条 `accept_train` 全部可 join。
  - **fixed40 ∩ `accept_train` = 0（四臂一致）**；fixed40 ∩ `accept_test` = **25/40**。
  - 末段 98 ∩ `accept_train` = **3/98**；98 ∩ `accept_test` = 0。
  - 这解释了 `per_image.csv` 的 28 条 `run_accepted=True`（25 + 3），且与 B6 四臂
    “fixed40 ∩ accepted train = 0” 的既有合同一致；B8 未改 split/准入。
- **`run_accepted` 字段语义**：`scripts/gs_b1_eval_render.py:164`
  `run_accepted=bool(decision and decision['decision']=='accepted')`，只表示该帧在本次运行中被
  准入（train **或** test），**不含 train/test 区分**；已核对 `run_accepted=True ⇔ run_decision=accepted`
  （28/28，无例外）。因此本审查撤回上一轮“25/40 帧在训练流内”的表述——该表述源于把布尔字段
  当作训练参与，属字段误读，不作证据。
- 98 的 3/98 训练参与是**设计内**的：§12.7 明确把末段 98 定义为“固定 train 参考集，含未准入帧”，
  不是泛化集；四臂该 3 帧身份相同，配对 Δ 有效。评价 fixed40 时不得混入 98 的训练属性。
- 训练/评测时间重叠不等于身份泄漏：未发现按接纳结果挑图、未发现 98 集合被 ON 结果反向选帧。
- 源身份：四臂 `runtime_source_sha.json` 的 11 个文件哈希两两完全相同（含
  `scene/__init__.py aa5f93c1…`、`scene/gaussian_model.py 4c5bafdf…`），与 `freeze.json` 的 `key_files` 一致；
  仅开关与 lockfree 不同。运行后的分析脚本勘误未触及冻结训练副本（未重做 hash，按已有证据接受）。
- 输入：四臂同一 `derived_w1.bag`（sha256 `e2934eac…`），`handshake.published_total=11190` 一致。

## 4. 分母检查

- 每帧分母：四臂 `accepted_total=82`、`accepted_in_window=79`、`zero=0`，源区间 0.704–138.831 s 一致；
  均值 35.110/24.793（p0）、34.561/24.732（p1），中位 32/21、32/20.5。**分母含 0 更新帧**（本轮 0 个）。
- W 分子只用唯一完成 token，不取 tqdm/循环次数/全程计数；W 秒为真实 `ready+5`→`measurement_stop`，
  非外推 155 s。全程完成数与 W 内数分列（2879/2790 等），差值 89 步为 W 外完成，未被混入。
- OFF 严格 byte 计数（2048/2043 receipt）与共同计数（1954/1948 credited）分列；差值 79/80 为 W 外完成
  与 15 次 nochange 的合计，报告未把 receipt 数冒充有效吞吐。**未发现任一处用全程分母除 W 秒。**

## 5. 真实问题（具体到路径/后果/最小修法）

| # | 位置 | 后果 | 最小修法 | 阻断? |
|---|---|---|---|---|
| R1 | `scene/__init__.py` 相位 3 `recheck_n` 只记“发生重做” | 在线四跑 `recheck_n=0` 无法区分“无并发”与“复核被跳过”；“锁内 epoch 精确复核已验证”证据不足 | 锁内只读输出 `recheck_reason`/`epoch0`/`epoch_now` 或 `basis_compared_n`，零行为影响 | 否（收窄措辞） |
| R2 | `scene/__init__.py:1835` 注释称 basis 与“两条去重路径”同为截断 | 若未来开 `use_vectorized_dedup`，注释会误导为等价；floor 与 int32 截断在 0 附近不同 | 改注释或在 `_dedup_basis_keys` 按所选路径取量化方式 | 否（当前配置不触发） |
| R3 | `docs/stage6/gs_host_b8_report.md` §6/§10 未交代评测帧的运行内角色 | 读者无法区分 fixed40 无训练参与、98 有 3 帧训练参与；不影响任何读数 | 补一句：fixed40∩accept_train=0（25/40 仅 accept_test），98∩accept_train=3/98 且属 §12.7 定义的 train 参考集 | 否（文档） |
| R4 | 报告 §1 把 ON/OFF 点数 2.15×/2.01× 与 fixed40 退化并列 | 易被读成因果；另有“ON 更多 `extended`”部分来自理由词表差异（OFF 无 `extended` 理由） | 已按报告 §6“未定位因果”处理；如再引，需明确“未证因果” | 否 |

## 6. 归因边界（不以猜想补结论）

- **速度增益的机制分解本轮不可证**：+42.61%/+40.82% 的实测成立，但 B7 剖析给出的 10.463 ms 摘要节流
  与 14.967 ms 锁等待两项，本设计无法分离（两开关同开，无单开关臂）。**不得写成“解锁锁等待带来 ×%。
  ** 摘要节流在 ON 中确定被移除（light 无 D2H digest），锁等待是否下降未知。
- **点数翻倍不能证明因果**：ON 更新步更多（35.1 vs 24.8/帧）→ densify 按 iteration 触发更多次 → 点数更多，
  是自洽链条，但未做受控实验；且点数更多不一定降 PSNR。**“更多步→更多点→fixed40 退化”只能记为猜想。**
- 质量否定侧：fixed40 双指标两 seed 均超负门，属预注册读数，**维持该强度**；末段 98 门内只记
  “未检出超门差异”，不构成质量无退化证明。

## 7. 未覆盖

未查 CUDA 行为、未复跑单测（复用 `test_gs_b8.log` 12/12、`test_tmr_r4_zero_change.log` 6/6、
`test_exact_vectorized_dedup.log` pass；`test_tmr_r4_legacy.log` 20/21 的 `NameError: Counter` 已核为
该测试脚本既有缺陷：`scripts/test_tmr_r4.py:442` 在函数内 import，使用点在 288 行，与 B8 无关）、
未核 5892 项 SHA256SUMS 逐文件、未读 checkpoint 张量、未评估尾 43 主判据、未做显著性检验。

## 8. 交付建议

1. 报告 §1 结论保持“速度成立但不登记工程提速”；补 R3 一句、R2 注释、R1 观测字段（可留待下次实现，不必重跑）。
2. 不因本审开启新实验；若后续再验 Arm D 精确复核，只需上述只读字段，不需新 profile。
3. 质量修复后仍需两 seed ON/OFF 与同一冻结门重判，不能沿用本轮读数。
