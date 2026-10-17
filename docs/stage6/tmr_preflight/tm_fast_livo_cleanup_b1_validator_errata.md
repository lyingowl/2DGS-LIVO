# SVC-B1-R 验证器窄勘误（原 OFF 失败记录保留）

**日期：2026-10-26。性质：对已冻结 B1 预注册的窄 addendum/errata，不覆盖旧预注册、旧 addendum、旧准备报告或首次失败报告。写入于补做 ON 之前。**
**触发：独立 `tm_fast_livo_cleanup_b1_off_validation_review.md/json` 判定 OFF 的 `FAST-LIVO2 resource samples missing` 是 runner 写-读顺序造成的假阴性；`can_run=true`，scope = ON-only after validator revalidation。**

## 1. 原始失败记录（不回写）

| 文件 | sha256 | 状态 |
| --- | --- | --- |
| `off/exit.json` | `1c4a4d6408ea42123e7c20eb414d5db21938f314960b9ca0340b08f5b3f5e156` | 保留 `ok=false`、`reason=FAST-LIVO2 resource samples missing` |
| `off/resource_samples.jsonl` | `5d32bb1149af9c7ff387402311de5e4ea9bf8c24b8bc008b4bfe66cd72d97d11` | 保留原 67 行 |
| `pair_stopped.json` | `ab62cc90da30f2057eacc46eca0c58abf8435cf8fbb5002b4ce2e53a61d330c3` | 保留原停止原因 |
| 首次报告 | `docs/stage6/tmr_preflight/tm_fast_livo_cleanup_b1_run_report.md` | 保留，不覆盖 |

原 OFF 不重跑；原 false 不改写为 true。

## 2. 只改两个验证器

| 验证器 | before sha256 | after sha256 |
| --- | --- | --- |
| `scripts/tm_fast_livo_cleanup_b1_run.py` | `be65fda0046eae36ad4a31c3ce5706808cfd298e4d0becd56e9ca2da33ecbf97` | `157be313bac552aa3a8c623da7d8273bee4c5a727c3e1434562e4a9da2416ea8` |
| `scripts/tm_fast_livo_cleanup_b1_analyze.py` | `8ded2d56eaa7fa566a5a3404612261c27b046910c2e2c2ea0d274d2b7a6b5b0a` | `695d76cc1250c5a9805a5d39064c0e8b9a549e1d56b10ec76201f6b7164b698c` |

- native FAST-LIVO2/D5、bag、calib、core、命令、清理/检测语义、ROI、census 口径不变。
- `prepare/validator_fix_hashes.json` 记录 17 项 before/after：15 项完全不变，只有上述两个 validator 变化；`native_fastlivo_d5_unchanged=true`。
- 未重建 C++，未重跑 70 项测试；只做 Python 语法与 validator CPU 反例。
- 任务 diff：`output/s6/tmr_preflight/fast_livo_cleanup_b1/diffs/validator_fix.patch`（reverse-apply rc=0）。

## 3. Runner 修法（只改写-读顺序）

- `execute()` 在资源检查之前调用 `Sampler.finish()`，使用其返回的样本列表判断 `have_fast/have_d5`；不再检查尚未写出的文件。
- `finish()` 后把 `sampler=None`；`finally` 仅在 `sampler is not None` 时再 finish，避免二次写。
- `finish()` 实际返回样本列表；若返回 `None` 则按空列表处理，不把 `None` 当样本。
- 原资源存在性条件、字段名和统计口径不变。

## 4. Analyzer 修法（窄 revalidation）

`validate_pair()` 只在本条同时满足时接受 OFF `exit.ok=false`：

1. `exit_info.reason` 精确为 `FAST-LIVO2 resource samples missing`；
2. `off/resource_revalidation.json` 存在，schema 为 `tmr-b1-resource-revalidation-v1`；
3. `original_exit_sha256` 与当前 `off/exit.json` hash 一致；
4. `resource_samples_sha256` 与当前 `off/resource_samples.jsonl` hash 一致；
5. `resource_gate_pass=true`、`all_other_gates_pass=true`、`accepted_for_pair=true`；
6. revalidation 中的 FAST-LIVO2/D5 pid/rss/cpu 行数与实际样本逐项一致。

其它门全部保持原样，不豁免：census 新鲜度、精确三区域、D5 errors、runtime、source 水位、处理计数 ratio、ON 正常 `exit.ok=true`。该 exception 只绑定本次 OFF 的两个 hash，不是通用 override。

## 5. `resource_revalidation.json` schema

位置：`off/resource_revalidation.json`。核心字段：

```json
{
  "schema": "tmr-b1-resource-revalidation-v1",
  "original_exit_sha256": "1c4a4d64...",
  "original_reason": "FAST-LIVO2 resource samples missing",
  "resource_samples_sha256": "5d32bb11...",
  "resource_samples_lines": 67,
  "fastlivo_pid_rows": 66,
  "fastlivo_rss_rows": 66,
  "fastlivo_cpu_n": 65,
  "d5_pid_rows": 67,
  "d5_rss_rows": 66,
  "d5_cpu_n": 65,
  "resource_gate_pass": true,
  "all_other_gates_pass": true,
  "accepted_for_pair": true,
  "basis": "runner checked resource_samples before Sampler.finish wrote it; ..."
}
```

实际文件还包含 `other_gate_results`（census 区域、source 水位、D5 counters、session 一致性）与 `revalidated_unix`。

## 6. CPU 验证

`prepare/checks_resource_revalidation.txt`：

- 实际 OFF 资源 + revalidation：accept。
- 故意改 `original_exit_sha256`：reject。
- 故意改 `resource_samples_sha256`：reject。
- 空 `resource_samples.jsonl`：reject。
- 故意改 `fastlivo_pid_rows`：reject。

## 7. 补做 ON 的冻结命令

```bash
source /opt/ros/noetic/setup.bash
cd /home/zcyf/Project/2d-gaussian-splatting
python3 scripts/tm_fast_livo_cleanup_b1_run.py --arm on --duration 30.0 --exit-timeout 30.0
```

不跑 `--arm both`，不重跑 OFF，不换段、不延长、不补跑第二对。ON 仍新 session/空地图/同一 bag。

## 8. 冻结

本 errata 写入于 ON 之前；原预注册、原 addendum、原失败报告、原 OFF exit/resource/pair_stopped 均不覆盖。ON 后分析必须同时展示原 `off/exit.json` false、revalidation 依据与 ON 结果，不能把原失败记录改写成正常成功。
