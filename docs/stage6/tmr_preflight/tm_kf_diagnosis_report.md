# KF-D 零完成诊断报告

日期：2026-10-22  
Revision1：仅收紧因果措辞（直接证据 vs 机制级推断），计数未重做。
输入：正式 attempt `output/s6/tmr_preflight/n5_prepare/attempts/attempt_20261022T013751Z` 的 `ctl_s0` / `n5_s0`；`ctl_s1` 仅作附录，不参与有效臂质量结论。  
脚本：`scripts/tm_kf_d_diagnose.py`；结果：`output/s6/tmr_preflight/post_n5/analysis/kf_d.json`。  
运行：`CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_kf_d_diagnose.py --attempt ... --out ...`。  
本批不新建采样平台、不重跑、不读取 N5 质量列来选择原因。

## 1. 分母复算

| 臂 | lifecycle train | accept_train 事件 | 零有效完成 | 服务窗 W accept_train |
|---|---:|---:|---:|---:|
| ctl_s0 | 371 | 371 | 254 | 354 |
| n5_s0 | 378 | 378 | 259 | 361 |
| ctl_s1（附录） | 379 | 379 | 261 | 362 |

- 零完成分母：`ctl_s0=254`、`n5_s0=259`。
- 服务窗 W = `[ready+5s, common_deadline)`，与总 accept_train 分母分开报告。
- 本地 UID 只在臂内连接；重复图像 occurrence 保留，未先按 MD5 去重。

## 2. 互斥主分类

| 臂 | A 从未选择 | B 选择后全部明确 skip | C 未终结/不可判 | U 字段缺失/身份冲突 | 合计 |
|---|---:|---:|---:|---:|---:|
| ctl_s0 | 5 | 248 | 1 | 0 | **254** |
| n5_s0 | 5 | 254 | 0 | 0 | **259** |
| ctl_s1（附录） | 11 | 250 | 0 | 0 | **261** |

每臂 `A+B+C+U` 与零完成分母严格相等；脚本内含守恒断言。U 未被当作“未选择”或“已 skip”。

### 2.1 A 类（从未选择）

| 臂 | frame_uid | entry_iter | 接纳 bin（20 s） | 结束时状态 |
|---|---|---:|---:|---|
| ctl_s0 | 421, 424, 425, 426, 427 | 2225–2240 | 6（120–140 s） | 仍在窗 |
| n5_s0 | 423, 424, 425, 426, 427 | 2132–2139 | 6（120–140 s） | 仍在窗 |

A 类全部在尾段进入，loop 结束时仍在窗口内。按“尾段保留实际长度”的规则，这是**机会不足**，不能记为确定调度遗漏。

### 2.2 C 类（未终结/不可判）

- ctl_s0：`uid=423`，`n_selections=1`，`first_sel_iter=2244`，结束时仍在窗，selected 后没有 skip/completion；属于 loop 结束前的未终结尝试。
- n5_s0：C=0。
- 该 1 个 C 不能用来推断 FIFO 或低纹理主因。

### 2.3 B 类（选择后全部明确 skip）

| 臂 | B 数量 | skip 原因 | 次数 |
|---|---:|---|---:|
| ctl_s0 | 248 | `unknown_or_future_auxiliary_depth` | 1612 |
| n5_s0 | 254 | `unknown_or_future_auxiliary_depth` | 1479 |

B 类所有 skip 原因一致，没有其他原因混入。B 中大量帧被选择多次仍零完成（例如 ctl_s0 的 uid 2/3/4/5/6 分别 21/20/19/18/17 次选择），说明不是“从未轮转到”，而是每次选择都在同一个辅助深度门控处退出。

### 2.4 交叉标注：离窗 vs 仍在窗

| 臂 | 截止前已离窗 | 截止仍在窗 | 未知 |
|---|---:|---:|---:|
| ctl_s0 | 234 | 20 | 0 |
| n5_s0 | 235 | 24 | 0 |

该交叉标注独立于 A/B/C/U，不相加进主分类。

### 2.5 接纳时间分层（固定 20 s）

| bin（相对 ready） | ctl_s0 | n5_s0 |
|---|---:|---:|
| 0–20 s | 47 | 45 |
| 20–40 s | 43 | 46 |
| 40–60 s | 47 | 44 |
| 60–80 s | 31 | 31 |
| 80–100 s | 28 | 28 |
| 100–120 s | 27 | 29 |
| 120–140 s（尾段实际长度） | 31 | 36 |
| 合计 | 254 | 259 |

### 2.6 首选时延（accept → 第一次 selected）

| 臂 | 有选择的零完成帧 | min | p50 | max |
|---|---:|---:|---:|---:|
| ctl_s0 | 249 | 0.025 s | 1.480 s | 5.278 s |
| n5_s0 | 254 | 0.006 s | 0.734 s | 3.182 s |

时延只描述“多久后被选中”，不证明选中后能完成。

## 3. 为什么 B 会全部落在辅助深度门控

### 3.1 输入账本

| 臂 | cloud admitted | cloud unknown | unknown 原因 |
|---|---:|---:|---|
| ctl_s0 | 1589 | 1950 | 1950 × `missing bag record provenance` |
| n5_s0 | 1536 | 1898 | 1898 × `missing bag record provenance` |
| ctl_s1（附录） | 1590 | 1964 | 1964 × `missing bag record provenance` |

没有 cloud 状态为 `future`；因此本批 B 的 skip 不是“未来信息被拒”，而是 **provenance unknown** 被同一 `unknown_or_future_auxiliary_depth` 分支合并拒绝。

### 3.2 记录级 provenance sidecar 的重复 header

`bag_provenance.jsonl`（两臂除 `run_id` 外记录一致；文件 SHA256 不同）：

| topic | records | unique headers | duplicate header groups | records in duplicate groups |
|---|---:|---:|---:|---:|
| `/cloud_registered` | 5859 | 4113 | 1432 | 3178 |
| `/rgb_img` | 2929 | 2929 | 0 | 0 |
| `/aft_mapped_to_init` | 2930 | 2816 | 114 | 228 |

`BagRecordProvenanceReader._next_by_header()` 的合同是：同一 header 匹配到多于一条未消费记录时返回 `None`（fail-closed），不按发送顺序猜测。

**直接证据（逐 occurrence 可核对）：**

- B 类每个零完成帧的 selected occurrence 都有 `skip(reason=unknown_or_future_auxiliary_depth)`；
- `inputs.sqlite3` 中没有 cloud `future` / `pending` / `discarded` 行；
- 因此该门控上的 cloud 状态是 `unknown`，不是 `future`；
- cloud unknown 行的 `reason` 全部为 `missing bag record provenance`。

**机制级推断（不是逐记录证明）：**

```
重复 cloud header（sidecar 统计）
  → _next_by_header 返回 None（代码合同）
  → cloud input_provenance = None
  → R3 classify('cloud', ...) = unknown
  → unknown_or_future_auxiliary_depth 分支 skip
```

这条链解释“unknown 为什么大量出现”，但持久化事件没有逐帧记录 `lidar_input_provenance` 的状态/原因，也没有保存 `BagRecordProvenanceReader.summary()`；因此**无法从现有数据区分**“记录尚未可见的 gap”与“重复 header”对每个 occurrence 的各自贡献。重复 header 的 1432 组/3178 条是 sidecar 侧的确定统计，不是逐 occurrence 的因果证明。

缺少的诊断接点（只登记，不在本修复实现）：在 skip 事件中记录 `lidar_input_provenance_status`、`reason`、`reader.duplicate_header_count`/`gap_count`，并在 run end 写 reader summary。没有该接点前，本报告只下机制级结论，不下逐记录因果结论。

### 3.3 是否需要新的来源身份修复

需要，但它是**独立后续项**，不在本批实现，也不作为 KF-E 候选的一部分：

- 已证实问题：sidecar 对 cloud 写入 5859 条记录，但只有 4113 个唯一 header；1432 个 header 重复，覆盖 3178 条记录。reader 无法唯一映射时 fail-closed。
- **保持 fail-closed**：重复 header 继续归为 `unknown`，不按第一个匹配、不按发布/接收顺序偏移、不按队列位置猜身份。
- **不修改 bag 数据/时间戳**：不得通过重打 header stamp、去重 payload 或改写源记录来“修复”身份；这会改变测量输入。
- **唯一 token 契约仍需设计**：若要修复来源身份，只能在不改数据的前提下增加可观测的唯一 token，并在接收侧做“token 不匹配即 `unknown`”的 fail-closed 关联；发布/订阅双方如何携带、丢消息/倍速/重放时如何保持，均未冻结，需单独设计评审。
- 在该契约冻结前，明确写“来源身份修法仍需设计”，不把改写源时间戳或按顺序猜身份列为可执行选项。
- 先补 `BagRecordProvenanceReader.summary()` 与逐帧 provenance reason，把“重复 header vs gap”分开，再决定是否需要 token；本批不实现。

## 4. 唯一候选（供 KF-E）

证据不支持“覆盖选帧”作为第一候选：

- A 类仅 5/254、5/259，且都在尾段、机会不足；
- B 类 248/254、254/259，主导原因是同一个执行门控；
- C 类仅 ctl_s0 1 个未终结尝试。

因此 KF-E 的唯一候选是**执行条件候选**，不是覆盖候选：

> **AUX-UNK fallback**：对辅助深度 provenance 分类为 `unknown` 的帧，丢弃该帧 LiDAR depth 并继续 RGB 训练；对 `future` 仍保持拒绝/延后。不改变覆盖、不改变窗口/reset/N、不引入未来信息。

该候选只处理“unknown 被当成 future 一起拒绝”的执行缺陷；重复 header 的来源身份修复另列后续项。候选实现与运行均未在本批执行。

## 5. 来源字段表

| 字段 | 来源 | 用途 | 未知/边界 |
|---|---|---|---|
| `frame_uid` | `frame_lifecycle.csv` | 臂内本地 UID | 不跨臂连接 |
| `image_md5` | `frame_lifecycle.csv` | 内容身份（跨臂对齐只作描述） | 重复 occurrence 保留 |
| `n_selections` / `n_updates` | `frame_lifecycle.csv` | 零完成分母 | 与事件不一致时进 U |
| `entry_iter` / `exit_iter` / `exit_reason` | `frame_lifecycle.csv` | 离窗/仍在窗交叉标注 | `-1` 表示 loop 结束时仍在窗 |
| `accept_train.frame_uid` | `events.sqlite3` | 把 occurrence 连到本地 UID | 缺失则 U |
| `selected/skip/optimizer_completed.occurrence_id` | `events.sqlite3` | A/B/C 判定 | 无日志不当“未选择” |
| `topic,status,payload.reason` | `tmr_r3/inputs.sqlite3` | cloud unknown 原因 | 只覆盖 Provider 观察到的输入 |
| `topic_key,header_time_sec` | `bag_provenance.jsonl` | 重复 header 统计 | 记录级边界，不含消息内部组成 |

## 6. 结论与边界

- 已直接证实：零完成的主类是“已 selected、随后以 `unknown_or_future_auxiliary_depth` skip”；cloud 账本没有 `future`，因此该分支这次实际处理的是 `unknown`。
- 机制级推断：重复 header → reader fail-closed → provenance unknown → 该 skip；但逐 occurrence 的 provenance 状态未落盘，不能把 sidecar 重复统计当作每个 B 帧的逐记录证明。
- 未知项：`not-yet-visible gap` 与 `duplicate header` 的逐 occurrence 占比不可分；A 类尾段机会不足不能用更多聚合次数推断；C 类仅 1 个未终结尝试。
- 不据此宣称 N5 调度普遍无效；不据此修改 test 分数、阈值或历史裁定；不把机制级推断写成确定根因。
- 下一候选只提交 AUX-UNK fallback，并按 KF-E 预注册审核；重复 provenance 修法作为独立后续任务，并先补上述诊断接点。
