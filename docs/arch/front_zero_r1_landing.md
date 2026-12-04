# Architect Landing Note — FRONT-ZERO-R1

- **实验编号**：`FRONT-ZERO-R1`（`G10` 定位精度 + `G15` 零语义路线 Round 2：零语义 LIO/VIO 鲁棒核 ESIKF + 因果静态 2DGS 渲染先验双向闭环）
- **核心 SLAM 代码影响**：**`0` 行改动**（严禁修改 `train_slam.py`、`scene/__init__.py`、`scene/gaussian_model.py`、`ros_bridge.py`、`replay_bridge.py`、`output/stage_sota/gs_a6/source/repo` 及 `/home/zcyf/Project/FAST_LIVO2_ws`）。
- **新增仓库落点（全部在 `scripts/front_zero_r1/` 与文档目录）**：
  - `scripts/front_zero_r1/zero_semantic.patch`：施加于隔离工作副本 `output/graduation/front_zero_r1/ws/src/fast_livo`（在 `frontend.patch` + `publication.patch` + `diag.patch` 之上）的零语义紧耦合与因果 2DGS 先验查询客户端补丁。
  - 所有新增前端 ROS 参数统一位于 `/front/zero_*`（`zero_vio_robust`、`zero_vio_delta`、`zero_vio_ncc_thre`、`zero_lio_robust`、`zero_lio_cauchy_c`、`zero_lio_map_protect`、`zero_lio_map_res_m`、`zero_2dgs_socket`、`zero_gs_alpha_thr`、`zero_gs_depth_gap`、`zero_gs_edge_thr`），**全部默认关闭（`false` / `""`）**，开启前不改变 `FRONT-BASE-R1` 任何数值路径。
  - `scripts/front_zero_r1/causal_2dgs_server.py`：本地 Unix domain socket 因果 2DGS 先验服务（只读复用 `scene/gaussian_model.py`、`scene/cameras.py`、`gaussian_renderer/__init__.py`、`utils/loss_utils.py` 与 `utils/cred_dynamic.py`；渲染分辨率 `320×240` M3DGR / `360×270` Oxford 去畸变针孔，峰值高斯数 `<= 120,000`，显存上限 `<= 6,144 MiB`，单函数 `<= 120` 行）。
  - `scripts/front_zero_r1/run_zero.sh`：使用独立隔离环回 `roscore` 端口 `17354` 执行 CPU/GPU 隔离回放，退出触发进程清理。
  - `scripts/front_zero_r1/evaluate_zero.py`：统一 10 Hz 共同状态时钟 `ATE`（含 `FRONT-BASE-R1` 冻结交叉杆臂回归口径）、`1 s` 世界/旋转 `RPE`、LIO/VIO 门控权重与残差、2DGS 因果/显存/时延统计（单函数 `<= 120` 行）。
  - `scripts/front_zero_r1/test_zero.py`：零语义 Cauchy/veto 数值、2DGS `R=Rcw.T` 离轴投影深度、Oxford 鱼眼针孔重映射、因果断定与 IPC 协议单元测试（单函数 `<= 120` 行）。
- **CLI 标志预算**：`0` 个新核心 SLAM CLI 标志（`train_slam.py=7544`、`training()=3059`、`flags=278` 不变）。
- **语义依赖**：**0**（不使用 HOG、LR-ASPP、YOLO 或任何人体/类别语义分割）。
- **Architect 结论**：`approve`（无核心路径改动，因果与显存硬边界可由单元测试和运行时断言强制验证）。
