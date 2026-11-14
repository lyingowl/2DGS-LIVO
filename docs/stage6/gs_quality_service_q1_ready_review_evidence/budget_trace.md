# GS-Q1-R2 预算守卫失败复核证据（只读 CPU，未运行）

对象：`output/s6/gs_quality_service_q1_ready/`，唯一 attempt `attempt_20261030T024149Z`。

## A. 预检与训练解释器

| 项 | 证据 |
|---|---|
| 预检时间/结果 | `preflight/preflight.log`：`timestamp_utc=2026-10-30T02:41:08Z`，`interpreter=/home/zcyf/anaconda3/envs/gs_env/bin/python`，`tensor_device cuda:0`，`PREFLIGHT_OK`，`return_code=0` |
| 训练解释器 | `scripts/tm_budget_runner.py:58-60`：`PYTHON` 优先 `TMR_PYTHON`，否则 `gs_env` 的 python；预检路径与之相同 |
| 训练进程 | `logs/run.exit=1`；`run.stderr.log` 栈在 `train_slam.py:3421` |
| 残留进程 | `pgrep` 仅匹配检查命令自身，无 train/publisher/rosbag 残留 |

## B. 失败点与真实读取接点

| 位置 | 作用 | 结论 |
|---|---|---|
| `scripts/tm_n5_runner.py:146` | `wall_budget_sec=base.HARD_LIMIT_SEC` 写入 R3 manifest | 本轮 adapter 把 `base.HARD_LIMIT_SEC` 设为 170（`scripts/gs_q1_online_quality_complete.py:78`），故 manifest 得 170 |
| `scripts/tm_kf_e_runner.py:128` | 把 release plan 的 `deadline_offset_sec` 传入 manifest | manifest 顶层 `deadline_offset_sec=160.0`（explicit 字段存在） |
| `train_slam.py:3412-3421` | 读 manifest，R4 flow 启用时断言 `wall_budget_sec == 150` | 直接触发失败；发生在 `ready` 之前 |
| `train_slam.py:3445-3450` | 读取 `--tmr_release_plan` | 晚于 3421 守卫，守卫内不能直接用 release plan |
| `train_slam.py:4254` + `utils/tmr_boundary.py:1108-1110` | `bind_r4_ready` 再次断言 `wall_budget_sec == 150` | 同一旧合同，修法若只改 3421 会在 4254 再次失败 |
| `utils/tmr_boundary.py:1097-1098` | ready 后 `(now - ready) >= wall_budget_sec` 时冻结 | 150 会在 ready+150 停止，早于 D=ready+160，因此 150 不能用于 160 运行 |
| `utils/tmr_boundary.py:1080-1096` | 公共截止 `ready+deadline_offset`（160）到达时先 capture terminal 并 return | 1098 位于其后，且只在未冻结时生效；wall=160 或 170 都不会早于 D 触发 |
| `train_slam.py:4256-4275` | 读 release plan：`_target=140`，`_offset=160`，`_hard=170` | 输入 140、训练 160、硬退出 170 的语义正确 |
| `train_slam.py:3780,3792` | 启动等待上限 = `wall_budget_sec - 构造后已耗时` | wall 从 150 变 160 时，ready 前启动等待上限多 10 s；不改变 D |

## C. 旧合同核对

`output/s6/gs_quality_service_q1/online_run/package/attempts/attempt_20261029T140705Z/ctl_s0/r3_manifest.json`：`wall_budget_sec=150.0`，无 `deadline_offset_sec` 键。旧路径仍应得到 150 默认值。

## D. 140 输入与 160 绑定的一致性（attempt 级配置，未经运行）

- `release_plan.json`：`target_progress_sec=140.0`，`deadline_offset_sec=160.0`，`hard_limit_sec=170.0`，`first_remaining_progress_sec=0.1307`，`rate=1.0`。
- `r3_manifest.json`：`target_progress_sec=140.0`，`checkpoint_targets_sec=[140.0]`，`deadline_offset_sec=160.0`，`wall_budget_sec=170.0`。
- 三者中，只有 `wall_budget_sec` 与 explicit 160 不一致。其余字段与 140 输入、160 训练预算一致。

## E. 未应用的最小修法草案（仅说明，未改生产代码）

1. `scripts/tm_n5_runner.py:146`：有显式截止时 wall 取显式截止值，否则保持原值。
   ```python
   wall_budget_sec=(float(deadline_offset_sec) if deadline_offset_sec is not None else base.HARD_LIMIT_SEC),
   ```
2. `utils/tmr_boundary.py:1110`：期望值由 manifest config 决定，默认 150。
   ```python
   expected = float(self.manifest['config'].get('deadline_offset_sec', 150.))
   if self.wall_budget_sec != expected:
       raise ValueError('R4 requires wall_budget_sec=%g from ready; refusing incompatible budget' % expected)
   ```
3. `train_slam.py:3420-3421`：与 2 使用同一期望值（`r3_config.get('deadline_offset_sec', 150.)`）。
4. `scripts/test_tmr_r4.py:400-406`：保留 150 默认与 140 拒绝；新增 explicit 160 接受、170 拒绝。
5. 新建隔离 package 目录重新 CPU prepare；不回写 `attempt_20261030T024149Z`，不手改 ready attempt 的 manifest。

注意：上面为复核草案，未应用，未运行。

## F. 结论

失败事实与根因已由源码和 attempt 文件直接核实。160 显式绑定在 release plan 层正确；manifest 的 `wall_budget_sec=170` 与守卫 150 为唯一不一致点。
