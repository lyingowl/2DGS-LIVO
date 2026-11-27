# Research decisions ledger

Use one entry per material decision. A later entry may supersede an earlier one,
but must not erase it.

## DEC-000: Preserve existing repository paths

- Status: accepted
- Date: 2026-11-14
- Decision: Add the OpenCode research-memory layer without moving or deleting existing
  code, reports, plans, logs, or output directories.
- Reason: Codex, Claude Code, and existing scripts already refer to the current paths.
- Consequence: New durable state goes under `research/`; old files remain compatible
  source material until a separately reviewed migration is approved.

## DEC-001: Use native compaction for the OpenAI main session

- Status: configured, pending runtime verification
- Date: 2026-11-14
- Decision: Configure OpenAI provider-native compaction for the ChatGPT-connected
  main session, with a 30k recent-token tail and 20% buffer.
- Limitation: Native checkpoints are provider/model-specific. Subagents using other
  providers must exchange durable state through files, not the main checkpoint.
- Verification: Connect OpenAI with `/connect`, choose a supported model in `/models`,
  then verify the session's compaction events before relying on it.

## DEC-002: Reorganize documentation layout (supersedes the path-freeze part of DEC-000)

- Status: accepted (user request, 2026-11-14)
- Decision: Move *documentation-only* root clutter into `research/archive/` and `docs/`; add
  `research/protocol.md`, `experiments/INDEX.md`, `timeline.md`, `docs/README.md`; add link check tool.
  Code, configs, `output/`, `docs/stage*`, `docs/arch`, `docs/graduation`, and the entry files
  (`plan.md`, `progress.md`, `review.md`, `AGENTS.md`, `CLAUDE.md`) keep their paths.
- Moves: see `research/archive/MOVES_20261114.md`. Links rewritten; link check shows no new breaks
  (23 pre-existing legacy breaks listed in `research/tools/known_broken_links.txt`).
- Not done (needs user decision): trimming `plan.md`/`progress.md`/`review.md` content, deleting stale
  `.claude/worktrees/` (registered git worktrees), committing the large untracked doc set.
- Consequence: `plan.md` may keep its scientific content untouched; future plan changes follow protocol §6.

## DEC-003: Slim review/progress, adopt naming convention, remove stale worktrees

- Status: accepted (user, 2026-11-14)
- Decision: (a) `review.md` and `progress.md` reduced to latest-round + index; full previous text archived verbatim in `research/archive/legacy/*_before_slim_20261114.md`. (b) Adopt `research/naming.md` (IDs, plan-section format, audit format, legacy §→ID map derived from `plan_audit.md`). (c) Removed six stale `.claude/worktrees/agent-*` worktrees, their registrations and branches (all at upstream `main` 335ad61, only file-mode diffs; the `/media/...` copy was not touched). (d) Work paused for model-quota exhaustion.
- Not changed: `plan.md` contract text and headings (heading migration to `[ID]` format happens at the next Planner revision).

## DEC-004: Goal tree, Architect checkpoint, change-request intake

- Status: proposed by assistant, **awaiting Planner/user confirmation of `goal_tree.md` pass criteria**
- Date: 2026-11-14
- Decision: add `research/goal_tree.md` (G1–G12), `research/code_health.md` (metric budgets, flag lifecycle, mandatory Architect triggers), `.opencode/agents/architect.md`, protocol §7a/§8.
- Reason: Architect was only used for per-experiment interface notes; `train_slam.py` = 7,339 lines / `training()` = 3,109 lines / 241 flags with no owner for removal; requests had no node to attach to.
- Not done: no code refactor; criteria marked TBD stay TBD until the Planner defines them.

## DEC-005: G4 and G9 criteria accepted; G10 quality target stated

- Status: G4/G9 accepted by user; G10 scope pending
- Date: 2026-11-14
- Decision: G4 and G9 pass criteria in `research/goal_tree.md` accepted as written (rows updated). User states G10 quality target ≈ 22 dB; dataset, metric (full image / outside-box), and frame set still to be fixed by the Planner before any run may claim it. Current TB-1 reference: 17.862 dB full / 19.068 dB outside-box (D01); Oxford not measured.
- Open: how G10 FPS and ATE rows are reworded (render-only vs input-service FPS; ATE wording depends on whether any feedback into FAST-LIVO2 exists).

## DEC-006: G9 comparison basis, G10 dataset scope, localization-claim rule

- Status: accepted by user (2026-11-15); localization item = rule pending evidence
- G9: main comparison is online-vs-online under equal causal protocol/budget (quality–time or quality–budget curves); offline results are a labelled upper reference, never the sole comparison. Baseline that cannot run → only measured resource/feasibility statements, no effectiveness claim.
- G10/G13: quality target ≈22 dB to be held across ~5 datasets. Currently 2 independent sources registered (M3DGR Dynamic01/02 same set; Oxford-Spires). Dataset list, per-dataset metric/tolerance remain TBD.
- Localization: a FAST-LIVO2 feedback patch exists (SVC-A1, `dyn_cleanup.cpp`; 30 s run passed engineering checks) but SVC-B1-R OFF→ON was never completed (OFF failed frozen gate; ON not started) and the 0.066 m trajectory metric was retracted. Localization effect = `not_measured`; SVC line is closed in plan §4–5. `plan.md` states no expected localization effect; prereg only says "not verified, no ATE fabricated". Thesis wording must follow this until a paired measurement exists.

## DEC-007: OXF-ENTRY延续与预算操作口径

- Status: accepted (user-approved continuation, 2026-11-16 UTC), not a new direction or fresh experiment arm.
- Canonical ID `OXF-ENTRY` retains `OXFORD-ENTRY/global8/O-0/O-1/O-2` aliases; the active plan heading becomes [OXF-ENTRY](../plan.md#oxf-entry). [Prereg](../docs/graduation/oxf_entry_prereg.md) and [dossier](experiments/closed/OXF-ENTRY/meta.md) are registered before unconsumed O-2, not retrospectively before global8.
- Confirm only the corresponding original approved G6 input and G7 NVS/FPS contract, with G5 TLS depth-surface measurement preserved. Global8 final inventory2582KF+1461cloud=4043; status2581KF was pre-end snapshot. No frontend rerun/global9; original records unchanged. Approved recorded processing-wall releases do not establish strict cloud entrance monotonic order or concurrent frontend/backend speed.
- Budget operational meaning: train subprocess launch→group exit≤170s includes initialization, READY wait and cleanup/grace; work cutoff=min(READY+160s, launch+170s). Eval launch→exit≤180s, at most2 CUDA stages/350s. Source140 is a target; insufficient source remains truthful partial, not compressed, extended or rerun; touched-CUDA failure no automatic rerun.
- Five Architect defects (guard, CHW RGB, Sim3 rotation scale, eval virtual320, log directory) require CPU repair; no new scientific criterion or passing measurement is created. FreeDS job requested CPU-only, actual result pending. G4/G9 prior accepted rules and G10/G13 ≈22dB/≈5 datasets with exact metric/TBD remain unchanged; no blanket adoption of other proposed criteria.

## DEC-008: OXF-ENTRY主Planner误中断与一次补偿例外

- Status: user explicitly approved, registered 2026-11-17 UTC before any compensation GPU. User wording: **“允许一次补偿训练，累计上限430秒”**。
- Intervention: main Planner cancelled scientific Coder job `job_1794899616695_4sq61p` (cancelled/exit143) based on stale launch errors and inadvertently interrupted the already-running unique training. Responsibility is Planner intervention, not algorithm/guard failure or a safe CPU boundary. The original two pre-CUDA shell source failures (ROS_DISTRO, ROS_MASTER_URI) remain in the ledger; actual CUDA consumption is now1 interrupted train, eval0, compensation0.
- Evidence supplied at registration: guard started_wall1794900480.480843, READY1794900486.9862566; train_console last normal log1794900556.33, about2145 raw iter/40 train cameras. True optimizer_completed requires Coder recount. About75.85s activity is not a proven exact whole-process-group exit duration. MCP finished_at2026-11-17T07:29:15.727Z precedes the model’s last log by about.6s; guard remained ready without final exit fields. No evaluable checkpoint has yet been found, absence not yet confirmed. Original model/log/guard/phase ledgers remain untouched; see [pre-exception plan](archive/plan_history/plan_history_oxf_entry_before_compensation_20261117.md).
- Sole exception to original2CUDA/350s/no-post-CUDA-rerun: **only if CPU inspection confirms no evaluable checkpoint**, add exactly one compensation train≤170s, then original unused unique eval≤180s. Total≤3 touched-CUDA phases (old partial + compensation train + eval), cumulative≤430s including old partial; eval also bounded by actual remaining cumulative allowance. If original checkpoint is usable, do not add compensation train; use the original conditional evaluation path. No automatic further retry, no frontend/global9.
- Original seed1, source140 target, READY+160 optimization cutoff/natural finalization, launch absolute170 and all data/algorithm/eval parameters stay unchanged. Use a separate compensation child-attempt/output directory; never cover interrupted artifacts. Old exit-time precision remains unknown until supported; disclose uncertainty and settle real phase times, never fabricate a duration to meet430. Old350/2-phase contract is historical, not retrospectively declared satisfied; [prereg dated addendum](../docs/graduation/oxf_entry_prereg.md#2026-11-17-utc补充主planner误中断后唯一补偿) makes this explicit.
- Current state: no training running, old Coder stopped. Its private ROS masters33516/33547/33557 may remain; only original owner may inspect/clean its own RUN processes, check checkpoint/residuals, and fix set-u/real Noetic environment before any conditional compensation. G7 quality/FPS and G5 TLS remain not_measured. This decision does not accept other unresolved goal criteria.

## DEC-009: OXF-ENTRY受限结案与下一CPU卡待审

- Status: current closure accepted by Planner, 2026-11-17 UTC; proposed future cards **not approved for execution**.
- Final [Codex point closure](../docs/graduation/oxf_entry_review_codex_close.md) accepts corrected [Gemini initial audit](../docs/graduation/oxf_entry_review_gemini.md) as accept_with_limits; status closed_limited, not normal training/full-goal PASS. Roles actual Gemini initial + independent Codex substitute close; hypotheses main+Sonnet+isolated Codex, Gemini hypothesis absent; Doc Codex fallback, Architect Terra final waiver consumed.
- Preserve frozen128/TLS/checkpoint and original failures: completed4435/old2139, historical attribution unknown, checkpoint then TypeError/124, Planner interruption responsibility and DEC-008 sole compensation. Exact old exit unknown, cumulative conservative353.170320234<430 vs observed activity259.019525; no retrospective fulfillment of original350/2phase/no-rerun contract.
- G5/G7 are limited measurements, G6 input usable with known unmodified pose-reference risk, G8 Oxford seeds unmeasured/G13 only2 sources. ≈22dB across≈5 datasets exact metric/TBDs do not pass by closure or a new mask. Native-gauge bbox is not metres; temporal lateness does not establish spatial non-coverage; quality root cause unproven.
- Scientific next choice is prioritize identified source/training-reference coupling, then fixed-prediction raw/processed-domain and view-support CPU evidence. [Two independent pending cards](../docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package) share one eventual approval/report/review, no mutual prerequisite; no GPU. They are not active/INDEX planned and cannot execute before user approval/new Architect landing. No oracle gain/paintwhite or SH/reset/exposure/normal sweep adopted.
- Architect waiver scope: root training3109→3109, experimental A6 training3951→3952 only existing flow injection, root flags241→241; helper guard flags stay experimental. Frozen A6 remains read-only. All jobs completed; no new AGY attempts, agents or experiments dispatched by this closure.
- Five missing historical assets remain a genuine documentation traceability gap, owner Planner/backup recovery, non-blocking to limited scientific acceptance; require authentic originals/authoritative mapping, not placeholders/knownbroken/old-text edits or unrelated B6 evidence.

## DEC-010: 最新完整一轮本机保留、历史大产物外接归档

- Status: accepted user long-term policy, 2026-11-17 UTC; not an experiment or approval of the pending CPU cards.
- User direction: “output现在在外接硬盘上，为了节约硬盘空间，以后除了最新的实验内容，不放在本机上。” Detailed rule has a single source: [protocol storage policy](protocol.md#storage-policy). Local-round scope includes every arm/seed and recovery material; historical bulk stays external while stable output entry points/metadata retain access. Repository reports/config/small indexes/maintained source remain.
- This update records policy only, not migration/deletion. Planner found current output/global8 still local ext4/no depth2 symlink; USB mounted at `/media/zcyf/新加卷`. The discovered old project/backup outputs are not confirmed as this migration’s root; the old project lacks A6/global8/the5 unresolved assets. User’s absolute target path is pending; it blocks actual transfer/reference repair, not this policy or unrelated work.
- Five current unresolved references may be unconnected migrated assets, not proven loss. No historic/knownbroken rewrite, placeholder, unique-copy cleanup, hash calculation or automatic historical re-download/local copy. Future connection relies on corresponding originals/authoritative target mapping and the protocol checks. Actual Doc Editor Codex fallback; scientific parameters/results unchanged, no new active/INDEX entry.

## DEC-011: 先恢复外接归档引用再提交Git

- Status: user explicitly chose “先恢复外接盘引用，再提交”, 2026-11-17 UTC; the5-link waiver was rejected. No scientific/new CPU-card approval.
- Confirmed archive root: `/media/zcyf/新加卷/Project/2d-gaussian-splatting/output_archive_older_than_2026-11-10`, with `MOVE_MANIFEST_2026-11-17.txt` recording “Moved from” this repository’s output, cutoff2026-11-10,38 moved top-level entries, excluding cross_dataset/newer entries. This supersedes DEC-010’s then-unknown target; old project/backup candidates were not adopted.
- Planner restored38 local top-level output symlinks, all entries previously absent, including s6≈24G external. No overwrite of local entries, no copying/moving/deleting bulk or writing external data. All5 original references directly readable; B3/B4 schemas match gs-b3-review-evidence-v1/gs-b4-haiku-review-evidence-v1, PNG/Q4diff/Q5note originals readable. [Current mapping](handoff.md#archive-map). No hashes, placeholders, unrelated B6 replacements or checker/knownbroken/historical-body edits.
- Planner check: links1023/broken23/new_broken0, exit0; original known23 remain. Historical review5-gap wording remains as its original-time observation; current dates/prefaces distinguish recovery. Actual final Doc link check recorded at delivery.
- Portable permanent CPU regression already accepted: scripts/oxf_entry/test_oxf_entry_cpu_regressions.py,220lines,9tests/.891s/OK, CUDA uninitialized, no output/external disk/HEAD/ROS dependence; no rerun. User-authorized Git review snapshot36staged files (6code+docs), cached --check0; exclude pre-existing external_baselines, third_party/LRRU, dirty submodules and bulk output. Two retained-snapshot end markers preserve full originals.
- Git review, portable regression and original-asset reconnection completed. Actual submission scope/record is authoritative in `git log`; no self-referential commit ID or unobserved submission success is written here. Prior path/waiver wait resolved; scientific runs/pending OXF-GATE/OXF-DOMAIN still unapproved. All external tasks delivered; Doc actual Codex fallback, no Git/data operation by Doc.

## DEC-012: 批准OXF-GATE与OXF-DOMAIN独立CPU包

- Status: accepted，用户2026-11-17 UTC明确“批准”。
- 批准[原两卡](../docs/graduation/oxf_entry_planner_synthesis.md#oxf-cpu-package)原参数；[执行预注册](../docs/graduation/oxf_cpu_diagnostics_prereg.md)。GATE归属G6、DOMAIN归属G7，两卡独立，GATE优先，共用报告与独审。
- 包implementation＋verification观察上限45min；各卡单次≤20min、DOMAIN≤100MiB，超限partial；无GPU/ROS/前端/新下载，新GPU另批。核心代码先Architect landing，轮末独立Reviewer和Architect checkpoint。
- 现登记planned，Architect原生Codex GPT 6.1 Terra `/root/oxf_cpu_architect`准备中；Coder/Reviewer未派发。AGY Doc job `job_1794923886267_vghjcs`启动参数解析exit2，无修改；Doc实际Codex `/root/oxf_cpu_docs`替代。OXF-ENTRY受限结案、G10/G13未定口径不变。

## DEC-013: OXF CPU包独审结案

2026-11-17 UTC，Planner接受[独立Codex最终关闭](../docs/graduation/oxf_cpu_diagnostics_review.md)。GATE closed / CPU修复通过；DOMAIN closed_limited / partial，raw归因not_measured。 固定真实trace：2582 available、2529 cutoff内，准入87→95、异常拒绝181→0。原版与patched default-off等价已核，固定2m/45°不扩门、无自动恢复；新flag experimental/default off，未测画质收益。DOMAIN raw127/128，两对应门失败，不采纳域收益；修正光轴后同一j联合支持17/128。近黑66.2%为PNG逐帧SSE份额均值。DOMAIN独立ledger构建cutoff1710256803.027256，非精确last-consumed帧，in23分组15/8、末gradient13/10不变。

实际Coder为付费DeepSeek，同session `ses_e1630ee3affezjzqzTpP39zLHB`；首交/返修均exit0，末job `job_1794925537492_yg9fuc`完成。独审实际Codex `/root/oxf_cpu_review`替代Gemini503无稿，R1–R4已关闭；Architect Terra最终限定waiver已接受，副本training接线+1事前未提请的流程偏差保留。Doc实际Codex替代AGY参数解析exit2。 后续仅raw映射差异CPU定位建议待批；无新卡/GPU/自动续跑。

## DEC-014: 批准OXF-HOLE与六条主口径

2026-11-17 UTC，用户原文：

> 批准C。
> 1. 主口径：全图 PSNR/SSIM/LPIPS，逐帧均值（同时报中位数），帧集合为同一轨迹上的留出帧（D01=fixed40，Oxford=in23）。
> 2. Oxford out105（外推）单独作为泛化指标报告，不参与 22 dB 判定；all128 只作汇总参考。
> 3. 框外（人物框）只在动态数据集上作辅助列，不作为通过门槛。
> 4. G10/G13：每个数据集按主口径取 3 个 seed 的均值，达到 22 dB 即该数据集通过。
> 5. 开题 30 dB/0.9 来自 SLAM 训练帧（Replica）口径，与本项目留出帧口径不可直接比较。
> 6. 以上只是补全定义，不改历史数值或裁定；OXF-FULL B1 的主读数相应改为 in23 达标情况 + out105 是否改善。

据此登记[OXF-HOLE](../docs/graduation/oxf_hole_prereg.md) planned，冻结C双门原文。Coder/Reviewer指定Antigravity `gemini-4-hydrogen-high`独立新会话，尚未派发；不可用须请求决定，不自动替换。B0/B1均无执行权限，A暂缓。Replica说明按用户提供口径记录，原开题文件/既有审查历史保留，不重写历史数值和裁定。B1若仍单seed，只报告距22dB目标线差值，不判数据集通过。

## DEC-015: OXF-HOLE结案与B0待审

2026-11-18 UTC，Planner接受[独立Antigravity审查](../docs/graduation/oxf_hole_review.md)及[Architect ok](../docs/arch/oxf_hole_checkpoint.md)，OXF-HOLE closed。Gate1近黑掩码125/128达标；首/中/末三训练相机alpha掩码IoU均1。全部128帧2,690,940近黑像素中a无有效投影77.75%、b低累计不透明度22.18%、c高不透明度近黑0.07%，a+b99.93%；全体和达标帧敏感性均coverage-dominated。结论限冻结checkpoint近黑区域，不识别截断、准入或局部几何等上游原因；DOMAIN域归因仍not_measured。

Coder实际Antigravity gemini-4-hydrogen-high：通道55990未获headless命令权限、零实验；通道3838完成实现和分析并交报告，服务重启后未取得CLI exit，状态码unknown，不填exit0。独立Reviewer同模型新会话12764，exit0/ACCEPT；Architect checkpoint为ok。额外Sonnet/Gemini猜想因外部材料传送权限不足未取得可用稿，记实际缺席；由主Planner完成取舍。

Planner优先建议B0验证全窗可达，并探索新增准入相机对原out105支持0/105的几何变化；此探索不增加或替换B0原通过门。B0仅待审草案，未登记/未执行；B1另批，A暂缓。 [下一轮草案](../docs/graduation/oxf_hole_planner_synthesis.md)。

## DEC-016: 批准独立OXF-FULL-B0

2026-11-18 UTC，用户批准B0一次CPU＋ROS/FAST-LIVO2派生，含legacy/GATE两臂trace共≤45min。[完整原合同与探索附表](../docs/graduation/oxf_full_b0_prereg.md)冻结登记；原终点/准入/消费/身份/test零泄漏通过门不变。支持几何表仅探索，B1 GPU无权限，A暂缓。Coder/独审分别独立AGY gemini-4-hydrogen-high新会话，尚未派发；接口变化先Architect landing；任意重派生另批。

## DEC-017: B0预检停结案与R1待审

2026-11-18 UTC。B0 closed_limited / preflight_stop。三路bag header、128留出UID与last-out之后112个360s窗内train候选已核；派生、legacy/GATE trace、隔离审计、探索支持表四项均not_measured，未启动ROS/FAST-LIVO2或写replay。 停止由AGY标准沙箱不可见运行依赖，以及既有14GiB总配额/0.7GiB单轮接线与当前目录存量冲突触发；文件系统物理余量44.127GiB，不是物理磁盘不足。目录与旧replay的_tree_bytes为getsize逻辑字节和，非du物理块占用。Planner可见宿主/opt/ros/noetic/bin/roscore及FAST_LIVO2_ws/devel/setup.bash，但未实跑或验证完整加载。

实际Coder独立Antigravity gemini-4-hydrogen-high通道14941 exit0；独立Reviewer同模型新通道73931 exit0/ACCEPT_STOP_BEFORE_DERIVATION；Architect checkpoint ok。额外外部猜想无单独材料传送许可，未派发；仅主Planner假设与Architect工程输入，不宣称独立双稿。

[R1草案](../docs/graduation/oxf_full_b0_planner_synthesis.md)申请同数据/原门，一次CPU/ROS≤45min；max-gib不超1,951,143,081B、总cap≤16.1GiB，原root/576MiB reserves/4GiB不动；明确批准宿主执行或最小可见环境，不绕过沙箱。未登记/未执行，B1无权。

## DEC-018: 批准OXF-FULL-B0-R1参数与隔离宿主执行

2026-11-18 UTC。批准参数：`--max-gib 1.8171 --total-cap-gib 16.3 --duration-sec 361 --wall-timeout-sec 600`。实际`int(1.8171*2**30)=1,951,096,268 B`，≤原卡上限1,951,143,081 B；用户括注与实际换算相差33 B，执行/账本使用实际值。原完整Oxford budget_root、512MiB＋64MiB reserves、4GiB启动余量不变。16.3GiB替代待审稿16.1GiB；361源秒/600s控制器墙钟不替代整轮一次派生与两臂共≤45min预算。

[完整预注册](../docs/graduation/oxf_full_b0_r1_prereg.md)保留同数据、原全门与探索表，一次派生两臂≤45min；用户明确授权隔离宿主执行，先核必要依赖可见/实际加载与完整root最新snapshot。无迁移/删除/下载/GPU，不静默绕过沙箱；重派生另批，B1不放行。独立Hydrogen Coder/Reviewer尚未派发。

## DEC-019: R1受限结案与OXF-RAM待审

2026-11-18 UTC。R1 closed_limited：唯一派生05:59:38→06:04:38 UTC、300s，MemAvailable<1GiB安全保护停止、exit1，非已证OOM。部分replay4658KF/2717cloud，跨度259.146994634s；派生及两臂终点failed。离线trace legacy146/GATE177、outlier782/0仅部分候选；元数据范围test/unknown违规0。完整训练/cache/物理图像来源隔离与跨run几何not_measured，54/105已撤回，B1禁止。

实际Coder为Antigravity gemini-4-hydrogen-high；64958/18889/42821限时exit3（脚本/修订分析有效产物保留），49325部分分析exit0，23892成稿exit0。独立Hydrogen新会话30773 exit0；Architect最终ok。全部任务结束，无后台。额外外发无授权，不派独立猜想稿；主Planner整合已有证据。

[OXF-RAM卡](../docs/graduation/oxf_full_b0_r1_planner_synthesis.md)为下一建议，≤20min只读CPU既有证据；不读进程私有内容/改系统/ROS/重派/GPU。不由单阈值命中判组件泄漏。未登记/未派发，B1禁止。

## DEC-020: 批准OXF-RAM离线定位

2026-11-18 UTC，用户批准[原卡](../docs/graduation/oxf_full_b0_r1_planner_synthesis.md)，冻结于[预注册](../docs/graduation/oxf_ram_prereg.md)。仅20min CPU离线现有R1日志、前端配置/实现保留点、已有宿主时段内存记录；不读进程私有内容、不改系统、不ROS/前端/重派/GPU/下载。归属须证据可追溯，缺采样unknown，仅交未来最小观测草案，不能用单阈值命中认定组件泄漏。独立Hydrogen两个会话尚未派发，额外外发无授权不派；B1仍禁止。

## DEC-021: OXF-RAM结案与OBS待审

2026-11-18 UTC。OXF-RAM closed：完成现有证据定位，组件物理RAM归属unknown。Sparse Map Size4733条、3638→95172为逻辑桶计数，不能折算物理RAM；MetaCache4096有界且驱逐14784、pending末值0不证明进程驻留或页缓存有界。缺起点/分进程PSS与匿名驻留/系统缓存脏页时序，单1GiB门命中不证明组件泄漏。

实际AGY gemini-4-hydrogen-high：Coder89254 read_file权限无稿、78973初稿、97711修订exit0；独审55095 read_file权限无稿、8919初审、41264点闭exit0。Architect ok；约12:43→12:54 UTC，20min内仅离线，Planner有只读检索，无新测量、无额外双猜想外发。全部任务结束，无后台。

[OBS草案](../docs/graduation/oxf_ram_planner_synthesis.md)申请一次受控CPU派生与1Hz数值采样，未登记/未执行。晚段未覆盖不得外推；配额需fresh snapshot核算实际可行有限cap，不删旧数据。新增脚本先Architect landing，B1/GPU禁止。

OBS草案现场预算依据（Planner只读）：完整root15,654,090,905 B，单轮1,951,096,268 B＋576MiB后需16.95861GiB，物理free约42.96GiB；申请总cap17.1GiB，未批准。启动前fresh snapshot不足即停，其他门不变。

## DEC-022: 批准OXF-RAM-OBS单次受控观测

2026-11-18 UTC，用户批准[OBS草案](../docs/graduation/oxf_ram_planner_synthesis.md)，冻结于[预注册](../docs/graduation/oxf_ram_obs_prereg.md)，Architect落点[oxf_ram_obs_landing.md](../docs/arch/oxf_ram_obs_landing.md)。沿用R1冻结数据、前端配置、准入阈值、`--max-gib 1.8171`（`1,951,096,268` B）、源`361 s`/控制器硬墙`600 s`/整包`≤45 min`及`MemAvailable < 1 GiB`强制停机门；将`--total-cap-gib`设为`17.1`（保留R1产物及完整Oxford root、576 MiB reserves与4 GiB启动余量，启动前fresh snapshot不足即停）。从启动前基线起以1 Hz只读采样`/proc/meminfo`与受控实验进程树（`Pss`/`Anonymous`/`Private_Dirty`/`Swap`及`Sparse Map Size`/源时对齐，日志`≤10 MiB`），不读进程私有内容/无关进程，未覆盖晚段不外推；仅此一次派生，不重置R1，B1/GPU仍禁止。

## DEC-023: OXF-RAM-OBS受限结案与fastlivo_mapping内存归因

2026-11-18 UTC。OXF-RAM-OBS `closed_limited`：单次宿主 CPU 受控观测（`13:08:39Z → 13:14:28Z`，墙钟 `349.014 s`，源时 `287.097 s`，`exit 1`）因 `MemAvailable < 1 GiB` 保护停机，未到达 `last_out`（差 `67.40 s`）。`354` 条 `1 Hz` 只读 `/proc` 采样（`0` 丢帧、`1.56 MiB <= 10 MiB`）明确将物理内存耗尽归属至 **`fastlivo_mapping`（`fast_livo`）**：触发前占整树 `Pss 11,558.697 MiB` 的 **`11,210.132 MiB`（`97.0%`，`Anonymous 11,199.883 MiB`）**，其余进程平稳有界，非页缓存/脏页/外部进程所致；进程退出后 `2 s` 内 `MemAvailable` 回升 `+11,446.832 MiB`。`fast_livo` 在早段（`0–150 s`）与晚段（`150–287.15 s`）均保持 `+32.61 → +33.01 MiB/s` 墙钟线性增长，同期 `Sparse Map Size` 桶增速放缓 `4.5×`（`+397.39 → +87.86` 桶/s），证明桶数增长放缓未减速物理堆增长。[独立只读审查](../docs/graduation/oxf_ram_obs_review.md) `ACCEPT WITH ERRATA`（4 项勘误已订正闭合），[Architect checkpoint](../docs/arch/oxf_ram_obs_checkpoint.md) `ok`。`287.45 s` 后区段与 `fastlivo_mapping` C++ 内部具体容器仍为 `not_measured`/`unknown`；B1/GPU 仍禁止。

## DEC-024: 批准OXF-RAM-FIX前端内存修复与361s全窗口验证

2026-11-19 UTC，用户批准解决 `fastlivo_mapping` 线性匿名堆增长问题并向 Planner 提交解决报告。冻结于 [oxf_ram_fix_prereg.md](../docs/graduation/oxf_ram_fix_prereg.md)，Architect 落点 [oxf_ram_fix_landing.md](../docs/arch/oxf_ram_fix_landing.md)。在 `FAST-LIVO2` 新增显式 opt-in `vio/feat_map_max_frame_age`（默认 `0` 关闭以保持 M3DGR 等旧配置不变，`oxford_spires.yaml` 设为 `400` 帧 / `prune_interval=20`）按帧龄安全淘汰 `VIOManager::feat_map` 过期 `Feature::img_` 与 `VisualPoint` 并调用 `malloc_trim(0)`，同时修复 `vio.cpp:927` `patch_temp` 泄漏与 `vio.cpp:369` `warp_map` 泄漏。随后在独立新目录执行单次 `361 s` 宿主 CPU/ROS 验证（`--max-gib 1.8171 --total-cap-gib 18.1 --wall-timeout-sec 600`，保留原 `1 GiB` 停止门与 1 Hz `/proc` 观测），核验内存有界、`first_kf -> last_out` 全覆盖、legacy vs GATE 两臂及全 128 留出 UID 元数据零泄漏；B1/GPU 仍禁止。

## DEC-025: OXF-RAM-FIX独审结案与361s全窗口B0基线交接

2026-11-19 UTC。`OXF-RAM-FIX` `closed`：单次宿主 CPU/ROS 受控运行 `20261119T_oxf_ram_fix`（`02:23:21Z → 02:30:29Z`，墙钟 `428.004 s`，源时 `361.146 s`，`exit 0`）验证了 `FAST-LIVO2` C++ 前端修复（`vio/feat_map_max_frame_age=400`、`feat_map_prune_interval=20`、默认 `0` 关闭、`malloc_trim(0)`、`VisualPoint::deleteFeatureRef` `is_converged_` 复位以及 `!add_flag` `patch_temp` 与 `!normal_en` `warp_map` 泄漏修复）：
- **前端内存有界**：`433` 条 1 Hz `/proc` 采样（`0` 丢帧、`1.913 MiB <= 10 MiB`）实证 **`fast_livo` 峰值 `Pss` 从 `11,210.132 MiB` 降至 `1,279.691 MiB`（`-88.6%`）**、峰值 `Anonymous` 从 `11,199.883 MiB` 降至 `1,247.648 MiB`（`-88.9%`）、晚段（`150.25–361.95 s`）墙钟斜率从 `+33.0117 MiB/s` 降至 **`-0.0218 MiB/s`**、整机最低 `MemAvailable` 从 `1,040.648 MiB` 提升至 **`9,069.645 MiB`（`8.857 GiB`）**、树 `Swap = 0.000 MiB`。`322` 次裁剪释放 `751,445` features / `746,506` points / `99,959` 空桶，视觉地图桶稳定在 `7,400–12,163`；前 `0–287 s` 与未裁剪 `OXF-RAM-OBS` 公共 `5,150` 帧 SE3 对齐 RMSE 仅 `0.00742 m`（`7.42 mm`，`0.414°`）。
- **B0 全窗口派生与双臂/元数据隔离交接**：`output/cross_dataset/oxford_spires/runs/20261119T_oxf_ram_fix/replay/` 完整覆盖 `cam0:1710256665.278851035 → cam0:1710257026.474742684`（`361.196 s`，`6,725` KF + `3,743` clouds，`1.186 GiB`，`covers_first_kf=true`，`covers_last_out=true`）；同流双臂 trace 显示真实相邻源跳变 `>2 m` 为 `0`，Legacy 臂 `180` 帧在 `idx=4902`（`step_m=2.028 m`）自锁（`1,823` outlier），而 `OXF-GATE` 候选臂 `249` 帧、`0` outlier、末准入 `cam0:1710257026.124746684 >= target_last_out`（时间戳覆盖 `105/105` `out` + `23/23` `in`）；全窗口 `128/128` 留出 UID 在落盘 `6,725` KF 与 `3,743` clouds 中 `test=0`、`unknown=0`、`missing_color_uid=0`（反例夹具 `fixture_passed=true`）。
- **未测项与门禁**：[解决报告](../docs/graduation/oxf_ram_fix_report.md) 经 [独立只读审查](../docs/graduation/oxf_ram_fix_review.md)（子代理 `824b1afb-8d30-4a9d-8efe-e76a38c48a57`）裁定 `ACCEPT`（零勘误），[Architect checkpoint](../docs/arch/oxf_ram_fix_checkpoint.md) `ok`。训练期 `CameraProvider` 缓存隔离与物理图像源认证（`b0_training_cache_and_full_isolation`）、跨运行公共坐标系 `out105` 几何支持对比（`b0_exploratory_appendix`）及 B1 GPU 训练仍保持 `not_measured`，已完整交接给 Planner 以供后续基线与 B1 决策。

## DEC-026: 批准FIX全窗OXF-FULL-B1单臂

2026-11-19 UTC，用户批准[原步卡](../docs/graduation/oxf_full_b1_baseline_intake.md)，冻结于[预注册](../docs/graduation/oxf_full_b1_prereg.md)。2026-11-19 UTC：用户批准OXF-FULL-B1，planned。FIX replay为冻结输入；Architect准备中，Coder/独立Reviewer为独立Hydrogen新会话，尚未派发。CPU准备≤30min，实际隔离/来源门未过不GPU；获门禁放行后seed1 GATE-on训练420＋评测180≤600墙秒/2触CUDA阶段，含失败不自动补跑。

CPU实际provider/cacher/replay与物理来源链门、反例缓存前拒绝必需；旧B0 PARTIAL_METADATA_ONLY保留，缺证/接口改动停CPU，先landing/独审再放行。新run、FIX坐标、本次实际梯度相机train-only配准；不得套旧global8变换或用249候选替实际梯度。历史成绩仅前端/预算/准入组合比较，单seed仅距22dB，不改原历史裁定。

## DEC-027: B1 CPU_NO_GO受限结案

2026-11-19 UTC。OXF-FULL-B1 closed_limited / CPU_NO_GO，未启动训练，不是训练失败。1x/360源秒计划释放READY+416.807294s，原420s仅余3.192706s，缺可靠初始化/收尾余量；10.592s为CPU索引实测参考，非物理下界。正式420+180≤600s/2阶段不改，候选450+180未批且不保证完成。

隔离证据仅真实bridge全量加载10,468事件与官方128 UID零交集＋合成provider/cache反例，不是全链PASS。来源27/27精确像素匹配为分层抽样；14云中2个尾部偏差未归因，1帧publication stamp缺失未闭环；这些异常不直接证明泄漏，unknown不得升级PASS。

实际Coder独立Hydrogen：12485权限无产出exit0，10185重试exit0并交CPU脚本/报告。独审66320 exit0初审；10296资格校验EOF exit1无稿；87069补审exit0。Architect landing早已交付，初审随附输入未含landing及来源抽样，补审已覆盖；不将初审材料缺失写成未做landing。额外猜想未外派，Planner依据Architect与独审取舍。无后台、0 CUDA。

[下一CPU卡](../docs/graduation/oxf_full_b1_planner_synthesis.md)仅待审，≤30min既有数据异常/全量同UID来源对账与配置预算论证，不hash/录制/GPU；450+180与B1-R1 GPU另批。

## DEC-028: 批准OXF-B1-CPU-FIX来源全核与Provider旁路闭合

2026-11-19 UTC，用户批准针对 `OXF-FULL-B1` CPU_NO_GO 所列问题完成检查、解决与提交报告，登记为 `OXF-B1-CPU-FIX`（归属 `G7`，冻结于 [oxf_b1_cpu_fix_prereg.md](../docs/graduation/oxf_b1_cpu_fix_prereg.md)，Architect 落点 [oxf_b1_cpu_fix_landing.md](../docs/arch/oxf_b1_cpu_fix_landing.md)）。限纯 CPU `<= 30 min`（`CUDA_VISIBLE_DEVICES=""`，0 CUDA，不重录、不改主仓库核心文件与冻结 A6 / integration / OXF-GATE）：(1) 定位 `keyframes/001789.npz` `pub_ns==0` 与 `pc[340]`/`pc[1021]` 采色尾差并用 `bag0.bag` 全量验证 `6,725/3,743` 事件来源；(2) 在独立 B1 工作副本中以 zero-new-CLI、strictly opt-in（`default OFF`，绑定 `--oxf_gate_source_continuity` + `--oxford_split_manifest`）补齐 `CameraProvider` 与 `PointCloudProvider` 旁路拒收门，并用真实 `10,468` 载荷及加严反例验证；(3) 实测拆解启动/索引/bootstrap/`416.807 s`/保存开销并提交去除 `140/160/170` 残留的 `B1-R1` 候选配置与预算分析，B1-R1 GPU 训练仍待 Planner 与用户另行审批。

## DEC-029: OXF-B1-CPU-FIX独审结案与B1-R1 GPU预算交接

2026-11-19 UTC，独立只读 `research` 子代理（`0c6f4c0c-695e-4be9-86fc-3ad23315178c`）就 `OXF-B1-CPU-FIX` 裁定 **`ACCEPT WITH ERRATA`**（[oxf_b1_cpu_fix_review.md](../docs/graduation/oxf_b1_cpu_fix_review.md)，4 项非阻断勘误同轮已在报告、Architect checkpoint、`verify_b1_cpu_fix.py` `speed=60x`/`OXF_GATE_WORKCOPY=<B1_WC>` 重跑中闭环关闭；Architect checkpoint [oxf_b1_cpu_fix_checkpoint.md](../docs/arch/oxf_b1_cpu_fix_checkpoint.md) `ok`）。技术裁定：(1) `20261119T_oxf_ram_fix/replay/` 无需重录或重跑——全量 `6,725/6,725` 关键帧（`001789.npz` 为 `LIVMapper.cpp:1266` 先发图后于 `:1280` 发 sidecar 的竞态，UID 来自 `img_msg.header.stamp`）与 `3,743/3,743` 点云（`pc[340]`/`pc[1021]` 及全序列 `1,385` 帧尾差源于 `handleLIO` 在 `:439` 先发 Pre-VIO odom 而 `publish_frame_world` `:1311-1315` 用 Post-VIO `T_f_w_` 采色，全部 `1,385/1,385` 帧经 6-DoF 微调均回到 `post_median <= 0.519` / `post_max <= 1.597 u8`，包括启发式初筛 `16` 项均已消解）100% 通过 `bag0.bag` 来源验证且无 test/unknown 泄漏；上游 VIO 消费全 bag 帧边界维持声明。(2) B1 隔离工作副本（[`build_b1_workcopy.py`](../cross_dataset/oxford_spires/oxf_full_b1/build_b1_workcopy.py)）闭合 `CameraProvider` 与 `PointCloudProvider` 双路径直连旁路，真实 `10,468` FIX 载荷全链路由仅准入 `249` `train` 且 `6` 类容器与官方 128 留出 UID 零交集。(3) `420 s` 硬墙钟确认不可行（预计端到端 `434.064–442.707 s`）；`B1-R1` GPU 仍未放行，须 Planner 与用户在维持 `1x / 360 s / work_sec=419.0 s / <=2 CUDA stages` 前提下，于 `450+180=630 s`（紧余量 `7.29–15.94 s`）或 `480+180=660 s`（推荐缓冲 `37.29–45.94 s`）间正式审批后再单发。

## DEC-030: 批准B1-R1训练480与评测180秒

2026-11-19 UTC。用户已批准OXF-FULL-B1-R1：训练launch→exit≤480墙秒、独立评测≤180墙秒，合计≤660s/≤2触CUDA阶段，含失败且不自动补跑。固定seed1/GATE-on/FIX replay/1x/360源秒、work_sec=419.0（C=READY+418.5s）；使用已审CPU-FIX B1副本，真实事件隔离及新train-only坐标合同不变。Architect须确认实际命令，Coder/Reviewer分别独立Hydrogen，尚未派发。

[完整预注册](../docs/graduation/oxf_full_b1_r1_prereg.md)登记；480仅放宽launch硬guard，不改变1x/360源秒/work419含义。CPU-FIX已审B1副本、强制入参/R4事件账本及本次实际train-only新坐标保持。新run不覆盖历史，0CUDA起算，含失败≤2阶段不自动补跑。历史420 CPU_NO_GO与CPU-FIX审结不追改。

## DEC-031: B1-R1 CPU准备受限结案

2026-11-19 UTC。OXF-FULL-B1-R1 closed_limited / CPU_NO_GO，非训练失败。prepare/train/watchdog/TLS准备及eval_prepare的b1-grad-roster/b1-fit候选已存在，但producer→真实梯度名册未验证；eval_run三个参数仅声明未接线，run/geometry的128训练深度cap仍在，独立180s评测入口与CPU闭环测试未交。语法检查仅证明语法，不标可运行；保留实际工作树，不回退。

实际独立Hydrogen Coder85313约16min、25271约9min均限时exit3；原CPU准备窗口约12:00→12:26 UTC。独立Hydrogen80921 exit0完成审查；审查时未包含后到的梯度名册候选/参数声明，Architect随后已补记这些实物。当前无后台、0 CUDA，未训练，480＋180=660s/≤2阶段GPU预算未消耗。

[下一CPU两交件卡](../docs/graduation/oxf_full_b1_r1_planner_synthesis.md)待审批，原GPU时限/窗口不重批，480+180未消耗；CPU与独审完成前不接受宿主执行。当前不启动新工作。

## DEC-032: 批准B1-R2 CPU评测闭环两交件

2026-11-19 UTC。用户批准OXF-FULL-B1-R2 CPU评测闭环两交件，planned：A≤18min、B≤20min，独立Hydrogen Coder/Reviewer未派发。GPU既有480+180=660s/≤2阶段额度保持未消耗；CPU门、独审与Architect实际命令未通过不放行，不改1x/360源秒/work419。

[完整预注册](../docs/graduation/oxf_full_b1_r2_prereg.md)沿原两交件内容冻结；旧R1工作树保留，A真实参与身份相容性先行，B完整>128分母/双ROI/180s guard/停止链，旧调用条件保持。CPU窗口分别18/20分钟，不自动延长；GPU预算不重批，门未过不放行。

## DEC-033: R2受限收口与独审缺失门

2026-11-19 UTC。OXF-FULL-B1-R2 closed_limited / CPU_READY_REVIEW_MISSING。A807s/141项、B867s/40项CPU mock通过；B返修275s限时结束但产物落盘，Planner定点实测36/36 exit0约5s，B合计约1147s在20min内。包括LPIPS本地CPU前向、结构化预算字段、guard后代清理、TLS360实物9370 poses/32,674,489点及独立140对照；真实CUDA性能/末梯度仍未测。

A job_1795092641061_yir14n、B job_1795093458097_snq2r2均exit0；返修job_1795094689400_pjjn0h限275s无最终报告。独审job_1795094334663_f07d3i资格EOF exit1；有限重试ovi06w虽exit0但MCP result空、无正式文件，独审缺失，不能视PASS。Architect最终追加段交接中，以checkpoint实际内容为准。无运行任务，0CUDA，480+180/≤2阶段额度未消耗。

同一候选仅补独立Hydrogen正式签收；指定模型不可用须用户批准替代，不申请新科学轮。独审及Architect launch-ready完成后，保留独立480/180 guard和运行时泄漏审计再接受宿主启动。私有ROS master是已知启动前依赖，尚未启用，须统一URI/生命周期/清理责任，不停止用户master、不启动rosbag。GPU当前仍NO-GO。

## DEC-034: OXF-FULL-B1-R2独立Hydrogen审查签收与宿主启动前条件

2026-11-20 UTC。针对前序会话中指定 Hydrogen Reviewer（`f07d3i` EOF exit 1、`ovi06w` MCP 空返回）导致的审查缺失，在**零改动保留 R2 候选、零重跑已通过 CPU 检查、零 CUDA 初始化**的条件下，派发独立只读 `research` 子代理（`95672aa0-aed0-4fbd-89e3-e64e48bad2fa`，使用同系列 `Gemini 4 Hydrogen (High)` 模型）完成逐文件交叉审查并签收 **`ACCEPT WITH ERRATA`**（[oxf_full_b1_r2_review.md](../docs/graduation/oxf_full_b1_r2_review.md)）。

技术裁定：(1) R2 CPU 候选闭环（交件 A 141/141、交件 B 40/40 及 Architect 返修后 36/36 定点核验）在代码与清单层全部成立；3 项非阻断勘误（`oxf_full_b1_r2_b_report.md` 写于返修前；`verify_b1_r2_b_fixups.py` F3 模拟检测 `train_b1_r1.sh` 且 `prepare_b1_r1.py` 未独立临时目录跑通；`verify_b1_r2_a_producer_roster.py` T7a 文本校验及 E2 `--skip-lpips`/140s TLS 桩边界）均已书面记明，不需重跑 CPU 测试。(2) 维持 **`GPU NO-GO`** 直至宿主启动前完成全部 3 项强制门槛：① Architect 结合独审完成 launch-ready 最终签收；② 经授权运行 `prepare_b1_r1.py` 物化 `20261119T_oxf_full_b1_r1` 工作目录与 `preflight_cpu_report.json`；③ 启动隔离的私有 ROS master（明确独立端口 URI 与宿主退出清理责任，严禁停止用户 master 或启动 `rosbag play`）。既有 `480 + 180 = 660 s`（`<= 2` 触 CUDA 阶段）额度保持未消耗。

## DEC-035: B1-R1宿主启动失败与阶段计账

2026-11-20 UTC。B1-R1唯一宿主尝试启动失败、未到READY：guard child_exit/exit0、315.487717s、group_reaped=true，但iteration0、0有效梯度、无checkpoint/R4 close，评测未启动。首RGB/云因bag run id mismatch被R3拒收，无点云bootstrap。训练run ID被混作FIX采集身份，不能放宽来源校验；相机构造实际.cuda路径已走，计1触CUDA阶段/315.487717s，唯一训练机会已使用，不能用剩余额度补跑。

独审MCP pw1hwo exit0但空稿；有限续接69bduk exit0交正式审查，Hydrogen会话0bfd0aa6-70cd-4277-bd6a-3cdde96c630c，输入为已核记录。Architect最终checkpoint已交，撤销本次可启动条件签收。无后台，私有master loopback54095/PGID16592已清理；无评测或自动补跑。

[启动故障CPU步卡](../docs/graduation/oxf_full_b1_startup_intake.md)仅待审批，未登记/未执行；拟≤20min分离训练身份与FIX源身份，以真实首图/云正反例核bootstrap/READY并核深度绑定语义。即便CPU通过，也不授权再次宿主训练；重跑须另批完整单次480+180与新鲜run。 历史R1 CPU_NO_GO与R2 CPU签收不追改。

## DEC-036: 批准B1-R3二十分钟CPU启动修复

2026-11-20 UTC，用户批准[原CPU步卡](../docs/graduation/oxf_full_b1_startup_intake.md)，冻结于[预注册](../docs/graduation/oxf_full_b1_r3_prereg.md)。仅≤20min分离训练/采集身份，保留来源严格门、真实bootstrap正反例和深度语义；无ROS/GPU/重录，不授权第二次宿主训练。OXF-FULL-B1-R3已获用户批准，CPU≤20min。实际独立Hydrogen Coder job `job_1795142517617_uob021`已启动，限1130s；Architect身份接口落点准备中，独立Reviewer未派发。本轮无ROS/GPU，第二次宿主训练未授权；旧尝试1CUDA/315.487717s保留，不重置。

## DEC-037: R3工程限定修复与独审缺失收口

2026-11-20 UTC。OXF-FULL-B1-R3 closed_limited / CPU_FIX_VERIFIED_REVIEW_MISSING。Coder1052s exit0、51/51 CPU替身检查；Architect工程限定ok，身份分离与bootstrap/READY接口已有CPU证据。正式独立审查缺失，不能记科学PASS。旧宿主入口尚未调用R3 builder/config/评测放行门，不是launch-ready；第二次运行未授权。

实际MCP Hydrogen Coder job_1795142517617_uob021 exit0；Reviewer job_1795143580315_43ppi2 exit0空稿，有限重试fgt9fx exit1资格EOF，无正式审查文件。无后台，本轮0CUDA/ROS，旧宿主1CUDA/315.487717s失败账本保留。

下一[OXF-FULL-B1-R4待审卡](../docs/graduation/oxf_full_b1_r4_host_intake.md)合并≤20min真实入口接线与条件性480+180宿主申请；必须先补同一R3修复独审及最终新入口独审，指定Hydrogen不可用须用户授权替代。未登记/未执行，前门未过不CUDA，不自动复跑。

## DEC-038: 批准B1-R4入口接线及条件性宿主单次

2026-11-22 UTC。用户批准OXF-FULL-B1-R4，planned：CPU入口接线≤20min，前门通过后条件性480+180≤660s/≤2触CUDA阶段。R3补审MCP Hydrogen job `job_1795335423299_cmamn2`正在运行；R4 Coder未派发。新run建议20261122T_oxf_full_b1_r4，保护旧失败目录；本轮尚0CUDA。

[原intake](../docs/graduation/oxf_full_b1_r4_host_intake.md)冻结为[预注册](../docs/graduation/oxf_full_b1_r4_prereg.md)，只更新建议新run日期。必须先取得同一R3修复及最终新入口正式独审与Architect签收，私有ROS统一URI和只清本轮进程；失败不补跑。AGY异常持续可另派工具修复，但不能代科学签收；指定模型不可用须用户批准替代。

## DEC-039: R3独立补审有限CPU签收

2026-11-22 UTC：R3独立MCP Hydrogen补审cmamn2已正式交付（MCP2.1 delivery_contract、只读）。签收限CPU身份分离、配置与Bridge→R3→Provider/READY状态逻辑（CPU-FIX PASS），不是宿主launch-ready或真实CUDA/墙钟通过；R4最终入口与治理文件必存在门仍待交付/独审。历史43ppi2空稿、fgt9fx EOF保留。 [原文](../docs/graduation/oxf_full_b1_r3_review.md)。工程入口需确保release_plan/guard状态必存在及有效watermark，并拒run ID首尾空白；交R4 owner实现/核验。R4 e2he7u继续运行，GPU尚未启动。五条历史s6引用因外盘路径不可见仍记录，不改knownbroken/历史引用或外盘。

## DEC-040: R4入口候选CPU_NO_GO收口

2026-11-22 UTC。OXF-FULL-B1-R4 closed_limited / CPU_NO_GO。Coder e2he7u在1120s CPU预算超时，无最终汇总/报告；实际入口候选已落盘。临时fixture日志记录150梯度roster、128图CPU LPIPS 34.426s，但无双几何、guard终态/最终汇总，不能称全套或端到端通过。评测门尚缺release_plan/guard必存在、guard正常终态/回收/watermark校验；Architect及最终独审NO-GO。

R3补审cmamn2 exit0正式签收有限CPU接口；R4最终独审2z32cz exit0正式意见已落盘。AGY MCP2.1本次启动及审查交付成功，不需另修工具；Coder问题为CPU预算超时。无后台，本轮无ROS/CUDA，条件性480+180/≤2阶段额度未用；旧R1失败run/1CUDA/315.487717s账本保留。

[R4入口定点收口卡](../docs/graduation/oxf_full_b1_r4_closure_intake.md)（拟R5，CPU≤15min）待用户审批；未经许可不实施。补门、完整落盘CPU结果及Architect/独审签收后才可按既有条件授权用未消耗480+180额度，当前不启动宿主。 五条历史外盘不可见引用保持记录，不修改knownbroken或外盘。

## DEC-041: 批准R5与Neon独立托管工作流

2026-11-22 UTC。用户批准OXF-FULL-B1-R5，planned，CPU≤15min入口定点收口，无ROS/CUDA。Neon gemini-4-neon-high独立托管intake/审核/轮次放行；仅授权范围内低风险自动推进，首次宿主GPU及科学/预算/重大架构变化先提交用户检查。角色分离与Architect门/留档保持；当前未派发。

2026-11-22用户批准，立即生效：Antigravity Neon（实际模型`gemini-4-neon-high`）独立托管intake、审核与轮次放行；仅在已授权范围内自动推进低风险步骤。Neon标记关键节点并提交用户检查，至少包括首次宿主GPU、科学合同/指标/对照变化、预算变化及重大架构变化；用户检查放行前不得触GPU或执行相应关键动作。角色分离继续：Coder不得自审，科学Reviewer须独立于实现；Architect landing/code-health门、预注册、独审原稿和失败账本/历史留档全部保留。工具故障修复不能代替科学签收，实际模型/会话/缺席如实记录。

[R5预注册](../docs/graduation/oxf_full_b1_r5_prereg.md)沿原卡冻结CPU≤15min。协议同步[Neon覆盖层](protocol.md#2a-current-approved-workflow-overlay--neon-stewardship)及[可写workflow](workflow.md)。只读.agents技能未改；与旧技能调度不同处以当前协议/用户批准边界优先，记录差异。无实验/角色自审或工具签收替代。

## DEC-042: Neon范围裁决R5受限结案与R6单次CPU续行

2026-11-22 UTC。OXF-FULL-B1-R5 closed_limited：Coder 8b9yra在850s限时停止，留真实shell 128/150与360 ROI部分日志，无最终汇总、完整终态及最终技术独审，不能判通过；无ROS/CUDA。Neon ieqh7d exit0交正式范围裁决，接受受限结案，不构成技术PASS。

OXF-FULL-B1-R6由Neon托管范围裁决批准：≤8min纯CPU一次，仅修改fixture的稀疏有效深度；真实入口、128官方UID/150梯度相机、双ROI、guard JSON及真实评测实现均保持。再超时、需改评测或动GPU即停并交用户。

实际Hydrogen Coder d9r2zd running，限430s；Neon范围裁决ieqh7d exit0，会话53e089d0-4d31-4b61-a0ac-a88456056a0d。R6最终独审尚未交付；Architect门保留。当前无ROS/CUDA，首次宿主GPU仍HARD STOP待用户检查。 [预注册](../docs/graduation/oxf_full_b1_r6_prereg.md)。这是用户已批准Neon托管规则内的范围裁决，不记为用户另批GPU或技术通过。

## DEC-043: R6独立CPU入口签收与宿主关键停点

2026-11-22 UTC。OXF-FULL-B1-R6 closed / PASS_CPU_ENTRY_ONLY。Coder d9r2zd外层430s timeout保留；实际脚本80.744s、78/78及持久JSON/报告已交，128 NVS、150梯度相机、双ROI各150与180s guard正常退出/回收已独审核验。此为CPU入口/门禁/分母/回收证据，未测真实GPU训练、全量TLS/LPIPS耗时或恢复。

独立Neon gemini-4-neon-high job job_1795340126293_lwc0zh exit0/125s，会话df577ec6-b267-4b6b-838b-94ff733c01a9，正式裁决PASS_CPU_ENTRY_ONLY / GPU HARD STOP；Architect checkpoint已交。当前无后台、无ROS、0 CUDA，本轮条件480+180额度未消耗。 [独审](../docs/graduation/oxf_full_b1_r6_review.md)。

非阻断勘误：反例拷贝未重绑watermark带来附加失败，不单凭该反例宣称单因素隔离；独审接受且无需重跑。持久JSON路径沿用oxf_full_b1_r5，记录为R6产出，不改名或覆盖。

下一节点等待用户明确批准物化真实新目录20261122T_oxf_full_b1_r4、私有ROS及单次480/419s训练＋过门后的180s评测。获批前不物化、不启动ROS/GPU；启动前清除继承的B1_EVAL_RUN_SCRIPT、B1_TLS_360、B1_TLS_140，使用真实评测与完整核准TLS/LPIPS。其余合同不变，失败不补跑，旧R1失败run/阶段账本保留。

## DEC-044: 用户批准R4真实宿主关键停点

2026-11-22 UTC，用户已明确批准GPU关键停点。CPU prepare实际success且无CUDA，R3装配/FIX身份及写入argv已核，Architect条件签收。真实目录20261122T_oxf_full_b1_r4的宿主wrapper session61104正在运行：先验证私有master，再唯一480/419s训练；180s评测等待实际运行门。宿主CUDA是否已触及、实际消耗和最终成功均待运行证据，不预填。

保持原科学参数与480+180≤660s/≤2触CUDA阶段合同，失败不补跑；实际评测前须满足READY、正常收尾/回收、无泄漏、有效checkpoint/roster和配准门。继续核私有master归属/清理及B1_EVAL_RUN_SCRIPT、B1_TLS_360、B1_TLS_140无fixture继承；使用真实评测与完整核准资产。

## DEC-045: R4宿主受限结案与CPU几何预算停点

2026-11-22 UTC。R4真实宿主 closed_limited / PARTIAL。训练467.669669s/exit0，评测179.959578s/exit124，两触CUDA阶段647.629247s；9624有效优化、248唯一梯度相机，最晚参与完成优化的相机源时比last out晚4.950s。真实NVS128已接受，in23均值13.963dB（距22dB差8.037）；单seed组合效果，不判数据集达标或单因素收益。双ROI几何not_measured (timeout)，原180s未过、不重裁、不补跑。

Neon首次rur6lf 300s超时无稿；定点54qc6a exit0/91s，会话a9d40f3b-fe3e-4213-a1a6-dedf67546e41，基于提供的已核实物摘录正式接受受限NVS与PARTIAL裁定，未独立重查仓库/主机。训练/评测/私有master均已退出，无运行中代理或后端进程，不再动GPU。watchdog零泄漏限其监控范围。 [独审](../docs/graduation/oxf_full_b1_r4_host_result_review.md)。

额外20min CPU几何补评由Neon裁定为预算关键节点，必须等待用户批准。仅提待审草案，不登记新实验或执行；原run与180s失败裁定保持。 [待审卡](../docs/graduation/oxf_full_b1_geometry_supplement_intake.md)。

## DEC-046: 用户批准B1既有产物离线CPU几何补充评测结案

2026-11-23 UTC。用户明确批准关键停点预算，授权对 R4 既有产物进行纯离线 CPU 几何补充评测。

1. **执行与资源**：纯 CPU（`CUDA_VISIBLE_DEVICES=""`），总耗时 333.34 秒，未超 ≤20 分钟（1200 秒）预算（消耗 27.8%）；0 GPU、0 ROS、0 重新训练、0 重新渲染。
2. **原判定永久保持**：原宿主 `20261122T_oxf_full_b1_r4` 训练 467.67s / exit 0、评测 179.96s / exit 124 超时及整卡 `closed_limited / PARTIAL` 判定永久保持，不重裁、不篡改、不回填伪称原预算内成功。
3. **双 ROI 几何基线闭合**：
   - 360s 全窗口：F1@0.10m = **0.5699**，中位数精度 **0.0637 m**；
   - 140s 历史窗口：F1@0.10m = **0.5981**（较历史 0.3587 大幅跃升 +0.2394），中位数精度 **0.0631 m**。
4. **原超时瓶颈定性**：cKDTree 双向查询净耗时 320.80 秒（360s 窗 211.41s + 140s 窗 109.39s），确认原 180s 看门狗必然超时的物理机理。
5. **独审与架构签收**：独立审查裁定 `ACCEPT_SUPPLEMENTAL_MEASUREMENT`，架构检查点证实核心 SLAM 文件 0 净增长。 [报告](../docs/graduation/oxf_full_b1_geometry_supplement_report.md) · [独审](../docs/graduation/oxf_full_b1_geometry_supplement_review.md) · [Architect](../docs/arch/oxf_full_b1_geometry_supplement_checkpoint.md)。

## DEC-047: 采纳2026-11-22硕士论文创新点与研究目标重构并同步项目结构

- Status: accepted (user request, 2026-11-23 UTC — project structure & documentation alignment only; **no GPU/ROS run or production code change authorized**).
- Source baseline: `/home/zcyf/Documents/硕士论文_创新点与研究目标讨论汇总.md`, imported verbatim to [`dissertation/thesis_innovation_and_targets_20261122.md`](../dissertation/thesis_innovation_and_targets_20261122.md).
- Pre-edit snapshots archived verbatim (with relative links adjusted):
  - [`plan_history_before_thesis_reframe_20261123.md`](archive/plan_history/plan_history_before_thesis_reframe_20261123.md)
  - [`progress_oxf_full_b1_supp_before_reframe_20261123.md`](archive/legacy/progress_oxf_full_b1_supp_before_reframe_20261123.md)
  - [`chapter_plan_before_reframe_20261123.md`](archive/legacy/chapter_plan_before_reframe_20261123.md)
- Structural & epistemic alignment:
  1. **Strict A/B/C epistemic separation**: Populated [`research/claims/claim_ledger.md`](claims/claim_ledger.md) separating **(A) established empirical results** (all historical verdicts, numbers, `OXF-*` & `TB-1` baselines preserved immutable), **(B) proposed methods (`Module D / B / G`) & conditional mathematical propositions §4.1–§4.5 + literature novelty boundaries** ([`research/evidence/literature/README.md`](evidence/literature/README.md)), and **(C) proposed three-tier targets (A/B/C/D) & three-track constrained benchmark** ([`docs/metrics_protocol.md` §7](../docs/metrics_protocol.md#7-论文重构指标体系与三赛道受限基准协议2026-11-22-讨论汇总)).
  2. **Thesis outline & objective alignment**: Updated [`dissertation/chapter_plan.md`](../dissertation/chapter_plan.md) (`Ch.1–Ch.8`, unified mainline `观测可信度 D → 训练预算调度 B → 静态可信度约束增密 G`), created [`dissertation/README.md`](../dissertation/README.md), and updated [`research/objective.md`](objective.md).
  3. **Naming, goal tree & plan**: Added `DIAG / CRED / SCHED / DENS / ABL / BENCH` families to [`research/naming.md`](naming.md); added `G14–G17` and Phase 1 `DIAG-B / DIAG-D / DIAG-G` (`proposed / not_measured`) to [`research/goal_tree.md`](goal_tree.md); updated [`plan.md`](../plan.md) with `[THESIS-REFRAME]`, `[PHASE1-DIAG]`, `[PHASE2-CORE]`, `[PHASE3-BENCH]` while preserving all historical `OXF-*` anchors and verdicts.
- Execution gate: `DIAG-B / DIAG-D / DIAG-G` and `G14–G17` remain `proposed / not_measured` until explicit user step-card approval, Architect landing note (if editing core SLAM code), and preregistration. DEC-014's 22 dB held-out protocol remains intact alongside the 2026-11-22 relative-improvement and anti-forgetting target framework.

## DEC-048 Phase 1 纯 CPU 诊断包（DIAG-B / DIAG-G / DIAG-D）独立审查结案
2026-11-23 UTC。经用户明确批准执行方案 A（纯 CPU 只读、0 GPU 训练、0 ROS master、0 核心 SLAM 代码改动），完整闭环 Phase 1 三项低侵入诊断（`DIAG-B` → `DIAG-G` → `DIAG-D`）：
- **资源与隔离验证**：全程使用 `CUDA_VISIBLE_DEVICES=""` 与离线 `/usr/bin/python3` rosbag 提取；`python3 research/tools/code_metrics.py` 与 `git status/diff` 确认 `train_slam.py`（7339 行, 241 flags, `training()` 3109 行）、`ros_bridge.py`、`replay_bridge.py`、`scene/__init__.py`、`scene/gaussian_model.py`、`gaussian_renderer/__init__.py` 及 `output/stage_sota/gs_a6/source/repo` **全部 0 修改**。
- **三卡闭环实测与独立审稿**：
  - `DIAG-B`（`G14`, 0.902 s CPU, `REV-DIAG-B` `3d8c36a3-7342-4dd4-bb15-6b11396474e3` `ACCEPT WITH ERRATA` → 勘误已闭环）：定量证实 Oxford 固定预算下 51.9% 离窗帧零回放、`out105` `-2.663 dB / 100 s` 遗忘斜率、回放池保留中位高 +1.559/+2.777 dB 及 D01 `P3` 中段下探。
  - `DIAG-G`（`G16`, 15.645 s CPU, `REV-DIAG-G` `35e80c56-0ef7-4483-a53e-7cad4d7f9944` `ACCEPT WITH ERRATA` → 6 项勘误已闭环）：解耦固定半径实测 Oxford 密度–曲率对数斜率仅 0.304（目标 `2/3`）、Q3 密度下跌且 27.53% `e_geom>0.05m`、1.353M opacity prune 损耗，并量化 D01 动态视锥极端各向异性（`aniso>4` 11.35% vs 5.93%）与 11,607 未投影延展幽灵面元。
  - `DIAG-D`（`G15`, 提取 3.778 s + 评测 144.25 s CPU, `REV-DIAG-D` `4a309ea0-2948-4890-a80b-3bc61b77465a` `ACCEPT WITH ERRATA` → 勘误已闭环）：暴露 FAST-LIVO2 `/aft_mapped_to_init` 双分支锯齿（`d2`: 16.79 → 4.77 mm）并证实在零语义先验下自运动残差 + 马氏检验将局部/全局 AUROC 升至 0.698 / 0.734（密实）与 `fast_preset` CPU P95 = 19.20 ms（≤ 20 ms 达标），明确给出 `dt_prev`/角速度协方差自适应及 `Arm2b` 光度互补的 Phase 2 设计约束。
- **后续边界**：`DIAG-B/G/D` 归属已转入 `research/experiments/closed/DIAG-{B,G,D}/meta.md` 与 `claim_ledger.md` (`A-14..A-16`)；Phase 2 核心模块改动（`SCHED / CRED / DENS`）及 `G14–G17` 在线 GPU 指标仍为 `proposed / not_measured`，进入 Phase 2 前须单独通过 Architect landing note、预注册与用户执行授权。

## DEC-049: Phase 2 Round 1 模块 B 纯 CPU 调度器与离线轨迹消融（SCHED-B1）独立审查结案

- **日期 / 状态**：2026-11-23 UTC · `approved / closed`
- **裁决**：依据用户授权的 Phase 2 Round 1（模块 B `SCHED-B1` / `G14`）纯 CPU 边界，正式签收 [utils/sched_budget.py](../utils/sched_budget.py)（0 CUDA/ROS、最长函数 `82 <= 150`、`code_metrics.py` 0 核心 SLAM 源码 edits）、6/6 单测 [test_sched_b1.py](../scripts/tests/test_sched_b1.py) 及 Oxford/D01 5 臂离线轨迹消融（[run_sched_b1_sim.py](../output/graduation/sched_b1/run_sched_b1_sim.py)），经独立只读 `research` 子代理 `REV-SCHED-B1`（`6f75cca0-4947-432a-bd1f-5a1b97522cc9`）裁定 **`ACCEPT WITH ERRATA`**，4 项非阻塞勘误/接线前清零项已在 [sched_b1_report.md](../docs/graduation/sched_b1_report.md)、[sched_b1_checkpoint.md](../docs/arch/sched_b1_checkpoint.md)、[sched_b1_landing.md](../docs/arch/sched_b1_landing.md) 与 [sched_b1_prereg.md](../docs/graduation/sched_b1_prereg.md) 全部闭环：
  1. `legacy_b5` 与生产 `RepresentativeReplayPool` 及 `model/history_replay_summary.json` 位级对齐（Oxford `216/32/72/112`、`32/32`；D01 `50/32/7/11`、`32/32`）；
  2. `A4_SchedB1_ForgettingIS` 将 Oxford 拒绝入池 `112 -> 1`、离窗零回放率 `52.31% -> 2.31%`（`211/216` 覆盖）、D01 零回放率 `22.00% -> 0.00%`（`50/50` 覆盖）、Oxford 滑窗末帧最少更新 `2 -> 6`（`100% >= 6`），留出空间 `tail_gap` 中位降 `-41.7%`（`A5`: `-57.6%`）与 `-73.0%`；
  3. 调度器步耗时 `mean = 155.19 us / P95 = 176.44 us`（`< 0.5%` 在线单步耗时），重要性采样单测方差下降 `-65.6%`；`A5` 在耦合物理线性模型上投影 `2,996`（Oxford `31.02%`）/ `976`（D01 `21.87%`）冲突步。
- **后续边界**：`SCHED-B1` 归属已转入 `research/experiments/closed/SCHED-B1/meta.md` 与 `claim_ledger.md` (`A-17`)；真实 2DGS GPU 渲染 PSNR 与在线 $\Delta_{\mathrm{forget}} \le 1.5\text{ dB}$ 仍为 **`not_measured`**，接线至 `train_slam.py`（`SCHED-B2`）及解决 3 项接线前工程清零项（`project_historical_gradient` 去 `+ float(eps)`、`ThreeTierBudgetScheduler` / `size()` / `uids()` 线程锁、超参转发）须单独审批；`CRED`（`G15`）与 `DENS`（`G16`）保持 `proposed / not_measured`。

## DEC-050: Phase 2 Round 2 模块 D 纯 CPU 时空动态可信度模块与 D02 基准（CRED-D1）独立审查结案

- **日期 / 状态**：2026-11-24 UTC · `approved / closed`
- **裁决**：依据用户批准的“继续纯 CPU / 零核心修改推进模块 D/G”，正式签收 [utils/cred_dynamic.py](../utils/cred_dynamic.py)（0 `torch`/CUDA/ROS、AST 最长函数 `105 <= 150`、`code_metrics.py` 0 核心 SLAM edits）、6/6 单测 [cred_d1_test.py](../scripts/cred_d1_test.py) 及冻结 D02 5 臂零语义基准（[run_cred_d1_bench.py](../output/graduation/cred_d1/run_cred_d1_bench.py)），经独立只读 `research` 子代理 `REV-CRED-D1`（`0b046073-3858-44d3-8254-8ebb1d137a3b`）裁定 **`ACCEPT WITH ERRATA`**，3 项非阻塞勘误/接线清零项已在 [cred_d1_report.md](../docs/graduation/cred_d1_report.md)、[cred_d1_prereg.md](../docs/graduation/cred_d1_prereg.md) 与 [cred_d1_checkpoint.md](../docs/arch/cred_d1_checkpoint.md) 全部闭环：
  1. `C1` 与 `DIAG-D` `Arm3a` 对齐至 `<= 1.71e-5`（`0.6917 / 0.1251`），独立重跑复现 `cred_d1_results.json` 精度 `4.715e-13`；
  2. `C2` 自适应 `dt_prev` + 角速率协方差将静态 $\chi^2_{95}$ 误报率由 `0.1251 -> 0.0795`（`-36.44%` 稀疏）/ `0.1679 -> 0.1070`（`-36.29%` 密实），将 `uid=128` 跳过帧大旋转误报由 `0.8508 -> 0.1270`（`-85.1%`），并使 `Rec@FPR5` 近翻倍（`0.1068 -> 0.2112`）；
  3. 融合 `Arm2b` 光度互补（`C3`: `AUROC=0.7205 / 0.7312`）与因果三态时序滤波（`C4`: 稀疏 `AUROC=0.7231`, `Rec@FPR5=0.2771 (2.59x)`, `F1=0.3311`, `78.39%` `STATE_STATIC`）；固定单线程策略（`OMP=1, OPENBLAS=1, cv2=1`）下 `C5_FastPreset_TemporalCred` 端到端 CPU 耗时达 **`mean = 14.01 ms / P95 = 15.44 ms`**（独审复测 `13.72 / 15.16 ms`, `<= 20.0 ms` PASS），同时保持静止行人 `0.00%–14.45%` 低误报并输出标量帧可信度 $C_i$（`0.7534` vs `0.7055`）。
- **后续边界**：`CRED-D1` 归属转入 `research/experiments/closed/CRED-D1/meta.md` 与 `claim_ledger.md` (`A-18`)；未知动态类别（箱/椅/推车）macro-F1 与 GPU 在线画质/残余鬼影收益仍 **`not_measured`**，须待自采 Track B 测试集与经审批的 `CRED-D2` GPU 接线 round（接线前须收敛 `_prev_w2c`/`_cache` 锁与补充两项单测）。

## DEC-051: Phase 2 Round 3 模块 G 纯 CPU 自适应增密模块与基准（DENS-G1）独立审查结案

- **日期 / 状态**：2026-11-24 UTC · `approved / closed`
- **裁决**：依据用户批准的“方向一（继续纯 CPU / 零核心修改推进模块 D/G）”，正式签收 [utils/dens_adaptive.py](../utils/dens_adaptive.py)（447 行、0 `torch`/CUDA/ROS、AST 最长函数 `61 <= 150`、`code_metrics.py` 0 核心 SLAM edits）、6/6 单测 [dens_g1_test.py](../scripts/dens_g1_test.py) 及 Oxford（`N=644,947`）/ D01（`N=305,129`）5 臂严格守恒增密基准（[run_dens_g1_bench.py](../output/graduation/dens_g1/run_dens_g1_bench.py)，wall `47.893 s`），经独立只读 `research` 子代理 `REV-DENS-G1`（`54068810-5696-4c64-9bbf-7895163dfb4b`）裁定 **`ACCEPT WITH ERRATA`**，4 项非阻塞勘误与 `DENS-G2` 接线硬化清单已在 [dens_g1_report.md](../docs/graduation/dens_g1_report.md) 及 [dens_g1_checkpoint.md](../docs/arch/dens_g1_checkpoint.md) §4 闭环：
  1. `G1` 与 `DIAG-G` 原始锚点 `0.0` 浮点对齐（Oxford `R=0.60 m` 斜率 `0.304215`、`k16 e>0.05m = 27.53%`、`r>=0.1499m = 61.79%`；D01 `R=0.25 m` 斜率 `1.031833`、`15.0 m` 视野外 `11,607` 点）；
  2. `G2_CurvAdaptiveInitScale` 将 `k16 e>0.05m` 在 Oxford 与 D01 上均降至 **`0.00%`**，`r>=0.1499m` 分别由 `61.79% -> 27.49%` 与 `4.91% -> 2.38%`，解耦 `Q3 e_geom>0.05m` 由 `3.635% -> 0.024%`（Oxford）/ `0.357% -> 0.0061%`（D01）；
  3. 在严格等总点数守恒条件（`644,947` Oxford / `305,129` D01）下，`G3` 与 `G5` 将 Oxford `R=0.60 m` 曲率–密度斜率由 `0.304215 -> 0.575782`（$r$: `0.1939 -> 0.3670`），有界总误差代理 $E_{\mathrm{bound}}$ 在 Oxford 降 **`-12.09%`**（`65.0486 -> 57.1813`）并在 D01 降 **`-9.14%`**（`7.9989 -> 7.2676`），`Q3` 几何中位误差分别降至 `0.00665 m` 与 `0.000792 m`；
  4. `G4` 过滤 `11,607 / 11,607`（`100%`）出视域点，在 D01 真实 checkpoint 梯度上将 `dyn_cone_triggers` 由 `1,624 -> 0`（`-100%`）并保留 `57,819 / 61,802`（`93.56%`）高置信静态触发；20k 曲率感知合并审计在无向 PCA 法向下分别保护 `650`（Oxford）/ `1,278`（D01）弯曲边，按 `REV-DENS-G1` 校验改为四元数/符号对齐法向后分别为 `613` 与 `1,154` 弯曲边、接受 `18` 与 `325` 组。
- **后续边界**：`DENS-G1` 归属转入 `research/experiments/closed/DENS-G1/meta.md` 与 `claim_ledger.md` (`A-19`)；真实 GPU 在线 2DGS 建图几何误差与遮挡后鬼影消除仍 **`not_measured`**，须待 `DENS-G2` GPU 接线 round 并优先落地 [dens_g1_checkpoint.md](../docs/arch/dens_g1_checkpoint.md) §4 四项硬化。

## DEC-052: SCHED-B2 Stage 1 GPU 试点结案（`ACCEPT WITH ERRATA`）与并行预研包汇总

- **日期 / 状态**：2026-11-26 UTC · `closed_limited`（`SCHED-B2` Stage 1）；`CRED-D2` / `DENS-G2` 保持 `planned`（待用户授权核心修改与 GPU 运行）
- **裁决**：在用户显式批准 `SCHED-B2` 核心接线与 GPU 试点并对宿主机台式机 RTX 3060 12 GB 施加硬件锁频限功（`100.0 W / 1455 MHz` + `6144 MiB` 进程显存上限）后，完成四条并行交付并全部通过独立只读审查员 `@verifier` 核验：
  1. **Laptop RTX 3060 6 GB 仿真器（`gpu-emu`）**：交付 [utils/gpu_laptop_emu.py](../utils/gpu_laptop_emu.py)（AST 最长函数 `61 <= 150`）、[scripts/sched_b2_gpu_profile_check.py](../scripts/sched_b2_gpu_profile_check.py) 与 [docs/arch/laptop_gpu_emulation.md](../docs/arch/laptop_gpu_emulation.md)，实证 `6144 MiB` 硬上限（`fraction=0.5`，`3000 MiB` 通过 / `6200 MiB` OOM）、`1 Hz` 遥测、外部硬件锁检测（`external_hw_lock`）与标定步频降速备选，经 `@verifier` 签收 PASS。
  2. **`SCHED-B2` Stage 1 配对 Oxford `360 s` GPU 试点（`G14` / Module B，[报告](../docs/graduation/sched_b2_report.md) · [独审 `REV-SCHED-B2`](../docs/graduation/sched_b2_review.md) · [Architect](../docs/arch/sched_b2_checkpoint.md) · [closed dossier](experiments/closed/SCHED-B2/meta.md)）**：
     - **代码健康与零泄漏**：`code_metrics.py` 实证 `train_slam.py` = `7343` 行（`<= 7359`）、`training()` = `3100` 行（`-9`）、`flags = 241`（5 个默认关闭 `[SCHED-B2, experimental]` 参数）、`scene/__init__.py` = `2201`（`0` 改动）、冻结 `A6` `0` 改动；[utils/sched_slam_adapter.py](../utils/sched_slam_adapter.py) 最长函数 `67 <= 150`；[scripts/sched_b2_test.py](../scripts/sched_b2_test.py) `5/5` PASS；双臂 `b1_leak_watchdog = 0` 泄漏、零回放后离线训练、零 OOM。
     - **失败记录与实测结果**：首试 `b0` 因宿主 SMR HDD 单条 SQLite `COMMIT` 耗时 `134.014 s` 触发 `480 s` 看门狗 `exit 124`（保留原目录未改）；切换 `/dev/shm` 活跃 I/O 并预热只读回放页缓存后，配对 `b0_r2`（`477.97 s`）与 `b1_r2`（`470.61 s`）在 `100 W / 1455 MHz` 锁频下顺利完成。机制与抗饿死全面通过：离窗零回放率 **`51.85%` (`112/216`) → `3.24%` (`7/216`)**（`<5%` PASS）、滑窗末帧最少更新 **`1 → 6`**（`>= u_floor` PASS）、总步数 `+9.3%`（`7,213 → 7,884`）、中位 `iter/s` `0.0%` 降幅（`16.30` vs `16.30`，双臂均低于绝对 `20 iter/s` 目标）、整卡 `nvidia-smi` 峰值显存 `4689 → 4071 MiB`（`-618 MiB`）。在线 $\Delta_{\mathrm{forget}}$（`216/216` 帧、`0` MD5 失配）B1 均值 `-1.170 dB`（达 `<= 1.5 dB` 绝对线；中位 `-1.053` 优于 B0 `-0.892 dB`；正遗忘比例 `22.2%` 优于 B0 `26.4%`），但均值略逊 B0 `-1.546 dB`（覆盖广度 vs 深度折中）；官方留出 NVS-128 中 `in23`（DEC-014 主口径）`14.724 → 14.451 dB`（`-0.273 dB`），`out105` `12.519 → 12.634 dB`（`+0.115 dB`），`all128` 均值 `12.915 → 12.960 dB`（`+0.045 dB`，中位 `+0.274 dB`）。
     - **独立审查裁定**：`REV-SCHED-B2` 签收 **`ACCEPT WITH ERRATA`**，附 3 项非阻塞勘误（E1: `r4/events.jsonl` 未落盘致 `torch_alloc_max`/`torch_reserved_max` 为 `unverified_in_persisted_r4`，`nvidia-smi` 1 Hz 峰值已核；E2: B1 收尾 `GS-A5` 既有 `cloud:10434` 排空竞态致原始 `gradient_roster.json` `ledger_closed=False`，全量 `7,857/7,857` RGB 归属干净且 Sim3 一致；E3: `selected` vs `effective` 回放计数区分及 `/dev/shm` 路径映射）。**`G14` 维持未毕业（open）**，下一候选步为 `SCHED-B2-R2`（消融关闭 `--sched_b2_use_is_weights` / 收紧裁剪与调节 `n_replay_sat` 恢复 `in23` 与均值 $\Delta_{\mathrm{forget}}$）。
  3. **`CRED-D2`（`G15`）与 `DENS-G2`（`G16`）纯 CPU 接线前立项（`planned`，0 核心改动 / 0 GPU）**：分别交付 Architect 落位、预注册、档案、纯 CPU 适配器与单测（[cred_d2_landing.md](../docs/arch/cred_d2_landing.md) · [cred_d2_prereg.md](../docs/graduation/cred_d2_prereg.md) · [utils/cred_slam_adapter.py](../utils/cred_slam_adapter.py) `max_fn=112` · [scripts/cred_d2_test.py](../scripts/cred_d2_test.py) `5/5` PASS，D02 实测单线程 CPU `P95=18.18 ms` [独审 `19.09 ms`] `<= 20 ms`；[dens_g2_landing.md](../docs/arch/dens_g2_landing.md) · [dens_g2_prereg.md](../docs/graduation/dens_g2_prereg.md) · [utils/dens_slam_adapter.py](../utils/dens_slam_adapter.py) `max_fn=85` · [scripts/dens_g2_test.py](../scripts/dens_g2_test.py) `6/6` PASS，四钩子单线程 CPU `P95 <= 7.75 ms <= 15 ms`），均经 `@verifier` 签收 PASS，按 `protocol.md` §2a 停于用户授权核心修改与 GPU 门前。
  4. **外部基线可比性与文献核查（`lit-audit` / `G9` / `G13` / Ch.2）**：交付 [baseline_comparability_20261125.md](evidence/literature/baseline_comparability_20261125.md)（严格四分：原文事实/作者主张/本团队解释与 D/B/G 差异/未知项 `unknown`），明确 `GS-LIVM` 为受控 30 s D01 smoke 第一顺位、`GS-LIVO` 为第二顺位（已演示 Jetson Orin NX 16 GB 统一内存，须区分独立 6 GB 显存与抗遗忘/动态边界）、`Gaussian-LIC` 维持 `BLOCKED / NOT READY`、`WildGS-SLAM` 属协议不对等的纯单目视觉辅照，并登记既有综述草稿 `references.bib` 与 `04/05_*.md` 勘误，经 `@verifier` 签收 PASS。


## DEC-053: SCHED-B2-R2 单因素消融结案（`ACCEPT WITH ERRATA`）与 G14 Stage 1 机制验证

- **日期 / 状态**：2026-11-26 UTC · `closed_limited`（`SCHED-B2-R2` 1-factor ablation）；**`G14` 仍未毕业（open）**
- **裁决**：依据用户选择 `"选择1"` 批准立项，在硬件锁频限功（`100.0 W / 1455 MHz` + `6144 MiB` 进程硬显存帽）下完成两臂配对 Oxford `360 s` 单因素消融（`B2a three_tier_no_is`、`B2b anchor24_rot8_no_is`），并经独立只读子代理 `REV-SCHED-B2-R2`（`53649adc-e57a-4ae9-b574-246a36e5b05a`）复核全部代码健康、CPU 单测与原始产物，裁定 **`ACCEPT WITH ERRATA`**（[report](../docs/graduation/sched_b2_r2_report.md) · [review](../docs/graduation/sched_b2_r2_review.md) · [checkpoint](../docs/arch/sched_b2_r2_checkpoint.md) · [closed dossier](experiments/closed/SCHED-B2-R2/meta.md)）：
  1. **代码健康与勘误 E1/E3 闭环**：[utils/sched_budget.py](../utils/sched_budget.py) 新增双子池空间锚点保留（`anchor_slots`，AST 最长函数 `85 <= 150`）、[utils/sched_slam_adapter.py](../utils/sched_slam_adapter.py)（AST `69 <= 150`）、[train_slam.py](../train_slam.py) 新增 1 个默认关闭 `[SCHED-B2-R2, experimental]` 参数 `--sched_b2_anchor_slots`（`7345 <= 7359`、`training()=3100 <= 3109`、`flags=242`、`scene/__init__.py=2201` `0` 改动）；[utils/gpu_laptop_emu.py](../utils/gpu_laptop_emu.py) 持久化 `torch_cuda_peaks_mib`（闭环 E1：`B2a 1455.7/3450.0 MiB`, `B2b 1390.7/3484.0 MiB`）且 `eval_sched_b2.py` 显式区分 `replays_after_leave_selected` 与 `replay_updates_effective_total`（闭环 E3）；`test_sched_b1.py` `7/7` 与 `scripts/sched_b2_test.py` `6/6` PASS；首试 0.15 s 非 CUDA 启动失误（`b2a_attempt1_emu_bug/`）已留档修毕。
  2. **四臂科学结论（`B0` vs `B1` vs `B2a` vs `B2b`，`seed=1`，零回放后离线训练）**：
     - **单因素 IS OFF（`B2a` vs `B1`）** 证伪“IS 权重导致 `in23` 下降”假说：`B2a in23 = 14.413 dB`（略低于 `B1 14.451`），且 **`out105` 下降 `-0.237 dB`（`12.397` vs `12.634 dB`）**、`all128` 下降 `-0.201 dB`（`12.759` vs `12.960`），证明裁剪 IS 权重实则有助于远端泛化；
     - **单因素 `anchor_slots=24`（`B2b` vs `B2a`）** 验证了空间锚点保护机理：`final_pool min_uid` 恢复至 `13`（`E/M/L = 10/5/17` vs `B2a 1/6/25`）、`iter=4800` 透明度重置后早期回放从 `178 -> 267`、离窗零回放降至全组最低 **`1.85%`（`4/216`）**、P90 遗忘降至 **`+2.445 dB`**（四臂最佳）、重度遗忘（`>1.5 dB`）降至 **`16.2%`**（四臂最佳）、均值 $\Delta_{\mathrm{forget}}$ 改善至 **`-1.297 dB`**、`in23` 回升至 **`14.522 dB`**（中位 `16.010 dB`、SSIM `0.5734`），但仍较 `B0`（`14.724 dB`）低 **`-0.202 dB`**（`out105` `12.241` vs `12.519 dB`），中位速率 `15.20 iter/s`（相对 `B0` `-6.75% <= 15%`）。
  3. **非阻塞勘误（E2-R2 / E4）与后续边界**：继承 `GS-A5` 既有收尾点云排空竞态（`B2a :cloud:10437` / `B2b :cloud:10432` 各 3 条非 RGB 错误，`7,815/7,815` 与 `7,469/7,469` RGB 归属与 Sim3 干净）；`plan_history` 链接与报告用词已于结案时修正。因预注册 `in23 >= B0` 未通过，**`G14` 保持 open**，后续可评估 `SCHED-B2-R3`（`anchor_slots=24 + IS ON` / `u_floor` 调优）或优先推进多模块集成（`CRED-D2` / `DENS-G2`）及 3-seed `G8` / TLS / D01。


## DEC-054: SCHED-B2-R3 2×2 矩阵补齐与 u_floor 消融结案（`ACCEPT WITH ERRATA`）

- **日期 / 状态**：2026-11-26 UTC · `closed_limited`（`SCHED-B2-R3`）；**`G14` 维持 open（单模块调度上限已探明，转入 `CRED-D2` + `DENS-G2` 协同与后续 3-seed/TLS/D01）**
- **裁决**：依据用户选择 `"选择1"` 批准立项，在 **`0` 核心 SLAM 代码修改、`0` 新增 CLI 参数**（`train_slam.py=7345`, `training()=3100`, `flags=242`, `scene/__init__.py=2201`）下，于 `100.0 W / 1455.0 MHz` + `6144 MiB` 硬件锁频仿真完成 `B3a (anc24_is_u6)` 与 `B3b (anc24_is_u4)`，经独立只读子代理 `REV-SCHED-B2-R3`（`b85c1ed8-97dc-47ec-9616-3b80281f1b72`）复核全部原始产物并裁定 **`ACCEPT WITH ERRATA`**（[prereg](../docs/graduation/sched_b2_r3_prereg.md) · [report](../docs/graduation/sched_b2_r3_report.md) · [review](../docs/graduation/sched_b2_r3_review.md) · [checkpoint](../docs/arch/sched_b2_r3_checkpoint.md) · [closed dossier](experiments/closed/SCHED-B2-R3/meta.md)）：
  1. **`2×2` `(IS × AnchorSlots)` 协同验证（`B3a` 为五组 `three_tier` 帕累托最优）**：`B3a (IS=ON, anc=24, u_floor=6)` 实现离窗零回放 **`2.31%`（`5/216`）**、窗尾 `min_updates=6`、`min_uid=13`（`E/M/L=10/5/17`）、`out105 = 12.566 dB`（超过 `B0 12.519`；中位 `12.236` vs `11.961` `+0.275 dB`）、`all128 = 12.925 dB`（超过 `B0 12.915`；中位 `13.023` vs `12.450` **`+0.573 dB`**）、五组最优 $\Delta_{\mathrm{forget}}$ 均值 **`-1.397 dB`**（中位 `-0.948` 优于 `B0 -0.892`）、五组最优 `in23` **`14.566 dB`**（中位 `16.261`、SSIM `0.5742`）、中位 `15.70 iter/s`（`-3.68%` vs `B0`）、峰值显存 `4263 MiB`（`-426 MiB` vs `B0`、`torch 1399.4/3530.0 MiB`）、`0` 泄漏/`0` OOM/零回放后离线训练。
  2. **1-factor `u_floor=6 -> 4`（`B3b` vs `B3a`）**：`B3b`（`gradient_roster.json closed=True`）全部画质与遗忘指标均逊于 `B3a`（`in23 14.509`, `out105 12.371`, `all128 12.755`, $\Delta_{\mathrm{forget}} -1.292\text{ dB}$），证实 `u_floor=6` 不可盲目下放。
  3. **非阻塞勘误与路线结论**：E1 为 `B3a` 既有 `GS-A5` 收尾 `:cloud:10432` 排空竞态（`7,365/7,365` RGB 归属与 Sim3 干净）；E2 为 `B3a` 重度遗忘率 `18.5%` 高于 `B1 17.1%`（均值与 P90 均优于 `B1`）；E3 为 `r4/resource_peaks.json` 空回退（`torch_cuda_peaks_mib` 已直接落盘）。`B3a` 在 `in23` 上仍差 `B0` `-0.158 dB`，完整探明了纯调度在无动态剔除与曲率增密前于 Oxford 上的单模块边界，**`G14` 维持 open**，建议下一阶段转入 **`CRED-D2` + `DENS-G2`** 协同并随后推进 3-seed `G8`/TLS/`D01`。


## DEC-055: Phase 2 DBG 多模块 GPU 试点（CRED-D2 / DENS-G2 / BDG）与 Ch.2 文献清理结案

- **日期 / 状态**：2026-11-26 UTC · `closed_limited`（`CRED-D2`、`DENS-G2` Stage 1、`BDG` 3-module 试点）；`lit-audit` `Ch.2` / `references.bib` 清理 `PASS`；**`G15`、`G16`、`G17` 均维持 `open`**
- **裁决**：在用户批准 Option 1 (`/swarm`) 实施核心接线与串行独占 GPU 0 试点（`100.00 W / 1455.0 MHz` + `6144 MiB` 硬显存帽，Oxford-Spires `360 s @ 1.0x`, `seed=1`，严禁回放后离线训练）并经独立只读审查员 `@verifier`（`claude-opus-5-5-high`）完成三阶段把关（Ch.2/BibTeX 审计 `[audit PASS]`、Pre-GPU 代码健康与 CPU 门禁 `[gate PASS]`、以及正式只读复核 `REV-DENS-G2` 与 `REV-CRED-D2`）后，签收以下全部交付：
  1. **代码健康与零泄漏门禁（Pre-GPU Gate PASS + Close Checkpoints）**：
     - 实测 `code_metrics.py`：`train_slam.py=7503` 行、**`training()=3072` 行**（较 `3100` 净缩 `-28`、较原始基线 `3109` 净缩 `-37`，无需 `training()` 增长豁免）、`flags=254`（新增 `6` 个 `[CRED-D2, experimental]` + `6` 个 `[DENS-G2, experimental]` 默认关闭参数）、`ros_bridge.py=1325`（`+6 <= +8`）、`scene/__init__.py=2210`（`+9 <= +12`，仅对 `not is_test_frame` 在 `_cameras_lock` 外调用 `CRED-D2`，零留出帧泄漏）、`scene/gaussian_model.py=1515`（`_merge_close_points_impl=158 <= 169`）；适配器函数上限均 `<= 150`（`sched=69`, `cred=112`, `dens=85`）；冻结 `A6`、`integration` 与 `cross_dataset/oxford_spires/sched_b2/` 均 `0` 改动。
     - 纯 CPU 门禁（`CUDA_VISIBLE_DEVICES="" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1`）：`sched_b2_test.py` `6/6`、`cred_d2_test.py` `6/6`（闲置 D02 `P95=18.66 ms <= 20.0 ms`, `cv2_threads=1`）、`dens_g2_test.py` `7/7`（四元数精度 `7.77e-16`, 四钩子 `P95 <= 7.83 ms <= 15.0 ms`）、`cred_d1_test.py` `7/7`、`dens_g1_test.py` `7/7` 全 PASS。
  2. **`DENS-G2` Stage 1（`G16`：`g1=B0+G`, `bg=B3a+G`, `bdg=B3a+D+G`）— `REV-DENS-G2` 裁定 `ACCEPT WITH ERRATA`**（[report](../docs/graduation/dens_g2_report.md) · [review](../docs/graduation/dens_g2_review.md) · [checkpoint](../docs/arch/dens_g2_checkpoint.md) · [closed dossier](experiments/closed/DENS-G2/meta.md)）：
     - 四臂均 `0` 泄漏、`0` OOM、零回放后离线训练，严格守住等高斯数上限（`g1 595,835 <= 613,056`, `bg 591,777 <= 593,098`, `bdg 571,080 <= 593,098`），弯曲边合并减少 `-57.7%` 至 `-71.7%`，全组 `all128` LPIPS 优于 `B3a`（`g1 0.5188`, `bg 0.5386`, `bdg 0.5456` vs `B3a 0.5468`），尾端遗忘 $\Delta_{\mathrm{forget}}$ P90 明显压降（`bg +1.997`, `bdg +1.699` vs `B3a +2.920 dB`）。
     - **纯 CPU 360 s TLS 表面几何（[tls_360s_summary.json](../output/graduation/phase2_dbg/tls_eval/tls_360s_summary.json)）**：对比同预算 `b3a`（`acc 0.4166 m`, `comp 0.8752 m`, `chamfer 0.6459 m`, `F1@0.10 0.4444`），`bg` 达 `acc 0.3588 m (-13.9%)` / `chamfer 0.6287 m (-2.7%)` / `F1@0.10 0.4485`；**`bdg`（`571.1k <= 593k`）实现 `acc 0.2944 m (-29.3%, P95 -42.9%)`、`comp 0.8624 m (-1.5%)`、`chamfer 0.5784 m (-10.44%)`、`F1@0.10 0.4720 (+0.0276)`**，在更少高斯数下全面胜出 `b3a`；`g1` 取得全 5 组最低 `chamfer 0.5745 m`（较 `OXF-FULL-B1-SUPP 0.6959 m` 降 `-17.4%`）与最高 `F1@0.10 0.5480`（直配 `b0_r2` TLS 因 Stage 1 未导出深度 NPZ 记为 **`not_measured`**）。
     - **折中与 4 项非阻塞勘误（G-E1..G-E4）**：原始 `in23` RGB PSNR 出现折中（`g1 14.463` [`-0.261 dB` vs `B0`], `bg 14.174` [`-0.392 dB` vs `B3a`], `bdg 13.858` [`-0.708 dB` vs `B3a`]，未满足 `-0.10 dB` 非退化门）；G-E1 勘误：`dens_g2_report.md` §2 误写 `B3a` "without IS weights"（实测 `actual_train_command.json` 含 `--sched_b2_use_is_weights`）且 §3.3 漏标 `b0_r2` `torch` VRAM `unverified_in_persisted_r4`；G-E2 `prune_log` 行数与 GiB 换算说明；G-E3 `b0_r2` 直配 TLS 与 Stage 2 D01 遮挡后鬼影均为 `not_measured`；G-E4 既有 `GS-A5` 非 RGB `:cloud:` 排空竞态（`g1/bg/bdg` 用 `gradient_roster_rgb_verified_nvs_only.json` 评测 TLS）及 `bdg` 豁免 `CRED-D2` 耗时。**`G16` 保持 `open`**。
  3. **`CRED-D2` Track A Oxford 静态健壮性与 `BDG` 三模块协同（`G15` / `G17`：`bd=B3a+D`, `bdg=B3a+D+G`）— `REV-CRED-D2` 裁定 `ACCEPT WITH ERRATA`**（[report](../docs/graduation/cred_d2_report.md) · [review](../docs/graduation/cred_d2_review.md) · [checkpoint](../docs/arch/cred_d2_checkpoint.md) · [closed dossier](experiments/closed/CRED-D2/meta.md)）：
     - `bd` 在真实因果 LiDAR 深度（`243/247 = 98.38%` 命中、`4` 次空深度安全兜底、`ledger_closed=True` `0` 错）下跑通 `C_i -> Module B` 交接（`is_weights` `[0.250, 2.500]` 均值 `0.939`），吞吐升至 `17.30 iter/s (+10.2%)`、$\Delta_{\mathrm{forget}}$ P90 降至 `+1.984 dB`（`-0.936 dB`）、360 s TLS 达 `acc 0.3635 m (-12.7%)` / `chamfer 0.6268 m (-3.0%)` / `F1@0.10 0.4699 (+0.0256)`、`in23` 中位 `16.271 > 16.261 dB` 但均值 `14.354` 降 `-0.212 dB`；`bdg` 验证三模块协同（TLS `chamfer -10.44%`、$\Delta_{\mathrm{forget}}$ P90 `+1.699 dB` 全组最优、`16.20 iter/s +3.2%`）。
     - **诚实延迟硬停与 4 项非阻塞勘误（D-E1..D-E4）**：(D-E1) 实时 SLAM GIL/线程并发下 `CRED-D2` 单帧耗时由闲置 D02 `P95=18.66 ms` 升至 **`bd P95=29.42 ms`（触发硬停）** 与 **`bdg P95=32.87 ms`（按 `#58` 单独豁免以完成 4 臂矩阵）**（在 `0.7 Hz` 入队下占空比仅 `~2.1%–2.3%` 且不阻塞训练）；(D-E2) Oxford 静态 `in23` 均值降幅超 `<= 0.10 dB` 非退化门及 `bdg` 零回放 `5.56%`；(D-E3) `--causal_replay_dir` 旁路 ROS ATS 致 `odom_desawtooth=0/0` 与单行 `cred_d2_log.csv`；(D-E4) **Track B 未见类别 macro-F1、像素级已知行人 F1、以及 Track A M3DGR D01/D02 动态去鬼影严格为 `not_measured`**（`/media/zcyf/新加卷` 未挂载且自采 Track B 尚未采集）。**`G15` 与 `G17` 保持 `open`**。
  4. **Ch.2 与 `references.bib` 文献清理（`lit-audit`，`G9` / `G11`）— `@verifier` 独立审核 `[audit PASS]`**：交付 [bib_cleanup_20261126.md](evidence/literature/bib_cleanup_20261126.md) 与清理后的 `dissertation/review/references.bib`（`52` 条实证条目、唯一键、括号配平 `361/361`、`0` 伪造占位符：修正 `16` 条错引/年份、移除 `2` 条虚构条目 `rgdslam2024`/`lgsslam2024` 并以实证 `xu2026dlslam` 替换 `dlslam2024`、补齐 `hong2025gslivo`/`lang2025gaussianlic2`/`zheng2025wildgsslam`），同步修订 `04_lidar_guided_gaussian_slam.md` 与 `05_dynamic_slam_and_antighosting.md` 的 WildGaussians vs WildGS-SLAM 拆分与 A/B/C 口径边界。
