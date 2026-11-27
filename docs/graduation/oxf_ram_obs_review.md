# OXF-RAM-OBS 独立只读审查报告

- **审查日期**：2026-11-18 UTC
- **独立审查会话**：Antigravity `Gemini 4 Hydrogen (High)` 只读子代理（`f31e0fb3-6101-4432-8fcb-cf94f4be86fc`，仅使用 `read_file` 只读核验，未修改文件或执行命令）
- **审查范围（严格只读核验）**：
  - 预注册契约：[oxf_ram_obs_prereg.md](oxf_ram_obs_prereg.md)
  - Architect 落地与轮末检查点：[oxf_ram_obs_landing.md](../arch/oxf_ram_obs_landing.md) · [oxf_ram_obs_checkpoint.md](../arch/oxf_ram_obs_checkpoint.md)
  - 观测与分析脚本：[observe_ram_obs.py](../../cross_dataset/oxford_spires/oxf_ram_obs/observe_ram_obs.py) · [run_ram_obs_host.sh](../../cross_dataset/oxford_spires/oxf_ram_obs/run_ram_obs_host.sh) · [analyze_ram_obs.py](../../cross_dataset/oxford_spires/oxf_ram_obs/analyze_ram_obs.py)
  - 原始运行与分析产物：`output/cross_dataset/oxford_spires/runs/20261118T_oxf_ram_obs/` 下 `host_preflight_snapshot.json`、`global8_ledger.json`、`bridge_status.json`、`ram_obs_meta.json`、`ram_analysis/ram_obs_analysis.json`，以及 `ram_obs_samples.jsonl` 起止/触发/清理/退出后各关键行（`idx=0–5, 346–353`）
  - 报告：[oxf_ram_obs_report.md](oxf_ram_obs_report.md)
- **审查结论**：**`ACCEPT WITH ERRATA` → 4 项勘误已于报告订正闭合**（预注册硬约束、隐私边界、代码健康、科学归因口径与反外推原则全部合格）。

---

## 1. 预注册约束与工程边界核验

| 预注册要求 | 核验结果 | 实测证据 |
|---|---|---|
| `--max-gib 1.8171` (`1,951,096,268 B`) | **PASS** | `run_ram_obs_host.sh`、`host_preflight_snapshot.json` (`1951096268`)、`ram_obs_meta.json`、`bridge_status.json` 一致 |
| `--total-cap-gib 17.1` 及完整 `budget_root` 启动前复测 | **PASS** | `used_at_start_tree_bytes = 15,654,090,905 B`、`cap_headroom_bytes = 2,102,914,509 B >= 1,951,096,268 B`、`free = 46,092,787,712 B >= 4 GiB`，未删旧数据/缩窄范围 |
| `--duration-sec 361`、`--wall-timeout-sec 600`、`512+64 MiB` reserves、`4 GiB` min_free | **PASS** | `run_ram_obs_host.sh`、`ram_obs_meta.json`、`global8_ledger.json` 一致 |
| `CUDA_VISIBLE_DEVICES=""` 与 B1/GPU 封禁 | **PASS** | `run_ram_obs_host.sh` 显式导出并经 `torch.cuda.is_available() == False` 强校验；`host_preflight_snapshot.json` `cuda_disabled = true` |
| 保留 `MemAvailable < 1 GiB` 硬停止门 | **PASS** | 冻结集成工具未改；实际在 `349.014 s` 墙钟 / `287.097 s` 源时命中 `fatal: ["MemAvailable < 1 GiB"]` 主动停机 |
| 禁止读 `/proc/<pid>/mem` 或无关宿主 PID | **PASS** | `observe_ram_obs.py` 仅沿 `root_pid` 的 `/proc/<pid>/task/*/children` 递归追踪自建进程树，仅读取 `/proc/meminfo` 与进程 `comm`/`cmdline`/`smaps_rollup`/`status` |
| 日志体积 `<= 10 MiB` 与零丢帧 | **PASS** | `samples_bytes = 1,634,785 B` (`1.56 MiB <= 10 MiB`)，`log_cap_hit = false`，`missed_ticks = 0`（`354` 条样本完整） |
| 单次派生不重派 & 核心代码零修改 | **PASS** | `run_ram_obs_host.sh` 含防重派锁检查；Architect checkpoint 确认核心 SLAM 文件与冻结工具 `0` 增量、`0` 新 flag |

---

## 2. 科学口径、归因逻辑与反外推核验

1. **禁止 `VmRSS` 求和与 `ΔVmRSS / |ΔMemAvailable|` 伪归因**：**PASS**。报告使用可加的 `Pss`、`Pss_Anon`、`Anonymous`/`Private_Dirty` 与 `Swap`，`VmRSS`（即 `smaps_rollup` `Rss`）单独标注“非可加/禁止求和”。
2. **内核缓存、Swap 与残差物理核对**：**PASS**。基线至触发刻前最后存活帧（`idx=347`），`MemAvailable` 下降 `10,924.676 MiB`，不可回收项合计（树 `Pss_Anon` + `Δ(Dirty+Writeback)` + `ΔShmem` + `ΔSUnreclaim` + `ΔPageTables`）为 `11,440.300 MiB`，差额 `-515.624 MiB` 与全机 `SwapUsed` 新增 `672.582 MiB` 中宿主非实验进程换出的 `495.398 MiB`（`672.582 - 177.184`）相互印证；实验进程退出后 2 s 内 `MemAvailable` 回弹 `+11,446.832 MiB`（至 `12,487.480 MiB`，高于基线 `522.156 MiB`，亦与宿主进程仍有 `+495.250 MiB` 处于 Swap 相符）。
3. **禁止将 `fast_livo` ~33 MiB/s 增长简单等同于 `Sparse Map Size`**：**PASS**。报告准确指出早段（`0–150 s`）至晚段（`150–287.15 s`），`Sparse Map Size` 增长由 `+397.3890` 桶/s（墙钟）放缓约 `4.5×` 至 `+87.8589` 桶/s，而 `fast_livo` `Pss` 仍维持 `+32.6115 → +33.0117 MiB/s`（墙钟）的近恒定线性增长，且未越界猜测 C++ 内部具体容器。
4. **反外推边界与 B1/GPU 封禁**：**PASS**。明确将 `287.45 s` 源时之后（距 `last_out` 尚差 `67.40 s`）记为 `not_measured`、禁止外推，并保持 B1/GPU 禁止状态。

---

## 3. 数值复核与勘误落实记录

`oxf_ram_obs_report.md` 中 §1、§3.1（`meminfo` 全表）、§4（早/晚段斜率全表）及 §5 账本数据经与 `ram_obs_analysis.json`、`ram_obs_meta.json`、`host_preflight_snapshot.json`、`bridge_status.json`、`ram_obs_samples.jsonl` 逐行比对，核心数字均准确匹配。独立审查提出的 4 处必改勘误与 3 处澄清注记均已直接在 [oxf_ram_obs_report.md](oxf_ram_obs_report.md) 修正闭合：

1. **勘误 1（§3.2 `fast_livo` 峰值 `Anonymous`）**：已由停机帧 `idx=348` 的 `11,204.609` 改回与 `active_running`（`idx <= 347`）及 `ram_obs_analysis.json` 一致的 **`11,199.883 MiB`**，并将 `idx=348` 短暂值移入表注。
2. **勘误 2（§5 `last_out` 源时秒数）**：已按对应原点订正为 `354.80 s`（`launch.log` 首帧原点） / `354.50 s`（`bridge_status.json` 原点）。
3. **勘误 3（§2 `running = 349` 样本分母拆解）**：已补齐启动过渡 `2` 帧（`idx=3–4`）+ 共同存活 `343` 帧（`idx=5–347`）+ 停机清理 `4` 帧（`idx=348–351`）= `349`。
4. **勘误 4（§2 `Sparse Map Size` 范围与引证）**：已将 `ram_obs_analysis.json` 对应的存活末值 `5,222 → 95,679` 与 `ram_obs_samples.jsonl` 停机末值 `95,682` 分列并补充引用。
5. **非阻断精准性注记（已一并完善）**：区分了 `global8_ledger.json` 与 `bridge_status.json` 的 `fatal` 字段、标明 `status_fallback_reads = 1` 对应 `idx=349` 退出瞬间的 `fastlivo_mapping`、表头标为 `Rss (VmRSS, 非可加)` 并注明 §4 `181 + 157 = 338 < 343` 系剔除 `idx=5–9`（尚无图像头时间）所致。

---

## 4. 最终审查裁定

- **Verdict**: **`ACCEPT WITH ERRATA`（勘误已全部落实，可定稿归档）**
- **科学边界**：本轮成功建立物理 RAM 归属（`fastlivo_mapping` 线性匿名堆增长 `~33 MiB/s` 墙钟、`11,210.132 MiB` 峰值 `Pss` / `11,199.883 MiB` `Anonymous` 主导 `MemAvailable` 耗尽，且在 `Sparse Map Size` 增速放缓 `4.5×` 后仍不减速）；未覆盖 `287.45 s` 之后区段，**B1/GPU 继续封禁**。
