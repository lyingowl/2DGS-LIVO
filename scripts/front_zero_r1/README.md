# FRONT-ZERO-R1 复现说明

- **目标**：`G10`（定位精度）+ `G15`（零语义闭环），`0` 核心 SLAM 修改，全部分离改动位于 `scripts/front_zero_r1/` 与隔离编译区 `output/graduation/front_zero_r1/ws`。
- **关键文件**：
  - `scripts/front_zero_r1/zero_semantic.patch`：施加于 `FRONT-BASE-R1` 工作副本之上的 `Z1/Z2/Z3` C++ 补丁（默认参数全关）。
  - `scripts/front_zero_r1/causal_2dgs_server.py`：严格因果锁步 2DGS 服务（`QUERY(t)` 先于 `UPDATE(t)`，`R = Rcw.T`，Oxford 鱼眼针孔重映射，Zero-semantic `utils/cred_dynamic.py` 动态屏蔽，峰显存 `<= 138 MiB`）。
  - `scripts/front_zero_r1/run_zero.sh`：独立环回 `roscore`（端口 `17354`）执行 `parity | cpu | gpu | all`。
  - `scripts/front_zero_r1/evaluate_zero.py`：10 Hz 共同状态时钟 `ATE` / 冻结交叉杆臂 `ATE` / `1 s RPE` / 零语义权重与 2DGS 显存/因果统计。
  - `scripts/front_zero_r1/test_zero.py`：2DGS 离轴投影深度、Oxford 鱼眼针孔重映射、因果 IPC 与 Cauchy/veto 数值单元测试。

## 隔离构建与验证命令
```bash
# 1. 隔离编译（位于 output/graduation/front_zero_r1/ws）
ln -sf /opt/ros/noetic/share/catkin/cmake/toplevel.cmake output/graduation/front_zero_r1/ws/src/CMakeLists.txt
source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
catkin_make -C output/graduation/front_zero_r1/ws -j4 -DSophus_DIR=/home/zcyf/Project/thirdparty/Sophus/build -DPYTHON_EXECUTABLE=/usr/bin/python3 --make-args front_replay

# 2. 单元测试
source /opt/ros/noetic/setup.bash
/home/zcyf/anaconda3/envs/surfel_splatting/bin/python scripts/front_zero_r1/test_zero.py

# 3. 隔离运行与评估
./scripts/front_zero_r1/run_zero.sh all
python3 scripts/front_zero_r1/evaluate_zero.py --stage all --out research/experiments/closed/FRONT-ZERO-R1
```
