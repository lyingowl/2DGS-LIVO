# CROSS-D1 有限返修响应（CPU-only，一次）

- 实际执行者：Coder（`opencode-go/deepseek-v4.1-flash`，session `ses_e315c24a3ffeMB5YfvbauOgP0g`）
- UTC：2026-11-12T08:38Z（收口时点；以 `status.json.updated_utc` 为准）
- 触发：`docs/graduation/cross_d1_review_codex.md`，裁定 **REQUEST_CHANGES**、前端启动停止门 **FAIL**
- 边界：未运行任何 ROS 节点/rosbag play/FAST-LIVO/整段离线状态生成/CUDA/GPU/训练/后台任务；未下载/安装；未计算普通内容 hash；未复跑 128 面板或大 TLS；未改 review/plan/progress/audit/门；未 Git 提交。
- 结论：逐项口径已修，**仍不是科学 PASS**；主 Planner 交原 Reviewer 定点关闭。

## 1. P1 相机 PSNR 量纲与“射线不一致”结论

| 项 | 修复 |
|---|---|
| 代码 | `cross_dataset/oxford_spires/offline_fixtures.py::psnr(a,b,peak=255.0)`：峰值显式，MSE=0 返回 `+inf`；docstring 明示旧版漏 `20log10(255)` |
| 原记录 | `offline_fixtures.json` **原样保留**（含负值），不覆盖、不追认正确 |
| 勘误 | 新增 `offline_fixtures_errata.json`：修正 offset `+48.13080361 dB`，给出 sensor.yaml **18.39858950 dB**、官方 FAST-LIVO 相机文件 **18.57777547 dB**、`np.roll` 参考 **25.93522780 dB**；MAE 22.83/22.45 保持 0–255 强度单位；roll 注明一列绕回、非严格平移上界 |
| 定点例（独立，仅新例，不跑 14-fixture） | 255 恒差 = **0 dB**；1 灰度恒差 = **48.13080361 dB**；identity = **+inf**；均通过 |
| 结论口径 | 撤回“已证射线不一致”“不是 1–2 px”“已确定白平衡/曝光处理”；改为 **光度/去畸变/像素坐标链尚未闭合**；交叉图左右存在色偏但轮廓大体对齐，未做特征对应/重投影残差；不得测试集拟合 K/颜色/挑分 |

## 2. P1 测试隔离

- `identity.py` / `test_cpu.py` 只证明**静态名单**与官方元数据成员关系。
- `adapter/virtual_camera_node.py` 只按到达计数 stride 抽帧并发布；`run_frontend.py` 回放整条 cam0；**均不加载 identity_manifest、不按源时间/身份拒绝 test**。
- 判定改为 **NOT_IMPLEMENTED / UNVERIFIED**；因为本轮无 odom/cloud/bootstrap/训练产物，**不声称已发生学习泄漏**。
- 继续任何可能产生彩色地图的前端/GPU 前，必须落实 all-camera 同源身份过滤、bootstrap/颜色来源账、消费者拒绝证据；本轮未实现、未运行。

## 3. P1 真实相机/世界坐标门

- 已如实记录：输入是 bag 内 **debayered CompressedImage/JPEG**（不是需重新 Bayer 解码的 RAW）；adapter 用 OpenCV BGR 解码发布 bgr8，格式链本身合理；源图偏色不能归因 Bayer 顺序。
- 两套标定来源分列：frontend 官方 fork `camera_fisheye.yaml`（fx 699.3743 / fy 698.0469 / k2 +0.000622）与 dataset `sensor.yaml`（698.1692 / 698.5148 / k2 −0.002422）；训练虚拟图用 sensor.yaml，frontend 用 fork 文件，**未互相核准**；去畸变/裁剪/光轴/颜色处理缺可追溯说明。
- 像素中心：`projection.py` 用整数索引+0.5，bilinear/OpenCV remap 按数组索引坐标；数学往返自洽，但**未与最终 renderer 像素中心约定相验**；76800 全落图内只支持当前假设下无越界。
- GL→CV / Sim(3) 仅合成 fixture；**未**得到真实训练共同身份的 COLMAP→米制参考、frontend 世界→TLS scale1、base/IMU/camera 正深度链验收；`gt-tum` 是 TLS 世界的 **base frame**，不能当 IMU 位姿。
- `calibration_contract.json`、整轮 `input_manifest.json`、`protocol.json` **未生成**；报告不再把分项文件称“全门 done/执行前已冻结”，只称对应静态映射/名单及当前参数记录。

## 4. P1 停止门与 No point

- 5 次启动（attempts 080500/081000；diagnostics 081500/081800/082100；diagnostic 标签不豁免）：wall **28.448 / 178.564 / 54.449 / 52.453 / 52.479 s = 366.393 s**；play_rc=0 不代表 LIO 成功。
- 允许 ≤3 次零状态启动 → **超 2 次**；构建 4 次与启动分列；原报告“多出 4 次”已删（不再把一次成功臂额度与失败额度混算）。
- 零状态：无一次 140 s 有状态臂；派生文件空或仅 RGB，**0 odom / 0 cloud / 0 source-state**。
- No point 只保留：`feats_undistort` 空门被观察到、从未发布 LIO odom；单条 scan 60,389 是**预计非空**；CDBG 61802 是 `fromROSMsg` 输入点数，不能排除运行时过滤/切片；`Reset ImuProcess` 位于 `IMU_init` 首次分支，属正常路径。根因未证，三条路径（WAIT/切片、图像积压、IMU 起点/参数、去畸变空输入）保留为待调研假设。
- 每次源码/配置冻结不全：同一副本在多次启动间被修改（CDBG 补丁 mtime 晚于前几次），不能追认每次 attempt 同一实现；仅 commands 在 spawn 前写盘。`status.subprocesses` 旧串为历史命令文本，已移到 `subprocesses_historical`，另立 `process_check` 记录当前核查时点与结果（无 ROS/前端进程；GPU compute apps NONE，仅收尾查询）。

## 5. P2 baseline / TLS / APE / 资源 / 状态

- `baseline_same_ray.py` 与 JSON：`full_res_reproduction_error` 保留为 deprecated，并新增 `cam0_subset_versus_published_aggregate` 与各集合 `cam0_subset_full_res_1000x534` / `cam0_subset_virtual_320x240`；删除“reproduce/proves”口径。
- 报告删除“cam0 更容易”“out 全面更好”；PSNR 与 SSIM 分开陈述（out PSNR 高、out SSIM 低），LPIPS **未测**。
- TLS 预处理 2,335 点/m² 改称 **点数 / XY 包围矩形面积**，非曲面密度/覆盖率；TLS 含官方测量/配准误差。
- 磁盘 12.01 GiB / 空闲 8.23 GiB 标为**收尾盘点**，非持续峰值。
- M3DGR：保留 2787 配对、RMSE 0.145689875 m、scale1/默认 0.01 s；差值与 R0-T 接近但**两个匹配/实现协议不同，未逐配对确认差异唯一来自容差**。
- `protocol_d1_0.json` 增加 `erratum_v1_1`：旧记录“官方结果 1440×1080”是 raw 相机尺寸；实际 NVS 每半 1000×534、面板 2000×534；**旧文本不覆盖**。
- 报告 Reviewer 行由 notrun 改为 **Codex 实际独审 REQUEST_CHANGES / 待定点关闭**，注明 Gemini auth-required 失败；未完整结果也可审失败。

## 6. 保留 gap（未因返修关闭）

1. 前端零状态根因未证；需新授权预算与可区分路径的物理调查。
2. 真实相机/颜色/坐标链、两套标定对应关系、像素中心与 renderer 约定未闭合。
3. 执行级 test 隔离未实现/未验证。
4. 无 checkpoint → 本方法 NVS/TLS 表面/FPS notrun；A4 未关闭。
5. `calibration_contract.json` / `input_manifest.json` / `protocol.json` 缺失。
6. 每次 attempt 的不可变源码/配置快照缺失；build 1–3 原日志被覆盖。
7. baseline LPIPS 未测；官方面板只到 cam0 子集重采样统计。
8. M3DGR 协议差异未逐配对分解。

## 7. 本轮新增/修改产物

- `output/cross_dataset/oxford_spires/offline_fixtures_errata.json`（新）
- `cross_dataset/oxford_spires/offline_fixtures.py`（psnr 峰值显式，历史 JSON 未覆盖）
- `cross_dataset/oxford_spires/offline_fixtures_errata.py`（定点例，仅新例）
- `output/cross_dataset/oxford_spires/eval/official_baseline_same_ray.json`（naming_erratum_v2 + 兼容字段）
- `output/cross_dataset/oxford_spires/geometry/tls_prepare.json`（density_note_v2 + 官方误差说明）
- `output/cross_dataset/oxford_spires/protocol_d1_0.json`（erratum_v1_1）
- `output/cross_dataset/oxford_spires/status.json`（session/phase/review/stop_gate/process_check/task_status）
- `docs/graduation/cross_d1_report.md`（口径修正 + 审查接入）
- 本文件

## 8. 原返修漏项补齐（同轮定点关闭，2026-11-12T08:42:06Z UTC）

前一轮返修被指出只改 JSON/未改生成器与部分措辞，本轮仅补齐以下 4 项，无评分/ROS/GPU/下载/hash：

1. `docs/graduation/cross_d1_report.md` §9 尚缺第 2 项：将“本轮已证不一致”改为 **几何与光度均尚未验证**，保留“不得测试集拟合”。
2. `cross_dataset/oxford_spires/offline_fixtures.py` 顶部 docstring：改为 **只比较光度差**；明确“不 validate/refute 同光轴”，几何需特征对应/边缘重投影/有据去畸变来源独立验证。
3. `cross_dataset/oxford_spires/baseline_same_ray.py` **生成器本身**已改：docstring 改为 cam0 subset vs published aggregate；schema 升为 v2；输出新增 `naming_erratum_v2`、`cam0_subset_versus_published_aggregate`、`sets.*.cam0_subset_full_res_1000x534` / `cam0_subset_virtual_320x240`；旧 `full_res_reproduction_error`/`full_res` 保留并明确 deprecated；打印改为 "cam0 subset vs published aggregate (NOT a reproduction error)"。重新运行会生成同结构勘误，不再依赖手改 JSON。仅 `py_compile` 静态校验，未运行 128 面板。
4. `offline_fixtures_errata.py` identity 的 `value_db` 写为字符串 `"+inf"`（计算侧仍判 `math.isinf`），写盘 `json.dumps(..., allow_nan=False)`；已重生成 `offline_fixtures_errata.json`，无 `Infinity` 非标准 token。

以实际 source 为准：`offline_fixtures.py`、`baseline_same_ray.py`、`offline_fixtures_errata.py` 与对应 JSON；`status.json.updated_utc` 为本轮时点。仍不是科学 PASS，不改 review/plan/progress，不再申请新臂。
