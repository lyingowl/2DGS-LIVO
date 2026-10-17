# KF-E fixed-40 资产审查（限定范围）

日期：2026-10-22  
复核对象：`scripts/tm_kf_e_assets.py`、`output/s6/tmr_preflight/kf_e_prepare/`、`frozen_test40.json`、当前 bag `output/s6_iso/derived_w1.bag`，以及当前同步接点 `ros_bridge.py`。  
复核方式：CPU/只读；不修改源码、产物、`plan.md`；不运行 GPU；不重审 RUN-END/KF-D，不读旧阶段报告。  
报告口径核对：`docs/stage6/tmr_preflight/tm_kf_e_assets_report.md`（SHA256 `e8df4149…`），在机器证据复核完成后只用于核对表述。

## 0. 裁定

| 问题 | 裁定 |
|---|---|
| 40 张图像身份/hash | **通过**：40/40 payload MD5、image MD5、header、PNG 逐像素一致 |
| 38 个可用资产 | **通过**：38 个 SE(3)/内参/图像有效，blocked 两项未进入 `assets.npz` |
| 4131/8228 的重复 odom 时间戳阻断 | **数据层面成立**：同一 header 下确有两个不同位姿；在“不猜位姿”的 fail-closed 口径下阻断成立 |
| 该阻断是否为既有 KF-E 要求 | **不是**：`exactly one ATS contact` 与 `material same-header tie` 是本轮资产准备新增的门槛，不是 `tm_kf_candidate_prereg.md` 已冻结的原文要求 |
| ATS 离线确定性配对能否声称“生产一致” | **不能**：只能声称“同一 ATS 类 + 冻结参数在 bag 顺序下的确定性 replay”，不能声称与生产运行时一致 |
| 当前能否开 GPU | **不能**：38/40，`experiment_condition_satisfied=false`；既有 40/40 端点未满足 |
| 是否发现新的数据损坏 | **没有**：40 张图像和 38 个资产均可复算；问题在协议/口径，不在资产完整性 |

## 1. 复核边界

本轮只检查：

- 冻结 40 清单的身份与 hash；
- 40 张 RGB 与 38 个 pose/intrinsics 资产；
- 4131/8228 的重复 odom header 案例；
- ATS 离线 replay 与生产同步接点的关系；
- “新增门槛”与既有 KF-E 要求的区分；
- GPU 是否可开。

未检查：候选 flag 实现、terminal 地图快照、四臂训练命令、RUN-END/KF-D、旧阶段选帧历史。未重跑资产抽取（报告称第二次抽取逐字节一致，本轮未复验）。

## 2. 冻结 40 与图像 hash

`frozen_test40.json`：

- SHA256 `38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4`；
- identity canonical hash `be3dda86…` 与 `identity_list_sha256` 一致；
- manifest canonical hash `84b06551…` 与 `manifest_sha256` 一致；
- 40 个唯一 `record_index`，10 个 stratum 各 4 张；
- `rule_text` 明确 `SHA256('kf-e-fixed40-v1:'+image_md5)` 分层取前 4，`no quality column read`；
- `selected`/`identities` 字段只有 record、时间、尺寸、编码、image/payload hash、ordinal、stratum，没有质量/分数列。

独立从当前 bag 重算 40 张：

- payload MD5、image MD5、width/height/encoding、header time 全部匹配；
- 40 个 PNG 解码后重算 image MD5 全部匹配；PNG 文件 SHA256 与 `bundle_sha256.json` 全部匹配；
- 未发现缺图、错图或 hash 漂移。

结论：40 张图像身份与 hash 通过；“选择不读质量”在冻结清单口径上成立（本轮未重算旧 split 的选帧过程）。

## 3. 38 个资产

`preflight.json`：

- `frozen=40`、`rgb_decoded=40`、`usable=38`、`blocked=2`；
- `verdict=incomplete_kf_e_assets`，`experiment_condition_satisfied=false`；
- blocked `record_index` 为 `4131`、`8228`。

`assets.npz`：

- 38 条记录，记录集合与 `usable_assets_manifest.json` 完全一致；
- 不含 4131/8228；
- `w2c` 有限、旋转 orthonormal（det≈1）、缩放内参有效、图像 `240x320x3 uint8`、`odom_delta_sec <= 0.05`；
- 未发现无效 pose、越界内参或图像形状错误。

结论：38 个资产本身完整可用；但 38/40 不满足既有 KF-E 的 40/40 端点。

## 4. 4131/8228：重复 odom header 阻断

独立从当前 bag 重放记录序号后得到：

| RGB record | image header | nearest odom | 同 header | 位姿差 | ATS trace 选中 |
|---:|---:|---|---|---|---:|
| 4131 | `1732437281.4420066` | 4132, 4136 | 是，`1732437281.4621224` | 平移 `0.037744 m`；旋转 Fro `0.0084524` | 4132 |
| 8228 | `1732437332.6631396` | 8224, 8225 | 是，`1732437332.6631396` | 平移 `0.042711 m`；旋转 Fro `0.0117655` | 8225 |

- 4131 的两个 odom 记录 bag time 相差约 `0.0101 s`，但 header 完全相同；
- 8228 的两个 odom 记录 header 与 bag time 都相同；
- 两组位姿差都远大于数值噪声，属于真实的“同 header 不同 pose”；
- 资产准备没有选其中一个，而是把该 RGB 标为 `blocked_duplicate_odom_header_stamp`，不写入 pose。

**阻断是否成立：**

- 若目标是“位姿必须唯一、可复算、不得猜”，则**成立**：现有证据无法在不引入新规则的情况下判定哪一个 odom 才是该图像的合法绑定；任选一个都会把 3.8–4.3 cm/0.008–0.012 rad 的差异带进评测。
- 但这不是既有 KF-E 冻结条款的直接结论：`tm_kf_candidate_prereg.md` 只要求 40/40 资产可复算、位姿有限；没有写“必须恰好一个 ATS contact”或“nearest 同 header 不同 pose 必须阻断”。这两个条件是 `tm_kf_e_assets.py` / 报告新增的资产准备门槛。
- 因而正确的表述是：**数据层面的歧义成立，fail-closed 阻断是可辩护的新门槛；不能把它倒写成“KF-E 一直要求这样”。**

## 5. ATS 离线配对与生产一致性

当前生产接点：

- `ros_bridge.py:149-162` 使用 `message_filters.Subscriber` + `ApproximateTimeSynchronizer(queue_size=10, slop=0.05)`，回调 `sync_callback`；
- 生产接收是 ROS transport 异步回调，跨 topic 没有全局到达顺序；
- ATS 在相等 header 下的选择依赖其内部队列状态和到达顺序，不是逐帧 nearest 查询。

资产脚本：

- 用 `SimpleFilter.signalMessage()` 按合并后的 bag 记录顺序重放；
- 使用相同的 ATS 类、`queue_size=10`、`slop=0.05` 和 header stamp；
- 用 stub ROS clock，未经过 ROS master/transport/回调调度；
- ATS 选中记录只是 audit trace；脚本另外用“nearest 同 header 不同 pose”做阻断，二者不是同一规则。

**结论：**

- 可以声称：“同一 `ApproximateTimeSynchronizer` 类、相同参数、在固定 bag 顺序下的确定性离线 replay”。
- **不能声称**：“与生产运行时一致/生产等价”。生产到达顺序、队列压力和回调调度都可能改变相等 header 下的选择；4131 选 4132、8228 选 8225 也说明 ATS 选择不是简单按 nearest 或 bag 顺序固定。
- **不能把 nearest 等同 ATS**：nearest 只是离线诊断；报告已正确写明“ATS contact 可能不同于 nearest”，这一点口径正确。
- 报告中的 “production ATS replay”“Production contracts used”以及“This supports the ATS-contact binding rule”应降级为“offline replay / current-bag consistency”。报告引用的 13/14 旧 probe 一致只能支持当前 bag 的可重复性，不能证明生产一致性。

## 6. 新条件与既有要求

已核对 `tm_kf_candidate_prereg.md`：

- 既有要求：40 张固定身份、40/40 资产/评测路径可复算、位姿有限、内参有效、启动前预检通过；
- 既有文本**没有** “exactly one ATS contact” 或 “material same-header tie” 的原文；
- 因而“逐帧必须恰好一个 ATS contact、nearest 同 header 不同 pose 必须阻断”属于**本轮新增的资产准备门槛**，不是既有 KF-E 要求。

这不否定该门槛的合理性：在无法证明生产一致、又不愿猜位姿时，fail-closed 是安全默认。但它必须被记录为“新条件”，并让用户/Planner 明确接受，不能作为“既有要求”直接宣布 38/40 合格或不合格。

## 7. 当前 GPU 裁定

**不能开 GPU。**

直接原因：

1. `usable=38/40`，`experiment_condition_satisfied=false`；既有 KF-E 端点要求 40/40。
2. 4131/8228 的位姿绑定没有冻结规则；即使接受 38 张，也只能是诊断子集，不是主端点。
3. ATS 离线 replay 不能声称生产一致；在未冻结“离线 replay 作为评测侧绑定”前，不能用它把两个 blocked 帧补成 40。
4. 候选 flag、terminal 快照、四臂/评测命令仍属下一任务（本轮不展开）。

## 8. 需用户/Planner 决定的最小协议问题

1. **端点是否允许 38/40？**  
   若否（推荐保持既有 40/40）：必须补一个合法绑定或替换身份。若是：必须明确改为“38 张诊断端点”，不能静默把 38 当 40，也不能删帧凑分母。

2. **若要保持 40，4131/8228 的 tie 如何合法解？**  
   可选：(a) 冻结一个确定性的离线 ATS replay 规则并接受其为评测侧绑定；(b) 用生产侧日志/额外 provenance 证明唯一 odom；(c) 替换这两张身份并重新冻结 40。三者都需要用户/Planner 明确授权，不能由资产脚本自行选择。

3. **离线 ATS replay 是否可作为 KF-E 的 pose 来源？**  
   若可以，必须写明“固定 bag 顺序的确定性 replay”，冻结 queue/slop/顺序，并禁止“生产一致”措辞；若不可以，则需要生产侧同步日志或其他独立证据。

4. **新门槛是否正式采纳？**  
   “恰好一个 ATS contact + material same-header tie 阻断”应登记为新增资产门槛；若不采纳，应删除该门槛并按既有 40/40 规则重新评估，而不是把新门槛当成旧要求。

## 9. 证据

| 文件 | 说明 |
|---|---|
| `output/s6/tmr_preflight/kf_e_assets_review/verify_assets.py` | 独立复核：frozen hash、40 图 hash、38 资产、4131/8228 重放、ATS 口径 |
| `output/s6/tmr_preflight/kf_e_assets_review/verify_assets.json` | 机器结果：`data_pass=true`、`gpu_ready=false`、40/38/2、两组 material ambiguity |
| `output/s6/tmr_preflight/kf_e_prepare/preflight.json` | 资产准备自报：`incomplete_kf_e_assets`、`experiment_condition_satisfied=false` |
| `output/s6/tmr_preflight/kf_e_prepare/blocked_pose_candidates.json` | 4131/8228 的候选记录与位姿差 |
| `docs/stage6/tmr_preflight/tm_kf_e_assets_report.md` | 报告口径核对；SHA256 `e8df4149…` |

复跑：

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
/usr/bin/python3 output/s6/tmr_preflight/kf_e_assets_review/verify_assets.py
```
