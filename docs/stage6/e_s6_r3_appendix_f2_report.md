# E-S6-R3 附录 F2 报告：M-detector replay 入口（runner 透传 / 前置检查 / 端到端）

日期：2026-10-09。范围：任务单 `docs/stage6/e_s6_r3_appendix_fix_tasklist.md` §3（F2）。
性质：附录，不改训练路径，不 commit，未跑任何训练。启动的进程仅 roscore / M-detector / relay / rosbag（CPU）。

改动文件：`scripts/s6_run_mdetector_replay.py`（修改，324 行）、`scripts/test_mdetector_replay_precheck.py`（新增）、本报告（新增）。
新输出目录（旧目录未动）：`output/s6/r3q1f2_mdetector_regen/`。

---

## 结论 0：偏离任务单的两处（先交代）

**事实**
1. 任务单第 3 点要求「找不到 launch 来源就停止端到端演示」。`/tmp/opencode/mdet_dense_mapping.launch` 不存在且找不到来源，所以 **`--live` 路径阻塞、未跑**。我仍然跑了默认的**非 live 路径**（回放 `output/s6_iso/derived_w1.bag`，该路径不读 launch），原因是它不依赖 launch，且是 runner 的默认入口。这是对「停止端到端演示」的偏离，请 Planner 裁定该演示是否算数。
2. 前置检查里 launch 缺失**只在 `--live` 时报错**；非 live 路径不读 launch，因此不要求它存在。任务单写的是「config、launch、bag 缺失时立刻报错」，我把 launch 收窄为「用到才要求」。

**证据**：`scripts/s6_run_mdetector_replay.py:41-57`（`precheck_inputs`）；`runner` 非 live 分支不引用 `args.livo_launch`。

**未验证项**：没有验证 `--live` 路径在任何 launch 下能跑通。

---

## 结论 1：relay 的 `--fast-livo2-config` 已是可选，runner 已透传

**事实**
- relay 的 argparse 中 `--fast-livo2-config` 为 `default=None`（`scripts/mdetector_body_relay.py:275`），只有 `--out-clouds` 必填。
- runner 新增 `--fast-livo2-config`，默认 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml`（该文件存在，`ls` 已确认），经 `shlex.quote` 透传给 relay。
- relay 日志中的外参来源路径等于传入路径（验收 b）。

**证据**
- 核实 relay：source ROS 后执行 `python scripts/mdetector_body_relay.py --help`，退出 0，usage 中 `--out-clouds` 必填、`--fast-livo2-config` 在方括号内。
- 注意：不 source ROS 时 `--help` 也会崩（`rospy` 为 None，`rospy.myargv` 报 AttributeError，退出 1）。这是 F1 把 ROS 导入改可选的副作用，只影响脱离 ROS 调用 relay 的 `--help`，不影响 runner。我没有改 relay。
- `output/s6/r3q1f2_mdetector_regen/logs/relay.log` 第 1 行：`extrinsic recorded (provenance only, not applied) from /home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/config/m3dgr_mid360.yaml`。
- `output/s6/r3q1f2_mdetector_regen/body_clouds/extrinsic_provenance.json`：`fast_livo2_config` 同上，sha256 `85c8dde1…`，`extrinsic_applied: false`，`t_imu_lidar = [-0.011, -0.02329, 0.04412]`。

**未验证项**
- 我没有跑「旧 runner + HEAD 版 relay」去复现 exit=2，只靠读代码判断它会因缺必填参数失败（HEAD 版 relay 在 `7b5e6d3` 里有 `required=True`）。
- 没有验证 `--fast-livo2-config` 传入一个格式错误的 yaml 时 relay 的行为。

---

## 结论 2：前置检查与单元测试

**事实**：缺 bag、缺 config、缺 launch（`--live`）各一例，CLI 均以退出码 2 退出，信息写明缺哪一项；失败时不创建输出目录；不启动 ROS。

**证据**：`/home/zcyf/anaconda3/envs/gs_env/bin/python -I scripts/test_mdetector_replay_precheck.py` 的实际输出（EXIT=0）：

```
[PASS] all present -> no errors 
[PASS] missing config reported ['fast-livo2 config not found: /tmp/tmpqlo061mz/does_not_exist']
[PASS] missing launch reported (live) ['livo launch not found: /tmp/tmpqlo061mz/does_not_exist (default lives under /tmp and is lost on reboot; pass --livo-launch <existing dense-mapping launch>. No launch is generated automatically.)']
[PASS] missing launch NOT an error without --live []
[PASS] missing bag reported ['bag not found: /tmp/tmpqlo061mz/does_not_exist']
[PASS] CLI missing bag: rc!=0 + message rc=2
[PASS] CLI missing config: rc!=0 + message rc=2
[PASS] CLI missing launch (--live): rc!=0 + message rc=2
[PASS] precheck failure created no out dir 
--- sample CLI output (missing launch):
[mdet-run] PRECHECK FAILED: livo launch not found: /tmp/tmpqlo061mz/does_not_exist (default lives under /tmp and is lost on reboot; pass --livo-launch <existing dense-mapping launch>. No launch is generated automatically.)
[PASS] consistency: same (commented-out rosparam ignored) {...}
[PASS] consistency: different different
[PASS] consistency: unresolved unresolved
ALL PASSED
```

**未验证项**：launch/config 一致性解析只用「伪造的 `$(find)` 解析器 + 临时文件」测过，**没有对任何真实 launch 文件跑过**（`rospack find` 路径未被执行）。

---

## 结论 3：launch 文件不存在，来源找不到，launch 与 relay 的 config 是否一致无法确认

**事实**
- `/tmp/opencode/` 不存在；全盘 `find / -name "mdet_dense*"` 无结果。仓库内只有任务单和 runner 默认值提到该文件名，没有内容。没有凭空编写 launch。
- 所以「relay 使用的 config 与 `--live` launch 实际加载的是否同一份」**无法对原 launch 做核对**。

**证据（只能间接，不构成一致性证明）**
- `output/s6/r3q1_mdetector_dense/logs/fastlivo.log` 记录了旧 live 运行加载 `/tmp/opencode/mdet_dense_mapping.launch` 后的参数汇总：`extrinsic_T: [-0.011, -0.02329…]`、`extrinsic_R: [1, 0, 0, 0, 1, 0…]`、`publish/dense_map_en: True`。外参数值与 `m3dgr_mid360.yaml` 一致（该 yaml 内 `dense_map_en: false`，所以 launch 有额外覆盖）。
- 仓库自带的 `/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/launch/mapping_m3dgr_mid360.launch` 加载 `$(find fast_livo)/config/m3dgr_mid360.yaml`，但它不是 dense 版。

**未验证项**
- 旧 launch 加载的是哪一个 yaml 文件（路径）：未知；只知道外参数值相同。
- 外参数值相同不等于同一份文件；其他参数（如 dense_map_en）确实不同。
- 如何得到可用的 dense launch：需要 Planner 提供来源或批准重建；我没有重建。

---

## 结论 4：端到端（非 live 路径，40 s 窗口）退出码 0

**事实**
- 命令：`python scripts/s6_run_mdetector_replay.py --out-dir output/s6/r3q1f2_mdetector_regen --bag-start 0 --bag-duration 40`（bag 默认 `output/s6_iso/derived_w1.bag`）。
- runner **退出码 0**（`/tmp/f2_work/runner_stdout.log` 末行 `RUNNER_EXIT=0`；该日志在 /tmp，不入仓库，关键内容已落在 `output/s6/r3q1f2_mdetector_regen/run_summary.json`）。
- 窗口：bag 时间 1732437229.74 起 40 s（实际播放 44.2 s 墙钟，从 19:45:16 到 19:46:19 共约 63 s）。
- 产出：`body_clouds` 1108 帧、`labels_origin` 1107、`labels_frame` 1107。**`pairing_ok` 为 false**：最后一帧云没有对应标签（旧产物同样差 1 帧：5078 vs 5077）。runner 不把它当失败，退出码仍为 0。
- 随后手动跑 `s6_mdetector_convert_labels.py`（默认严格模式，未加 `--allow-illegal-as-unknown`）：**退出 0**，`illegal_label_counts: {}`，`n_pairs_written: 1078`，`n_trailing_empty_labels: 29`，`identity_clean: false`（cloud-only 索引 [1107]）。日志 `output/s6/r3q1f2_mdetector_regen/logs/convert_labels.log`。
- 结束后 `pgrep -a "roscore|rosmaster|fastlivo|m_detector|dynfilter|rosbag|mdetector_body_relay"` 无输出（开跑前同样无残留）。

**证据**：`output/s6/r3q1f2_mdetector_regen/run_summary.json` 中 `bag_rc: 0`、`child_rc_before_teardown: {bag: 0, mdet: None, relay: None, roscore: None, rosparam: 0}`、`failures: []`、`ok: true`；`logs/relay.log`：`published=1108 skipped_no_odom=8 skipped_duplicate=481`。

**关于 convert_labels 退出码**：runner **没有调用** convert_labels，也没有调用 uid verifier，因此「非零退出码传递到 runner」无可传递的位置；上面的 convert 是我手动单独运行的。runner 的退出码现在由自身检查决定（见结论 5）。

**未验证项**
- 只跑了 40 s 窗口，未跑全 146 s；mask 包（`s6_mdetector_mask_pack.py`）未生成，所谓「产出 mask 包」这一步没有做。任务单写「跑到产出 mask 包」，我只到 convert_labels 的 frames 为止。
- relay 停止时 `relay.log` 末尾出现 `CondaError: KeyboardInterrupt`，`stopped relay rc=1`：这是 runner 对 `conda run` 发 SIGINT 的收尾现象，relay 在此之前已写出 `published=…`；没有深入核实。
- 未验证 `--live` 路径。
- M-detector 标签本身的质量未评估。

---

## 结论 5：runner 的退出码语义改了

**事实**：旧 runner 无论子进程是否崩溃都 `return 0`。现在：前置检查失败返回 2；relay/mdet/livo/roscore 在 runner 主动停止它们之前就自行退出、bag 播放非 0、无 body 云、无标签、`extrinsic_provenance.json` 缺失，任一发生返回 1，并写入 `run_summary.json` 的 `failures`。

**证据**：`scripts/s6_run_mdetector_replay.py` 的 `finally` 块及末尾 `if failures: return 1`。本次正常运行 `failures: []`。

**未验证项**：失败分支（子进程崩溃、bag 非 0）**没有被实际触发过**，只有读代码和 `py_compile`；前置检查失败分支（返回 2）已由单元测试覆盖。

---

## 结论 6：新旧 body 云差异

**事实**：比较对象为新产物 `output/s6/r3q1f2_mdetector_regen/body_clouds/clouds/` 与旧产物 `output/s6/r3q1_mdetector/body_clouds/clouds/`（`r3q1_mdetector_dense` 未比）。两边 idx 在第 407 帧起错位，所以不按 idx 而按「stamp（6 位小数）+ 点数」配对。新产物 1108 帧中 1101 帧能配对，其中非空 1072 帧（3,924,618 点）；配对帧覆盖前段（idx<369）、中段、后段各约 1/3。

| 子集 | 帧数 | 点数 | 逐点差中位 | p99 | 最大 |
| --- | --- | --- | --- | --- | --- |
| 全部配对帧 | 1072 | 3,924,618 | 0 | 5.34e-2 m | 0.3936 m |
| 两边 `odom_dt` 相同 | 1034 | 3,616,491 | 0 | 0 | **0（逐点完全相同）** |
| 两边 `odom_dt` 不同 | 38 | 308,127 | 1.996e-2 m | 0.2386 m | 0.3936 m |

- 「中位 0」的含义：新旧云在 `odom_dt` 相同的 1034 帧里**逐点相等**，没有 0.0441 m（外参 z 分量）或 0.051088 m（外参模长）的固定偏移。
- 差异只出现在 38 帧，这 38 帧里新旧所选的里程计帧不同（`odom_dt` 一边为 0，另一边为 0.07–0.09 s），差异大小与 `odom_dt` 量级（几厘米到几十厘米）相符。
- 全部点中 `|diff|` 落在 0.051088±1e-3 的有 2627 个（占 0.07%），分布散，不构成固定偏移的证据。

**旧 relay 版本（git 数据，不下结论）**
- `021f06a`（2026-10-08 15:46）版 relay：`xyz_body = ((xyz - t) @ R)`，无外参，不写 `odom_stamp`（对 `odom_stamp|R_imu_lidar @|xyz_lidar` grep 无命中），argparse 里只有 `--out-clouds` 是 `required=True`（我没有单独 grep `--fast-livo2-config` 是否以非必填形式存在）。
- `7b5e6d3`（2026-10-08 22:46，最近一次触及该文件的提交，即 `git show HEAD:` 的版本；工作区另有 F1 的未提交修改，`--fast-livo2-config` 已改为 `default=None`，`mdetector_body_relay.py:275`）版 relay：`xyz_lidar` 再乘 `R_imu_lidar` 加 `t_imu_lidar`（外参重复施加），写 `odom_stamp`，`--fast-livo2-config` 为 `required=True`。
- 旧产物 `manifest.jsonl` 修改时间 15:07 / 15:19，旧 `npz` 无 `odom_stamp` 键。
- 以上三点合起来，旧产物的数据形态与 `021f06a` 版（无外参）一致、与 HEAD 版（重复外参）不一致。但 `021f06a` 的提交时间（15:46）晚于旧产物时间（15:07/15:19），所以**当时磁盘上跑的脚本是否就是 `021f06a` 内容无法确认**。这解释了 F1 结论 3 的矛盾的一种可能，但不是证明。

**证据**：`output/s6/r3q1f2_mdetector_regen/analysis/compare_body_clouds.py`（脚本）与 `compare_body_clouds.out`（输出）；`git show 021f06a:scripts/mdetector_body_relay.py`、`git show 7b5e6d3:…`。

**未验证项**
- `r3q1_mdetector_dense` 未比较。
- 新旧窗口不同（新 40 s、旧全长），只比了能配对的帧；7 帧新帧（idx 407、465、521、614、724、969、1089）在旧产物里找不到同戳同点数的帧，原因未查。
- 38 帧里程计配对不同的原因（两次运行的 odom 到达时序）未验证。
- 这个比较**不能**说明旧产物是否「真的受外参重复影响」：旧产物看起来本来就没有外参重复，但这只是数据形态一致，不是生成过程的证明。

---

## 验收对照（F2）

| 项 | 状态 |
| --- | --- |
| (a) 官方入口端到端 exit=0 并附日志 | 非 live 路径 40 s 窗口完成，exit=0；**`--live` 未跑（launch 缺失）**；mask 包未生成 |
| (b) relay 日志外参来源路径等于传入路径 | 完成（relay.log 第 1 行、provenance json） |
| (c) 缺文件失败用例有输出 | 完成（缺 bag / config / launch 各一例，已贴输出） |
| (d) 重新生成的产物与旧目录分开 | 完成（`output/s6/r3q1f2_mdetector_regen/`，旧目录未触碰） |
| 任务 2：launch 与 relay config 一致性 | **阻塞**：launch 不存在且无来源，无法核对 |
| 任务 4：relay 命令行与 provenance 路径入 run 元数据 | 完成（`run_summary.json` 的 `relay_cmd`、`bag_cmd`、`extrinsic_provenance_json`） |

## 边界声明

- 不改判 H6，不重开阶段 6，不解锁阶段 7，不入 `paper_evidence`；M-detector 结论只属附录。
- 未改动：`scripts/mdetector_body_relay.py`、`scripts/s6_verify_prequential_uid_map.py`、`scripts/s6_mdetector_convert_labels.py`、`ros_bridge.py`、`train_slam.py`、`plan.md`、`review.md`。
- 未 commit，未跑训练。
