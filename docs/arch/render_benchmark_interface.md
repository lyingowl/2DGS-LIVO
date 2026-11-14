# R0-F：TB-1 终点纯渲染测速接口

实现落点建议根工作树 `scripts/benchmark_terminal_render.py`，CPU 定点测试 `scripts/test_benchmark_terminal_render.py`；结果单独写 `output/` 下新目录。冻结源码和 checkpoint 只读，不改训练、渲染实现或既有评估脚本。以 `output/stage_sota/gs_a6/source/repo` 作为运行时源码根，并在导入 renderer/scene/utils 前显式放到 `sys.path` 首位，防止导入根工作树的不同版本。

输入固定为 `output/stage_sota/gs_a6/runs/Q_clean/attempts/20261106T110636Z_a6_qc/a6_qc/terminal_checkpoint/terminal_004462.pth` 和 `output/s6/tmr_preflight/kf_e_execution_prepare/reference/fixed40_eval_manifest.json`。按同版 `scripts/gs_a6_eval.py:180–220`：`torch.load(..., map_location='cuda', weights_only=False)`，`GaussianModel(sh_degree=3).restore(model_args, _args_defaults())`，`_pipe()`，黑背景，`terminal_eval.load_manifest(..., verify_images=True)`、`build_cameras(..., device='cuda')`，`render(cam, gaussians, pipe, background, scaling_modifier=1.0)`。相机函数使用 manifest 的完整 fx/fy/cx/cy、w2c、尺寸，不重新生成或居中 K。启动前验证恰好 40 个不同身份、checkpoint 迭代数及相机顺序；模型和全部相机先加载完成，不计入 render FPS。

无需导入或运行 `gs_a6_eval.main`：其 `main` 包含评分和写图；只引用同版 `utils.terminal_eval` 及 `scripts/gs_q1_render_quality.py` 的 `_args_defaults`、`_pipe`（后者有 main guard），并延迟 GPU 导入到实际运行路径。注意 `restore()` 自身调用 `training_setup()` 并加载 optimizer state：这是既有恢复链的初始化开销，允许在计时外执行；测速路径不得调用 optimizer `step`/`zero_grad`、训练或 backward，不能用“无 optimizer 实例”作为测试前提。

在 `torch.inference_mode()` 中，按固定顺序先渲染前 5 帧预热并同步，排除预热所有计数和时间；随后 3 遍 fixed40，共 **120 次**。每次 render 的 CUDA event 紧贴调用前后，完成后同步读取，用事件耗时统计逐帧 p50/p95、总 120 / 事件耗时总秒；另以 host 单调时钟在每次调用前同步、调用后同步，报告逐帧 p50/p95 和 120 / host 同步耗时总秒，明确包含 Python 调度和同步。不要将两套耗时相加，也不要以 p50 倒数冒充总体 FPS。事件只覆盖当前流所包含的工作；若 renderer 使用其他流，先核实同步关系再解释结果。

预加载、预热、指标计算和图像读写均不在上述 render 区间。需要输出或验证图像时，D2H 和写图分别用同步 host 计时，单独报告次数与秒数；也可完全不写图并记录未测。记录 checkpoint、40 身份、GPU/软件版本、分辨率、每帧 pass/ordinal、事件和 host 时长、总帧/总秒、异常与完成状态。重置 CUDA peak memory stats 的时点及 `torch.cuda.max_memory_allocated()` 字节数单列为进程 PyTorch peak_alloc，不能称整卡峰值；整卡监测由独立工具采样并报告采样周期、监测区间及峰值，未采样则标未测。包含 warmup 或模型加载的显存峰值口径必须写清楚。

GPU 执行预算 ≤60 秒；设置可检查的截止时间并安全结束，若未完成 120 帧则记录实际帧数与超时，不能报告完整 fixed40 结果。渲染 FPS、D01 输入约 20 Hz 的端到端跟随能力、有效 optimizer events/s 是三个独立量，互不替换。

CPU 测试以注入假 renderer、计时器和同步器的纯调度/汇总函数验证：5 次预热加 120 次计时恰为 125 次调用，预热不入统计；每轮 40 身份各一次、分母 120，缺帧/重复/超时不可标完成；手算可控时长检查事件与 host 的总帧/总秒、p50/p95，D2H/写图不混入；mock optimizer step/zero_grad 与 backward 为失败哨兵，确认测量循环不调用它们。检查模块导入不会执行 main、加载 checkpoint 或启动 CUDA。GPU 实测由 Coder 在 CPU 测试通过后按本轮授权执行。
