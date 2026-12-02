# FRONT-DYN-R1 前端落点

仅编辑独立 FAST-LIVO2 源码工作副本。保留原树本地修改的 diff 及源码备份。实验导出、发布与前景门均默认关闭。视觉门置于构建测量向量之前，激光门置于降采样后、构建点面匹配之前。研究库保留源码差异和复算入口，原始包、日志、构建产物放在忽略区。2DGS 核心无接口变更。

## 结案检查

ok。代码指标前后核对，train_slam.py 7544 行，training() 3059 行，278 flags；scene、ros_bridge、replay_bridge 和冻结 A6 无改动。实验代码仅在前端副本生效，诊断脚本在 scripts/front_dyn_r1。front/trace、regions 均默认空，publish、visual、laser 均默认关闭。首次构建错误及发布修正前后的证据分别保留。

仓库链接检查剩余 5 个历史 output/s6 外置卷引用，与本轮新增链接无关。归档卷“新加卷”未挂载，保持历史指向。
