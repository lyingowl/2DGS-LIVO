# Post-N5 Revision1 独立复验（限定范围）

日期：2026-10-22  
复核对象：`output/s6/tmr_preflight/post_n5/delivery.md`（Revision1）及其声明的交付物。  
复核方式：CPU 定点复验；不修改源码、`plan.md`、旧 review 或旧 evidence；不启动 GPU。  
本轮只核用户指定的五项：训练三处 rejected token、7/7 反例、B4 来源修法措辞、B5 暂静文档、DYN-C 时钟原点/乱序修订。已通过的 KF-D 计数与旧测试不复审；B2/B3 候选与 40 资产未实现按用户指令留给下一准备任务。

## 0. 裁定

**RUN-END 可以作为下一准备任务的共同基线：是（限定为 RUN-END 关闭协议 + 训练循环写 token）。**

- 本轮没有发现新的阻断项；Revision1 对旧 B1（训练循环 rejected token 仍执行 body）的修复成立。
- 三处生产写点均把写体放在守卫的 `else` 分支，不在拒绝分支内；三种 token 的 CPU 反例均不执行 body，且拒绝可审计。
- `scripts/test_run_end.py` 7/7 通过；总 patch 与 `v1 + Revision1` patch 均对冻结 baseline 逐字节一致（13/13）。
- B4 已删除“重打时间戳/顺序匹配”作为可执行修法，改为 fail-closed + 不改数据 + 未冻结 token 契约。
- B5 已补暂静保留、复动 ghost 风险、静止判据/滞回待调研，并进入验收表。
- DYN-C 已把相对水位归一到绝对源域，并明确“普通乱序 ≠ seek”、重复 stamp 不算新观测。
- 撤回的 RUN-END-A 早退共享 R3 假设不再列为阻断；本轮未重开该路径。
- **B2/B3 仍未关闭**：KF-E 候选 flag、40 张资产、可执行评测命令均不存在。这不阻断 RUN-END 基线，但阻断任何 KF-E GPU 运行；下一任务必须先实现/冻结。

## 1. 权威与完整性

以 `delivery.md`（Revision1）为权威，不读取动态工作树的未声明改动。

| 项 | 实测 | 结论 |
|---|---|---|
| 总 patch `increment.patch` | `a8066b2ee92f0cb40c0ae489e9e5853b26fe22025d9b253226f6829b03621f4c` | 与 delivery 一致 |
| 返工 patch `revision1/increment_revision_v1_to_v2.patch` | `95a0abca2354face0cad1a779edc80fbd6c898f53f3794237134934bced024a1` | 与 delivery 一致 |
| 首版 patch `revision1/patch/increment_v1.patch` | `8e58dd4b6865f306d4ddd7a94bc087d8e74124bfe46127c37d71b4a3b888cd94` | 原样保留 |
| `sha256_task_files.txt` | 21/21 条目存在且哈希匹配；文件 SHA256 `23452ff2b701d2af24d10975996285c67ed918970ba7afc93ff00a2eaddbeebd` | 自洽 |
| 总 patch 应用到 `baseline/files` 临时副本 | `patch` 返回 0；13/13 与当前交付文件 `cmp` 一致 | 逐字节一致 |
| 先 v1、再 Revision1 patch | 两次 `patch` 均返回 0；13/13 与当前交付文件 `cmp` 一致 | 逐字节一致 |

说明：当前 `sha256_task_files.txt` 是 Revision1 版本（21 条，覆盖源码、脚本、文档、patch 与证据）；首版清单保留在 `revision1/sha256_task_files_v1.txt`。本轮没有改写任何交付文件。

证据：`output/s6/tmr_preflight/post_n5/review_revision1/patch_apply_check.sh` / `.log`。

## 2. RUN-END-B：三处训练写点的 rejected token

### 2.1 结构复核（AST，不靠字符串计数）

`train_slam.py` 中恰好有 3 个 `with _mutation_scope as _mutation_token:`：

| 站点 | 位置 | 拒绝分支 | 写体位置 |
|---|---|---|---|
| `densify_and_prune` | 约 4169–4199 | 仅 `logwarn_throttle` | `else` 内：`densify_and_prune`、`_write_prune_log_row`、`_run_scheduled_gaussian_merge` |
| `opacity_reset` | 约 4201–4228 | 仅 `logwarn_throttle` | `else` 内：`reset_opacity`、`_write_prune_log_row` |
| `dynamic_prune` | 约 4314–4344 | 仅 `logwarn_throttle` | `else` 内：`decay_opacity`、`prune_points`（含 decay 与原样 prune 两个分支） |

AST 检查结果：

- 3/3 个 `with` 均绑定 `_mutation_token`，守卫均为 `not _mutation_token.get('allowed', True)`；
- 拒绝分支没有任何 map 写调用泄漏；
- 三处写体均位于 `else`；
- 生产代码没有裸 `with _mutation_scope:`。

这与 delivery 的语义一致：`map_mutation` 的 context manager 只负责记录/同步，不能自行抑制 body；调用方必须检查 `allowed`。`utils/tmr_boundary.py` 的 docstring 已明确该契约，`begin_map_mutation()` 在提交时过截止会写入 `_map_write_rejections` 并返回 `allowed=false`，`end_map_mutation()` 对拒绝 token 直接返回。

### 2.2 三种 token 的 CPU 反例

在同一 probe 上先让外层 `map_write_allowed()` 通过，再把共同截止移到过去，分别请求三种写：

| 观测 | 结果 |
|---|---|
| 外层 gate | `true` |
| `densify_and_prune` / `opacity_reset` / `dynamic_prune` token | 三者均 `allowed=false`、`submitted_after_deadline=true` |
| body 执行 | 三者均 `false` |
| `_map_mutations` | 0 |
| `_map_write_rejections` | 3（每次请求一条） |
| terminal `map_mutation_after_deadline` | `false`（未把拒绝伪标成污染） |
| terminal `map_write_rejection_count` | 3 |

证据：`review_revision1/verify_revision1.py` / `.json`（`rejected_token` 段）。作者侧 `revision1/verification/run_end_b_revision_check.py` 也已独立重跑，结果同为 PASS（单 kind `body_executed=false`、rejection=1）。

### 2.3 7/7 反例

独立执行：

```bash
CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/test_run_end.py
```

结果：`status=pass`，7 个 case 全部 `pass`，无失败。覆盖 shutdown 幂等/超时、迟到回调、Provider join、截止前/跨截止/截止后写、绕过前置 guard 的 Provider 写点，以及本轮新增的 `case_rejected_token_does_not_execute_body`。

证据：`review_revision1/verify_revision1.json` 的 `test_run_end` 段。

## 3. B4：KF-D 来源身份修法措辞

`docs/stage6/tmr_preflight/tm_kf_diagnosis_report.md` §3.3 已改为：

- 保持 fail-closed：重复 header 继续 `unknown`，不按第一个匹配、不按发布/接收顺序偏移、不按队列位置猜身份；
- 不修改 bag 数据/时间戳：不得重打 header stamp、去重 payload 或改写源记录；
- 唯一 token 契约仍需设计；token 不匹配即 `unknown`；发布/订阅携带方式与丢消息/倍速/重放行为均未冻结；
- 先补 `BagRecordProvenanceReader.summary()` 与逐帧 provenance reason，区分 duplicate header vs gap，再决定是否需要 token；
- 本批不实现来源身份修复。

旧版中“显式去重/重打时间戳”和“顺序一对一匹配”作为可执行修法的表述已不存在。§3.2 同时把“直接证据”和“机制级推断”分开：重复 header 的 1432 组/3178 条只作为 sidecar 统计，不写成每个 B 帧的逐记录因果证明。

结论：B4 通过。因果强度仍只到机制级；这符合当前事件能支持的强度，没有过度声明。

## 4. B5：DYN-M 暂静保留与复动风险

`docs/stage6/tmr_preflight/tm_dyn_method_proposal.md` 已补：

- §4.5 单列“暂静保留与复动伪影风险”：暂静对象按当前状态保留；复动后旧点可能成为 historic ghost；阶段 6 只标记/报告，不删历史点；历史删点属阶段 8，须另行授权。
- 单列指标：复动 ghost 率、静态误报、旧标记撤销延迟、复动确认延迟；不得把复动 ghost 当作检测漏检隐藏。
- §4.6 明确“静止判据与滞回：需要调研”：可靠静止证据、进入/退出 static、撤销旧动态的滞回均未冻结；遮挡保持 `occluded`，低证据保持 `unknown`；未冻结前不得把 `static` 当验收通过；不得用“未检测到运动”当静止证据。
- 验收表新增“复动 ghost 率”行。

结论：B5 通过；满足用户“暂时静止的可移动物体按当前状态保留”的目标，也明确保留了复动 ghost 这一已知风险。

## 5. DYN-C：时钟原点与乱序

`docs/stage6/tmr_preflight/tm_dyn_clock_protocol.md` 的修订：

- 字段拆分为 `source_stamp_sec`（绝对）、`bag_progress_sec`（相对冻结 origin）、`epoch_source_origin_sec`（绝对源原点）、`replay_watermark_relative_sec`（相对）、`replay_watermark_source_sec`（归一后的绝对水位）。
- `evidence_age_sec = replay_watermark_source_sec - source_stamp_sec`，仅同 epoch；明确禁止 `bag_progress_sec - source_stamp_sec` 或相对水位直接减绝对 stamp。
- 普通乱序：单条 `source_stamp` 回退但 watermark 未回退，只标 `out_of_order`、计数，不递增 epoch、不清状态、不记 seek。
- 真正 seek/backward：只有 watermark 回退或显式 seek/backward 才开新 epoch、清 pending/confirmed、递增 `seek_count`。
- 重复 stamp：`source_stamp` 相等计入 `duplicate_stamp_count`，不算新观测，不刷新看门狗、不延长 TTL；只有严格前进才算新观测。
- 门限边界统一写成 `<=`/`>`，并明确不得使用未写明的 `>=` 变体。

结论：DYN-C 的原点域混用与“乱序当 seek”两个问题在设计层已关闭。

实现前仍需冻结一项（非本轮阻断）：`epoch_source_origin_sec` 在每个 epoch 建立时如何取得（bag 起点、首条消息、或 seek 后的绝对进度）尚未写成唯一规则。该细节不影响本轮 RUN-END 基线裁定，但在 DYN-C 接线前必须冻结，否则相对水位归一仍可能依赖实现侧约定。

## 6. B2/B3 与 KF-E 状态

按用户本轮指令，B2/B3 不作为本批返工项；复核只确认交付没有虚假宣称：

- `tm_kf_candidate_prereg.md` 仍写明 `B2 尚未关闭`、当前没有可执行命令、命令模板含 `...` / `<ATTEMPT>` 占位符且“不可直接执行”；
- 候选 flag `--aux_depth_unknown_policy drop_depth_continue_rgb` 尚未实现；
- 预注册与 delivery 仍写明 N5 terminal 只有固定 40 张中的 `ctl_s0 7/40`、`n5_s0 9/40`；没有 40/40 资产；
- B3 的深度消费者表已补，但按预注册仍属“下一任务实现 + CPU 反例”，不是本批已验收；
- delivery 明确写 `KF-E 不可运行`，没有把 RUN-END 通过等同于 KF-E 条件满足。

结论：B2/B3 保持未关闭，符合用户“下一准备任务再补实现”的边界；不构成本轮 RUN-END 阻断，但构成 KF-E GPU 运行的硬条件。

## 7. RUN-END 基线裁定

**可以作为下一准备共同基线。** 基线范围与条件如下：

1. 基线代码以 `increment.patch`（`a8066b2e…`）应用到 `baseline/files` 的结果为准；下一任务不要从可变的实时工作树重新取文件。
2. RUN-END-A 正常主循环路径未被 Revision1 修改；`CameraProvider.shutdown()` 仍关闭 `self._probe`（frame-identity），共享 R3 仍由 `train_slam.py` 在两个 Provider 停止后统一关闭。已撤回的早退共享 R3 假设不再列为阻断。
3. RUN-END-B 的旧 B1 已由三处 token guard 关闭；拒绝请求不执行 body，terminal 可审计，跨截止已提交写仍按旧契约标污染。
4. 该基线只证明 CPU 关闭/写契约，不证明 SIGSEGV 根因，也不证明 GPU 收尾安全。
5. 下一任务若进入 KF-E，必须先完成 B2/B3：候选 flag、40/40 资产冻结与预检、无占位符的四臂命令与 fixed-40 评测命令、首失败停止；在此之前不得开 GPU。
6. DYN-M 的静止判据/滞回、DYN-C 的 epoch origin 取得方式，分别在其实现任务前冻结；不影响本轮 RUN-END 基线。

## 8. 本轮未做

- 未重算 KF-D 计数、未重做 selected→skip 配对；该项已在旧 review 通过。
- 未复跑旧测试全集；只跑用户指定的 `scripts/test_run_end.py` 7/7。
- 未实现、未生成、未评测 KF-E 候选或 40 张资产；未使用 GPU。
- 未修改源码、`plan.md`、旧 review、旧 evidence；只新增 `review_revision1/` 证据。

## 9. 证据索引

| 文件 | 用途 |
|---|---|
| `output/s6/tmr_preflight/post_n5/review_revision1/verify_revision1.py` | AST、三 kind token 反例、7/7、文档标记、manifest 复核 |
| `output/s6/tmr_preflight/post_n5/review_revision1/verify_revision1.json` | 上述检查的机器结果（总 `pass=true`） |
| `output/s6/tmr_preflight/post_n5/review_revision1/patch_apply_check.sh` | 总 patch 与 v1→Revision1 patch 的逐字节复验 |
| `output/s6/tmr_preflight/post_n5/review_revision1/patch_apply_check.log` | 13/13 + 13/13、`PATCH_INTEGRITY=PASS` |
| `output/s6/tmr_preflight/post_n5/revision1/verification/run_end_b_revision_check.py` / `.json` | 作者侧单 kind 反例；本轮已独立重跑 |
