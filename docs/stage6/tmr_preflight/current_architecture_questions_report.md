# 当前架构四项定点核查报告（只读）

- 核查日期：2026-10-21
- 核查性质：只读证据报告；未修改源代码、`plan.md`、`review.md`、旧产物；未启动 GPU/ROS/训练/回放。
- 主要依据：`plan.md` 尾部（§12.8.24.22–§12.8.24.24 及 M2V-R/SCALE-D/SCALE-V 条目）、`review.md` 当前有效条目、`docs/stage6/tmr_preflight/tm_budget_v2_run_report.md`、`output/s6/tmr_preflight/m2v/runs/*/slam_cfg.json`，以及为确认当前机制所读的必要源码。
- 边界：本报告只回答四项架构问题，并把“代码/配置能确认的行为”与“尚未实测或需要调研的部分”分开。下文不把建议写成实测结论。

## 结论速览

| 问题 | 当前可确认的结论 | 证据强度/限制 |
|---|---|---|
| 1. CameraProvider 门控、窗口与 N=5 | 已有 outlier、低运动、stale 和队列“保留最新”机制；窗口默认 32，FIFO 淘汰；训练选择只在 `viewpoint_stack` 耗尽时重新取 Provider 快照。N=5 代码存在但默认 0，且只作用于该快照栈，不是真正按 Provider 实时新帧优先；M2V 未启用、M3 未执行。 | 代码/配置可确认；实际更新预算只有 M2V 描述性统计，N=5 效果未测。 |
| 2. `reset_opacity` | 公式是 `inverse_opacity_activation(min(α, value))`，即只压低高于上限的 α；默认值 0.1，常规 prune 阈值 `opacity_cull=0.05`；作用域全局，无可见/视锥/梯度机会约束。0.1 不会提高低 α，只防止高 α 超过 0.1。 | 代码可确认；M2V 运行未到 3000 次，未触发该 reset，不能拿 M2V 评价其效果。 |
| 3. Gaussian/optimizer 内存管理 | 全图统一 CUDA 参数和单一 optimizer；没有分块、冻结参数或 CPU 换出机制。`freeze_map_after_bootstrap` 只冻结新点摄入，`MaskedAdam` 只限制可见行更新。 | 代码可确认；现有资源证据仅为 1 Hz 采样下界，不能证明卸载净收益。 |
| 4. YOLO 与动态链 | 权重是单类 pose 模型（`nc=1`、`names={0:'person'}`、训练数据为 `coco-pose.yaml`），person-only 来自权重本身，不是运行时 class filter；`ea1_run.py`/`ra1_pilot_yolo.py` 都没有显式过滤类别。动态残差/深度→3D→时序体素→发布/新点过滤的相关开关在代码与 M2V 配置上开启，但 M2V 实测 `lidar_valid_pixels=0`、候选/体素全为 0，depth→3D→voxel 段未真正产生结果；RGB loss mask 与动态高斯删除均关闭，外部消费未确认。 | 权重元数据与代码可确认；M2V 日志可确认零候选/零体素；外部消费、删除效果和 lossmask 的实际收益未测。 |

---

## 1. CameraProvider：门控、window=32、N=5 与有效更新预算

### 1.1 当前行为

**(a) 运动/姿态门控已经存在，分两类。**

- **outlier（位姿异常）**：超过 `max_pose_step_m` 或超过 `max_pose_rot_deg` 即丢弃。在线入口的 argparse 默认值是 `2.0 m` / `45.0°`。
- **low_motion（低运动）**：同时低于 `min_pose_step_m` 和 `min_pose_rot_deg` 才丢弃（AND 语义）。`CameraProvider.__init__` 的默认值是 `0.1 m` / `5.0°`。
- 在线构造 `CameraProvider` 时只显式传了 max 阈值，**没有传 min 阈值**，所以在线路径实际使用类默认的 `0.1 m / 5.0°`；离线 `ReplayCameraProvider` 构造时用 `getattr(..., 0.0)`，默认等价于关闭低运动门控。这一点是两条路径的实质差异。
- 另有 `max_keyframe_age_sec=4.0` 的 stale 过滤；M2V 为处理旧 bag header 使用了 recv 时间语义，但门控本身仍在。

**(b) 队列与选入。**

- `SLAMDataBridge.keyframe_queue` 的 `maxsize=32`；队列满时直接丢弃新帧并记录 `queue full`。
- Provider 在消费时会先排空队列并只保留最新帧（`Provider_keep_latest`），被 flush 的帧计入诊断，不进入窗口。
- 通过 stale/pose 门控后，按冻结 identity split（M2V）或 `test_every=8`（旧路径）决定 train/test；test 帧进入 `_test_cameras`，不进入训练 deque。

**(c) window=32 的淘汰。**

- `--window_size` 默认 32；`_train_cameras` 是 `deque(maxlen=window_size)`。
- 满窗时默认淘汰最旧帧（FIFO）；只有显式 `--window_evict_by_updates` 且启用了 `frame_lifecycle` 时，才改为淘汰 `most_updated` 的帧（即更新次数最多的帧）。该开关默认关闭。
- 相机被逐出窗口只影响 `_train_cameras`，不会删除任何 Gaussian；Gaussian 地图是全局的，见第 3 节。

**(d) 训练选择。**

- 在 M2V 这种非 incremental replay 的 live 路径中，训练循环只在 `viewpoint_stack` 为空时才调用 `camera_provider.get_train_cameras()` 重新取快照。也就是说，训练是在一份**快照栈**上逐个 pop；新进入 Provider 窗口的帧，要等当前栈耗尽并重新快照后才可能被选中。
- 默认采样带 recent-bias：以 `sample_recent_prob=0.8` 的概率在栈尾最近 `recent_sampling_window=12` 个位置中随机选。
- 可选 `mixed_batch` 的 `covisible` 分支只是在栈尾最近 `covisible_window=8` 个位置中随机选，**不做几何共视/重叠判定**；该分支默认关闭。
- 因而当前没有“按视锥重叠/覆盖度选关键帧”的策略；“covisible”是调度位置命名，不是重叠度量。

**(e) N=5 新帧优先：代码存在，但当前不是“真正 Provider 新帧优先”。**

- `BudgetAllocator` 的 `new_frame_priority_n` 默认 0；`forced_index(stack)` 从 `viewpoint_stack` 的尾部向前找“被选中次数 < N”的最新帧。它操作的是训练循环手里的快照栈，**不是** Provider 的实时窗口；快照之后才到达的帧不在这个 stack 里，无法被它优先。
- 选中一次也不等于完成一次有效更新：若该帧随后被 visibility gate、R3 unknown/future 等跳过，只增加 selection，不增加 update。
- M2V 两跑的 `slam_cfg.json` 均为 `new_frame_priority_n: 0`；M3 尚未执行。因此当前结论是：**N=5 机制尚未生效，不能把旧栈内的优先级实现当作真实新帧优先已经验证。**

**(f) 实际有效更新预算。**

- 代码没有给每帧设定固定更新配额；每帧实际获得多少次 optimizer 更新，由它在窗口/栈中的停留时间、采样和 skip 共同决定。`frame_lifecycle` 记录 `n_selections` 与 `n_updates`，`window_evict_by_updates` 也只读取这个计数。
- M2V 的描述性统计是当前最直接的可核对数据：已离窗 train 帧 OFF 272、ON 282；窗内完成中位 **OFF 4 / ON 3**；零更新比例两臂均 **0%**。ON probe 的窗内完成分布为 `[4,2,3,2,3,3]`，exit 时更新为 `[3,2,2,1,3,2]`。
- 这些数字说明“中位更新次数 < 5”的分流条件有数值依据，但不证明低质量由欠训练造成；本报告不把它升级为因果结论。

### 1.2 证据路径与行号

| 事项 | 位置 |
|---|---|
| `window_size=32` 类默认 | `scene/__init__.py:223` |
| max 位姿阈值默认 `2.0/45.0` | `train_slam.py:4889-4892` |
| min 位姿阈值类默认 `0.1/5.0` | `scene/__init__.py:227-228` |
| 在线构造未传 min | `train_slam.py:2868-2887` |
| 离线 replay 构造 min 传 0.0 | `train_slam.py:2743-2752` |
| outlier/low_motion 判定语义 | `scene/pose_filter_utils.py:19-39` |
| stale 默认 `4.0 s` | `scene/__init__.py:229` |
| 相机队列 `maxsize=32`、满队列丢弃 | `ros_bridge.py:109, 350-370` |
| 消费时 flush 保留最新 | `scene/__init__.py:472-492` |
| deque 与 FIFO/按更新淘汰 | `scene/__init__.py:283-285, 397-404` |
| 训练栈仅在空时重新取快照 | `train_slam.py:3394-3396` |
| N=5 `forced_index` | `train_slam.py:188-195, 3432-3440` |
| N 默认 0 | `train_slam.py:4999-5003` |
| recent-bias 0.8/12 | `train_slam.py:3474-3480` |
| mixed_batch/covisible | `train_slam.py:3441-3462` |
| M2V 更新中位数/零更新 | `docs/stage6/tmr_preflight/tm_budget_v2_run_report.md:151, 196` |
| M2V N=0 配置 | `output/s6/tmr_preflight/m2v/runs/on_s0/slam_cfg.json:174`（OFF 同值） |

### 1.3 已知证据限制

- M2V 的更新中位数是描述性统计，不是对 N=5 的对照结果；M3 未执行。
- 低运动阈值没有 CLI 参数，在线路径实际使用类默认值；M2V 日志中的 `low_motion` 拒绝数与门控开启一致，但本次没有另做阈值敏感性实验。
- 训练快照栈可能让“已进入 Provider 但尚未进入 stack”的帧等待；实际等待时长/漏训比例未在本次核查中重新计算。

### 1.4 最小后续建议（未实测）

- 若 M3 采用 N=5，建议在预注册中明确它作用于 **Provider 实时窗口**还是当前快照栈，并分别统计“选中次数”和“有效更新次数”；否则容易把旧栈内的优先误当成新帧优先。
- 建议把 low_motion 的 min 阈值显式参数化并写入运行配置，避免在线/离线路径默认值不同却不出现在 argv 中。
- 若要判断“覆盖/重叠关键帧”是否必要，先补一个只读的共视/重叠统计，不要直接把它当作已有策略。

---

## 2. `reset_opacity` 的公式、默认值与作用域

### 2.1 当前行为

**(a) 确切公式。**

```python
# scene/gaussian_model.py:617-621
def reset_opacity(self, value=0.01):
    opacities_new = self.inverse_opacity_activation(
        torch.min(self.get_opacity, torch.ones_like(self.get_opacity) * value)
    )
    optimizable_tensors = self.replace_tensor_to_optimizer(opacities_new, "opacity")
    self._opacity = optimizable_tensors["opacity"]
```

其中 `self.get_opacity` 是 sigmoid 后的激活 opacity。因此：

```text
α_new = min(α, value)
raw_new = logit(α_new)
```

**(b) 默认值与调用条件。**

- 在线入口新增参数 `--opacity_reset_value`，默认 **0.1**。
- `GaussianModel.reset_opacity()` 自身仍保留 **0.01** 的函数默认值；只有调用方显式传 0.1 时才使用 0.1。
- 触发条件：`iteration % opacity_reset_interval == 0`（默认 interval=3000），或白底场景在 `densify_from_iter` 的特殊分支；调用位于 `iteration < densify_until_iter`（默认 15000）的训练分支内。
- 常规 prune 的透明度阈值是 `opacity_cull=0.05`；尺寸剪枝在 `size_prune_from_iter`（默认 3000）之后使用 `size_threshold=20`。
- 动态分支另有 `dynamic_opacity_prune_threshold=0.005`（仅 `dynamic_opacity_decay` 开启时使用），与常规 `opacity_cull` 不是同一个阈值；当前 M2V 运行未开启该分支。

**(c) 作用域。**

- `reset_opacity(value)` 没有 mask 参数，直接对 `self.get_opacity` 全张量取 `min`；作用域是**当前地图的全部 Gaussian**。
- 没有视锥过滤、没有 `visibility_filter`、没有“本帧可见/有梯度机会”的判断；也不区分窗口内/已离窗/动态点。
- `replace_tensor_to_optimizer` 会替换 opacity 参数并重置该参数组的 optimizer 状态；按代码注释，这会使整个 opacity 参数的 Adam 动量清零。该实现事实应与“重置后能否恢复”分开评价，本报告不据此推断质量。

**(d) 0.1 上限的语义。**

- 因为使用 `min(α, 0.1)`，**α≤0.1 的点完全不变**；只有 α>0.1 的点被压到 0.1。
- 因此 0.1 不会提高任何低 α 点的透明度，也不会让 α<0.05 的点免于下一次 `opacity_cull=0.05` 的剪枝；它只限制高 α 点的上限。
- 若目标是“保护低 α 点/避免近全图剪枝”，单靠提高 cap 不具备这个语义；需要另设机制并在预注册中验证。

### 2.2 证据路径与行号

| 事项 | 位置 |
|---|---|
| reset 公式与全局 `torch.min` | `scene/gaussian_model.py:617-621` |
| 在线默认 `0.1` 与参数说明 | `train_slam.py:4950-4957` |
| 周期调用与 prune 日志 | `train_slam.py:4072-4080` |
| 常规 `opacity_cull=0.05` | `arguments/__init__.py:88` |
| `opacity_reset_interval=3000` | `arguments/__init__.py:91` |
| `densify_until_iter=15000`、interval=100 | `arguments/__init__.py:90-93` |
| 动态分支阈值 0.005 | `train_slam.py:4176-4182` |

### 2.3 已知证据限制

- M2V 两跑的迭代数均远低于 3000（ON 的 terminal iteration 为 1146；OFF 的完成计数为 1273，同样远低于 3000 所需），因此 **M2V 没有实际触发 `reset_opacity`**；不能用 M2V 的点数/质量评价该 reset。
- T-M3 已就 Dynamic01 replay 范围内的 0.1 默认值作出窄范围接受；本报告按要求不重审 T-M3，也不把 0.1 外推为长期/跨场景结论。
- “Adam 动量清零”是代码实现事实；其对恢复速度的实际影响未在本次核查中测量。

### 2.4 最小后续建议（未实测）

- 若后续要讨论低 α 保护，建议把目标写成“提高低 α 点的存活/可见性”，并另设可观测指标；不要用“把 cap 从 0.1 调高”代替该目标。
- 若坚持使用全局 reset，建议在预注册中同时记录 reset 前/后 opacity 分位数、下一次 prune 的删除原因和同图质量；仅看 cap 数值不能说明效果。

---

## 3. Gaussian 参数/optimizer 的内存管理与“卸载净收益”

### 3.1 当前行为

**(a) 全图统一 CUDA 管理。**

- `create_from_pcd()` 将 xyz、SH、scaling、rotation、opacity 以及 `max_radii2D` 等全部创建在 `device="cuda"`。
- `training_setup()` 为同一组全图参数建立一个 `torch.optim.Adam` 或 `MaskedAdam`；六个参数组（xyz/f_dc/f_rest/opacity/scaling/rotation）覆盖全部 Gaussian。
- `extend_xyz()` 通过 `cat_tensors_to_optimizer()` 在原有张量后追加新行，保持同一个 optimizer 对象；不是按区域建立多个 optimizer。
- 没有 per-block/per-region 的参数服务器、分片或设备放置策略；当前实现默认单 GPU。

**(b) 已有的“冻结/限制更新”机制是什么。**

- `--freeze_map_after_bootstrap`：只关闭在线点云扩图（`enable_online_extend=False`），**不冻结 Gaussian 参数**，也不停止现有点的 optimizer 更新。
- `--use_masked_adam`：`MaskedAdam.step(visible_mask=...)` 只对 `visibility_filter` 选中的行做 Adam 更新；未选中行仍保留在显存和 optimizer state 中。它是更新掩码，不是冻结、分块或换出。
- `densify_and_prune`、`prune_points`、`merge_close_points` 是拓扑增删；`prune_points` 会实际移除行并减少显存占用，但这是删除地图内容，不是把参数换到 CPU。
- checkpoint/snapshot 的 `state_dict` 保存与 `save_ply` 的 CPU 拷贝是落盘/诊断路径，不是运行时换出。

**(c) 没有找到的机制。**

- 未发现 CPU offload、swap、paging、LRU 参数块、按相机/区域换入换出，或“冻结某个 Gaussian 子集”的通用接口。
- 因此不能把 camera window 当作局部高斯地图：窗口只管理 `Camera` 对象；Gaussian 地图是全局的，相机逐出不会删除对应 Gaussian，除非显式开启 `prune_dynamic_gaussians` 等删除路径。

**(d) 现有资源证据。**

- M2V 两跑 1 Hz 整卡采样各 134 次；峰值 OFF 1.707 GB、ON 2.0615 GB（总显存 6.442 GB），RSS 峰 1.519/1.485 GB，未见 OOM。
- 报告明确这是**采样下界**，不是真实设备峰值；也没有换出/换入耗时、命中率、峰值下降或质量变化的数据。

### 3.2 证据路径与行号

| 事项 | 位置 |
|---|---|
| 全图 CUDA 参数创建 | `scene/gaussian_model.py:397-426` |
| 单一 optimizer/参数组 | `scene/gaussian_model.py:533-575` |
| 追加新行保持同一 optimizer | `scene/gaussian_model.py:475-517, 749` |
| `freeze_map_after_bootstrap` 仅关闭扩图 | `train_slam.py:2899-2900, 5167` |
| MaskedAdam 可见行更新 | `scene/masked_adam.py:29-68`；`train_slam.py:4126` |
| 动态删除/衰减（可选） | `train_slam.py:4159-4188` |
| M2V 1 Hz 资源峰值 | `docs/stage6/tmr_preflight/tm_budget_v2_run_report.md:186-188` |

### 3.3 仅凭当前证据能否证明“卸载有净收益”？

**不能。** 当前证据只能说明：

1. 代码中没有可执行的卸载机制，因而没有可测的换出收益；
2. M2V 在约 2 GB 采样峰值下未见 OOM；
3. 没有传输开销、参数命中率、GPU 空闲率或质量保持的数据。

因此“卸载有净收益”属于**尚未确认/需要实验**，不能从“没有 OOM”反推“卸载会更快或更省”。若要讨论，至少需要实现一个可开关的换出路径，并在同一预算下同时测传输耗时、峰值、吞吐和质量；本报告不预设其结论。

### 3.4 最小后续建议（未实测）

- 先把问题限定为“显存峰值/长程增长”还是“吞吐/延迟”，两者对应的卸载设计不同。
- 在实现前先补只读的资源水位统计（点数、optimizer state 大小、峰值、增长斜率），避免把 camera window 或 prune 误当成卸载。

---

## 4. YOLO 权重/类别过滤与动态残差→体素→ROS 链

### 4.1 YOLO 权重与类别过滤

**(a) 权重身份（CPU 读取 checkpoint 元数据，未做推理）。**

- 文件：`output/ra1_pilot/yolov8n-pose.pt`
- SHA256：`c6fa93dd1ee4a2c18c900a45c1d864a1c6f7aba75d84f91648a30b7fb641d212`
- checkpoint 元数据：模型类型 `PoseModel`，`nc=1`，`names={0: 'person'}`，`train_args.data=/usr/src/app/ultralytics/datasets/coco-pose.yaml`，checkpoint `version=8.0.77`，`date=2023-04-17`。
- 复现命令（只读 CPU，不加载 GPU、不做推理）：
  ```bash
  /home/zcyf/anaconda3/envs/gs_env/bin/python - <<'PY'
  import torch
  ck = torch.load('output/ra1_pilot/yolov8n-pose.pt', map_location='cpu', weights_only=False)
  m = ck['model']
  print(m.nc, m.names, ck['train_args']['data'], ck['version'], ck['date'])
  PY
  ```
  输出关键字段：`1 {0: 'person'} /usr/src/app/ultralytics/datasets/coco-pose.yaml 8.0.77 2023-04-17`。
- 因此：**person-only 来自权重本身（单类 pose 模型），不是运行时 `classes=[0]` 过滤出来的。** 数据是 COCO-pose（单类 person），不是 COCO80 多类检测权重。

**(b) 代码里有没有 class filter。**

- `scripts/ra1_pilot_yolo.py` 在检测循环里记录 `cls`，但没有按类别过滤；`scripts/ea1_run.py` 直接把 `res.boxes.xyxy` 全部转成 bbox，也没有 `classes=` 或 `cls == 0` 判断。
- 由于权重只有一类，这两条路径实际得到的都是 person 框；但这不等于代码显式做了 class filter。
- 文档 `docs/stage3/ea1_protocol.md:20` 和 `docs/stage3/ra1_pilot_protocol.md:18` 把类别写成 `{0:person}`/COCO 预训练零样本；与 checkpoint 元数据一致（单类），但文档中的 “Ultralytics v8.4.0” 与 checkpoint 内 `version=8.0.77` 不是同一字段，不能据此推断权重版本。

**(c) 当前在线训练是否用 YOLO。**

- `train_slam.py` 没有导入 ultralytics，也没有调用 YOLO；在线动态 mask 来自 residual/depth 计算或 `--dynamic_mask_load_dir` 的预生成 PNG。YOLO 语义 mask 目前是离线 E-A1 产物，不在在线链路中自动生效。
- 代码允许把任意 PNG（包括 YOLO combined mask）通过 `--dynamic_mask_load_dir` 喂入，但当前 M2V 配置该路径为空；因此“语义 mask 已接入在线链”不成立，只能算“可手动接入”。

### 4.2 动态链是否连通

按当前代码，链路可拆成五段：

| 段 | 当前实现 | 关键门控 |
|---|---|---|
| 1. 2D 动态 mask | residual（渲染 vs GT 的残差分位数）+ depth（渲染深度 vs LiDAR 深度误差），可 AND/OR 融合；或外部固定 PNG 完全替换 | `dynamic_mask_from_residual`、`dynamic_mask_from_depth` 默认 **False**；外部 `dynamic_mask_load_dir` 为空则不加载 |
| 2. depth→3D | 仅用 LiDAR depth 反投影 mask 像素到世界点；要求 LiDAR depth 存在且时间差 ≤ `lidar_depth_max_dt`（M2V 配置 0.1 s） | 无有效 LiDAR 深度则不产生 3D 候选 |
| 3. 时序体素 | `DynamicVoxelMap.update(points, observation_ts)`；同一体素需至少 `min_hits=3` 个不同源时刻，时间跨度 ≥ `min_observation_span_sec=0.05`，live 模式还受 `max_age_sec=0.5` 约束 | 时间戳来自 LiDAR `lidar_cloud_ts`；无有效时间戳则丢弃 |
| 4. 本地消费 | `PointCloudProvider` 在摄入新点云前调用 `dynamic_voxel_filter`，丢弃落在已确认体素内的新点；不删除已有 Gaussian | 仅 live 路径设置该 filter；离线 replay 不设置 |
| 5. ROS 发布 | 满足 latency/age 门控后发布 `/slam_2dgs/dynamic_voxels`；过期时发布空清云 | `dynamic_voxel_frontend_max_latency_sec=0.1`；M2V 帧 ID 为 `camera_init` |

**(a) 当前 M2V 运行的实际开关。**

- `dynamic_mask_from_residual=True`、`dynamic_mask_from_depth=True`、`dynamic_mask_fuse='and'`；因此 2D mask 段是开的。
- `dynamic_mask_load_dir=''`；没有外部固定 mask。
- `prune_dynamic_gaussians=False`；**已有 Gaussian 的动态删除没有开**。
- `exclude_dynamic_from_rgb_loss=False`；**RGB loss mask 没有开**。
- `publish_dynamic_voxels=True`；ROS 发布段是开的。
- 但以上只是**代码/配置层面的连通**。实际 M2V 的 `loss_log.csv` 在 OFF 133 行、ON 114 行中，`lidar_valid_pixels`、`depth_detection_valid_pixels`、`dynamic_candidate_points`、`confirmed_dynamic_voxels`、`voxel_cells`、`voxel_update_total` 全部为 0；同期 `dynamic_mask_ratio` 均值约 **0.486**（OFF 0.4858 / ON 0.4857，范围约 0.385–0.576）。
- 也就是说：**2D residual 残差 mask 确实被计算了，但由于该运行没有有效 LiDAR 深度像素，depth→3D 候选和时序体素确认在实测中没有产生任何点或体素。** 即使发布段开启，也没有已确认体素可供发布；“新点过滤”同样因为体素集合为空而不会实际丢弃新点。
- 因此准确表述是：**代码/配置链路存在，但 M2V 运行没有走通 depth→3D→voxel 这一段**，不能用 M2V 声称该段已被验证或产生了效果。`lidar_valid_pixels=0` 的原因（LiDAR 深度未绑定、时间不同步还是回调无数据）属于**需要调研/尚未确认**。
- 另外，“体素→删除已有 Gaussian”（`prune_dynamic_gaussians=False`）和“mask→RGB loss”（`exclude_dynamic_from_rgb_loss=False`）在 M2V 都未启用；不能把 M2V 的点数变化归因于动态删除或 loss mask。

**(b) 是否独立于 RGB loss mask。**

- 体素更新在 `dynamic_mask` 计算之后、loss 计算之前执行，且不读取 `exclude_dynamic_from_rgb_loss`；因此两者是**独立开关/独立消费者**。
- 但它们共享同一个 2D `dynamic_mask` 来源：如果 mask 检测关闭且没有外部 PNG，两者都没有输入；如果使用 `dynamic_mask_load_dir`，同一个固定 PNG 同时供体素和 loss 使用。
- 所以准确说法是：**执行上独立，输入上不独立**；不能把“体素链开着”当成“RGB loss 已被 mask”。

**(c) frontend 消费/删除边界。**

- 本仓库只找到 `/slam_2dgs/dynamic_voxels` 的**发布者**，没有订阅者；没有 FAST-LIVO2 前端消费该话题并删除地图点的实现。外部前端是否消费、如何删除，属于**需要调研/尚未确认**。
- 仓库内的“删除”边界有两处：
  1. `PointCloudProvider` 在**新点摄入**时丢弃落在确认体素内的点（不删除已有 Gaussian）；
  2. 可选 `prune_dynamic_gaussians` 对已有 Gaussian 做 `decay_opacity`/`prune_points`（M2V 关闭）。
- 若使用 `dynamic_mask_load_dir`，动态 Gaussian 删除改为按 2D mask 投影选择，不再查询体素；这是代码里明确的旁路。

### 4.3 loss mask 是否复合改变 SSIM/normal/dist/depth

当 `exclude_dynamic_from_rgb_loss=True` 且 `dynamic_mask` 非空时，当前代码同时改变：

- **L1/RGB**：只在 static 像素上归一化求 L1；动态像素不参与。
- **SSIM**：直接把 `lambda_dssim` 设为 0，整个 SSIM 项被关闭，而不是“只在 static 像素上算 SSIM”。
- **normal loss**：`normal_loss = 0`。
- **dist loss**：`dist_loss = 0`。
- **LiDAR depth loss**：有效像素再与 static mask 相交，动态像素不参与深度 Huber。
- **train PSNR**：在 static 像素上计算，动态像素不计入。

因此它是一个**复合 loss intervention**，不能表述为“只排除动态像素的 RGB loss”。这与 `review.md` 既有结论一致；本次只核对当前代码仍在这样做。

### 4.4 证据路径与行号

| 事项 | 位置 |
|---|---|
| YOLO 权重路径 | `scripts/ea1_run.py:45` |
| 推理未做 class filter | `scripts/ea1_run.py:80-99` |
| bbox→mask（全部框） | `scripts/ea1_run.py:62-70, 102-114` |
| `ra1_pilot_yolo.py` 记录 cls 但未过滤 | `scripts/ra1_pilot_yolo.py:155-165` |
| 协议中的类别说明 | `docs/stage3/ea1_protocol.md:20`；`docs/stage3/ra1_pilot_protocol.md:18` |
| residual/depth mask 生成与融合 | `train_slam.py:3771-3818` |
| depth→3D 候选与时间门控 | `train_slam.py:3820-3845` |
| 体素确认语义 | `train_slam.py:1000-1195` |
| 新点摄入过滤 | `scene/__init__.py:1063-1072` |
| 动态 Gaussian 删除/衰减（可选） | `train_slam.py:4159-4188` |
| ROS 发布与空清云 | `train_slam.py:2923-2933, 4251-4281` |
| 发布者参数默认 | `train_slam.py:5143-5145` |
| loss mask 复合改变 | `train_slam.py:3855-3900, 3916-3920, 3935-3936` |
| M2V 实际开关 | `output/s6/tmr_preflight/m2v/runs/on_s0/slam_cfg.json:83-84, 113, 214-215` |
| M2V 零 LiDAR 像素/零候选/零体素 | `output/s6/tmr_preflight/m2v_run/attempts/attempt_20261021T023527Z/off_s0/model/loss_log.csv`（133 行）；`.../attempt_20261021T023807Z/on_s0/model/loss_log.csv`（114 行）；相关列全 0 |

### 4.5 已知限制/需要调研

- 外部 FAST-LIVO2 是否真正消费 `/slam_2dgs/dynamic_voxels`、是否据此删除前端地图点：**需要调研/尚未确认**；仓库内只有发布者。
- YOLO 语义 mask 与在线动态链没有自动接线；当前 M2V 也没有使用外部语义 mask。是否存在计划中的接线，需查后续任务单，不能从现有代码推断。
- M2V 的 `publish_dynamic_voxels=True` 只证明发布段开启；实测没有任何确认体素（`confirmed_dynamic_voxels=0`），发布消息的消费效果、删除延迟和动态质量均未测。
- M2V 中 `lidar_valid_pixels=0` 导致 depth→3D→voxel 段未实际产生候选/体素；根因（LiDAR 深度未绑定、时间不同步、数据为空等）尚未确认，需单独调研，不能据 M2V 判断该段的有效性。
- 2D residual 检测在 M2V 是开启的（`dynamic_mask_ratio` 均值约 0.486），但 `exclude_dynamic_from_rgb_loss` 与 `prune_dynamic_gaussians` 关闭；因此不能用 M2V 评价“动态 mask 对训练质量的贡献”。

---

## 5. SCALE-D 与 SCALE-V 状态核对

### 5.1 SCALE-D 已接受修复是否仍在工作树

**仍在，且与已接受交付一致。**

- 已接受总增量：`output/s6/tmr_preflight/scaling_diagnostic/delivery/increment.patch`
  - SHA256：`9ad79ad85cf57113775d2338c895165c16b0e33b3a7acc51928242610dcb3760`
  - 与同目录 `increment.patch.sha256` 一致。
- 当前工作树文件与 `delivery_manifest.json` 的 `current_targets` 哈希一致：
  - `scene/gaussian_model.py` = `0eea4120114499ef311a6a5194c6f5e0abe8f65102b6bd479976e5bac5a681ca`
  - `utils/render_snapshot.py` = `fc71c5a29a2ad88724d06da01da7156025a0e0ff917483b1f65d02384d7bd38e`
  - `utils/tmr_boundary.py` = `b81c3a405e95f65c73e8b6da3d185698aae2c5f4a74e343f68206b277bd4b21c`
  - `scripts/tm_scaling_validation.py` = `f99d3211aa78079351874c413a8c308888cdf036d8b2086cdc5980804fa34e83`
- `git apply --reverse --check` 对该补丁返回 0，说明补丁内容已落在当前工作树（不是仅存在于交付目录）。
- 当前 `extend_xyz()` 中仍保留 N<4 分支：N=2/3 取批内可用邻居均值，N=1 取现有地图有限 scale 的中位，空地图 fallback 为 `max(1e-6, 0.01*spatial_lr_scale)`；N≥4 仍走原 `distCUDA2` 路径。该分支位于 `scene/gaussian_model.py:441-459`。
- 本次没有重跑 CPU/GPU 验证；以上只是存在性/配置核对，不重新裁定 SCALE-D。旧 run 的失败谓词是否唯一根因仍未确认，按既有裁定保留。

### 5.2 SCALE-V 是否已有真实运行产物

**没有发现真实运行产物；当前只有预注册与入口脚本。**

- 预注册：`docs/stage6/tmr_preflight/tm_scaling_diagnostic_prereg.md`
  - SHA256：`d61f7d18d7d51d167d5d26fd9421d3d58ba66d2bca1984c7259fe5d316e6e13b`
  - 与计划中记录一致。
- 入口脚本：`scripts/tm_scaling_validation.py` 存在。
- 运行包目录 `output/s6/tmr_preflight/scaling_validation/` **不存在**；`find output/s6/tmr_preflight -maxdepth 2` 也没有发现 `scaling_validation` 或 `on_s0` 运行产物。
- 预注册明确本轮只做 CPU prepare/dry-run/selftest 与停止机制模拟，只有 `run --execute` 才启动 GPU/ROS；因此当前状态是“方案已准备、未运行”，不能声称 SCALE-V 已覆盖小批次分支。

---

## 6. 明确标注为“需要调研/尚未确认”的事项

1. **外部 frontend 消费/删除**：本仓库只发布 `/slam_2dgs/dynamic_voxels`，没有订阅者或 FAST-LIVO2 删除实现；外部是否消费、删除哪些点、延迟多少，尚未确认。
2. **YOLO 语义 mask 的在线接线**：代码允许通过 `--dynamic_mask_load_dir` 手动喂 PNG，但没有自动把 E-A1/YOLO 产物接入在线链；当前 M2V 未使用。是否需要接线属于后续设计，不是现有行为。
3. **N=5 的真实新帧优先效果**：当前实现只作用于训练快照栈，默认关闭，M3 未执行；其质量/等待时间/挤占旧帧效果均未测。
4. **reset 0.1 对低 α 的保护效果**：公式上只降不升，不能提高低 α；实际训练效果未在本次核查中测量，且 M2V 未触发 3000 次 reset。
5. **卸载净收益**：没有卸载实现，也没有传输/命中率/峰值/质量数据；不能证明净收益。
6. **动态 mask 对训练质量的贡献**：M2V 中 `exclude_dynamic_from_rgb_loss=False`、`prune_dynamic_gaussians=False`；且实测零 LiDAR 有效像素、零候选、零确认体素，只能证明 2D residual mask 与发布开关存在，不能评价删除、depth→3D→voxel 段或 loss mask 的收益。
7. **YOLO 权重版本文档差异**：checkpoint 元数据为 `version=8.0.77`/`date=2023-04-17`，协议文字写 “Ultralytics assets v8.4.0”；两者不是同一字段，不能据此判断权重被替换。权重本体哈希为 `c6fa93...`，与协议记录的前缀一致。

---

## 7. 本次实际修改文件

本次只新建了本报告：

- `docs/stage6/tmr_preflight/current_architecture_questions_report.md`

未修改任何源代码、`plan.md`、`review.md`、旧产物或原始实验目录；未执行 GPU/ROS 实验、未重跑训练/回放、未运行新的质量评测。
