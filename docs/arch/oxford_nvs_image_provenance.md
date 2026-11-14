# Oxford NVS 图像来源：几何与光度分开判断

## 已证实

[官方 Image Processing wiki](https://github.com/ori-drs/oxford_spires_dataset/wiki/Image-Processing) 明确说明 bag 中为 raw 图像，数据集另提供 processed 图像；官方提供 [raw_image_pipeline](https://github.com/ori-drs/raw_image_pipeline)，可对白平衡、gamma、渐晕等处理。wiki 示例输入正是 `cam0/debayered/image/compressed`，示例开白平衡，关闭 debayer、flip、color calibration、gamma、vignetting、color enhancer 和 undistortion。**这是示例配置，不是已证明的 NVS 生产配置。** pipeline 支持 180° flip、逐图白平衡、BGR 3×3 加偏置、gamma、渐晕与去畸变；支持不等于生成该包时实际启用。曝光采集设置及后处理曝光操作在已查材料中未找到，不能认定存在或不存在。

官方 [SfM 脚本](https://github.com/ori-drs/oxford_spires_dataset/blob/main/scripts/reconstruction_benchmark/sfm.py) 对 image 文件夹以每文件夹一个 `OPENCV_FISHEYE` 相机做特征匹配、mapper 与全局 bundle adjustment（含主点优化），再执行 `colmap image_undistorter`；[重建入口](https://github.com/ori-drs/oxford_spires_dataset/blob/main/scripts/reconstruction_benchmark/main.py) 将 dense 相机与图像组织为 undistorted Nerfstudio 输入。当前入口 `max_image_size=-1`，但不能据此追认历史 NVS 包的实际生成版本、缩放或裁剪。COLMAP 去畸变可改变输出 K、有效视野和尺寸；所查脚本没有单独的旋转命令，无法证明上游未旋转。官方 [NVS 脚本](https://github.com/ori-drs/oxford_spires_dataset/blob/main/scripts/reconstruction_benchmark/nvs_benchmark.py) 下载现成 ZIP 并对其中 transforms 训练评测，不生成图像，故不能从它恢复包的完整生产链。

本地 `assets/nvs/nvs_keble_04/transforms_train.json` 首帧是 cam0、时间 1710256664.928854835，PINHOLE 输出 1000×534，K=(268.0216457,267.8285318,496.0181176,275.8936746)。这证明该实际产物含其自身每帧相机参数，不能推定是当前脚本默认参数生成。`assets/downloads/sensor.yaml` 是原鱼眼标定；[Sensors wiki](https://github.com/ori-drs/oxford_spires_dataset/wiki/Sensors) 将 `configs/sensor.yaml` 追溯到 2024-03-19 Kalibr/DiffCal 主标定，鱼眼为 equidistant/OpenCV fisheye。COLMAP BA 优化得到另一组内参，而 NVS JSON 又是去畸变输出相机；两者物理角色可区分，**该 NVS 包对应的源码 commit、精确校准输入及生成配置尚不可确知**。本地 `transforms_colmap.json` 的对应原图相机参数可按同一 UID 查询，不能将首条 cam2 误当 cam0。

## 推断和待查

已记录的 raw 首帧对同 UID 官方图重采样 PSNR 18.40 dB 是观测到的光度差；官方提供白平衡等处理使其成为合理候选，但还无法归因到任何具体操作。两套内参、输出视域和重采样也可能影响对齐；低 PSNR 既不能证明几何错，也不能证明几何正确。需要生产时 pipeline 版本、启用模块及参数、输入图来源、COLMAP 版本及 sparse 模型/相机参数、undistorter 选项和包制作脚本，才能复现精确图像；是否有 per-frame 自动曝光/白平衡、旋转裁剪或 JPEG 重编码也待这些证据确认。

官方 SfM 对其 image 文件夹做联合匹配和 BA，导出 COLMAP 位姿；这类离线解依赖输入集合，不是逐帧在线估计。[官方 NVS 脚本](https://github.com/ori-drs/oxford_spires_dataset/blob/main/scripts/reconstruction_benchmark/nvs_benchmark.py) 的 train/fraction 和 train_eval/filename 是在既成图像与位姿上选择评估。当前材料尚未证明此具体包的 BA 是否包括 lawn、各 test 或未来帧，也未证明两集合的共同坐标和到 TLS 的关系；不可将其 pose 当因果在线输入。训练段独立约束的坐标映射仍须另行验证。

## 对执行门的影响

当前没有足够证据按官方 NVS 生产参数复现完整色彩链，不建议凭 test 图拟合颜色或调整 K。在线图可继续用 raw 同帧与已冻结传感器标定构造 virtual 输入；官方测试图使用其 JSON 中实际 PINHOLE K 投到同一射线域。两路各自九条解析射线、像素中心和有效域及独立的真实坐标链须通过原 GPU 几何门：仅凭数学往返无法证明两套标定描述同一物理射线。若几何链通过，未知光度处理应作为跨域颜色及 PSNR/SSIM/LPIPS 可比性限制单独报告，不能因为色偏而封锁与光度无关的前端定位或一概认定 TLS 不可评估；不能把已有单帧色差结论升级为光度等价。
