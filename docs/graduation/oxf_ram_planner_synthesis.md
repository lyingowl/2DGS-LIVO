# OXF-RAM结案与OXF-RAM-OBS待审卡

2026-11-18 UTC。[报告](oxf_ram_report.md) · [独审](oxf_ram_review.md) · [Architect](../arch/oxf_ram_checkpoint.md)。

OXF-RAM closed：完成现有证据定位，组件物理RAM归属unknown。Sparse Map Size4733条、3638→95172为逻辑桶计数，不能折算物理RAM；MetaCache4096有界且驱逐14784、pending末值0不证明进程驻留或页缓存有界。缺起点/分进程PSS与匿名驻留/系统缓存脏页时序，单1GiB门命中不证明组件泄漏。

实际AGY gemini-4-hydrogen-high：Coder89254 read_file权限无稿、78973初稿、97711修订exit0；独审55095 read_file权限无稿、8919初审、41264点闭exit0。Architect ok；约12:43→12:54 UTC，20min内仅离线，Planner有只读检索，无新测量、无额外双猜想外发。全部任务结束，无后台。

## Planner取舍

优先一次受控全窗观测来区分具名实验进程与整机缓存/脏页变化，保留1GiB保护。当前没有组件物理归因，不能据静态地图增长直接实施算法修复；晚段未覆盖不得从早段外推。

## OXF-RAM-OBS · G6 · 待用户审批，未登记/未执行

**问题/对照。** 同R1冻结数据、前端配置、准入阈值、原保护与源361s/控制器硬墙600s，独立新目录一次宿主CPU受控派生，整包≤45min，不覆盖R1。以本次起点为内存增量基准，从起点连续观察到终止，区分可归属、相关、unknown；观测不证明算法质量改善。

**采样与分母。** 整机与具名实验进程树1Hz数值：UTC/单调累计墙钟/源进度/Sparse Map Size对齐；递归区分fast_livo、roslaunch、roscore/rosmaster、consumer、rosbag。PSS可读才采，匿名驻留/Private_Dirty/Swap分列，缺权限显式unknown，不读进程私有内容或无关进程。同步meminfo的MemAvailable/MemFree/Buffers/Cached/Dirty/Writeback/Shmem/SReclaimable/SUnreclaim/PageTables/Swap，不能将RSS简单相加或与MemAvailable差额当归因比例。记录预期/实际样本数、缺样/不可读和已覆盖源时段。观测日志≤10MiB。

**通过与停止。** 从起点到终止的样本与时间轴可核，报告分进程和系统项绝对增量/阶段斜率及未解释项；缺采样记partial/unknown。强制MemAvailable<1GiB立即停，不放宽门；晚段未覆盖不能否定晚段驱动因素，不由残差直接断言某个外部进程。仅一次派生，失败不重派；B1/GPU禁止。

**配额与运行前置。** 沿R1 max-gib1.8171（1,951,096,268B）、完整Oxford root、512＋64MiB reserve与4GiB启动余量。先fresh只读snapshot核算完整root逻辑字节/free；若16.3GiB不能容纳本轮上限，须向用户申请明确且实际可行的有限新总上限后才执行，不以删除/迁移旧数据凑预算。Planner现场只读snapshot：完整root逻辑字节15,654,090,905 B（14.5790GiB），加单轮1,951,096,268 B及576MiB reserves需16.95861GiB；物理free约42.96GiB。因此本卡申请总cap17.1GiB，替代不足的16.3GiB，须用户批准。启动前再次fresh snapshot，若17.1GiB不能容纳完整本轮上限和原reserves则停，不自动提额。

**角色/产物。** Coder和独审分别独立AGY gemini-4-hydrogen-high新会话；未派发，额外外发无权不派。新增观测脚本必须先Architect landing；拟报告/审查`docs/graduation/oxf_ram_obs_{report,review}.md`及独立run内≤10MiB数值日志。无下载/系统改动/GPU；本卡只提交审批，不执行。
