# Architect checkpoint — OXF-FULL-B0-R1 — 2026-11-18 UTC

**Verdict: refactor-needed for analysis interfaces; derivation partial.** The single host derivation exited 1 on `MemAvailable < 1 GiB`; no further derivation is authorized by this checkpoint. Root metrics (`python research/tools/code_metrics.py`): `train_slam.py` 7339 lines / `training()` 3109 / 241 flags; `scene/__init__.py` 2201 / longest 404; scripts 379, utils 40. These match B0 baseline. No new core flag; run wrapper and CPU analysis are in `cross_dataset/oxford_spires/oxf_full_b0/`, separate from frozen source.

## Geometric interface requires a common frame

`analyze_b0_r1.py` loads global8 `references.json` and applies its official→global8-online Sim3 to test cameras, then compares those coordinates with camera poses from the new FAST-LIVO2 run. It also compares those new poses against global8's old 87 gradient cameras. A shared input bag and matching UID do not by themselves establish that two independently initialized frontend runs share a world frame. The old87 self-comparison can validate the old path but cannot establish R1-to-global8 registration. No such registration/common-frame evidence was supplied with this analysis. Therefore distances, angles, threshold support and improvements involving R1 cameras are **not_measured in a validated common frame**; do not present the machine field `b0_exploratory_appendix: MEASURED` as a valid cross-run result. A future analysis requires independently verified common-frame transformation from matched train-source poses, with sufficient residuals and frame conventions, before recomputing those values. This checkpoint does not authorize another frontend run.

## Isolation result has a narrower meaning

`Cam0SplitIndex.classify()` returns `train`, `test`, or `unknown`, with official in/out carried in the reason; the audit branches on `train`, `in`, and `out`. A held-out record would therefore be counted as unknown rather than in/out: the zero-test subtype counters do not separately measure in/out. Because unknown is included in the zero-violation predicate, this mismatch alone does not make a test record pass as train. The 4,658 keyframe and 2,717 cloud-color records reported as train describe classification of the recorded UID metadata under the split index, not independent proof that each UID identifies the physical image/color source. Manifest UID comparison is conditional on the manifest field being present; the script reports the camera training cache as not applicable and trace-arm test admissions are hard-coded zero after selecting a train-only replay. Thus `isolation_pass=true` is at most a recorded-replay metadata consistency result for this partial run, not proof of end-to-end training, color, cache and replay isolation across all stages or the unreached endpoint. Resolve exact test classification and source-identity evidence before a broader isolation verdict; retain unknown where evidence is absent.

No experiment was rerun and no production code was changed in this checkpoint. The independent Reviewer owns evidence assessment; the Coder/Planner own any analysis correction and report update.

## 定点收尾 — 2026-11-18 UTC

**分析接口返修 verdict：ok，保留上述测量限制。** 当前代码按 `classify()` 的 `test` 及 reason 区分 in/out，并将 unknown 纳入零违规判定；已有反例 fixture 记录覆盖 in、out、unknown 和不匹配 cloud 颜色 UID。当前 JSON 将隔离限定为 `PARTIAL_METADATA_ONLY`，单列原始计数、已提交 replay、trace 模拟及未执行训练/cache 的分母；显式标记物理图像来源未证实、端到端隔离 `not_measured`，并记录 snapshot 与盘上记录差异的对账依据。trace 臂计数现由候选 UID 分类统计，而非硬编码零。R1 相机跨运行几何与探索附表的机器状态现为 `not_measured`；旧87自域结果与时间可达分开保留。

此结论仅关闭此前架构/分析接口的错误表达，不补齐新 frontend 与 global8 的共域配准、物理图像来源证明或训练/cache 实测，也不改变内存停止导致的派生与两臂端点失败。独立 Reviewer 仍负责证据和科学结论验收；本次只读现有代码与 JSON，未启动实验或重跑测试。
