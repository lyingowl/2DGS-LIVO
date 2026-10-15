# 审计复现材料归档（plan.md §12.8.21.5 T-OR-4）

来源：2026-10-15「训练失效归因审查」使用的临时材料 `/tmp/run_geom_gate.sh` 与
`/tmp/rostub`。按 review P2 要求归档，**复制而非移动**——`/tmp` 原件保持原样，
`diff -r --exclude=__pycache__` 确认归档副本与原件逐字节一致。

## 环境版本（审计与本次归档时的机器状态）

| 项 | 值 |
|---|---|
| 仓库 git commit | `39deb7164c605d7bd4205b38b7454abcb4ff5b22` |
| conda 环境 | `gs_env`（`/home/zcyf/anaconda3/envs/gs_env`） |
| Python | 3.9.25 |
| PyTorch | 2.7.1+cu118（CUDA 11.8，cuDNN 90100） |
| GPU / 驱动 | NVIDIA GeForce RTX 3060 Laptop GPU / 535.230.02（6144 MiB） |
| OS | Ubuntu 20.04.6 LTS |
| ROS | **本机无 ROS 安装**（见下节） |

归档文件 sha256：

```
9cb810b66b2cefcc457507b3cbb2d1e8ccb2f20db9d13a53d70176a17a40f021  run_geom_gate.sh
e87a125abc20cd6862d905c4fd5caaa45b76c07a5156f8268b3a2a1c35dbc1b4  rostub/rospy.py
e4726d295a581dd459954e61aa69e2a2899d9d59a497f2b7d5713cd784f31a1c  rostub/message_filters/__init__.py
a2772c36d5b9b4420a1311194f3deee1dca295129831796e098033b62b6b912f  rostub/nav_msgs/__init__.py
6aaf0482c4c8cbc9e0a3ea6731c28f341cfcc8180ba1fed6862d7c8ebb41b4e0  rostub/nav_msgs/msg.py
da398caee24d7c34490a98ba0be0a8113e05f810ec0da1f2668e266006234ecc  rostub/sensor_msgs/__init__.py
abed7d8d396474659adba285d466ff33aeb554739a6058c1662f56f38f378b80  rostub/sensor_msgs/msg.py
705fbd0dec06922ba222626753dd2fa8383ee5fd50b133538c21429eeca196ce  rostub/std_msgs/__init__.py
7538ee573b5226b4e53d7bd79204a6105a8a362f16214932fc49704c6cb6d112  rostub/std_msgs/msg.py
```

## 为什么离线 replay 也需要这个桩

`train_slam.py:72` 在模块顶层 `import rospy`，而把日志/生命周期替换成纯 Python 实现的
`_install_offline_rospy_fallbacks()`（`train_slam.py:113`）要到 `training()` 内部
（`:2016` 分支）才被调用。因此即使 `--offline_replay_dir` 全程不碰 ROS，进程在导入阶段
仍必须能解析到 `rospy` / `message_filters` / `sensor_msgs.msg` / `nav_msgs.msg` /
`std_msgs.msg`，否则直接 `ModuleNotFoundError`。

plan.md §12.8.21.10 明确「不改离线 ROS 导入顺序（审计 D4）」，所以这个桩是本阶段
**必需的复现前置条件**，不是可以顺手删掉的临时补丁。任何在此仓库上重跑离线臂的人都需要
先把它挂上 PYTHONPATH。

桩只实现 `train_slam.py` / `ros_bridge.py` / `scene/__init__.py` 实际触碰到的 API：
`loginfo/logwarn/logerr/logdebug` 及其 `_throttle` 变体、`is_shutdown`、`init_node`、
`get_param`、`Time`（`now/from_sec/to_sec/减法/比较`）、`Duration`、`Rate`、`Publisher`、
`Subscriber`、`message_filters.Subscriber`、`message_filters.ApproximateTimeSynchronizer`，
以及 `Image` / `PointCloud2` / `PointField` / `Odometry` / `Header` 的裸字段容器。
它不做真实通信，不要用它来判断 ROS 链路是否正常。

## 运行

```bash
cd /home/zcyf/Project/2d-gaussian-splatting
bash scripts/audit_geom_gate/run_geom_gate.sh
```

归档版与原版的唯一差异：`PYTHONPATH` 指向本目录的 `rostub`（不再依赖 `/tmp`），
输出根目录改为可环境变量覆盖的 `OUT_ROOT`（默认仍是 `output/rev_geom`），
因此重跑不会覆盖当年 `/tmp` 时代留下的产物。

自测（确认归档桩可用）：

```bash
source /home/zcyf/anaconda3/etc/profile.d/conda.sh && conda activate gs_env
PYTHONPATH=$PWD/scripts/audit_geom_gate/rostub python -c "import ros_bridge; print(ros_bridge.POSE_CHAIN_CHOICES)"
PYTHONPATH=$PWD/scripts/audit_geom_gate/rostub python scripts/test_opacity_prune_counts.py
```
