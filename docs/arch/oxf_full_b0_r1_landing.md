# OXF-FULL-B0-R1 Architect landing

**入口。** 复用 `output/cross_dataset/oxford_spires/integration/tools/oxford_run_controller.py` → `oxford_bridge_consume.py` → 测量版本 `utils/oxford_replay.py`，新 run 目录；不改核心或冻结源。显式传批准的 `--max-gib 1.8171 --total-cap-gib 16.3 --duration-sec 361 --wall-timeout-sec 600 --reserve-mib 512 --log-reserve-mib 64 --min-free-gib 4` 与完整 `--budget-root .../output/cross_dataset/oxford_spires`。启动前按 recorder 相同 `_tree_bytes` 口径重新实测完整 root、实际 filesystem free 和 cap，确认 16.3 GiB 扣除现有使用与两项预留仍容纳 1.8171 GiB；不以缩小 root 或关闭任何检查换取通过。`max-gib` 是 recorder 上限，raw-size precheck 可在压缩前触发；完整过程必须如实保留 stop/incomplete。旧 replay 不覆盖；控制器拒绝已有 replay 目录。两种 budget、额外 4 GiB 启动最低剩余、两臂与端点/隔离科学门分别保持。

**隔离与计时。** 原控制器选本机空闲端口，设置私有 `ROS_MASTER_URI`、独立 `ROS_HOME` 与 loopback，先 master/frontend/consumer，三路订阅确认后才启动 bag，无 `--clock`，进程独立 session 并按本次进程组关闭。`duration-sec` 按 bridge 首个实际 image source time 起算，非 bag 开头或冻结首 KF 的保证；361 秒不能替代实测首 KF、最后 out 和其后 train 准入的端点门。600 秒是控制器从启动起的墙钟上限；其超时错误字符串仍硬编码 210 秒，判断以传参、时间与真实状态为准，不为改文案编辑冻结脚本。

**环境。** global8 实际 `commands.txt` 顺序为 source `/opt/ros/noetic/setup.bash`、source FAST-LIVO2 `devel/setup.bash`、加载 conda 并 activate `gs_env`，之后用其 `python` 启动控制器。控制器用 `sys.executable` 启 consumer，同时通过 PATH 启 `roscore/roslaunch/rosnode/rostopic/rosbag`。当前可读的 `/opt/ros/noetic/bin` 这五个入口 shebang 均为 `/usr/bin/python3`；不能据此断言 conda 环境无污染：继承的 `PYTHONPATH`、`LD_LIBRARY_PATH` 与 PATH 仍可能改变系统 ROS 依赖，尤其 `rosbag` 原生库。启动前只读核对实际 `command -v`、shebang、`sys.executable`、ROS package 路径与系统 ROS/conda consumer 各自必要 imports、共享库解析；不要运行 ROS 进程作环境探测。优先保留原 global8 已用环境；若检查发现冲突，先确定具体污染并采用仅针对受影响子进程的可复现环境隔离，须经 Architect landing 修订，不能静默换整个执行图或绕过许可。环境不可达/依赖不通即停并记录，不据沙箱不可见推断宿主缺失。

此 landing 不授权额外试跑或第二次派生；实际资源、授权执行环境、独立审查与 B1 门按 Planner 已批卡执行。
