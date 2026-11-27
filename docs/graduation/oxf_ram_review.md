# OXF-RAM独立审查记录 — 初审与定点关闭

2026-11-18 UTC。实际独立Antigravity gemini-4-hydrogen-high：55095因read_file权限未交稿；8919初审、41264点闭exit0。下文保留两次正式意见原文，仅链接重定位。

## 初审原文

# OXF-RAM 独立 Reviewer 审查意见与归档裁决

> **审查边界**：仅依据随附 `OXF-RAM` 预注册合同、Coder 报告、`global8_ledger.json`、`bridge_status.json` 及宿主核验统计进行独立审查；未调用任何工具、未读取外部文件、未沿用任何既往会话。

---

## 1. 独立归档裁决

**裁决：`CONDITIONAL PASS（科学归因结论成立，但须完成必要修正后方可正式归档 `docs/graduation/oxf_ram_report.md`，且第 4 节观测草案未修正前不得直接用于后续受控运行立项）。`**

- **合同核心要求达成情况**：
  - **守住只读与证据边界（通过）**：报告未启动运行、未修改代码、未将源码静态结构（`feat_map.size()`、`Feature.img_` 引用、滑窗默认关闭）升级为运行时归因，亦未以 `MemAvailable < 1 GiB` 单阈值触发推断 OOM 或组件“内存泄漏”。
  - **客观列明 Unknown（通过）**：明确指出缺起点 `MemAvailable`、缺各进程 `RSS/PSS` 时序、缺宿主系统监控记录、缺运行二进制与当前源码一致性核验。
- **阻塞直接归档的问题（须修正）**：
  1. **第 4 节观测草案存在两处方法学缺陷**：（a）以 `≤ 180 s`（`120–150` 源秒）短窗代替 `259–300 s` 晚段并据此“证伪 H1”不成立；（b）将单进程 `ΔVmRSS` 直接比作 `|ΔMemAvailable|` 的占比（`>70%` / `<20%`），混同了 `VmRSS`、`PSS` 与 Linux 整机 `MemAvailable` 三套不可直接相减的口径。
  2. **部分引述与随附快照存在未闭环细节**：如 `4658 KF` vs `bridge_status.json` 的 `4657`、`latest_queue` `maxsize=4` 未在随附快照中体现、忽略了 `bridge_status.json` 中 `881 MiB` 落盘写入与 `4720` `cloud_unknown_uid` / `15.999M` `cloud_rejected_points` 对页缓存及消费端瞬时缓冲口径的含义。

---

## 2. 关键技术项的独立判断

### 2.1 `ros_bridge.py:209–212` 与桥接缓存观察能否解释 RSS？
**独立判断：不能解释，且与 R1 主链路存在代码/口径区分。**
- 宿主已核 `ros_bridge.py:209–212` 的 Oxford pending `OrderedDict` 上限为 `16`、TTL 为 `0.25 s`（且其不是 `latest_queue`）。该队列属于在线训练侧 `ros_bridge.py` 的有界小缓存，无论容量还是生命周期均无法解释整机可用内存跌破 `1 GiB`。
- 随附 `bridge_status.json` 显示 R1 实际运行的是 replay 采集/消费端（`oxford_bridge_consume.py` 产出）：`meta_cache` 满容 `4096`（累计驱逐 `14784`，`4096 + 14784 = 18880 = meta_received`），`cloud_pending` 累计 `5778`、`flushed = 5778`、`expired = 0`、末值 `0`。这仅证明**这两项显式计数容器在条目数上未泄漏**，但仍**不能证明** Python 进程自身驻留内存有界——例如处理 `7444` 帧点云（含 `4720` 个 `unknown_uid`、`15,999,245` 个被拒点）与持续序列化写出 `881,023,574 bytes`（约 `840 MiB`）replay 数据过程中，Python 堆碎片/NumPy 临时缓冲及 Linux 文件页缓存的行为在无 `PSS`/系统内存明细前仍属 `unknown`。
- **对报告的挑错**：Coder 第 3 节第 3 条直接引用 `maxsize=4 的 latest_queue`，但随附 JSON 与合同材料中并无该数值来源；若保留该细节，须标明其源码行号核验依据，或删除该未随附实证的数字，仅保留 `bridge_status.json` 可见字段。

### 2.2 短窗（`≤ 180 s` / `120–150` 源秒）能否代表晚段？
**独立判断：不能。用前 `120–150` 源秒“证伪 H1”存在逻辑漏洞。**
1. **R1 停机发生在晚段而非早段**：`global8_ledger.json` 与 `bridge_status.json` 表明停机发生于墙钟 `300 s`（`source_elapsed = 259.10 s`），而 `120–150` 源秒仅覆盖 R1 推进长度的 `46%–58%`、目标 `361 s` 的 `33%–42%`。
2. **SLAM 地图与系统缓冲增长未必线性、未必前段恒斜率**：
   - `launch.log` 统计仅给出 `Sparse Map Size` 总数 `4733` 条及起止值 `3638 → 95172`（`0` 次下降），**随附材料中并无分段斜率或时间序列形状**，不能假定前 `150 s` 与 `150–259 s` 同斜率。
   - 在典型视觉-激光 SLAM（以及底层哈希桶/容器扩容、`MetaCache` 在 `4096` 满容后进入稳态驱逐、`rosbag` 连续读取积累页缓存、消费端写满近 `840 MiB` 落盘文件、glibc/Python 堆碎片化）中，**后半段完全可能出现非线性加速、新探索区域特征暴增或延迟触发的驻留增长**。
3. **证伪条件不对称**：
   - 若前 `150 s` 内 `fast_livo` 私有内存已高速爬升并主导可用内存下降，可支持早段关联；
   - **但若前 `150 s` `fast_livo` 增长温和或出现局部平台，绝不能据此“否定 H1”**——因为真正压穿 `MemAvailable < 1 GiB` 的机制可能只在 `150–259 s` 阶段显现。
- **修正方向**：后续若另批单次最小采样，不应把 `120–150` 源秒当作全段代理并设置“早段小斜率即否定 H1”的判据；应明确区分**阶段性**：（a）若仅跑短窗，只能检验 `0–150 s` 早段斜率且结论不可外推至 `259 s`；（b）若要真正覆盖 R1 失效区间的归因，应在保留 `MemAvailable < 1.0 GiB`（或更保守如 `< 1.5 GiB` 早停）硬止损的前提下，允许采样覆盖至触发阈值或 `source_elapsed ≥ 260 s`（墙钟覆盖 R1 `300 s` 窗）。

### 2.3 `RSS` / `PSS` 与整机 `MemAvailable` 口径如何判别？
**独立判断：不能直接用 `ΔVmRSS / |ΔMemAvailable|` 作组件归因比例，也不能靠“汇总全机其他进程 `VmRSS`”做闭环校验。**
1. **`VmRSS` 会重复计算共享页，高估进程独占物理内存**：
   - `VmRSS = RssAnon + RssFile + RssShmem`。ROS / C++ / Python 进程间大量共享 `.so` 动态库与映射文件，`rosbag` 读文件或进程间共享内存也会计入 `RssFile`/`RssShmem`。直接对多个进程求和 `VmRSS` 会把同一份物理页多次计账，甚至可能出现 `Σ ΔVmRSS > |ΔMemAvailable|` 的荒谬结果。
   - 进程真实物理内存分摊应优先使用 `/proc/<pid>/smaps_rollup` 的 **`Pss`**，并至少拆分 **`Anonymous` / `RssAnon` / `Private_Dirty`**（不可由内核直接丢弃回收的匿名私有内存）与 file-backed 映射，同时记录 **`Swap`**（防止换出隐藏真实分配增长）。
2. **`MemAvailable` 不是 `MemTotal - Σ 进程 RSS`**：
   - Linux `/proc/meminfo` 的 `MemAvailable` 估算的是“在不发生换页的前提下可用于新分配的内存”，它包含 `MemFree`、**可回收文件页缓存**（`Active(file)` / `Inactive(file)` 扣除低水位保护）与 `SReclaimable`（扣除水位线）。
   - 反之，R1 中 `rosbag play` 顺序读 `.bag`、`oxford_bridge_consume.py` 写出 `~840 MiB` replay 文件与日志，会推高 **`Cached`、`Dirty`、`Writeback`** 及内核 **`Slab`（`SReclaimable` + `SUnreclaim`，如 dentry/inode 缓存）**、**`PageTables`**。其中 `Dirty`、`Writeback`、`Shmem`（tmpfs 等不可回收共享内存）以及 `SUnreclaim` 均会压低 `MemAvailable`，却**不体现**在任何一个实验进程的 `RssAnon` 中！
   - 因此，报告第 4.1 节用 `ΔVmRSS(fast_livo) > 70%` 或 `< 20% of |ΔMemAvailable|` 作为 H1 判据，在物理口径上**不自洽**：例如当 `rosbag` + replay I/O 产生大量 `Dirty`/页缓存水位挤压或 `Shmem` 增长时，即使分母 `|ΔMemAvailable|` 变化剧烈，也不等于某进程 `VmRSS` 未涨或已泄漏；反之，`RssFile` 波动也会污染 `VmRSS`。
3. **进程树与权限口径陷阱**：
   - `roslaunch`（Python 父进程）会派生 `fast_livo`（C++ 节点）等子进程，采样必须按**实验私有进程组（PGID）或递归子进程树**逐 PID 分别记录（区分 `roslaunch`、`fast_livo`、`roscore/rosmaster`、`consumer`、`rosbag play`），避免只采到顶层 `launch` PID 而漏掉 `fast_livo` 本体。
   - 同理，“统计全机可见进程 `VmRSS` 汇总”对非同 UID/root 进程往往无权读 `smaps_rollup` 且容易跨界触碰无关进程信息。更干净、严格闭环的整机账本应当是：
     $$\text{实验进程组 } \sum \text{PSS}\ (\text{拆分 } \text{Anon}/\text{File}) + \text{内核/页缓存项}\ (\text{MemTotal},\ \text{MemFree},\ \text{Cached},\ \text{Dirty},\ \text{Writeback},\ \text{Shmem},\ \text{SReclaimable},\ \text{SUnreclaim},\ \text{PageTables},\ \text{SwapUsed}) \longrightarrow \text{对齐 } \text{MemAvailable}$$
     只有在“实验进程组自身 `PSS/RssAnon` 增量 + 内核/已知缓存项变化”仍无法解释 `|ΔMemAvailable|` 时，才说明存在**外部进程或未统计内存池**。

---

## 3. 对本卡报告的必要修正清单（按优先级）

1. **【必改 — 第 4.1 / 4.2 / 4.3 节】重写最小采样判据与口径**：
   - 将主采集指标从 `VmRSS` 改为优先 **`PSS` + `RssAnon`（或 `smaps_rollup` 中的 `Pss` / `Anonymous` / `Private_Dirty`）+ `VmSwap`**，`VmRSS` 仅作不可读时的降级参考并显式标注不可跨进程直接相加。
   - 修改 H1/H2 判据：不再使用 `ΔVmRSS / |ΔMemAvailable|` 的单一百分比切线（`>70%` / `<20%`），改为分别检验：
     - **进程私有驻留斜率**：各子进程（递归展开进程组，单独拆出 `fast_livo` C++ PID 与 `roslaunch` PID）的 `ΔPSS` 与 `ΔAnonymous/Private_Dirty`（单位 MiB/s 及对总可用内存降幅的绝对贡献 MiB）；
     - **整机分解核对**：`/proc/meminfo` 中同步采集 `MemTotal`、`MemAvailable`、`MemFree`、`Buffers`、`Cached`、`Dirty`、`Writeback`、`Shmem`、`SReclaimable`、`SUnreclaim`、`PageTables`、`SwapTotal`/`SwapFree`，先剥离页缓存/脏页/`Shmem`/内核 Slab 变化，再评估组件 `ΔPSS` 占比与残留差额（替代“遍历全机他进程 `VmRSS`”）。
2. **【必改 — 第 4.1 / 4.3 节】修正短窗代表性与证伪边界**：
   - 删除“仅跑 `120–150` 源秒（`≤180 s`）即可证伪 H1”的表述；明确说明短窗无法排除晚段（`150–259 s`）非线性扩张或延迟累积，若要对 R1 停机区间做可证伪判定，单次采样须以 `MemAvailable < 1.0 GiB`（或安全早停 `< 1.5 GiB`）为硬止损，覆盖至目标失效窗口（`260+` 源秒）或直到触发可观测稳态/阈值。
3. **【必改 — 第 1 / 2 / 3 节】校核快照数值与未附依据项**：
   - 统一或注解 KF 计数：`bridge_status.json`（`06:04:34Z`）记录 `replay.keyframes = 4657`（`image_received 4719 - image_test 62 = 4657`），报告中 `4658 KF` 与快照差 `1` 帧应明确标注来自 `oxf_full_b0_r1_report.md` 且与 `bridge_status.json` 存在 `4 s` 落盘时间差（`06:04:34Z → 06:04:38Z`）。
   - 补充记录 `bridge_status.json` 中两个不可忽视的运行事实：**replay 已写出 `881,023,574 bytes`（约 `840 MiB`）**（提示页缓存/脏页核对的必要性）及 **`cloud_unknown_uid = 4720`、`cloud_rejected_points = 15,999,245`**（反映消费端实际处理吞吐高于 accepted 云数 `2717`）。
   - 清理第 3 节第 3 条关于 `latest_queue maxsize=4` 的引述（随附材料未提供该源码行证，建议改以 `bridge_status.json` 已实证的 `meta_cache` 与 `cloud_pending` 为准，或补足精确源码路径/行号后再保留）；同时在桥接边界中明确区分 `oxford_bridge_consume.py`（R1 实际运行）与 `ros_bridge.py:209–212`（Oxford pending `OrderedDict` limit `16`、TTL `0.25 s`，非 `latest_queue`，与 R1 RSS 无解释力）。
   - 在第 2 节指出 `launch.log` 的 `4733` 条 `Sparse Map Size` 读数在当前汇总中仅有条数与首尾极值（`3638 → 95172`、`0` 下降），**缺少时间对齐曲率（早段 vs 晚段斜率）**，应将其列入 `Unknown` 或约束说明中。
4. **【流程注记】交付路径对齐**：
   - 合同拟定输出为 `docs/graduation/oxf_ram_{report,review}.md`（不创建空产物），Coder 报告当前标注“仅输出至 stdout 归档”。待上述 1–3 项修订合入后，由 Planner 按 `OXF-RAM` 合同与 `research/protocol.md` 归档至对应文档并完成本轮 Architect checkpoint。


## 定点关闭原文

### 最终裁定

**裁定：`PASS WITH MECHANICAL ERRATUM`（上轮 3 项实质阻断已全部闭合；仅余第 1 节 1 处因果措辞须作机械勘误，Planner 按下文修改后即可直接接收并归档，无需再次送审）。**

---

### 上轮 3 项修正闭合核验

1. **项 1（第 4.1–4.3 节采样口径与判据）—— 已闭合**：
   - 第 4.2.3 / 4.3.1 节已切换为主采 `/proc/<pid>/smaps_rollup` 的 `Pss`、`Anonymous`/`Private_Dirty` 与 `VmSwap`（`VmRSS` 仅作不可读回退并标注不可跨进程相加），且改为按实验私有进程组（PGID）递归拆分各子进程 PID，取消遍历全机他进程。
   - 第 4.2.2 / 4.3.1 / 4.3.2 节已移除 `ΔVmRSS / |ΔMemAvailable|` 百分比切线（`>70%` / `<20%`），补充了完整的 `/proc/meminfo` 内核/页缓存/脏页/`Shmem`/`Slab` 分解核对口径。
2. **项 2（第 4.1 / 4.3 节短窗代表性与证伪边界）—— 已闭合**：
   - 已删除 `≤ 180 s`（`120–150` 源秒）证伪 H1 的逻辑，明确规定不得以早段温和增长外推否定晚段归因，须在原 `361` 源秒 / `600` 墙秒与 `MemAvailable < 1 GiB` 硬止损下覆盖晚段或命中阈值才作晚段判断。
3. **项 3（第 1–3 节数值校核与未附依据项）—— 实质闭合（余 1 处文书勘误）**：
   - 已清理无实证的 `latest_queue maxsize=4`，明确区分实际运行的 `oxford_bridge_consume.py` 与在线侧 `ros_bridge.py:209–212`（`OrderedDict` 上限 `16`、TTL `0.25 s`）。
   - 已补充 `881,023,574 bytes`（~`840 MiB`）replay 写入、`cloud_unknown_uid = 4720`、`cloud_rejected_points = 15,999,245`，并将 `Sparse Map Size` 缺少时间对齐曲率（早/晚段斜率）列入表 2 约束与 `Unknown`。
   - **唯一遗留措辞问题**：第 1 节第 1 条写为“相差 `1` 帧，**源于**快照与最终停机间存在 `4 s` 时间差”，将时间差直接表述为唯一因果。

---

### 要求 Planner 执行的机械勘误

- **位置**：修订稿第 1 节第 1 条末句
- **原句**：`相差 1 帧，源于快照与最终停机间存在 4 s 时间差。`
- **替换为**：`相差 1 帧，与快照（06:04:34Z）至最终停机（06:04:38Z）间存在 4 s 时间差及末次落盘写入相容（仅凭两份静态快照无法证明唯一因果）。`

完成上述单句替换后即可按既定合同归档 `docs/graduation/oxf_ram_report.md` 与审查记录。
