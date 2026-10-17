#!/bin/bash
# PAIR-LIVE reference capture wrapper.
#
# Real ROS transport + the production bridge/ATS, CPU-only.  The reviewer must
# approve the wiring before this is run for PAIR-LIVE-2.  This script never
# starts FAST-LIVO2, training, or any GPU path.
set -euo pipefail
cd /home/zcyf/Project/2d-gaussian-splatting

# CPU-only.  Empty is deliberate; torch must not see a device.
export CUDA_VISIBLE_DEVICES=

set +u
source /opt/ros/noetic/setup.bash
set -u
source /home/zcyf/anaconda3/etc/profile.d/conda.sh
conda activate gs_env
# gs_env has torch but not rospy; ROS noetic supplies rospy/message_filters.
export PYTHONPATH="/opt/ros/noetic/lib/python3/dist-packages:${PYTHONPATH:-}"

exec python -B scripts/tm_pair_live_capture.py "$@"
