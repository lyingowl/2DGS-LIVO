# SCALE-V 单次 ON 独立复核（限定裁定）

日期：2026-10-21  
范围：只读复核 `tm_scaling_validation_report.md` 与 `scaling_validation/` 原始产物；未重跑 GPU/CPU，未重算 finite，未查全仓 hash，未改源码/plan/review/旧产物。旧 M2V 失败结论不参与回填。

## 1. 裁定

**核心分支结论：可接受（限定）。** 在固定 bag、seed 0、单 ON、`deadline_offset_sec=139.869257` 下，实际发生 N=1（iteration 348）与 N=2（iteration 635）小批次；二者之后最近的快照分别为 exit iteration 353 / `map_epoch 536` 与 exit iteration 654 / `map_epoch 999`，均为 `snapshot_completed`，measurement 有效，且期间无 `densify_and_prune`。按预注册 §6.2，这支持本轮修复版 N=1/N=2 分支。

**报告文本：需修正一处事实。** §2 的“采样最大 util 9%”与原始 `gpu_samples.csv` 不符：147 个 1 Hz 样本的 util 最大值为 **65%**（中位 24%，133/147 个样本 >9%；最高值时间戳 `1792587616.610090662`）。`env.json` 的 `gpu_samples.peak_util_pct=9` 同样误记。该错误不影响 `_scaling` 分支结论，但修正前不能把 §2 当作无保留的环境事实。

## 2. 关键原始证据

| 核查项 | 原始证据 | 复核值 |
|---|---|---|
| 固定输入 | `validation_prepare.json`、`bag_provenance.jsonl` | bag `output/s6_iso/derived_w1.bag`，SHA256 `e2934eac…a7f1`；11718 条 provenance 全部同 SHA；seed 0；单臂 `on_s0`；targets `[120,140]`；hard limit 150 s |
| 实际退出 | `run_rc.txt`、`run_result_on_s0.json` | runner rc **0**，train rc **0**，publisher rc **0**，arm status `ok`；进程墙钟 154.796 s |
| 小批次 | `run_stderr.log` 第 242/318/341/562/610/619/1021 行；`events.jsonl` | N=1 **1 次**（iter 348）；N=2 **1 次**（iter 635）；N=3 **5 次**（iter 270/369/583/643/1036） |
| N=1 后快照 | event_seq 537→548；`measurements.jsonl` | exit 353 / epoch 536；`n_gaussians=25472`；extend total 25344；其间仅 3 次 extend，无 densify；measurement `valid=true` |
| N=2 后快照 | event_seq 1013→1045；`measurements.jsonl` | exit 654 / epoch 999；`n_gaussians=25537`；extend total 24328；其间仅 extend，无 densify；measurement `valid=true` |
| 快照账本 | `events.jsonl`、`runs/on_s0/diagnostics/` | `snapshot_completed=13`，`snapshot_missing=0`；诊断目录 **0 文件**；attempts 78 条，`failure_reason` 全空 |
| finite 证据 | `utils/render_snapshot.py:162-190,274`；`utils/tmr_boundary.py:1008-1014` | `snapshot_completed` 只在 `validate_state`（六字段含 `_scaling` finite）通过、消费完成、digest 未变后写入；生产路径不落盘快照张量，**本轮未独立重算 finite** |
| terminal | `terminal/manifest.json`、`events.jsonl` | deadline `44308648329006`；detected `+86.252 ms`；last completion `−54.344 ms`；capture `+1.704 s`；617 次 map mutation 中 **0** 次跨 deadline；1163 次 optimizer completion 全部 in-window |
| terminal 字段 | `terminal/manifest.json` | `map_mutation_after_deadline=false`；`overrun_contaminated=false`；`receipt_status=complete`；`strict_same_budget_quality_adopt=true`；`target_progress_sec=119.922785`；`n_supported=66`，`n_D=6`，`n_G=6` |
| 120/140 | `terminal/manifest.json`、`measurement_stopped` | `missing_targets=[120,140]`，reason `common deadline reached before all checkpoints`；120 目标差约 77 ms |
| OOM | `analysis/oom_scan.json`、原始 stderr/stdout | 命中 **0**；GPU 峰值 2436/6144 MiB |
| 源码基线 | `env.json.source_hashes`、`pre_run_baseline/`、文件 mtime | 9 个源文件哈希与当前文件、pre-run 副本全部一致；运行窗口内无 `.py/.sh/.yaml/.yml` mtime 变化；本轮未改源码 |

N=1/N=2 的 `n_gaussians` 均大于对应 extend total，说明新点仍在被校验的状态中；两者与下一快照之间没有 densify，排除了“新点先被剪掉、快照未覆盖”的解释。

## 3. 预注册分支逐条

1. **§6.1 仍出现 `_scaling` 失败**：未出现。`snapshot_missing=0`，无诊断 JSON，无首次失败谓词可报告。
2. **§6.2 实际 N=1/2 且其后快照有效**：成立。N=1/N=2 均实际发生，且其后最近快照通过 `validate_state` 并完成消费；支持本轮 N=1/N=2 分支修复。
3. **§6.3 只发生 N=3**：不成立；N=1/2 已独立覆盖。N=3 单列，不能反向用于支持 N=1/2；其中 iter 583 与 iter 1036 的 N=3 分别经历后续 densify 或只有 post-deadline terminal，只能算状态级证据，不能做点级 scale 归因。
4. **§6.4 没有任何小批次**：不成立；实际有 1/1/5 次。
5. **§6.5 小批次后无快照**：N=1/N=2 不适用；N=3 的 iter 1036 由 terminal 覆盖，按 §6.7 只能作 scale-finite 证据，不等于 strictD。
6. **§6.6 `added=2` 仍出现**：实际 1 次；这是 `n_new<4` 修复分支的正常输入，不是“修复未生效”，也不是失败。
7. **§6.7 terminal 原始快照**：可作为当时 scale finite 的证据，但**不等于 strictD**；跨 deadline 写与 strict 判据未被本轮改变。
8. **§6.8 旧 M2V-R 结论**：不因本轮改变，也不回填；本轮“无失败”不能反推旧失败谓词、`+inf` 值或唯一根因。

## 4. 必须保留的限定与不得误判

- **rc=0 只说明进程完成**，不是 SCALE-V 通过依据；本轮通过依据是 N=1/N=2 实际发生 + 其后快照校验。
- **“无报错”不等于覆盖**；本轮不是空结果，N=1/N=2 有实际事件和后续有效快照。
- **`added=2` 不是修复未生效**；修复处理的是 `n_new<4`，不负责消灭 N=2。
- **terminal 捕获不等于严格 D 可采纳**；manifest 的 `strict_same_budget_quality_adopt=true` 是单臂描述性字段（无跨 deadline 写、receipt complete、D 非空），不是跨臂质量采纳，也不是 140 s 同预算质量通过。terminal 成功只支持当时 `_scaling` 校验通过。
- **finite 不能事后独立重算**；本轮只确认 `snapshot_completed` 的代码路径要求 `validate_state` 通过，未重读或重算原始张量。
- **N=1 的“地图中位”子路径、N=2/3 的内部距离值不可事后复核**；只能确认走了对应 `n_new` 修复分支且其后快照校验通过。
- **120/140 checkpoint 缺失是独立缺项**，不能用 N=1/N=2 的覆盖替补，也不能用 terminal 成功替补。
- **进程墙钟 154.796 s 含初始化、terminal 与后终评**，不是 139.869257 s 优化窗口的延长；本轮无跨 common deadline 的 optimizer completion 或 map mutation。不要用 terminal 成功替代 strictD。
- 报告 §7 的“81 次 overflow”与原始计数一致；另有 1 次 `invalid value encountered in multiply` 未在 81 次 overflow 中单列，属非阻断观察，不影响结论。

## 5. 修改范围与 dirty 基线

`env.json.source_hashes` 中 9 个文件（`scene/gaussian_model.py`、`scene/__init__.py`、`utils/render_snapshot.py`、`utils/tmr_boundary.py`、`train_slam.py`、`ros_bridge.py`、`scripts/tm_scaling_validation.py`、`scripts/tm_budget_runner.py`、`scripts/tm_budget_v2_runner.py`）与当前文件、`pre_run_baseline/` 副本逐一 SHA256 一致；`pre_run_baseline/SHA256SUMS.txt` 的 7 项也全部匹配。运行窗口 `1792587466.5–1792587621.3` 内没有源文件 mtime 变化。**本轮未修改源码**；工作树相对 HEAD 的 dirty 状态是运行前既有 SCALE-D/诊断改动，基线对比一致。

## 6. 结论

**限定裁定：SCALE-V 单次 ON 的 N=1/N=2 分支覆盖结论可接受；报告 §2 的 GPU 采样最大 util 需修正（9% → 65%）。** 修正该环境事实后，报告对本轮分支覆盖、退出状态、无 OOM、terminal 跨截止与旧 M2V 边界的表述均与原始证据一致；不把 terminal 捕获写成 strictD，不用 N=3 支持 N=1/2，不用 120/140 缺失替补小批次覆盖。
