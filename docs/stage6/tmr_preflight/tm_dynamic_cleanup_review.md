# SVC-D6 独立复核（D6_CLEANUP_REVIEW_20261025）

**裁定：implementation_accepted=true；region_criterion_pass=false；timing_criterion_pass=false；resource_complete=false；d6_pass=false。** 工程接入可接受，不等于验收通过；本轮不伪造 D6 通过。

## 1 证据与实现

唯一真实运行 `attempt_20261025T122606Z`：30 s、1×，train/publisher rc0，handshake/terminal 通过，发布 2408 条；前 3 次入口失败发生在 publisher/训练/CUDA 启动前，未产生 bag/训练数据，不计 3 次真实运行。D5 core hash 未变（`62a07b18…`），仅 status 同消息增 `cleanup_schema/cells/voxel_size`，`source/recv/version` 对应同一 item，训练端单槽原子读取；开启外部清理时在原调用点关闭旧 `dynamic_order_live/publish/prune`，默认关闭。

坐标用 float64 `floor(xyz/0.1)`，21-bit offset 编码并显式拒绝域外；`float32(-0.3)` 得 -4，无碰撞。`prune_points` 同 mask 切参数、Adam 动量、逐点统计并推进 `map_epoch`（`scene/gaussian_model.py:724-746`）；每版本最多消费一次，candidate/unknown/过龄/旧版本不删，`M>floor(.01N)` 整批拒绝。快照只有单槽，`replaced=672` 是正常的最新覆盖，不构成重复删除；训练在既有 `gaussians_lock` 和 R3 写许可内消费，StopGate 拒绝时跳过。CPU 16/16；实际 837 snapshots/164 consumed/46 events/130 deleted，保护 0。未发现影响删除语义的实质实现 bug。本轮不重开 D5 历史 21/19 问题，也不为已有启动开关另写专项测试；CPU 定点检查已覆盖坐标、保护、真实 prune 与状态过滤。

## 2 区域判据

人物球 15 个清理步下降、累计 21、最大 iter106 487→483；静态 5/469=1.0661%>1%。`static_initial` 在首个 confirmed 非空合格快照设置（unknown 不初始化）；本例 iter2 设置且同条即首次删除，469 正是“首次清理前”分母，**无分母勘误**。但代码并非严格绑定“首次实际删除”；若未来先出现 confirmed no-match，分子分母会漂移，建议改在首次删除分支取初值。

人物球内包含背景，21 是“区域内的 Gaussian”删除数，不是 21 个经语义确认的真实人物 Gaussian；同一步最大 4/487=0.82%，只能证明该区域确有下降。人物计数 209→574 的净增来自普通点云 extend，不能用净增量冒充下降。报告把 5 个静态删除归因为“人物与背景同 cell”缺乏唯一证据：两个 label 时刻人物球到静态盒最近距离约 2.8/4.2 m；iter25/50/52 的 `moving_roi_match=0`，iter54 才 1。5 点更可能来自静态盒内/边界的 confirmed cell（D5 误报或未标注运动），而非已标注人物的同 cell 连带；需逐 cell 日志才能定因。另有 104/130 删除落在两个 ROI 之外，单静态盒不能证明全局静态基本不变。区域判据仍为 false，不改分母、不改 1% 阈值。

## 3 耗时判据

16 个同 iter 窗口样本（iter10–160，22239 vs 22293 点）：p50 121.34 vs 119.13 ms（+1.86%），p95 168.75 vs 137.54 ms（+22.69%）。p50 过、p95 未过，判 false。p95 主要由 iter100 的 261.86 ms 单点抬高；该步 render 208.6 ms、cleanup 仅 4.96 ms，剔除后 15 点重算 p95 136.79 ms（−0.5%）。故无证据表明清理系统性拖慢，但 16 样本 p95 判据仍按冻结口径失败。N0 全 36 样本 p50/p95 112.74/137.54 ms 仅作背景，不替换同 iter 窗口；不能事后剔除 iter100 或改样本量通过。

清理成本 `dynamic_prune_sec` 均值约 2.6 ms、最大 8.19 ms，与 p50 +2.21 ms 相符；不能用它解释 +31 ms 的 p95。代码确有可避免的全表回读：每次 confirmed 非空先 `get_xyz().cpu()` 匹配（67 次），删除后再次全表读回算 ROI（46 次），no-match 也先算 ROI（`utils/dynamic_cleanup.py:304-348`）。`prune_ms` 只计 `prune_points`，低估真实同步成本。建议 GPU 上算 cell mask/单次回读，删除后计数用 before−match 推导；但这是优化项，不是本轮 p95 的唯一归因，也不要求新剖析臂。

## 4 资源与年龄

train CPU 峰 219.74%、RSS 1,399,016 KB；publisher 97.84%/68,968 KB。detector 未挂 `ResourceMonitor`（`tm_dynamic_cleanup_d6_run.py` 只 add publisher/train），CPU/RSS 缺测，resource_complete=false，禁止用 D5 旧探针代替。资源缺测不是数值偏差，而是验收项缺失；train 峰值可核对，但 detector 的 stage 耗时不能反推 CPU/RSS。

年龄用 wall：`recv_unix` 由 D5 在收包时 `time.time()` 写入，训练用 `time.time()`，同机无 wall/mono 混用，本轮无因时钟口径导致的错删。两点小边界：①status 已有 `recv_mono_ns`，改用 monotonic 更稳，但非本轮错误；②年龄在 consume 入口检查，未在 `prune_points` 前复查；两条在 96.77/99.28 ms 被删，极可能在处理中越过 100 ms。若合同是“删除时不过龄”，应前置复查；若按“决策时”口径则不构成错删。

## 5 结论与下一步

工程接入可接受；区域、耗时、资源三项均未全过，d6_pass=false。下一步按证据做最小修正，不重选分母、不扫参、不为 1 个静态点或 16 样本 p95 重跑同配置：

1. 先为 5 个静态删除补逐 cell 记录（cell、xyz、version、moving/static 归属、confirmed 计数），确认是 D5 静态误报还是未标注运动；若是前者，修 D5 确认精度/静态排除，而不是放宽 1%。
2. 清理消费改为 GPU mask/单次回读，删除后 ROI 计数用 before−match，no-match 跳过 ROI；age 在 prune 前复查并优先用 `recv_mono_ns`。
3. 在 runner 的 `DETECTOR.start()` 后加 `MONITOR.add('detector', DETECTOR.proc)`；待下次既定实验时同臂 30 s 补采 detector CPU/RSS 与更稳的 p95，不新增对照臂。

若下一轮仍要做 D6 验收，应在上述修正后用同一 30 s 臂复跑一次，并保留本轮数据作对照；不新增臂、不扫参、不把复跑次数当独立样本叠加。

## 6 定点收尾核对（D6_FINAL_CHECK_20261025）

仅核对两项后修，不重审 D6、不新跑回放。①`utils/dynamic_cleanup.py` 已透传 status `recv_mono_ns`，`recv_age_ms()` 优先 monotonic、缺失时回退旧 `recv_unix` 且不刷新；匹配后、`prune_points` 前再次取龄，>100 ms 整批丢弃，版本已在入口标记消费、不重试。`cpu.json` 18/18，新增 `stale_before_prune_no_delete` 与 `stale_version_not_retried` 均 true。②runner 在 `DETECTOR.start()` 后执行 `MONITOR.add('detector', DETECTOR.proc)`；`monitor_instance.json` 用当前 pid 做句柄检查 `ok=true`，仅实例/语法检查，本次旧 detector 资源仍缺。当前 patch 已落到上述两文件（hash 见 `current_hashes.txt`）。

三项裁定不变：原 1.0661%、p95 +22.69%、detector CPU/RSS 缺测均不回写；剔除 iter100 render 208.6 ms 仅作辅助解释，冻结判据不改。implementation_accepted 仍 true，region/timing/resource/d6_pass 仍 false；不因接线补齐改成实跑通过，也不新增故障假设或测试计划。
