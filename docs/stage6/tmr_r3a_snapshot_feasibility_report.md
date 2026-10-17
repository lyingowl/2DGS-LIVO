# R3a 单快照可行性小检（Coder，2026-10-18）

结论：现有 T-M1 地图的**只读渲染状态复制、独立存储和重载对拍自测通过**。291094 个 surfel 的状态在公共锁内同步复制到 CPU，三张真实相机重载后的 RGB 最大绝对差和统一 PSNR 差均为 0，满足 `<1e-4 dB`。本交付只完成 R3a 小检，待独立 Reviewer 复验；没有实现生产快照调度、真实 exit、水位或 R4/R5，不据此通过实时性、完整训练显存或长期资源验收。

## 范围、基线与实际输入

本轮仅新增 `utils/render_snapshot.py`、`scripts/test_tmr_r3a.py` 和本报告。既有 R0–R2/B1 的源码作为依赖读取，未修改生产训练、候选默认、`plan.md`、`review.md` 或论文证据；没有训练、live、opencode、commit/push、子代理或后续任务。开工前保存了 `output/s6/tmr_r3a_delivery/baseline_manifest.json`、`git_status_before.txt` 和 `git_diff_before.stat`，基准 commit 为 `630f0f9ca334084647d4ec5207d41896f2e9f18a`。增量补丁只包含上述三个新文件，不使用整个 dirty 工作树 diff。

地图来自 `output/s6/tm1_meas_s0/chkpnt5000.pth`，206103605 字节，SHA256 `4ee700bd0ffe970e9d25aa4da2f8434e0f953452fe986f2a19213fc3eb5997d4`，实际 iteration=5000、291094 点、active/max SH degree=3。它是旧 12 字段格式，只提取六类原始渲染参数，没有调用 `restore()`、`training_setup()`，也没有安装或复制 optimizer；旧格式在门控 ON 时的训练恢复拒绝契约保持原样。磁盘旧 checkpoint 的 CPU 反序列化暂时读到了 optimizer 内容，故进程 RSS 包含该读取成本，但渲染快照和 GPU 源模型均无 optimizer。

配置使用同目录 `slam_cfg.json`：黑背景、`compute_cov3D_python=false`、`depth_ratio=0`、缩放修饰值 1；实际 renderer 强制 `convert_SHs_python=false`、`debug=false`，screen-space 模式为 `off`。捕获配置和 renderer 源文件 hash 随快照保存，GPU 使用同一 renderer 串行渲染。相机从配置指向的 `output/s6/r3q0_ctl001/replay` 的 488 条唯一 keyframe 中，事前确定取首/中/末索引 0/244/487，均为 320×240，未按质量挑图。三张相机的 NPZ hash、原始 RGB MD5、地图/配置/replay manifest/renderer hash 见 `input_manifest.json` 及最终复核子目录同名文件。

| 相机索引 | RGB MD5 | 原模型 PSNR/dB | 重载 PSNR/dB | 绝对差/dB |
|---|---|---:|---:|---:|
| 0 | 220736c521cbf617f9575220a0b71606 | 12.050457474243634 | 12.050457474243634 | 0 |
| 244 | c6838658e13381f4f2bfd21f8d82253f | 11.77861656221426 | 11.77861656221426 | 0 |
| 487 | d30a19fae42596ddb0608e59e4b8492f | 16.39510411773134 | 16.39510411773134 | 0 |

PSNR 使用 R0 `rgb_sse_v1`、完整 RGB 域和 float64 累积，两端均重新计算。每张 `n_elements=230400`，逐帧 SSE/MSE/身份和 event ID 保存在 `results_gpu.json`。这些绝对分数只用于同图往返，不是训练质量结论。

## 最小实现与反例

`RenderSnapshotSlot.capture()` 非阻塞占用一个槽，第二个在途请求显式拒绝。取得共享地图锁后同步相关 CUDA device，再读取元数据及 xyz、SH DC/rest、opacity、scale、rotation、active/max SH、背景和有效 renderer 配置，以 `detach().to('cpu', copy=True)` 完成直接阻塞复制；CPU 来源同样具有独立存储。没有先克隆一整份 GPU 地图。复制后同步并释放地图锁，CPU 校验/hash/写盘均在锁外。`save_state()/load_state()` 带版本和内容摘要，错误版本、异常形状及摘要篡改拒绝；`render_inputs()` 仅重建独立渲染字段，不恢复训练状态。槽租约覆盖整个保存/重载/渲染作业，调用方须在租约结束时释放引用；当前没有生产队列或缓存管理器。

四项 CPU 测试实际通过：所有参数 detached 且 storage 独立，源参数/背景/配置/元数据修改不改变快照；第二在途请求拒绝且异常后槽可再使用；共享锁内 writer 将 4 点扩到 8 点并推进本地 epoch 后，捕获一致的 8 点/epoch=1，再写原模型不改变快照；真实 torch.save/load 对拍及磁盘张量篡改拒绝。此并发反例是 CPU 可控 writer，不是已集成的异步 Provider 或训练线程。

GPU 小检在捕获后，实际原位修改源模型六类参数、背景、active SH 和 pipe；快照摘要不变，且修改后的源模型渲染最大 RGB 变化为 0.9667055010795593，排除“根本没有改变原模型”的空验证。随后由落盘状态重建独立 GPU 渲染字段，三帧逐像素差均为 0。源模型一直保留在 GPU，以实测源状态与恢复状态同时驻留的最小代价。

## 成本实测与字节账本

下表采用最终代码复核运行 `output/s6/tmr_r3a_delivery/verification_run/results_gpu.json`。原首次 GPU 运行仍完整保存在交付目录根下；补充失败路径资源落盘后，才用新子目录重跑最小检查，未覆盖首轮原始记录。这是单次小检耗时，不是分位数或稳定吞吐。

| 项目 | 最终复核测得值 |
|---|---:|
| 共享锁等待 | 50.138 ms（人为 50 ms 占锁） |
| 复制前 CUDA 同步 | 0.071 ms |
| 直接 GPU→CPU 复制 | 34.884 ms |
| 复制后 CUDA 同步 | 0.021 ms |
| 总持锁 | 35.088 ms |
| 锁外状态校验（包含一次摘要） | 82.198 ms |
| 单独摘要计算 | 54.034 ms |
| 保存（含校验/摘要/序列化） | 192.456 ms |
| 重载（含校验/摘要） | 157.913 ms |
| 重建 GPU 渲染输入及同步 | 83.017 ms |
| 首次 warmup 渲染 | 56.817 ms |
| 原模型三帧渲染 | 4.955 / 3.170 / 3.193 ms |
| 重载模型三帧渲染 | 4.997 / 3.764 / 2.989 ms |
| 单份 CPU 快照张量 | 67533820 字节（64.405 MiB） |
| 保存文件 | 67537721 字节 |
| 同一作业的捕获/重载两种 CPU 表示合计 | 135067640 字节（128.811 MiB） |
| 进程 RSS 观测峰（5 ms 轮询） | 918728704 字节（876.168 MiB） |
| CUDA allocated 峰 | 257221120 字节（245.305 MiB） |
| CUDA reserved 峰 | 270532608 字节（258.000 MiB） |
| 整卡占用观测峰 | 750 / 6144 MiB，23 条样本，请求 50 ms 间隔 |

渲染耗时含 Python 包装、CUDA 完成同步和返回 RGB→CPU，PSNR 计算在其后单列于输出逻辑，不是纯 kernel 时间。保存测的是 `torch.save` 关闭文件后的墙钟，未执行 fsync，不能称持久化延迟。锁等待采用受控占锁，仅验证可测性；同步前没有真实训练积压，不能预测生产同步等待。第一次运行持锁 33.335 ms、D2H 33.052 ms，三帧差同为 0，整卡采样峰同为 750 MiB；不利用两次运行估计分布。

`resources.stages` 分列各边界 RSS/CUDA allocated/reserved，原始 `rss_5ms.csv`、`whole_card_50ms.csv` 保留。整卡采样包括桌面和当前进程，采样间的瞬时峰可能遗漏，它只是观测下界，不能替代 CUDA 分配器峰或称精确整卡峰。这里没有训练 optimizer、梯度、FAST-LIVO2、ROS/live 消息或训练中间张量，因此仅证明当前只读负载未 OOM，**完整 6 GB 在线训练复制可行性仍未验证**。

同一单在途作业为了对比摘要，暂时保留了捕获和重载两份 CPU 表示，已把两者字节相加；不是两个快照请求或队列扩容，也没有宣称总内存只有单份 64.405 MiB。三相机 RGB 和 CPU checkpoint 读取、hash 临时字节、库/allocator 内存另进入 RSS。结束后的 RSS 不等于完全回到开工值，当前未做长期释放验收，也不改变 R1 的完整默认资源有界不足。生产集成可减少重复校验/暂存，但需另做正确性与成本复核，当前没有把这些测量开销删除。

## 命令、交付与停止点

实际依次运行 CPU 小检、首轮 GPU 小检及最终代码 GPU 复核，退出码均为 0；每次 CPU 四项测试通过，两个 GPU 运行的三图对拍通过。首个沙箱内 `nvidia-smi` 退出 9（驱动不可见），按权限机制在沙箱外读取成功，然后获批执行最小 GPU 检查；没有把沙箱设备可见性问题记为实现失败。命令、权限和输出登记见 `commands.json`，最终复核原始控制台见 `verification_run/console.log`。

最终复核命令为：

```bash
conda run --no-capture-output -n gs_env python -B scripts/test_tmr_r3a.py --gpu --out output/s6/tmr_r3a_delivery/verification_run
```

交付目录包括 baseline、两轮实际 GPU 结果/输入 manifest/快照/资源原始采样、CPU 结果、命令登记、语法/差异/补丁应用检查、文件 manifest 和 `tmr_r3a.patch`。不把未跟踪新文件的空 `git diff` 当作完整补丁检查；补丁以 `/dev/null → 新文件` 生成，并在独立临时目录实际应用后核 hash。源码依赖是否保持开工 hash 也独立登记。

真实 `map_epoch` 推进、cloud/RGB 序号、源时间/发布进度都没有从旧 checkpoint 恢复；快照中的 epoch=0 只是离线本地标签，缺失水位显式为 null，不能充当严格源因果边界。本小检没有 first/exit/final 三元指标、逐支持域覆盖、实际 Provider 扩图 GPU 并发或 GPU optimizer 并发；只验证捕获 helper 的共享锁契约，所有写入方真正共用同一锁仍待 R3b。没有执行持锁整批后备，因为当前复制没有失败。今后出现单份复制 OOM 应停止并保留失败/资源证据，不自动扩大队列或进入 live；当前 harness 在失败时同样落盘资源摘要。

本轮到此停止，由 Planner 根据小检证据安排独立复审与 R3b，不自动推进。论文证据更新：无，未形成新方法或服务结论。
