# SVC-R1 真实服务与动态时钟验收：准备报告

日期：2026-10-23  
角色：Coder / opencode  
任务：SVC-R1「准备一次真实服务与动态时钟验收」  
包目录：`output/s6/tmr_preflight/service_runtime/`

## 1. 结论与边界

**准备完成，未执行。** 本包只做 CPU 冻结、生成、dry-run、负例与可重放校验；没有启动 ROS master、bag、CUDA、训练子进程或任何 GPU 负载，也没有 commit/push。

本包交付的是一个**单臂、默认不执行**的真实运行入口：

- 固定唯一臂 `ctl_s0`，1×，原 bag/前缀/split/固定 40 参考不变；
- 训练 argv 只比已复核 KF-E/KF-STOP 合同多一个显式开关
  `--service_runtime_probe_dir`；
- 观测实现固定计数 + 固定清除原因键 + 年龄聚合 + 有界发布事件环，
  不建立逐 cell 历史索引，不改变检测、接纳、确认、发布阈值；
- `run` 在缺 `--execute` 或缺外部 `--freeze-anchor-sha` 时于 master/launcher/
  attempt 之前拒绝；
- 真实运行时刻 `D = ready + 139.869257 s`、`C = D - 0.500 s`，R3/R4、
  submit ledger、5 s warm-up、1 s/95% 服务门与首失败即停保持原合同。

本报告**不**宣称 0.1 s 发布预算可达、95% 服务通过、动态检测质量或非空
发布覆盖；这些只能由后续一次真实运行及其独立复核回答。

## 2. 基线与源码来源

真实 dirty 基线在准备开始时保存，未修改旧包、未伪造旧 hash：

| 项 | 值 |
| --- | --- |
| HEAD | `630f0f9ca334084647d4ec5207d41896f2e9f18a` |
| branch | `code-advice-priority-implementation` |
| captured UTC | `2026-10-23T05:53:42Z` |
| tracked dirty patch | `output/s6/tmr_preflight/service_runtime/baseline/tracked_dirty_baseline.patch` |
| tracked dirty patch SHA256 | `719468af882630f8f4e43e1c9a9cd652a9d9ca857b8a3025e85f1a6748e4d8cd` |
| 基线关键源码清单 SHA256 | `0eb87b57a1d0581f8034219b0d4a7a33c584433b2181c101d9e39474466454e8` |
| git status 快照 | `baseline/git_status_porcelain.txt` |
| 基线文件副本 | `baseline/files/`（8 个关键源码） |

基线本身已包含 SVC-F revision1/revision2 已复核实现
（`tm_service_fix_revision2_review.md/json`：`blocker_closed=true`,
`implementation_ready=true`）。本任务在其上**只**增加下列 6 个交付文件：

| 文件 | 性质 |
| --- | --- |
| `utils/service_runtime_probe.py` | 新增有界观测 sink（默认关闭） |
| `scripts/tm_service_runtime.py` | 新增单臂 prepare/dry-run/run/analyze/freeze 入口 |
| `scripts/test_service_runtime_probe.py` | 新增 CPU 正反例 |
| `train_slam.py` | 仅在既有接点插入 probe 调用与 opt-in flag |
| `ros_bridge.py` | 仅 cloud 接收入口/入队/拒绝计数 |
| `scene/__init__.py` | 仅 LiDAR 绑定结果计数 |

没有修改 `utils/evidence_clock.py`、`utils/loss_log_csv.py`、停止门、
阈值、队列容量、固定 40 或原 bag。源码快照保存在
`source_snapshot/`，清单为 `source_snapshot.sha256`。

### 2.1 任务增量可重放性

`task_increment.patch` 以真实 dirty 基线副本为旧侧、当前源码为新侧生成。
在临时目录中用 `git apply` 从 `baseline/files/` 重放后，6/6 文件逐字节一致：

```text
replay: baseline/files + task_increment.patch applied with git apply
patch_sha256: f9345ee24765b15901253da0dcfa5b083117f690d850cd18b1ecb2b69230de70
MATCH train_slam.py d80dfb62f7dd86e24a57b224c294aa6defff323eb68fde3e45a444c9f23e6e58
MATCH ros_bridge.py 410af0ad4cf7c72cb43625bba490f4ce288d5387578528286732d627c05d8d56
MATCH scene/__init__.py 2d0b7a5634d38b6f5e7cdf49725eef59cb7fce7ada47fd5b33e9f4021a42506b
MATCH utils/service_runtime_probe.py f3b92deaeef608574f9ad43e13510c0c5149bae87bd9445c58823da767c13845
MATCH scripts/tm_service_runtime.py 4e8458e9b19d4aa8e4f0d614070a27f98d68205364ffc4012dcdef98d5161c8c
MATCH scripts/test_service_runtime_probe.py 7dcb35ee79f90810a93c0eb0671e19f40c1a9a78fc53b4d597411689332257e8
```

完整记录：`replay_check.txt`。`freeze` 会按未变源码重新生成同一 patch，
其 SHA 记录于 `task_increment.patch.sha256`、`manifest.json` 与
`freeze_anchor.json`。

## 3. 冻结输入

| 输入 | SHA256 |
| --- | --- |
| 原 bag `output/s6_iso/derived_w1.bag` | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| 固定 40 `post_n5/kf_e/frozen_test40.json` | `38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4` |
| identity split | `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| 参考 40 manifest | `eb9b196ae22de52e6925ad356bc70cb855612a0f5e25175d2c753c3725d8d6e1` |
| 两替代位姿 | `c693143831d806e054ae14fec55749b03ce5eb01f4f7d71e75ec2642ff427010` |
| 归一化 bag index（odom-full-v2） | `233cb2b79d9e401314d8ee3e6247503bcd5902d3a7e268ccbe0c0b1f28d53241` |

固定 40 身份表内部 hash 为
`be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5`
（`identity_list_sha256`）。`prepare`/`dry-run` 逐项核验路径、SHA、40/40
参考相机及 2930 条归一化索引，不重采、不换 split、不删帧。

## 4. 固定运行合同

| 项 | 冻结值 |
| --- | --- |
| 臂 | 仅 `ctl_s0`（无四臂回退） |
| 发布速率 / 硬上限 | 1× / 150 s |
| N / window / reset | `0` / `32` / `0.1` |
| AUX-UNK | `skip` |
| 时间对齐 / sim time | `recv` / `use_sim_time=false`（任务本地 master 启动前固定） |
| keyframe stale | `4.0 s`（`CameraProvider` 默认；调用点未覆盖） |
| LiDAR 深度 | `0.1 s` |
| 动态体素 | `3 hits` / `0.5 s` 观察窗 / `0.01 s` min dt / `0.05 s` min span |
| 发布年龄 / 源年龄 | `0.1 s` / `0.5 s` |
| 截止 / 停止裕量 | `D = ready + 139.869257 s`，`g = 0.500 s`，`C = D - g` |
| R3/R4 | 保留；submit ledger 与统一 StopGate 保留 |
| 服务门 | 5 s warm-up、1 s 及时门、95% 阈值（沿用 `pilot.analyze`） |
| 参考 | 原固定 40，非空发布与质量比较均不改分母 |

`dry-run` 的 32 项检查全部为 true，包括：单臂、阈值、D、140 s、probe
路径、StopGate/margin、submit ledger、R3/R4、固定 40、原 bag、identity、
`use_sim_time=false`、`explicit_execute=true`（即默认拒绝执行）等。详见
`dry_run.json`。

## 5. 观测合同（本任务唯一新增生产路径）

### 5.1 有界、固定键

`utils/service_runtime_probe.py` 只在显式
`--service_runtime_probe_dir` 存在时启用；默认路径下所有函数立即返回。
启用后每个 attempt 在自己的 `service_runtime/summary.json` 写：

- 固定计数器键：cloud 接收/无效/入队/队满拒绝；LiDAR 绑定
  attempt/ok/no_match/error；训练选择/带证据选择；候选帧/空帧/候选点；
  体素更新调用/有候选调用/候选点/accepted；发布门 attempts/候选/带记录/
  达标/非空发布/已发布 cell/清除 attempts；未知键只折叠到 `other`。
- 固定清除原因键：`clock_unbound`, `publish_late`, `stale`, `future`,
  `out_of_order`, `no_confirmed_cells`, `other`。
- 年龄聚合：`publish_age_sec`, `source_age_sec`, `reference_age_sec` 的
  count/sum/min/max/mean；NaN 不计入。
- 有界事件环：默认 512 条实际发布尝试，记录 seq/iteration/reason/
  confirmed/with_record/qualified/published/三个年龄；**没有逐 cell 历史**。
- 自测开销：calls/ns/us_per_call。
- 体素状态快照：cells、total_updates、过期删除、源推进、invalid/unbound/
  out_of_order 拒绝、latest 源/接收时间、5 s 更新/源 Hz。

事件环 `maxlen` 固定，键空间固定，未知计数器/原因不会扩展字典。

### 5.2 全候选分母

`observe_publish` 在**实际发布尝试**处调用，分母是 gate 之前的全部
confirmed cells：

- `gate_candidates` = 每次尝试的 confirmed cell 总数（含随后被整组清除的
  cell）；
- `gate_candidates_with_record` = 其中带证据记录的数量；
- `gate_qualified_candidates` = 整组通过 gate 的 cell；
- `gate_published_cells` / `gate_publish_nonempty` = 真正非空发布的子集；
- `gate_clear_attempts` / `gate_reasons` = 整组清除次数与原因；
- 清除行的 publish/source/reference 年龄仍然进入年龄聚合。

因此后续报告必须同时给出「全部候选」「确认达标」「有效非空」及每个清除
原因，不能用 gate-passed 子集的条件分布宣称 0.1 s 预算或 95% 服务通过。

### 5.3 与 R3/R4 服务账本分开

unknown 拒绝、queued、completed 及其他拒绝**不**塞入 probe，而是运行后用
既有 R3/R4 flow ledger 的 occurrence 类别读取：

- `unknown_rejected`（`cloud_outcome(reason=unknown_provenance)`）
- `queued`（已入队、尚无终态）
- `completed`（bootstrap/pending_aggregate/lockfree_processed 或
  accept_train/accept_test）
- `queue_full_rejected`、`invalid_rejected`、`other_rejected`、`in_flight`

`analyze` 将这些类别与 probe 的候选/发布分母并列输出，不合并、不用总量相减
推断丢包。

## 6. CPU 验证

全部只读/CPU，未启动 ROS/GPU/bag/训练：

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 新增 probe 合同 | **44/44 PASS** | `execution/test_service_runtime_probe.log` |
| SVC-F1/F2/F3 生产 helper 回归 | **81/81 PASS**（原 77 项未减） | `execution/test_tm_service_fix.log` |
| KF-STOP 生产 call-site | **22/22 PASS** | `execution/test_tm_kf_stop_callsites.log` |
| py_compile 6 文件 | PASS | `execution/compile_check.txt` |
| `prepare` | PASS | `execution/prepare.log` |
| `dry-run` | 32/32 checks true | `dry_run.json`, `execution/dry_run.log` |
| patch 重放 | 6/6 byte-identical | `replay_check.txt` |
| 无 `--execute` | 启动前拒绝 | `execution/negative_run_without_execute.log` |
| 有 `--execute` 无 anchor | 启动前拒绝 | `execution/negative_run_without_anchor.log` |
| 错误 anchor | 启动前拒绝 | `execution/negative_run_wrong_anchor.log`（freeze 后复核） |

44 项新增检查覆盖：默认关闭 no-op；固定键空间与未知折叠；候选/空帧/
体素接纳计数；真实 `evaluate_publish_gate` 的正例与 stale 清除；清除行仍保留
全年龄；全候选分母与达标/非空子集不混；NaN 年龄不计；512 环有界且 seq
持续；多线程计数；自测开销；原子写无 `.tmp`；voxel state 透传；R3/R4
unknown/queued/completed 分离；无 execute/无 anchor/阈值漂移/缺 probe argv/
缺外部 anchor 的负例；生产接点顺序与默认 opt-in flag。

CPU 通过只证明观测合同与接线，不证明真实时钟语义、动态输出或服务及时性。

## 7. 复现与后续命令

### 7.1 准备与冻结（已完成）

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
conda run -n gs_env python scripts/tm_service_runtime.py prepare
conda run -n gs_env python scripts/tm_service_runtime.py dry-run
# 写报告/交付后：
conda run -n gs_env python scripts/tm_service_runtime.py freeze
```

### 7.2 唯一真实运行命令（需独立审查通过后执行）

`freeze` 输出 `freeze_anchor.json` 的 SHA256（同时写入
`freeze_anchor.sha256`）。该 SHA 作为带外可信参数，不从待验包内自动读取：

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_service_runtime.py run \
  --execute --freeze-anchor-sha <freeze_anchor.json 的 SHA256>
```

`run` 会先核验：单臂、源码 SHA、输入 SHA、固定 40、归一化索引、临界 argv、
slam_cfg、release plan、manifest/docs 与外部 anchor；任一不符在 master 前
拒绝。运行只创建一个新 attempt；首失败保留并停止，不重试、不调参、不启用
四臂。

### 7.3 运行后分析

```bash
/home/zcyf/anaconda3/envs/gs_env/bin/python scripts/tm_service_runtime.py analyze \
  --attempt output/s6/tmr_preflight/service_runtime/attempts/<attempt_id> \
  --out output/s6/tmr_preflight/service_runtime/analysis/service_runtime.json
```

分析输出：既有 KF-E 服务账本 + `observation_chain`（probe 全量计数）+
`dynamic_coverage`（是否真正观察到接收→绑定→训练→候选→确认→非空发布）+
`service_accounting`（unknown/queued/completed 分离）+ `observation_overhead`。

报告中必须：

- 先给全候选分母，再给确认达标与有效非空子集；
- 每个清除原因分别计数，给出 publish/source/reference 年龄的 min/median/
  max 与超限比例；
- unknown 拒绝、queued、completed、queue-full、invalid、其他拒绝分列；
- 明确区分「证据不足」「无新鲜非空输出」「真实超时」；
- 不以空输出或 gate-passed 条件分布证明动态成功或 95% 服务通过；
- 记录新增观测开销，但不把单次负载当作普遍上界。

## 8. 验收与失败规则（预先冻结）

本次真实运行任一成立即失败并保留 attempt：

1. 任一不兼容/跨域/缺失证据被实际发布；
2. 异常输入改变 cell/源参考状态；
3. StopGate `C` 后出现新写，或 `D` 后仍有已接纳工作未排空；
4. 每个有效非空发布组不满足 `publish_age ≤ 0.1 s` 且
   `source_age ≤ 0.5 s`；
5. 固定 40/参考/源码/输入 hash 漂移，或正常 publisher/handshake 收尾失败。

若没有确认达标候选或没有新鲜非空输出，必须报告为动态覆盖未验证，不能记
通过；若真实预算失败，按接收/排队→匹配→训练取用→体素更新→发布链路定位
最小调度问题，不放宽年龄门、不扩大 500 队列、不减少有效处理量。

## 9. 未验证与已知边界

- 未运行 ROS master、bag、bridge、ATS、CUDA 或训练；`use_sim_time=false`
  只在 dry-run 中核对接点，未做真实生效验证。
- 未证明 SVC-F2 时钟修复在真实负载下消除误清除；未证明 0.1 s 预算可达。
- 未证明动态检测质量、非空发布覆盖或 95% 服务；本 bag 无人物运动对象，
  类别外泛化无证据。
- 观测 ring 只有 512 条发布尝试；更早尝试只保留计数/年龄聚合，不保留逐条
  事件。终态去重仍受既有有界窗口约束。
- 1760 条历史来源 unknown 的根因、吞吐上限与动态确认饥饿仍为 unknown。
- 本轮不承担 AUX 质量收益验证；任何新算法/SOTA 方向需另立「需要调研」。

## 10. 交付清单

| 文件 | 说明 |
| --- | --- |
| `prepare.json` | 输入/源码/生成文件/固定合同/观测合同 |
| `dry-run.json` | 32 项 CPU 合同检查与完整训练 argv |
| `commands.json` | publisher/train 完整 argv 与路径 |
| `runs/ctl_s0/` | 单臂 cfg、R3 manifest、release plan |
| `source_snapshot/` + `.sha256` | 冻结源码快照 |
| `baseline/` | 真实 dirty 基线、status、关键源码副本 |
| `task_increment.patch` + `.sha256` | 可重放任务增量 |
| `replay_check.txt` | 6/6 字节一致重放记录 |
| `execution/` | CPU 检查、prepare/dry-run、三个启动前负例日志 |
| `manifest.json` | 包清单与分项 hash |
| `freeze_anchor.json` + `.sha256` | 外部冻结锚点 |
| `delivery.md` | 简短交接与命令 |
| `docs/stage6/tmr_preflight/tm_service_runtime_prepare_report.md` | 本报告 |

旧包、旧 attempt、旧审查、固定 40、原 bag 与 split 均未修改；未 commit/push。
