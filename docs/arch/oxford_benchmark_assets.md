# Oxford Spires Keble-04：公开资产及探针

官方 [NVS README](https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/blob/main/novel_view_synthesis_benchmark/README.md) 定义 Keble-04 前段 quad 训练及序列内、同次采集后段 lawn 序列外测试。官方多相机、原分辨率、完整训练轨迹与本实验单 cam0、320×240、前缀140s不相同。数据许可 CC BY-NC-SA 4.0，保存版本与署名。

公开资产以 `https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/resolve/main/` 为文件前缀：

- `sequences/2024-03-12-keble-college-04/raw/rosbag/1710256650_2024-03-12-15-17-31_0.bag`：官方历史目录列 9.47 GB，约 8.82 GiB；第二片 `_15-26-05_1.bag` 3.89 GB，前缀140秒暂不假设需要，先查首片覆盖。[目录](https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/tree/ae62d14692a80ce7cec795db7976d7e4342d7dc8/sequences/2024-03-12-keble-college-04/raw/rosbag)。
- `ground_truth_map/keble-college/merged-cloud-1cm.pcd`：[官方 1.55 GB](https://huggingface.co/datasets/ori-drs/oxford_spires_dataset/blob/main/ground_truth_map/keble-college/merged-cloud-1cm.pcd)，约 1.44 GiB；未见可独立下载的官方裁区。裁出的文件及临时副本另计。
- `sequences/2024-03-12-keble-college-04/processed/trajectory/gt-tum.txt`：遵循官方结构的候选路径，下载前 HEAD 验证存在性、大小；实际 pose/时间范围待查。标定小文本为 [configs/sensor.yaml](https://github.com/ori-drs/oxford_spires_dataset/blob/main/configs/sensor.yaml)，前端参考官方 FAST-LIVO2 `config-used-OSD`。
- NVS 位于 `novel_view_synthesis_benchmark/training_data/`，官方脚本使用 `nvs*`，需先查实际 Keble ZIP 名称、字节和条目，不能假设名称或全量下载。公共目录 API `https://huggingface.co/api/datasets/ori-drs/oxford_spires_dataset/tree/main/novel_view_synthesis_benchmark/training_data?recursive=true&expand=true`；文件用上述 resolve URL 做 HEAD，记录重定向、真实 Content-Length 和版本。当前 Web/API 查询不可达、本机网络沙箱拒绝连接；这不是文件不存在的证据。

Coder 应在获准网络环境只读查询 API/HEAD，定位 Keble ZIP，使用成熟 ZIP range 读取器读取尾部中央目录，检查响应是否返回 206、Content-Range 和可靠版本；选择读取 `transforms_train.json`、`transforms_train_eval.json` 等小文本，再按官方 split、cam0、源时刻冻结 in/out 身份后按 ZIP entry range 取对应图片，记录下载峰值与输出清单。若服务不支持 range 或 ZIP 压缩布局不允许，则按 HEAD/中央目录报告完整 ZIP 的真实大小及临时峰值；大于预算时止于该资产并交 Planner 决策，不自动下全包或降低测试集。未核出条目、是否支持选择读取及真实大小，不能算出 NVS 最小字节。

模型/渲染目录须同样通过公开 API 查；README 和脚本只明确输入与重新训练，并未证明可下载官方 Splatfacto checkpoint 或渲染图。若无可用同视角 RGB，保留发表数字作为原协议背景，同分辨率对照需另做，不得凭空声称比较。

必要预算：8.82 + 1.44 + NVS 下载及解压峰值 + 派生、缓存、源码副本、checkpoint 和日志 ≤14 GiB；名义余量约 3.74 GiB，所有数应由 HEAD 精确字节、可用空间及峰值复核。数据资产/相机 pose 的官方坐标系、COLMAP 是否联合全序列 BA、评估 GT 到训练地图的独立转换尚待读取 transforms/官方生成代码后核实；不在测试集拟合对齐。无新下载、清理或迁移。
