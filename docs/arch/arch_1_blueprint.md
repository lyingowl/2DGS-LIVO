# ARCH-1：按行为收口，保留实验入口

本蓝图是只读 CPU 源码调查后的迁移设计，不授权实施，不改变正在进行的 OFF-Q2。后续功能实验先由 Architect 定义最小正交接口，再申请实现；不再新增按轮次命名的补丁。已批准的纯 cap 调整不受此规则约束。冻结副本与现有运行始终只读。

## 三份源码的实际边界

| 对象 | 根工作树 | TB-N2 冻结副本 | OFF-Q1 冻结副本 |
|---|---:|---:|---:|
| `train_slam.py` | 7257 行 | 8280 行 | 8280 行 |
| `scene/__init__.py` | 2177 行 | 3068 行 | 3068 行 |
| `scene/gaussian_model.py` | 1284 行 | 1457 行 | 1457 行 |

按文件内容递归比较并排除 `__pycache__`/`.pyc`，OFF-Q1 相对 TB-N2 增加七个 `scripts/off_q1_*.py`，其余同路径文件未发现差异；这不代表运行配置或输入相同。根目录仅有 `scene/gs_a5_pipeline.py` 这一组轮次模块，该文件导入根目录不存在的 `scene.gs_a4_pipeline`，且未发现根 `train_slam.py` 或 `scene/__init__.py` 调用它；它是未接入且依赖不完整的候选，不能据名称直接删除。根目录 `scene/__init__.py` 已从 `scene.offline_scene` 重导出 `Scene`，`train.py`、`render.py`、`view.py` 依赖此入口；AGENTS.md 中称根目录缺少该 API 的描述已过时。

以 TB-N2 作为在线已验收行为的迁移参考，OFF-Q1 七脚本作为离线入口的独立增量，根工作树作为现存使用合同；不能直接覆盖根目录或把副本默认值当成根目录默认值。TB-1 是 A6 Q_clean 的实际命令及行为合同，不等于 TB-N2 的所有默认值。每个迁移需先逐项对照对应命令、配置及现有调用者。

A8 特别需要核实：TB-N2 的 `train_slam.py:7016` 调用 `a7_runtime_identity_checked`，但同副本全局源码搜索只发现 `construct_a7_filter`、`attach_a7_snapshot`、`resolve_a7_filter_mode` 的定义，没有其调用；`training` 中 A6 的构造仍在 4275 行附近内联。A8 独立工作副本已验收不意味着这些 helper 均已接入 TB-N2；应对照 `output/stage_sota/gs_a8_cpu/source/repo` 的真实入口与验收报告逐项恢复和测试，保留 identity 统计，不能仅移动 helper 后宣称修复已接入。

## 功能落点与调用状态

以下状态指 TB-N2 源码静态调用，并不证明所有分支在 TB-1 中启用。功能目录为建议名，旧模块/CLI 在迁移后保留兼容转发，必要时保留旧实现以便回退。

| 现有模块 | 功能落点 | 当前关系与保留要求 |
|---|---|---|
| `gs_a2_dynamic_mask`、`gs_a3_dynamic_mask` | `dynamic/masks.py` | A3 复用 A2 的框/膨胀；训练按开关调用，保留 A2/A3 不同掩码及 masked SSIM。 |
| `gs_a2_point_filter`、`gs_a3_source_filter`、`gs_a6_source_filter` | `dynamic/source_filter.py` 和 `observations.py` | A2 上下文、A3 观测队列及过滤、A6 P1/P2 各自有条件接线；TB-1 源滤 off，观测队列仍服务匹配。分离策略与缓存，不合并其语义。 |
| `gs_a2_scale`、`gs_a3_scale` | `initialization/scale.py` | GaussianModel 与训练开关调用；保留出生与 step 双阈值、A3 截断轴动量清零及互斥检查。 |
| `gs_a4_pipeline`、`gs_a5_pipeline` | `pointcloud/queue.py`、`snapshot.py`、`ledger.py` | A4 批处理/入队快照与 A5 Latest 队列/消费时匹配均有调用；A5 依赖 A4 类型。TB-1 要保留 Latest-K4、不等满、superseded 和因果匹配。 |
| `gs_a8_entry` | `runtime/filter_wiring.py`、`runtime/identity.py` | 现有 identity helper 有调用，其他 helper 在此副本未发现调用；按 A8 已审真实入口核对 A7 模式、构造和 attach，而非假定已接好。 |
| `gs_n1_birth_rotation` | `initialization/birth_rotation.py`、`sampling.py` | GaussianModel 和 PointCloudProvider 实际调用；保留模式、法向有效性阈值、无效 identity 回退及采样随机序列。该系列结论封板，不改生产默认。 |
| `gs_n1_snapshot` | `runtime/snapshot.py` | `train_slam.py` 导入触发器和轻量快照；保留触发节点、路径及输出内容。 |
| OFF-Q1 `off_q1_prepare/train/densify/eval` | `offline/data.py`、`training.py`、`densification.py`、`evaluation.py` | 四个脚本是实际离线入口/能力，训练依赖 `GaussianModel` 和 renderer，评测依赖 RGB 指标；保留脚本参数、身份、配置、截断顺序和输出。`cpu_gate/freeze/ros_stub` 随入口保留，不能作为通用离线执行的新前提。 |

A3 源滤、A4 enqueue 批处理、A5/A6 源滤等有条件被调用，属于可用历史路径；实验结论已关闭不等于代码未接入。无明确调用者或已关闭策略只能标为淘汰候选，待盘点脚本、外部入口和历史复现后另行决定，不在本蓝图删除。

## 拆解顺序与验收

每阶段仅一个 Coder 拥有涉及的共享写区；Architect 审接口和原合同，阶段完成后再交接下一 owner。以下 CPU 等价检查使用确定性小型输入、原实现作对照，不执行训练或渲染；涉及 CUDA 真实行为的等价性仍需未来获得相应运行授权后验证。每阶段失败即切回原入口及实现，保留新模块以供修复，不触碰冻结证据。

1. **先抽纯函数与测试夹具**。单一 owner：初始化/尺度模块及其兼容导入；依赖是分别固定根目录和 TB-N2 的调用合同，建立固定点、法向、尺度及随机状态夹具。对照四元数、有效掩码、采样索引/顺序、截断尺度与动量、空/无效输入，要求数值和状态一致；回退旧函数导入。先做这一步，因为边界清楚且不改训练状态机；对根默认与实验模式分别测试。
2. **拆点云接纳与匹配**。单一 owner：队列、观测缓存、快照和 ledger；依赖阶段 1 的兼容层及原 `PointCloudProvider` 接线。CPU 输入固定到达/源/decision 时钟、云与测试身份序列，对照接收、淘汰、批次顺序、匹配、计数及 test/fixed40 排除；保留锁边界与原 provider 方法。回退至原 A4/A5 导入及 provider 调用。
3. **拆动态过滤与入口接线**。单一 owner：mask、源滤、A8 wiring 和 identity；依赖阶段 2 的快照接口，先对照 A8 工作副本查清接线差异。CPU 用 mock renderer/filter 验证各模式构造、attach 次数、OFF 不构造、真实 runner 调用、身份记录和错误字段，并对照掩码/过滤结果；源滤 off 的 TB-1 路径也测。回退旧条件分支与入口；不启用已锁定的前端或历史清理。
4. **拆 `train_slam.py` 编排**。单一 owner：CLI、初始化与生命周期；依赖前述接口稳定。按参数解析及验证 → bridge/provider 构造 → 数据准入和回放 → 训练步/拓扑 → 评测与日志 → 终止/保存拆分；锁、stop gate、事件次序及状态仍由一个编排 owner 管理。以假 bridge、假时钟和 optimizer receipt 对照事件序列、参数默认、失败退出、关闭顺序和输出字段；`train_slam.py` 保留原入口和参数。回退入口直接调用原编排。
5. **收口 OFF-Q1 离线流程**。单一 owner：离线 prepare/train/densify/eval 及旧脚本包装；依赖 GaussianModel 合同及各阶段接口，但不依赖在线入口重构完成。CPU 对照 manifest 身份与相机、固定 epoch 队列、cap 下 clone/split 候选与排序、剪枝原因、逐图指标聚合及输出 schema；真实 GPU 训练/渲染另行授权。回退原七脚本路径与原配置。保留已有 nearest ATS 回退及 screen 剪枝现状，不在重构中改变数据意义。

贯穿各阶段：维持既有入口、参数默认、前置条件、时间与身份含义、点云世界坐标、训练/测试隔离、随机数及 checkpoint/日志 schema；新接口不能给旧用法增加额外前置。涉及在线和离线共用模型时只设一个共享写 owner。原实现与新实现在同样输入下比较，数值容差和允许的非确定性须在实施前按具体函数明确，不能以通过 CPU 检查替代 GPU 等价性。
