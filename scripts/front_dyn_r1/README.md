# FRONT-DYN-R1 复算

本轮使用外部 FAST-LIVO2 已修改的 M3DGR 基线。源码 HEAD 为 `b145cbdd5816176f2962036ce081d6c6cf2fcf9a`，其已有 tracked diff 的 SHA256 为 `700478f4bec0dbab5062864b0a8ad3851360dae0e359faf5558e5886254bdc6f`。未跟踪的配置及清理模块也参与构建。原始快照、diff、状态清单位于本地 `output/graduation/front_dyn_r1/{baseline,baseline.diff,baseline.status}`。以下命令在研究库根目录运行，使用新的输出目录。

```bash
repo=$PWD
root=$(mktemp -d "$repo/output/front_dyn_repro.XXXXXX")
data=/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets
mkdir -p "$root/ws/src/fast_livo"
cp -a "$repo/output/graduation/front_dyn_r1/baseline/." "$root/ws/src/fast_livo/"
(cd "$root/ws/src/fast_livo" && patch --fuzz=0 -p1 < "$repo/scripts/front_dyn_r1/frontend.patch")
mkdir -p "$root/ws/src/fast_livo/Log/result"
source /home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash
export PATH=/usr/bin:/opt/ros/noetic/bin:$PATH
(cd "$root/ws" && catkin_make -j3 -DSophus_DIR=/home/zcyf/Project/thirdparty/Sophus/build -DPYTHON_EXECUTABLE=/usr/bin/python3 --make-args front_replay)
python3 scripts/front_dyn_r1/regions.py "$data/Dynamic02.bag" "$root/regions.txt"
bash scripts/front_dyn_r1/run.sh "$root" Dynamic02 "$data"
python3 scripts/front_dyn_r1/evaluate.py "$data/Dynamic02.txt" "$root"/Dynamic02.*
```

每次回放按 bag 记录顺序调用原始输入回调、同步、IMU 传播和滤波，只读取 RGB、MID360 激光和 IMU。行人检测与深度预先按记录顺序计算，滤波时按 RGB 原始纳秒精确取该帧；检测器用时单列。位置真值只交给评测。逐帧 `state.txt` 各列依次为状态时刻、xyz、四元数 xyzw、L/V、准入数、门控剔除数、滤波毫秒、估计逆曝光、原始 RGB 纳秒（A/B 不启用原始图像头导出时为 0）。配置中的 0.1 秒相机偏移进入滤波状态时钟；两种时间保留以便核对。B 的状态时刻为激光扫描末端。切换数据时，在独立根目录重新生成该序列的 regions.txt。

八组测量使用 frontend.patch。回放后修正了发布顺序，保留 as-run 补丁以便复算。要验证最终发布行为，在已打过第一份补丁的副本上执行下列命令。

```bash
(cd "$root/ws/src/fast_livo" && patch --fuzz=0 -p1 < "$repo/scripts/front_dyn_r1/publication.patch")
(cd "$root/ws" && catkin_make -j2 --make-args fastlivo_mapping)
bash scripts/front_dyn_r1/check_publication.sh "$root" "$data/Dynamic02.bag"
```
