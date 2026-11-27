# OXF-GATE Architect 落点

**范围与基线。** 按已批准 OXF-GATE 卡执行，参数、通过门和预算以卡为准。实测调用是 Oxford causal bridge → `integration/source/repo/scene/__init__.py` 的 `CameraProvider._ingest_loop_impl`；`cam.camera_center` 为 world center，现有 `_prev_cam_center/_prev_w2c_R` 在 pose、identity 和 rate 门后、append 前更新，且 test 接受也会更新。该事实须纳入默认路径等价，不能把现有变量直接重命名为 train-only 后宣称等价。`ReplayCameraProvider` 是另一入口，不应改变。原 `output/stage_sota/gs_a6/source/repo` 和当前测量版本 `integration/source/repo` 均只读；以当前测量版本为基础建立单独工作副本，记录来源，不复制 bag 或模型。

**实现接口。** 在工作副本的 `scene/pose_filter_utils.py`（或同功能域小模块）放可 CPU 调用的连续性状态/判断；`CameraProvider` 仅在现有 identity/pose 判定附近接线，不在 `training()` 增长逻辑。显式 Oxford-only、默认关闭的构造选项控制新路径；真实 causal 调用须能明确传入该选项，不能仅在测试中启用。若用 CLI，help 标 `[OXF-GATE, experimental]`，默认 off，须有 Oxford split 的显式身份输入；不改变 legacy/D01 初始化条件。新路径先验证来源、train 身份、finite world center/rotation，再相对可信 source pose 判最大跳变；通过才推进 source，即使后续 min-motion 或 rate 拒绝。test/unknown 不推进也不进入 train；异常不推进。min-motion 对 last train-admitted pose 判断，rate 使用现有 last train source timestamp；两者仅真实 train append 成功后推进。首次有效来源初始化 source，首次真实训练接纳初始化 train；每帧留拒因和两参考。不得对异常自动重置或调阈值。实现时保留现有 observation cache、锁和 append 的副作用顺序；若冲突先向 Planner 报告，不改变科学合同。

**允许修改与验证。** 仅工作副本内上述 pose 功能模块、`scene/__init__.py` 的最小接线、必要时 causal 构造调用/flag，以及本卡命名的 CPU fixture 和 trace 脚本；输出写 `output/cross_dataset/oxford_spires/diagnostics/oxf_gate/`。对实际 provider 入口而非仅新 helper 做默认 off 前后逐帧决策、参考及副作用等价，包括 test、unknown、rate、low-motion 和异常；覆盖卡内平滑跨 2m、真实 2.20015m、孤立 10m 恢复及真实 2582 trace/cutoff。两路径用相同输入和原阈值，记逐帧拒因、两个参考及计数；复现旧日志不符须报告。不要更改其他 replay 或 live 调用。

**代码健康。** 2026-11-17 CPU `code_metrics.py` 基线：root `train_slam.py` 7339 行、`training()` 3109 行、241 flags；`scene/__init__.py` 2201 行、最长 404 行；scripts 379、utils 40。脚本不统计副本；轮末另记副本 training 行数及 flags。新增 flag 保持 experimental，轮末按结果列生命周期；若实际调用必须令副本 `training()` 增长，先说明唯一必要的一行接线及 waiver，不把它当作 root 指标。轮末运行 metrics 并由 Architect 出 checkpoint。

## Architect checkpoint — OXF-GATE / OXF-DOMAIN — 2026-11-17

root `code_metrics.py` 实测：`train_slam.py` 7339→7339 行、`training()` 3109→3109、flags 241→241；`scene/__init__.py` 2201→2201 行、最长 404→404；scripts 379→379、utils 40→40。报告列工作副本 `training()` 3958→3959、flags 256→257；新增 `--oxf_gate_source_continuity [OXF-GATE, experimental]` 默认 off。副本的单行 provider 实参接线在功能上有明确用途，可考虑限定 waiver，但 Coder 未按 landing 要求事先提请；不能称为预先批准。

**verdict：refactor-needed，当前 GATE 不可验收。** 新状态机按 source 时间间隔放大 2 m / 45° 最大跳变，并引入 pending 异常确认后推进参考，与批准卡的固定阈值、异常不推进及不自动重置不一致；报告“阈值未变”须随修复更正。`workcopy/` 仅含三个派生文件，不是可独立运行的完整 repo；builder 的一致性检查也不建立其可运行性，需提供以只读测量源为基础的可运行组装路径。现有 provider fixture 比较新代码 off 与 on，不能单独证明原始 provider 与新代码默认 off 的等价；应对真实原始入口与新入口使用相同包括 test/unknown/rate/异常的输入比较决策、参考和相关副作用。以上是 Architect 落点及合同检查，不替代独立科学审查。

DOMAIN 的 raw-input 与 processed 对应门均未通过，按 partial 记录，不支持配对域贡献结论。其独立 CPU 诊断未增加 root 训练入口或 CLI；完整数据口径和证据交独立 Reviewer。修复仅在仍获授权预算内进行；否则以现状和缺口交 Planner 决策。

## 最终 Architect checkpoint — OXF-GATE — 2026-11-17

返修后状态机按固定 max step/rotation 判断，无时间扩门或 pending 自动恢复；原版 provider 与 patched default-off 的双进程对照覆盖 test、unknown、rate、异常及相关 cache 副作用（报告 24 checks），新路径固定门 fixture 报告 28 checks。`build_workcopy.py --check` 实测一致；完整组装已改为 `copy2` 独立文件，拒绝已有路径、与测量源相互包含的路径及不存在的父目录，不再删除目标目录或通过 hardlink 共享 inode；安全 fixture 报告 15 checks。三项 Architect 阻断及后发现的组装保护阻断已关闭，科学结果仍由独立 Reviewer 审核。

**verdict：waiver。** root 复测 `train_slam.py` 7339 行、`training()` 3109、241 flags，scene 2201 行 / 最长 404，均与基线相同。工作副本 `training()` 3958→3959 的唯一新增行是将默认关闭的 Oxford 选项传给真实 `CameraProvider` 调用，属于必要最小接线，准予本轮限定 waiver；Coder 未事先申请的过程偏差保留在上一 checkpoint，不追认事前批准。新 flag `--oxf_gate_source_continuity [OXF-GATE, experimental]` 保持默认关闭，未晋升 adopted。既有长函数及副本生成器文本替换是后续维护债务，不扩大本轮范围。
