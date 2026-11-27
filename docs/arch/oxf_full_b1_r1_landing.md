# OXF-FULL-B1-R1 Architect landing — 2026-11-19 UTC

**已批准合同与状态。** B1-R1 单臂使用已审 CPU-FIX 工作副本、FIX replay、seed1 和原 TB-1 训练设置；训练 launch 至退出硬上限 **480 s**，评测独立硬上限 **180 s**，合计 **660 s / 最多两个触 CUDA 阶段**，含失败，不自动补跑。保留 1x recv 顺序和 360 源秒目标、128 留出隔离和原 A6 冻结。CPU-FIX 路由/来源证据及限制见 `docs/graduation/oxf_b1_cpu_fix_review.md` 和 `docs/arch/oxf_b1_cpu_fix_checkpoint.md`；生产和冻结输入不改。

**实际入口。** 从 `cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py` 将 CPU-FIX 补丁与测量版组成独立完整副本，使用该副本 `train_slam.py`、相同副本 `scene`/`utils`；不能运行只有三个文件的片段或误导入 root/integration 的 `scene`。采用 compensation1 `governance/train_causal.sh` 的 TB-1、causal、Latest-K4、R3/R4 与 checkpoint 参数为参照，明确替换新 run/model、FIX replay、split、ready/flow/ledger/terminal 路径，并显式 `--oxf_gate_source_continuity`。旧脚本及旧 140/160/170 配置不可直接执行。启动前检查实际 Python import 路径、完整 argv、真实设备 6 GB、固定输入、全新输出、同一代码与 CPU-FIX 门，不更改训练参数或绕过隔离。

**候选配置不是最终启动文件。** `diagnostics/oxf_b1_cpu_fix/candidate_configs/release_plan_candidate.json` 仍标 `DRAFT_CANDIDATE_UNAPPROVED_DO_NOT_EXECUTE_GPU` 且 `hard_limit_sec=450`；Coder 应由该已审候选生成新 run 自有配置，显式 `hard_limit_sec=480`，R3 manifest 与 release plan 的 run ID、目标 360、`rate=1.0`、`deadline_offset_sec=419.0` 一致，`first_remaining_progress_sec` 留空由真实 READY 注入，不使用预制 READY。`wall_budget_sec=419`、`--tmr_stop_margin_sec 0.5`：真实 `StopGate` 关新工作 C=READY+**418.5 s**，共同 terminal deadline D=READY+**419 s**；该内部门与独立 launch+480 s 硬 guard 是不同基准，不因 480 延长优化时间。第一个达到 360 源秒的计划释放 READY+416.807294 s，C 前仅约 1.693 s；末帧计划 READY+418.038573 s，C 前约 0.461 s。计划释放不代表消费、训练或保存，须记录实际消费与最后梯度，不能承诺完整到达。`hard_limit_sec` 在 R3/R4 为 READY 相对参考，**外部 guard launch+480 s 是约束性上限**；配置和日志应分列。

**评测入口与 guard。** 原 `governance/eval_oxford.sh` 以 `oxford_guard.py --hard-sec 180 --work-sec 0` 包裹独立 `oxford_eval_run.py`，先要求实际 `admitted_train.json` 和 `references.json`。仅在训练正常退出、checkpoint 可恢复、来源与隔离检查及实际梯度身份准备完成后，以本次 FIX 坐标和仅训练数据拟合的本轮 references、官方128 manifest、实际梯度相机与本次 checkpoint 新路径执行；不得沿用 global8 的 Sim3、旧 140 s geometry ROI 或 249 候选代替实际梯度。评测包含经批准指标、渲染与必要 GPU 工作的同一有界 CUDA 阶段；确认所有子进程均处于 guard 可控进程组，任何另起 CUDA 阶段须先停并按两阶段合同处置。采集实际峰值显存、render-only FPS 和真实终点，未达到门如实失败。

**Launch-ready 交接条件。** Coder 在 GPU 前交核：独立组装及真实 import、批准候选的具体配置/完整 argv、`hard=480` 外 guard 与内 D/C、固定 1x 和 split、真实 READY 及路径新旧隔离、GPU 审计事件与泄漏停止链、checkpoint/退出和 180 s 评测 guard/恢复路径。保留预算按实际启动至退出记账，失败无补跑；以上任何项缺失先停在 CPU 并回 Planner，不另改核心。此 landing 核接口和预算，不替独立科学审查或预言目标完成。

## 评测入口补充阻断与兼容落点

**GPU 前必须具备可执行评测链。** 现有 `cross_dataset/oxford_spires/oxford_eval_prepare.py::admitted_from_probe` 硬编码 global8 `REPLAY`，按 probe 的 train admission / image MD5 去重构造名单，并在 >128 时退出；admission 不等于真实完成梯度的相机。`oxford_eval_run.py` 和 `oxford_eval_geometry.py` 各有独立 >128 拒绝，前者输出 `budget_cap: 128`。因此即便训练成功，当前入口不能证明本次 FIX 实际梯度名单，也不能对超过 128 的真实名单完整导出深度/TLS。FIX 的 249 是 CPU trace 候选，不是实际梯度数量或可预先替代的分母。

**最小兼容接口。** 保留现有命令、函数入口、默认 global8 replay、admission 含义、128 上限与既有结果不变；增加明确的 B1 opt-in / 独立入口，要求显式 FIX replay 路径与本次真实 optimizer 完成事件的可验证参与相机来源，将事件身份无歧义关联 train UID、时间、replay 图像与 pose，构造去重后的完整实际梯度 roster，记录总事件数、可关联数、唯一相机数和缺失/冲突。仅 selection/admission、空或缺失 participant 不能冒充梯度；真实参与身份无法闭环则相关 fit/支持/TLS 标 `not_measured`。每个 roster UID 经官方 split 检验为 train，unknown/test 拒绝，并与本次 checkpoint 截止及记录对账。旧使用条件不因 B1 新前置而改变。

B1 明确传入该 roster 至 train-only official→FIX-online Sim3 与 online→TLS 刚体拟合；保留匹配数、时间容差、残差和退化检查。以同一完整 roster、可核对 manifest 索引导出所有实际梯度相机深度/alpha/K/pose，并在 geometry 消费逐条核对；B1 >128 是允许的完整分母，不能简单截断、静默取子集或仅调显示的 `budget_cap`。评测耗时和空间须在 180 s 同一 CUDA 阶段预算下可行；若完整导出无法在预算内完成，对应 TLS 记 `not_measured`，不重启 GPU。

**ROI 口径须显式分开。** 现有 `fit_references` 调 `_roi_meta()` 验证固定 `reference_trajectory_140s.npy` 的连续 GT 窗口；它不是本次 360 s 全窗 ROI。若报告固定 140 s / 25 m ROI，用原 asset 并明确是旧区域的可比分析；若需要全窗 TLS，另以预先规定、独立于预测且与本次窗口匹配的 GT 轨迹构造 25 m ROI，并对重建与 TLS 使用同一固定域，完整说明参考数量/范围及 F1 分母。两口径不得混称同一数或事后按预测调整 ROI；若匹配全窗 GT/ROI 或配准证据不足，相应全窗几何 `not_measured`。保留旧 `_roi_meta` 与旧评测调用语义；B1 opt-in 有独立接口和产物。

**交接门。** Coder 须先以 CPU fixture 钉住原始入口默认行为/128 限制、B1 >128 完整路径、多个 optimizer participant/重复与缺失身份、heldout/unknown、FIX 与旧 replay 混用拒绝、缺深度/分母、两种 ROI 的坐标与区别；只读验证真实训练事件能提供所需身份，不能从现有不存在的未来梯度记录预断。若真实 producer 不提供身份，按相关 landing 与独审修复或停在 CPU；不启动 GPU 来探查该缺口。实际完整运行仍受 480+180 与两阶段限制。此补充与原 launch-ready 条件并列，完成前不放行 GPU。
