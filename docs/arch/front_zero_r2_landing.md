# Architect Landing Note — FRONT-ZERO-R2

- **实验编号**：`FRONT-ZERO-R2`（`G10` 定位精度 + `G15` 零语义路线 Round 3：修复 `FRONT-ZERO-R1` Codex 4 项勘误、室外 `Dynamic03` 轻量化 LIO 长尾/宽松 NCC 消融、精确查询位姿因果 2DGS 先验与 `Oxford` 静态护栏复验）
- **核心 SLAM 代码影响**：**`0` 行改动**（严禁修改 `train_slam.py`、`scene/__init__.py`、`scene/gaussian_model.py`、`ros_bridge.py`、`replay_bridge.py`、`output/stage_sota/gs_a6/source/repo`、`output/graduation/front_zero_r1/` 及 `/home/zcyf/Project/FAST_LIVO2_ws`）。
- **新增仓库落点（全部位于 `scripts/front_zero_r2/` 与文档目录）**：
  - `scripts/front_zero_r2/zero_semantic_r2.patch`：基于 `output/graduation/front_base_r1/ws/src/fast_livo` 隔离生成并应用于 `output/graduation/front_zero_r2/ws/src/fast_livo`，在 R1 零语义补丁基础上修复 `ERRATA-Z1..Z4`：
    - `ERRATA-Z1`（`src/vio.cpp`）：仅在 `!zero_vio_robust` 保留旧 `obs_.size() >= 30` 位置以保 `Z0_parity`；启用 `zero_vio_robust` 时先完成视野边界、2DGS 先验及 `final_mse` 检验，通过后再执行满 30 观测驱逐。
    - `ERRATA-Z2`（`include/voxel_map.h`, `src/voxel_map.cpp`）：`effct_feat_num_ == 0` 提前退出前清零 `zero_lio_eff_weight_sum` 与 `zero_lio_downw_frac`；移除 `zero_lio_map_protect` 对未匹配点成熟根体素的盲删逻辑，改为仅对匹配点按更新后 `state_` 复算残差并仅剔除 `res_final > zero_lio_map_res_m`（及 2DGS 否决点）。
    - `ERRATA-Z3`（`include/LIVMapper.h`, `src/LIVMapper.cpp`, `include/vio.h`, `src/vio.cpp`）：缓存 `zeroQueryPrior()` 时精确位姿 `(zero_gs_Rcw, zero_gs_Pcw)` 与 `zero_gs_epoch_ns`，`resp.valid == 0` 时清空缓存防止旧先验残留；VIO 冲突查询改用 `(zero_gs_Rcw, zero_gs_Pcw)` 投影世界地图点。
    - `ERRATA-Z4`（`src/vio.cpp`, `src/LIVMapper.cpp`）：新增 `/front/zero_gs_max_depth_m`（默认 `25.0 m`）与非有限值拦截，将邻域冲突判定升级为更保守的 `min_depth_3x3 - p_c.z() > zero_gs_depth_gap`，并记录 LIO/VIO 先验漏斗 `ZF` 遥测与 LIO 降权占比 `zero_lio_downw_frac`。
  - 所有 `/front/zero_*` ROS 参数**全部默认关闭**（`false` / `""`），满足 `Z0_parity <= 0.05 cm`。
  - `scripts/front_zero_r2/causal_2dgs_server.py`：复用 R1 锁步因果 2DGS 服务（`320×240` M3DGR / `360×270` Oxford 去畸变针孔，`<= 120,000` surfels，`<= 6,144 MiB`，单函数 `<= 120` 行），额外在 `gs_stats.json` 记录有效查询渲染 `alpha_p50` / `alpha_p90`。
  - `scripts/front_zero_r2/test_zero_r2.py`：C++ 真实谓词逻辑（编译独立测试可执行程序直接验证 `ERRATA-Z1..Z4` 边界与分支）+ Python 数值/去畸变/2DGS 离轴深度/因果 IPC 单元测试（单函数 `<= 120` 行）。
  - `scripts/front_zero_r2/run_zero_r2.sh`：独立隔离 `roscore` 端口 `17355`、`/tmp/fzr2_*.sock`，退出清理确保 `0` 残留进程。
  - `scripts/front_zero_r2/evaluate_zero_r2.py`：统一 10 Hz 共同状态时钟 `ATE`（同时严格分解并校验 `ATE² = XY² + Z²`）、冻结交叉杆臂回归、`1 s` 世界/旋转 `RPE`、LIO/VIO/2DGS 漏斗统计（单函数 `<= 120` 行）。
- **CLI 标志预算**：`0` 个新核心 SLAM CLI 标志（`train_slam.py=7544`、`training()=3059`、`flags=278` 不变）。
- **语义依赖**：**0**（彻底无语义）。
- **Architect 结论**：`approve`。
