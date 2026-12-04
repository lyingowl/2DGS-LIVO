# `FRONT-ZERO-R2` 脚本说明

本目录承载 `FRONT-ZERO-R2`（`0` 核心 SLAM 编辑、彻底零语义）的独立隔离前端补丁、C++/Python 单元测试与 13 臂回放评测脚本：

- `zero_semantic_r2.patch`：相对 `output/graduation/front_base_r1/ws/src/fast_livo` 的 6 文件隔离补丁，在 R1 基础上修复 `ERRATA-Z1..Z4` 并新增 `zero_gs_max_depth_m`、精确查询位姿绑定、`zero_lio_downw_frac` 与 `ZF` 先验漏斗遥测。
- `causal_2dgs_server.py`：严格因果锁步 2DGS 深度/不透明度服务，增加 `alpha_p50/alpha_p90` 统计（单函数 `<= 120` 行）。
- `test_cpp_predicates.cpp` & `test_zero_r2.py`：直接链接 `libvio.so`/`liblio.so` 验证 `ERRATA-Z1..Z4` C++ 真实逻辑，并验证 Cauchy/veto、Oxford 去畸变、2DGS 离轴投影深度与因果 IPC。
- `run_zero_r2.sh`：独立 `roscore` 端口 `17355` 隔离回放脚本（`/tmp/fzr2_*.sock`，退出清理确保 `0` 残留进程）。
- `evaluate_zero_r2.py`：统一 10 Hz 时钟 `ATE`（校验 `ATE² = XY² + Z²`）、冻结交叉杆臂回归、`1 s` `RPE` 与漏斗统计。

## 常用校验命令

```bash
# 1. C++ + Python/CUDA 单元测试
bash -c 'source /opt/ros/noetic/setup.bash && /home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/front_zero_r2/test_zero_r2.py'

# 2. 全量 10 Hz 评估
/home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/front_zero_r2/evaluate_zero_r2.py --stage all --out research/experiments/closed/FRONT-ZERO-R2
```
