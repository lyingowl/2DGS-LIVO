# FRONT-MOTION-R1 复算

本轮沿用 FRONT-MASK-R2 的前端取证副本。独立新目录下重新构建 front_replay，以 Dynamic03.bag 生成同帧 HOG regions.txt，沿用 R2 run.sh 仅回放 Dboth，输出为 Dynamic03.<attempt>/Dboth/state.txt、ws/src/fast_livo/Log/projected.txt。CPU，源数据与构建环境见前轮报告。预训练掩膜权重及开发数据取自本机 output/graduation/front_mask_r2。以下命令在仓库根目录运行。

```bash
r=output/graduation/front_motion_r1
dev=output/graduation/front_mask_r2
data=/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets
source /opt/ros/noetic/setup.bash
python3 scripts/front_mask_r2/frames.py "$r" "$data/Dynamic03.bag"
python3 scripts/front_motion_r1/history.py "$dev/samples.json" "$data/Dynamic01.bag" "$r/history01"
python3 scripts/front_motion_r1/history.py "$r/samples.json" "$data/Dynamic03.bag" "$r/history03"
/home/zcyf/anaconda3/envs/comfyui/bin/python scripts/front_mask_r2/masks.py "$dev/lraspp.pth" "$r/frames" "$r/samples.json" "$r/masks"
python3 scripts/front_motion_r1/blind.py "$r"
python3 scripts/front_motion_r1/motion.py "$dev" "$r/history01" "$dev/masks" "$r/motion01"
python3 scripts/front_motion_r1/motion.py "$r" "$r/history03" "$r/masks" "$r/motion03"
python3 scripts/front_motion_r1/score.py "$r"
```

盲判图只显示当前投影点、局部放大、深度及两边的时间邻帧。算法可用输入只含当前图像、当前已到达的对齐深度、第三个此前 RGB 和同帧语义掩膜。人工判读辅助的未来帧未送入算法。
