# OXF-FULL-B1-R4 Architect landing — 2026-11-22

**目标与范围。** 已批准 R4 为约 20 min CPU 接线验收，复用 R3 已审身份接口和原 B1 训练/评测主链；不启动 GPU、ROS、回放或训练。建议新鲜 run ID `20261122T_oxf_full_b1_r4`，实际使用须固定在配置、目录和证据中；失败 R1、FIX replay、原 A6、integration 测量源、CPU-FIX/R3 参考均只读。root 基线 `train_slam.py` 7339 / training 3109 / 241 flags、scene 2201 / 404、scripts 379 / utils 40，轮末复测。禁止改核心或新 CLI；如必要先另请 landing。

**最小入口。** 优先沿用 `cross_dataset/oxford_spires/oxf_full_b1/` 的 prepare、train、eval 现有入口，在明确 opt-in R4 的局部配置/薄适配中传入新 run 路径，避免复制训练命令或再造 guard；旧调用、固定 R1 默认、数据含义和原有检查条件必须不变。R4 prepare 必须调用 `oxf_full_b1_r3/build_b1_r3_workcopy.py` 组装独立完整副本，生成由 `config_and_gate_r3.py::build_b1_r3_configs` 构造的独立 run 配置，并调用 `validate_b1_r3_configs` 校验真实 FIX replay、训练 run ID 与 `source_bag_run_id=20261119T_oxf_ram_fix` / R3 mapping 一致；实际训练的 `train_slam.py`、scene、causal/R3 modules 全从该副本加载。错 replay、错源身份、缺字段、旧 run 输出与目录已存在均拒绝，不能用空 mapping 绕过。准备可记录但不伪造运行期 READY。

**真实调用及评测门。** 接入现有训练 480 s launch guard → watchdog → 训练与独立评测 180 s guard，不拆额外 CUDA 阶段；R3/R4 deadline READY+419、stop margin .5、目标 360 与 speed1 不变。真实训练退出后，评测入口在启动评测 guard **之前**调用 `config_and_gate_r3.py::check_train_run_ready_for_eval` 或已证等价接口，以本次 run 的真实 guard、READY、R3 measurement 状态、可恢复 checkpoint 和闭合 R4 记录判定；exit0/clean watchdog 单独不足，拒绝时不创建评测 CUDA 进程。真实 optimizer participant roster、train-only 配准、128 官方图与完整 >128 深度分母及两种 ROI 仍按既审 R2 合同；缺证相应 not_measured。每次启动、失败与收尾纳入唯一 480+180 / ≤2 CUDA 阶段预算，R4 CPU 接线本身不授权 GPU 重跑。

**宿主边界。** 真正启动另经 Planner/用户授权及 Architect launch-ready 签收：私人 loopback ROS master 同 URI、独立进程组、仅清理自己，绝不停止用户服务或启动 rosbag；记录环境、实际完整 argv、输入/新鲜输出、运行时间和 guard 归属。R1 固定 ID 不得用于 R4；不能删除历史产物绕过新鲜目录检查。真实末梯度、CUDA、性能和 180 s 是否达成只在运行中判定，不能由 CPU fixture 预称通过。

**CPU 验收。** 从实际 R4 prepare→train 命令构造→eval 前门做可复现隔离临时目录 dry-run，用进程/ROS/CUDA 替身且标注边界；验证配置传到真实 R3 构造路径与实际 imports，FIX 正例、错源/错 replay、test/unknown、旧 R1 默认等价；以真实失败 R1 账本验证 exit0 + 无 READY/measurement_stopped/无 checkpoint 被评测入口拦截，并核完整合成正例、guard/watchdog 后代退出/硬停与预算字段。不要将无训练时的正例称真实训练。若 20 min 内未闭合，交部分与明确缺口；交独立 Reviewer 与 Architect 检查实际候选后再谈后续运行。
