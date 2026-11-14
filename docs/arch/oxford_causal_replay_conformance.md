# Oxford 因果 replay 定点符合性审查

**训练输入尚未就绪，不启动唯一 GPU 训练。** global 8 派生保留且已完成；不需要重跑 frontend。当前 emitter 的方向符合复用原 provider/LatestK4 的决定，但实际命令的治理前置和 READY/水位未闭合。科学评测入口另未实现，不能把训练模板当完整 O-2。

## 必修：实际命令不能启动

`governance/train_causal.sh` 启用 `--tmr_stop_gate`、`--tmr_submit_ledger`，没有 `--tmr_r3_manifest`；A6 `train_slam.py:3898` 要求 R3+R4，会直接退出，submit ledger 和 terminal snapshot 也要求 R3。生成与本次 Oxford 数据及真实输入对应的有效 R3 配置、治理路径和完整命令，不复用 D01 语义。现 `release_plan.json` 缺 `first_remaining_progress_sec`，`train_slam.py:4984` 必需读取该字段；须由真实 READY/释放状态产生，不能臆造。`ready.json` 的 prepared 标记是准备状态，不是运行时 READY；须记录 provider bootstrap、首相机、真实 READY 和与 emitter 同一时基的起点。

## 必修：保持 140/160/170 合同和真实水位

`bridge.start()` 在 `CameraProvider`、`PointCloudProvider` 构建及真实 READY 之前已开始释放；可能在初始化期间消费、淘汰或提前推进。使用真实 bootstrap prefix 后暂停，两个 provider 实际就绪并记录 READY，再释放余下事件，记录释放位置、source watermark 与相对壁钟；不得事先创建 READY 或假报水位。保持记录的处理壁钟间隔，不压缩回放。实际全事件 span **162.702s**、source span **140.348s**，release plan 的 `recorded_wall_span_sec=140.098...` 实际是 global8 source elapsed，并非 replay 壁钟跨度。应以真实 prefix/READY 后剩余跨度计算可达性；若 ready+160 截止时目标源水位仍未达到，如实记未达，不延长预算或靠 `timeout 180` 冒充硬 170。硬 170 须从真实 READY 有效约束进程组及收尾，区分已提交工作、完成水位和超时结果；不可把源秒与墙钟 deadline 混为一谈。

## 接入与证据边界

`utils/causal_replay.py` 对 cloud 从 `oxford_reference_ns` 取得 source 时间，保留 publication，按记录处理壁钟排序；image 为 virtual320 和 T_cw，不做二次 warp/外参。`train_slam.py:4232` 将 emitter 接真实 keyframe queue、LatestCloudQueue，并构建原在线 CameraProvider/PointCloudProvider；CPU 日志覆盖真实 CameraProvider 与 LatestK4 队列。实际 PointCloudProvider+CUDA 在唯一训练中核，不再额外开 CPU 整轮或 GPU 臂。接受的因果口径是记录处理壁钟释放，严格统一接收入口 monotonic 未保存，不能声称逐包原序或复现前后端并发。

目前 `_load()` 在启动时读取并驻留所有图像和云数组，不是轻量 metadata/events index；虽未将未来数据直接交 provider，内存与预读取不符合有界薄接入。只加载排序字段及路径，事件到释放时读取 payload，继续保持原文件只读，不全量复制或重压。keyframe 队列满时 emitter 现等待而 live bridge 会 drop，可能改变释放时间和选择；按已定真实 provider 契约明确队列满行为与记录，禁止无界回压把真实 release 时间悄悄延后。对源水位和队列释放进行针对性 CPU 测试即可。

inventory 的 **2582 keyframes + 1461 clouds = 4043** 是完成后 manifest/目录实际数；bridge status 的 **2581** 是结束时并发最后一帧落盘前 snapshot，两者按时点报告，不将其误判为文件损坏。原 replay 已保留，轻量索引避免全量复制，14 GiB 总额及 512 MiB checkpoint/eval 预留仍生效。

训练前还需准备实际 128 图、坐标链、深度与 FPS 的独立评测入口及治理，详见 `oxford_scientific_eval_handoff.md`。此审只判断输入和预算实现，不替代科学独审；修复后静态/定点 CPU 复核，不追加 frontend 回放或新 GPU 臂。

### 最短 READY 接口

emitter 按原记录壁钟释放最小 bootstrap prefix，直至真实首个合格 cloud 与首个 train camera 已分别被原 provider 消费且初始化完成，然后冻结后续释放；从已释放 prefix 的真实源进度确定 `first_remaining_progress_sec`，在实际 READY 时原子写运行时 marker 并绑定现有 R3/R4 deadline，随后以原记录的相对时间继续余下事件。记录 prefix 末位置、下一待释放事件和真实两域时间，不以准备文件充当 READY，也不重放 prefix。具体 prefix 来源和水位按实际消费事实确定；仅启动前的静态计划不能充当该事实。

ready+160 和 hard+170 是严格上限，source140 仍为原目标，不是必须预先证明可达才允许启动的新增门。保持 1× 记录间隔；若本次时序在截止时未达完整 source140，但已有有效观测，正常结束并报告真实已达水位和 partial/未完成，不压缩时间、不延预算、不补跑。
