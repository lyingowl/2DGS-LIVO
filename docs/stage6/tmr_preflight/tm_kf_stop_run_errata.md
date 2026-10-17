# KF-STOP-3 实跑报告勘误

日期：2026-10-22。**本勘误须与原报告 `tm_kf_stop_run_report.md` 合并阅读。**原报告保留不改；本文件仅按独立Reviewer指出的口径作两项限定补充，不重写原始 attempt、账本或既有hash历史。本轮仅作文档勘误，未运行实验、ROS/GPU或CPU测试，未改源码、plan、review、原报告、原attempt、冻结包或原delivery。

## 1. Handshake 计数勘误

原报告 §1 的“released/published均为11,718/11,718”混合了 prefix 与 prefix 后 release 两种计数。正确口径为：

- prefix：**8**条；
- prefix 后 publisher release：**11,710/11,710**；
- published indices：0–11,717，共 **11,718** 条（含 prefix）；
- handshake：`phase=complete`、`released=true`、`failure=null`；train/publisher退出码均为0。

因此“11,710/11,710”只描述 prefix 后 release，“11,718”是包含prefix的published total；不得写作两者相同。正常publisher完成结论不变。

## 2. Optimizer完成计数对账状态

三个计数属于不同事件/分母，必须分别保留：

| 来源 | 数量 | 含义 |
|---|---:|---|
| StopGate与真实CUDA sync completion | **438** | 438个optimizer操作有同步完成证据；用于本次gate/terminal完成判定 |
| R4 `optimizer_completed` stage | **434** | R4该stage事件数 |
| integrity service window `completed_steps` | **419** | 434减去service window开始前warm-up的15个：`419 = 434 - 15` |

计数关系为 **419 = 434 − 15**：这15个`optimizer_completed`发生在ready后的5秒warm-up，即`[ready, ready+5s)`，不计入service window。

另外，**4个**发生在service window内的`optimizer_sync_completed`没有对应R4 `optimizer_completed` stage，分别对应iterations **1000、1100、1300、1400**。原始证据没有说明缺stage原因；标记为 **`unresolved receipt reconciliation`**，不得猜测原因、声称已闭合，也不得将三种计数合并。

此未闭合项不改变438个真实sync completion、StopGate的active/failed/late检查、合法terminal或fixed40协议合法性裁定；也不升级R4服务结论。

## 3. 其他口径与结论边界

- **1,801**是桥接层`drop_full`计数；**953/2,656**是R4 transport-drop cohort。来源与分母不同，不能合并、互相替代或通过相减对账。
- 观察到**113条**dynamic-voxel latency警告，量级约**60,242,617–60,242,629 s**，并发送empty clear cloud。根因未诊断；没有正向动态体素发布证据，不扩展为源码诊断。
- 结论保持：停止接纳/排空机制仅在本次受限`ctl_s0`上通过；fixed40协议端点合法；R4实时/服务失败或证据不足；单臂无质量对照，**AUX无收益结论**。g=0.5s不作为吞吐收益，旧KF-OBS仅描述性参照，不作因果比较。

## 4. 原始文档绑定

原报告SHA256：`e113d9afb6c5ad07f0348bad2f7c1dd0089a9128eb83c3a042ef274ceeb981dd`。独立review Markdown SHA256：`a3958816ceeac351e66a4053a90aab5d56bc7cbaab8ca56221a1c00da635868b`；review JSON SHA256：`c53de39144cb6b40a1bbdd96eb601deefa5235495c9a06873bfa95755a73703c`。本勘误不更改这三份既有文件。
