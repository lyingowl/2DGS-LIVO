# SVC-B1 OFF 资源门反例定点复核

**审查日期：2026-10-26。角色：独立 Reviewer。**
**快照：2026-10-26 03:22 PDT。只读；未改源码、未回放、未重审其它项；Coder 的本次失败报告不覆盖。**

## 结论

**这是 runner 的检查时序 bug，不是字段名错配，也不是真实资源样本缺失。**

`off/resource_samples.jsonl` 最终有 **67 行**，其中 FAST-LIVO2 `pid/rss` **66 行**、D5 `pid` 67 行/`rss` 66 行，FAST-LIVO2 与 D5 的有限 CPU 各 **65 个**。字段就是 `fastlivo_pid`、`fastlivo_cpu_pct`、`fastlivo_rss_kb`、`d5_pid`、`d5_cpu_pct`、`d5_rss_kb`，与 runner/analyzer 检查使用的字段完全同名。

失败原因是：runner 在 `result` 判定阶段读取 `resource_samples.jsonl`（`scripts/tm_fast_livo_cleanup_b1_run.py:515-527`），而 `Sampler.finish()` 到 `finally` 才写文件（`:534`）；检查时文件尚未落盘，随后才写出 67 行。因此 `exit.json` 的 `ok=false / FAST-LIVO2 resource samples missing` 是**检查器时序造成的假阴性**。

**已有 OFF 数据足以闭合原冻结资源合同。** 可以在保存原 `exit.json`/`pair_stopped.json`、保持 native FAST-LIVO2/D5 及命令不变、只重新 hash runner/analyzer 验证器的条件下，**补做原定 ON 一次，无需重复 OFF**；但必须按下面 §5 的窄 revalidation 记录执行，不能直接忽略原 `ok=false`。

## 1. OFF 实际记录

`off/exit.json`：

| 字段 | 值 |
| --- | --- |
| `ok` | `false` |
| `reason` | `FAST-LIVO2 resource samples missing` |
| `bag_exit_code` | `0` |
| `d5_exit_code` | `0` |
| `fastlivo_exit_code` | `0` |
| `bag_timeout` | `false` |
| `census_exists` | `true` |
| `started_unix` / `ended_unix` | `1793010379.499` / `1793010416.828` |

资源文件在失败记录之后已经落盘：

| 项 | 值 |
| --- | ---: |
| `resource_samples.jsonl` 行数 | 67 |
| FAST-LIVO2 `pid` 行 | 66 |
| FAST-LIVO2 `rss_kb` 行 | 66 |
| FAST-LIVO2 有限 `cpu_pct` | 65 |
| D5 `pid` 行 | 67 |
| D5 `rss_kb` 行 | 66 |
| D5 有限 `cpu_pct` | 65 |
| 采样跨度 | 33.04 s（覆盖 30 s bag 窗口 + 收尾） |

第一行在 `fastlivo_pid` 尚未取得时只含 D5，随后行同时含两进程；这不影响“至少一个有效 FAST-LIVO2、至少一个有效 D5 样本”的冻结合同。

## 2. 检查器时序，而不是字段名

runner 的顺序是：

1. `execute()` 完成各门检查；
2. 在 `:515-527` 读取 `resource_samples.jsonl` 并计算 `have_fast/have_d5`；
3. 把 `result` 以及 `exit.json` 写入；
4. 直到 `finally` 的 `:534` 才调用 `sampler.finish()`；`Sampler.finish()` 在该方法内才 `open(self.path,'w')` 写入文件。

因此检查时看到的是“尚未写出的文件”，而不是“字段名不对”。字段名核对：

- 数据：`fastlivo_pid`、`fastlivo_cpu_pct`、`fastlivo_rss_kb`、`d5_pid`、`d5_cpu_pct`、`d5_rss_kb`。
- runner：`s.get('fastlivo_pid')`、`s.get('fastlivo_rss_kb')`、`s.get('d5_pid')`、`s.get('d5_rss_kb')`（`:519-522`）。
- analyzer：同样四字段（`scripts/tm_fast_livo_cleanup_b1_analyze.py:442-446`）。

**结论：字段匹配；失败是写文件晚于检查。**

## 3. 用已有 OFF 数据复验资源合同

不新增采样，直接对已有 `off/resource_samples.jsonl` 复算；方法与 analyzer `stats()` 一致（过滤非有限 CPU，RSS 取有效行）：

### 3.1 全文件（analyzer 语义）

| 进程 | CPU n | CPU p50 / p95 / max (%) | RSS n | RSS p50 / p95 / max (KB) |
| --- | ---: | --- | ---: | --- |
| FAST-LIVO2 | 65 | 127.859 / 143.872 / 159.827 | 66 | 192536 / 230492 / 230512 |
| D5 | 65 | 69.923 / 85.897 / 99.889 | 66 | 168308 / 169056 / 169120 |

FAST-LIVO2 CPU >100% 是进程多线程累计 CPU%，不是异常；合同没有 CPU 上限。

### 3.2 bag 30 s 窗口敏感性（只作披露，不换主口径）

| 进程 | CPU n | CPU p50 / p95 / max (%) | RSS n | RSS p50 / p95 / max (KB) |
| --- | ---: | --- | ---: | --- |
| FAST-LIVO2 | 59 | 129.851 / 144.079 / 159.827 | 60 | 183596 / 218284 / 229700 |
| D5 | 60 | 69.925 / 86.006 / 99.889 | 60 | 168292 / 169040 / 169056 |

两套口径都满足“资源样本存在且可给 p50/p95/max”；没有改变任何阈值。主表用 analyzer 全文件语义与实际产物一致；bag-window 表只用于说明收尾 3 s 对尾分位的影响。

## 4. OFF 其它冻结门

OFF 的资源门之外均通过：

- bag/D5/FAST-LIVO2 退出码均 0，`bag_timeout=false`。
- census：`apply=false`、`census_rois_ok=true`，区域恰为 `person_uid31/person_uid79/static_sentinel`；`cloud_publish_count=1185`、`map_processing_count=1781`、`totals.nodes=6006`、`census_total_ms=30.764`、`started_lidar_stamp=1732437229.341162`、`last_source_stamp=1732437259.274655`、`census_unix=1793010416.632`（晚于 started）。
- D5 summary：`cloud_messages=1185`、`processed=591`、`core_errors=0`、`publish_errors=0`、`session.active.session_id=fastlivo-18e20d7119a13b4b-57d36`，与 census 一致。
- `runtime.jsonl`：1781 行，与 `map_processing_count` 一致。
- OFF 运行代码 `off/code_hashes.json` 的 17 项与最终 `prepare/code_hashes.json` **完全一致**（包括 runner `be65fda0…`、analyzer `8ded2d56…`、C++/D5/命令）；OFF 确实使用最终冻结 native 代码，未在中途换实现。
- `pair_stopped.json` 保存了原停止原因；`off/exit.json` 原失败记录未被覆盖。

因此，OFF 的失败只发生在 `resource_samples.jsonl` 的写-读顺序，不是数据缺失，也不是 native 运行失败。

## 5. 最小修法（只动验证器）

### 5.1 runner（根因）

在 `execute()` 的资源检查之前完成采样收尾，并用返回的样本，而不是再读尚未写出的文件：

```python
# scripts/tm_fast_livo_cleanup_b1_run.py, before resource check
if sampler is not None:
    samples = sampler.finish()
    sampler = None
else:
    samples = []
```

然后 `have_fast/have_d5` 直接对 `samples` 判断；`finally` 中改为仅当 `sampler is not None` 时再 `finish()`，避免二次写。这样 `resource_samples.jsonl` 在 `exit.json` 之前落盘，`before/after` 语义不变。

也可以只把现有 `finally` 的 `sampler.finish()` 提前到资源检查之前；关键是**先 finish/write，再检查/写 exit**。

### 5.2 analyzer（只用于本次已有 OFF）

因为原 `off/exit.json` 仍是 `ok=false`，不能悄悄把它改成 true。建议保存原文件，新增一个窄 revalidation：

`output/s6/tmr_preflight/fast_livo_cleanup_b1/off/resource_revalidation.json`

至少包含：

```json
{
  "schema": "tmr-b1-resource-revalidation-v1",
  "original_exit_sha256": "1c4a4d64...",
  "original_reason": "FAST-LIVO2 resource samples missing",
  "resource_samples_sha256": "5d32bb11...",
  "resource_gate_pass": true,
  "fastlivo_pid_rows": 66,
  "fastlivo_rss_rows": 66,
  "fastlivo_cpu_n": 65,
  "d5_pid_rows": 67,
  "d5_rss_rows": 66,
  "d5_cpu_n": 65,
  "all_other_gates_pass": true,
  "accepted_for_pair": true,
  "basis": "runner checked resource_samples before Sampler.finish wrote it; data exists and meets the original presence/stats contract"
}
```

`validate_pair()` 的最小改动：

- 原 `exit_info.ok` 检查处，只有在 **`exit_info.ok=false` + reason 精确等于上述字符串 + `resource_revalidation.json` 的 `original_exit_sha256`/`resource_samples_sha256` 匹配 + `resource_gate_pass=true` + `all_other_gates_pass=true`** 时，才把这一条资源错误视为已闭合；
- 其它所有检查（census 新鲜度、精确区域、D5 errors、runtime、source 水位、处理计数 ratio）保持原样，不豁免；
- 不把 revalidation 作为通用 override；它只对应本次 OFF 的 exit hash 和资源文件 hash。这样不是降低门槛，而是纠正“文件尚未写出”的假阴性。
- 若不想改 analyzer，则不能按冻结 `pair_valid` 合同补做 ON；只能重跑 OFF。这是明确的分叉。

### 5.3 hash/冻结

只改 runner/analyzer 后：

- 重新生成 `code_hashes.json`（仅这两个条目变化；native FAST-LIVO2/D5 文件 hash 不变）；
- 重新生成 `task_2dgs.patch`/`diff_stat`；`task_fastlivo.patch` 不变；
- 更新 prepare report/readiness；原 `off/exit.json`、`off/resource_samples.jsonl`、`pair_stopped.json` 和 Coder 失败报告保留；
- 不需重建 FAST-LIVO2，不需重跑 OFF，不需回放。

## 6. 是否可补做 ON 一次、不重复 OFF

**可以，但仅限上述“验证器修复 + 本次 OFF revalidation”路径；不是无条件放行。当前不能立即跑 ON；完成 §5 的最小修法后即可补做原定 ON 一次。**

条件：

1. 原 `off/exit.json` 保持 `ok=false`，原 `resource_samples.jsonl` 保持 hash `5d32bb11…`，原 `pair_stopped.json` 保留；
2. 资源合同用同一字段/同一存在性条件从已有 67 行复算通过，不修改阈值；
3. runner 先 finish/write 再检查；analyzer 只对本次 OFF 的 exit hash + 资源 hash 做窄 revalidation，其它门不豁免；
4. native FAST-LIVO2/D5、命令、bag、census/清理语义不变；只有 runner/analyzer 验证器 hash 变化；
5. 补做的是原定 **ON 一次**（建议 `--arm on --duration 30.0 --exit-timeout 30.0`，不跑 `--arm both`，避免重复 OFF），ON 仍新 session/空地图/同一 bag；完成后 analyzer 用 off revalidation + on 正常数据做 pair 判读；
6. ON 的 `started_lidar_stamp`/`last_source_stamp` 与 OFF 差 ≤0.1 s、处理计数 ratio ∈ [0.5,2.0]；不满足则 pair invalid，不补跑；
7. 报告必须同时展示原 `exit.ok=false`、revalidation 依据和 ON 结果，不能把原 OFF 失败记录改写成正常成功。

如果协议不接受任何 validator-only exception，那就**不能**补做 ON；只能重跑 OFF。按本轮用户条件（保存原失败记录、native 不变、仅重 hash runner/analyzer），上述路径是可执行的最小例外。

## 7. 结论

- **资源字段：匹配，不是错配。**
- **资源数据：真实存在且足以闭合原冻结合同；不需要新采样。**
- **原 OFF：除检查器假阴性外，所有冻结门通过；OFF 未实际失败。**
- **ON：可补做原定一次，无需重复 OFF；但必须先修 runner 写-读顺序、加窄 revalidation、重新 hash 验证器，并保留原 exit/失败记录。**
- **不修改源码/不回放/不重审其它项** 的本任务边界内，以上是唯一可辩护路径。
