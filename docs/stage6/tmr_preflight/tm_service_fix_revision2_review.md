# SVC-F revision2 独立复核

日期：2026-10-23  
裁定：**PASS — `blocker_closed=true`, `implementation_ready=true`**

## 范围与结论

仅审查 revision1 唯一阻断 **F3-ACCEPTED-PATH-006**：

1. `scene/__init__.py` 中 `_process_cloud_unchecked()` 的一行 `emit` 导入；
2. `scripts/test_tm_service_fix.py` 新增的四个真实 helper 断言；
3. 按要求独立运行 81 项检查，并核对 revision2 manifest、相对冻结 revision1 的差异和已保存的 8/8 replay 证据。

独立复核确认 `scene/__init__.py:1267` 在 `_process_cloud_unchecked()` 内恢复了 `from utils.tmr_flow import emit`，其后 `:1293` 的 `cloud_sampled` 调用因此有有效绑定。

四个新增断言均通过。R4 accepted 与 default-off fixture 调用真实 `_process_cloud()` 路径，并到达未替换的 `_process_cloud_unchecked()` 与 `_bootstrap()`；没有用 stub 替换这两个生产 helper。CPU fake 仅用于 flow/probe/Gaussian/map-write 边界。R4 路径实际记录 `dequeued → cloud_sampled → cloud_outcome`，bootstrap/processed 各一次且只产生一个 `bootstrap` 终态；default-off 也完成 bootstrap/processed，且未伪造 R4 终态。旧 77 项中的 stubbed accepted/default-off 断言保留，但不作为本结论的真实路径证据。

独立执行：`conda run -n gs_env python scripts/test_tm_service_fix.py`，**81/81 PASS**。没有发现新的直接回归，故 revision1 的唯一 blocker 关闭。

## 有限差异与证据完整性

- revision2 manifest：**14/14 匹配**，没有未列出的交付文件。
- revision2 相对冻结 revision1 的 source snapshot：差异恰为 `scene/__init__.py` 与 `scripts/test_tm_service_fix.py` 两个文件；`minimal_fix.patch` 也仅含这两个路径。
- revision1 冻结 full-merge/fix patch、hash 清单及 revision1 review MD/JSON 的核对哈希均匹配。revision1 其它 live key source 与 plan 哈希保持匹配。
- 仅核对 revision2 已有 replay 记录（未重放）：full-merge 与 sequential replay 均记载 **8/8 byte-identical**、无 mismatch；该记录在已验证 manifest 内。
- revision1 首轮独立审查所列其余五项 PASS **只引用原裁定，不在本轮重开**：F1 recovery、F2 map admission、F2 stream/pair/freshness gate、F3 terminal idempotency、F3 aggregation。引用范围限于 `tm_service_fix_revision1_review.md/json` 的对应条目。

## Readiness 边界

`implementation_ready=true` 仅表示本轮 CPU 可验证的实现合同与生产 helper wiring 已闭合；不代表已验证真实 ROS 时序、动态检测质量或运行收益。未运行 ROS、GPU、bag、训练或广泛测试，未 commit；未修改源码、plan、revision1 交付或旧证据。Coder 自述不作为证据。

独立执行证据（位于 revision2 冻结目录之外）：
`output/s6/tmr_preflight/service_fix/attempt_20261023T035639Z/revision2_review/`。
