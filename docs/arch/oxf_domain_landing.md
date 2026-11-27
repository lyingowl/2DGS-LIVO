# OXF-DOMAIN Architect 落点

**接口与隔离。** 独立于 OXF-GATE，从当前测量版本只读输入：128 个保存 PNG、逐帧原成绩与官方 GT；87 个实际 gradient camera；global8 raw bag 的精确 source UID、已审 Sim3 与 virtual320 map（699 系 raw K、integer OpenCV）。入口建议为 `cross_dataset/oxford_spires/` 内一个命名的只读 CPU 诊断模块/脚本，复用已有解码、映射及评测功能；仅写 `output/cross_dataset/oxford_spires/diagnostics/oxf_domain/` 派生表与图和共同报告。不得修改模型、位姿、原图、原指标或 ROI，不修改任何训练入口与冻结 `output/stage_sota/gs_a6/source/repo`；不因缺文件取近邻或下载。输入清单须记录实际路径、UID 和缺因，128 原分母与配对 n 分列。

**可执行合同。** 先做 128 UID 精确覆盖与本地解码，并按训练 source 排序取首/中/末三个实际 UID，raw virtual 对保存训练输入满足 uint8 最大差 ≤2、归一化平均绝对差 ≤0.25/255；不符即停配对归因并交差异。固定相同 saved PNG 对 official GT 重算 CPU PSNR/strict SSIM，PSNR 与原浮点结果差 ≤0.01 dB，再对同 UID raw virtual 做配对；保留全 128、in 23/out 105 及缺 raw 的真实分母，按卡中 ≥3、<1、1–3 dB 和 SSIM 方向报告。LPIPS 仅在既有依赖与 cache 可用时执行，不下载。逐帧记录近黑 `maxRGB < 8/255` 的面积和原 full SSE 份额，分母 76800；不把 proxy 当 alpha 或 sky。

**视角与检查。** 按已审 Sim3 在 metric world 对 87 gradient→128 test 逐帧计算 nearest distance、min angle、nearest 相机 angle，联合覆盖须同一 train j 同时满足 ≤10 m、≤30°。输出连续 Spearman、实际分母及预定 15/30/60°、2/5/10 m bins，区分消费 cutoff 的 in 15/8 与末 gradient 的 13/10；不改变评分 mask。对精确 UID join、缺失传播、同一 j 联合条件、固定预测、阈值/分母与 CPU PSNR 对应做小型 CPU fixture。单次诊断 ≤20 min、输出 ≤100 MiB、两卡实施验证总 ≤45 min，超限交 partial。

**代码健康。** 本卡不新增训练 CLI 或生产状态；诊断新脚本以 OXF-DOMAIN 命名并由实验记录引用。root 2026-11-17 基线 `training()` 3109 行、241 flags、scripts 379；轮末由 Architect 复测并检查新增脚本归属。测量版本和原 A6 保持只读。
