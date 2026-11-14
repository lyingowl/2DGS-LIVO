# P3：三 seed 两冻结配置重复性

状态：**6/6 臂完成；保留两冻结配置的重复性差值与完成事件。未宣称全合同/全隔离独审通过。**  
独审：`docs/graduation/execution_review_codex.md`（实际审核者 Codex；Gemini 两次超时，无裁定）。  
边界：单序列 D01、单会话、n=3；不证显著/普适；40 帧不是 40 seed；未完成 test 泄漏逐事件 join、固定 40 两个 manifest 入口语义等价、每臂 source 全量字节复核与全部评测 GPU 活动守恒。

## 1. 冻结与协议

- 源：`output/graduation/p3/source/tb1/repo`（TB1 A6 Q_clean）与 `output/graduation/p3/source/b11/repo`（B11/B8 配置）。跑前/跑后源码清单 SHA256 一致（P3 未改源码；`source_postcheck.json`）。
- 输入：`derived_w1.bag` SHA256 `e2934eac…a7f1`；common fixed40 `frozen_eval_manifest.json`；同一 identity split；同一 K。
- 每臂：source 140 s / ready 160 s / hard 170 s / stop margin 0.5 s；命令、输入和运行表在启动前冻结。
- 顺序：seed0 A→B、seed1 B→A、seed2 A→B。
- A = TB1（densify 280、A3 ROI、Latest-K4）；B = B11（densify 160、K32 replay p=0.3、B8 switches）。本表不证明 B11 被换参，也不把 densify 当单一因果。
- B11 旧协议 seed0/1 不复用；本表是新的 common-protocol B11，旧 B11 数字（16.56/17.40）不可与本表合并。
- CPU gate 只做文件存在/关键 flag/seed/预算检查，不能独立证明全部默认行为、固定 40 入口语义与原预算契约等价。

## 2. 每臂结果

| seed | 顺序 | 臂 | PSNR | full SSIM | strict bg SSIM | outside PSNR | 有效 events | train 进程 wall s | 点数 |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| 0 | A | TB1 | 17.551706 | 0.597852 | 0.600150 | 18.709553 | 4,483 | 171.217 | 271,651 |
| 0 | B | B11 | 16.837560 | 0.572274 | 0.570832 | 17.499884 | 3,068 | 172.280 | 169,555 |
| 1 | B | B11 | 17.074384 | 0.574188 | 0.573130 | 17.826063 | 3,066 | 172.035 | 170,958 |
| 1 | A | TB1 | 17.751062 | 0.609470 | 0.613651 | 18.940140 | 4,412 | 171.172 | 301,205 |
| 2 | A | TB1 | 17.839116 | 0.610621 | 0.615175 | 19.068941 | 4,432 | 171.010 | 301,332 |
| 2 | B | B11 | 17.126669 | 0.575266 | 0.574769 | 17.803071 | 3,051 | 171.940 | 170,837 |

strict bg SSIM 用 D01 的 40 帧 GT 与 A2 原始 RGB 框；与 full SSIM 分开列。

## 3. 均值 ± SD（ddof=1）

| 指标 | TB1 A | B11 B |
|---|---:|---:|
| PSNR | **17.713962 ± 0.147253** | **17.012871 ± 0.154058** |
| full SSIM | 0.605981 ± 0.007063 | 0.573909 ± 0.001515 |
| strict bg SSIM | 0.609659 ± 0.008270 | 0.572910 ± 0.001978 |
| outside PSNR | 18.906211 ± 0.182080 | 17.709673 ± 0.182046 |
| 有效 events | 4,442.33 ± 36.61 | 3,061.67 ± 9.29 |
| train 进程 wall s | 171.133 ± 0.109 | 172.085 ± 0.175 |
| 点数 | 291,396 ± 17,100 | 170,450 ± 777 |

## 4. 同 seed 配对差（B − A）

| seed | ΔPSNR | Δstrict SSIM | Δoutside PSNR | Δevents |
|---:|---:|---:|---:|---:|
| 0 | −0.714146 | −0.029318 | −1.209669 | −1,415 |
| 1 | −0.676678 | −0.040522 | −1.114077 | −1,346 |
| 2 | −0.712447 | −0.040406 | −1.265869 | −1,381 |
| **均值 ± SD** | **−0.701090 ± 0.021159** | **−0.036749 ± 0.006435** | **−1.196538 ± 0.076743** | **−1,380.67 ± 34.50** |

三个 seed 的 ΔPSNR 全部为负，方向一致。  
这是同一会话相邻配对差；负载/时钟、异步采样、densify 时刻不同均可能贡献，不写显著性、不写单一因果。

## 5. 有效完成事件率与跨度

由每臂 `model/tmr_r3/events.jsonl` 的 `optimizer_completed` 复算（独审）：

| seed | TB1 events | TB1 events/s | B11 events | B11 events/s |
|---:|---:|---:|---:|---:|
| 0 | 4,483 | 28.26068 | 3,068 | 19.33641 |
| 1 | 4,412 | 27.79957 | 3,066 | 19.31687 |
| 2 | 4,432 | 27.92613 | 3,051 | 19.22700 |

- 事件率 = 唯一 `optimizer_completed` 数 / 首末完成单调跨度；各臂跨度约 **158.63–158.72 s**。
- 独审复算：各臂 iteration 唯一，未发现同一 iteration 重复完成。
- 六臂均无 completion 晚于事件声明的 `common_deadline`。
- 这是**有效完成事件率**，不是 FPS、不是 raw iteration 率；raw/进程 wall 另列，不能混用。

## 6. 预算：总 wall 与 ready 截止

- 配置 hard 预算合计：6 × 170 = **1,020 s**；post-ready stop gate 为 6 × 159.5 = **957 s**。
- 训练进程 wall 合计：**1,029.654 s**，与 6×170 差 **+9.654 s（+0.95%）**。
- 但完成事件均在 `common_deadline` 前；因此**不能**仅用含 ready 前启动/收尾的进程 wall 断言优化超时或预算已违规。
- 本审未独立重建全部 ready/cutoff/kill 时钟；完整预算审计**未完成**，不能写“已完全核清”。也不自动追认预算偏离。该区别交 Planner 按原合同裁定。
- 单臂最大评测 compute 4.926 s；评测 compute 合计 27.91 s；整批 wall（首个成功 arm 启动到末个 arm 结束）20 min 27 s，<4 h。
- 资源：TB1 峰值整卡 2,228–2,339 MiB、训练 RSS 2,108–2,169 MB；B11 峰值整卡 2,640–2,769 MiB、训练 RSS 1,983–2,011 MB；均无 OOM。

## 7. 失败、复用与评测追溯

共享总账 `output/graduation/launch_failures.json` 目前有 **2 次已证零优化启动失败**：

1. `roscore_not_reachable`：ROS env 缺 `roslaunch`/`rosmaster`；零优化；修复后重试。
2. `train_slam.py` 读 `--tmr_r3_manifest` 时文件尚不存在；零优化；预置后重试。

未追溯评测失败范围标 unknown；**不伪造第三次**，也不由 Reviewer 事后豁免。Planner 需按原合同裁定评测失败是否计入、以及总账范围。

复用与日志局限：

- `seed0_tb1` 的同一 attempt 目录先经历 2 次零优化失败，后成功运行。
- `run_arm.py` 对 `train.log`/`publisher.log` 使用覆盖写，对 `run_result.json` 覆盖写；成功文件不代表该路径只启动一次。
- 失败现场日志另存到 `output/graduation/p3/failures/`（来自会话日志副本）；原 attempt 日志已覆盖，但原失败保存链、修改后 CPU 复验再冻结未获本审完整认证。
- 评测失败日志部分同路径覆盖；不能仅列 6 主 + 6 strict 成功次数就宣称全部 GPU 活动守恒。

评测尝试/失败阶段/GPU 前向/耗时的完整可追溯清单见 `output/graduation/review_reconciliation.md`。可证实项：

- `seed0_tb1` primary：3 次失败后成功；失败分别在 terminal_eval manifest 路径、`rospy` 导入、terminal_eval 路径；均未到 render 前向。首次失败耗时 3.477 s；其余耗时未保存，记 unknown。
- `seed0_tb1` strict：2 次失败后成功。第一次在 `fixed_ordinal` KeyError，checkpoint 已加载但未见 render；第二次在首帧 render 后 `frame_index` KeyError，**已至少有 1 次 GPU 前向**。耗时未保存，记 unknown。
- 其余 5 臂 primary/strict 均首次成功；成功 compute 为 primary 1.063–1.484 s、strict 3.253–3.443 s。

不重跑评测补证；失败日志已覆盖的项保持 unknown。

## 8. 结论

- 保留两冻结配置的重复性负差：B11 相对 TB1 PSNR **−0.701 ± 0.021 dB**、strict bg SSIM **−0.0367 ± 0.0064**、outside PSNR **−1.197 ± 0.077 dB**、events 少 **1,381 ± 35**；三 seed 方向一致。
- B11 用相近 wall 只完成约 69% 的 TB1 有效更新；与 densify 160 的额外开销一致，但不能由本表单独证明因果。
- **不支持**把 B11 作为相对 TB1 的质量提升；也不外推为“B11 方法无效”或“TB1 普适最优”。
- 本审未完成全部数据隔离/评测像素级复核；不宣称全合同/全隔离独审通过。旧 B11 协议不等价，旧 seed0/1 只能作为各自重复性。
- C6.2 写法：速度—质量折中与 seed 稳定性；TB1 不换；动态裁决不借配置差支持账本。
