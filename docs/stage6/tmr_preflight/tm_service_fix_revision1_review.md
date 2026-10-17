# SVC-F revision1 独立复核

日期：2026-10-23  
范围：仅复核首轮 review 的五项阻断修复及直接回归，对照 `plan.md` §12.8.28 末段合同。未改生产源码、plan、旧 review/旧证据；未运行 ROS、GPU、训练或 bag。

## 总裁定

**首轮五项合同中，F1/F2/F3 幂等与聚合均 PASS；但发现一个 revision1 直接引入的 F3 accepted/default-off 生产路径回归，`implementation_ready=false`。** 具体复现：`PointCloudProvider._process_cloud()` 进入未 mock 的 `_process_cloud_unchecked()` 后，在 `scene/__init__.py:1292` 调用未定义的局部名 `emit`，R4 accepted 与 default-off 均抛 `NameError`。首轮快照在该 helper 内有 `from utils.tmr_flow import emit`，revision1 移除了它。77 项的 accepted-path check 替换了 `_process_cloud_unchecked`，未覆盖真实 accepted 路径。未运行真实 ROS/GPU/bag。

## 五项阻断复核

| 项 | Verdict | 独立核对 |
|---|---|---|
| F1 兼容启动恢复追加 | **PASS** | `utils/loss_log_csv.py:135-150` 对既有兼容 header 先校验后保留，不再截断；测试通过生产 schema/初始化 helper 保存历史行，再追加第二行。不兼容 83 列旧 header 在初始化及 append 前拒绝，文件字节不变。 |
| F2 地图接纳先验证 | **PASS** | `train_slam.py:1464-1519` 在推进 observation/source/pair/receive reference、rate window、cell/hit 前验证证据。77 项对首条 missing、后续 cross-domain、cross-stream、unmatched future、source/receive 回退、重复 source、缺配对参考逐一比较完整 map/rate/reference 状态；除拒绝诊断计数外无变化。StopGate 拒绝也无 map 写入。 |
| F2 stream、实际配对及时间门 | **PASS** | 实际 bridge 在 `ros_bridge.py:575-681` 用接收 topic 和 callback 入口 monotonic stamp 构造证据；真实最近云 helper `:784-807` 返回同一 evidence，并给出 `pair_source_ts`/实际 `max_dt`。Camera 在 `scene/__init__.py:667-688` 原样绑定，训练路径在 `train_slam.py:4463-4488` 保留到 map；map 的 `expected_stream_id` 来自实际 bridge `cloud_topic`（`:3422-3452, 3683-3685`）。独立默认配置正例实例化真实 `SLAMDataBridge`，确认默认 `/cloud_registered` 可经 callback→matcher→map admission→新鲜非空 gate；三帧 source epoch 为 1,000,000，未因绝对时间值被拒。没有新增跳变阈值；已有 pair-source 关联决定许可。header 整体平移不改变 publish age；旧 Camera/重复 source 不续命；source 停顿及任一不合格 cell 整组 fail-closed。 |
| F3 occurrence 终态幂等 | **PASS（幂等子项）** | `scene/__init__.py:983-989,1155-1247` 在有界缓存中按 occurrence 去重；同对象、同 occurrence 不同包装、future→unknown、shutdown 重入各只发一次终态，future 未提前终结。accepted/default-off 生产路径另见下项阻断。容量为有界队列的 2 倍（生产队列 500，即 1000 项），无界上游时 1024；最旧项逐出后，超出保留窗口的历史重复不再保证去重，这是明确边界而非无界集合。 |
| F3-ACCEPTED-PATH-006 accepted/default-off 生产路径回归（直接回归） | **BLOCK** | `scene/__init__.py:1265-1292` 的 `_process_cloud_unchecked()` 在本 revision1 失去 helper 局部 `from utils.tmr_flow import emit`，却仍在 `:1292` 调 `emit(flow, 'cloud_sampled', ...)`。独立调用真实 `_process_cloud()`，R4 accepted 得到 `NameError: name 'emit' is not defined`，只产生 `dequeued`、聚合为 `in_flight`；flow=None 的 default-off 同样抛错。首版快照 helper 有此 import。77 项 `f3_accepted_path_unchanged` 以 lambda 替换整个 `_process_cloud_unchecked`，因此不能发现该回归。证据：`review_revision1/evidence/f3_accepted_path_regression.txt`。 |
| F3 topic/reason 聚合 | **PASS（聚合规则）** | `utils/tmr_flow.py:407-441` 保留旧 `stages`/`disposition`，并按 occurrence 保留 topic、terminal reason，按 topic 分 `queued`、`unknown_rejected`、`completed`、`other_rejected`，queue-full/invalid 独立。raw rows 中处理异常但无终态保持 `in_flight`，未误计完成；`unknown_provenance` 优先归拒绝、不计 completed。当前 accepted 路径回归会让该 occurrence 留在 `in_flight`，不是虚报成功，但仍是实现阻断。 |

## 完整性与停止机制

- Revision1 manifest **59/59** 文件 SHA256 匹配；冻结 `plan.md` SHA256 为 `e7ca790ff8898bc71ceb6293b82de0a008fe953f4e04038450a3093b2717f891`，与当前文件一致。
- 两种路径均从保存的 dirty baseline 独立重放：`task_increment.patch + fix.patch` 与 `full_merged_from_original_dirty_baseline.patch`，各 **8/8 文件逐字节匹配**。重放基线包含 HEAD、tracked dirty patch 及注明的原 untracked 文件，不是 pristine HEAD。
- Revision1 stop-callsite 测试只补 evidence 导入/fixture 输入；旧 snapshot 与当前文件的 22 个断言名称及 AST 完全相同，没有放宽原 stop/锁序断言。`scripts/test_tm_kf_stop_callsites.py`：**22/22 PASS**。
- 原 attempt 根目录 `hashes.sha256` 仍缺失；`revision1/hashes.sha256` 是有边界的后补清单，不冒充原冻结 manifest。原 review 指出的 untracked `utils/tmr_boundary.py` 当前哈希仍与原 key-source 登记值相同；这不追溯恢复其首版快照。旧 review、旧 reviewer-checks 快照、plan 与原交付均未改写。

## 独立执行与证据

- `conda run -n gs_env python scripts/test_tm_service_fix.py`：**77/77 PASS**。
- `conda run -n gs_env python scripts/test_tm_kf_stop_callsites.py`：**22/22 PASS**。
- 默认 bridge topic 正例、处理异常不计完成、manifest/历史边界、双 patch 重放及 stop 断言对照记录于：`output/s6/tmr_preflight/service_fix/attempt_20261023T035639Z/revision1/review_revision1/evidence/`。

**最终：`implementation_ready=false`。需恢复 `_process_cloud_unchecked()` 的 `emit` import，并以未替换真实 helper 的 accepted/default-off 正例复验；本 review 不代改生产代码或追加泛化测试。**
