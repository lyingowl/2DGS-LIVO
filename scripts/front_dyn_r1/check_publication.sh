#!/usr/bin/env bash
# Post-experiment transport check on four seconds of the same native bag.
set -eo pipefail
root=$1
bag=$2
source "$root/ws/devel/setup.bash"
export ROS_MASTER_URI=http://127.0.0.1:17350 ROS_IP=127.0.0.1
check=$(mktemp -d "$root/publication.XXXXXX")
export ROS_HOME="$check/ros" ROS_LOG_DIR="$check/ros/log"
mkdir -p "$ROS_LOG_DIR"
pids=()
cleanup() {
    for ((i=${#pids[@]}-1; i>=0; --i)); do kill -TERM -- "-${pids[i]}" 2>/dev/null || true; done
    for pid in "${pids[@]}"; do wait "$pid" || true; done
}
trap cleanup EXIT
if rosparam list >/dev/null 2>&1; then exit 1; fi
setsid roscore -p 17350 > "$check/master.log" 2>&1 &
pids+=("$!")
for i in {1..30}; do rosparam list >/dev/null 2>&1 && break; sleep .25; done
rosparam load "$root/ws/src/fast_livo/config/m3dgr_mid360.yaml"
rosparam load "$root/ws/src/fast_livo/config/camera_pinhole_m3dgr.yaml" /laserMapping
rosparam set /front "{publish: true, trace: '$check/state.txt'}"
rosparam set /vio/outlier_threshold 150
setsid rosrun image_transport republish compressed in:=/camera/color/image_raw raw out:=/camera/color/image_raw > "$check/image.log" 2>&1 &
pids+=("$!")
setsid "$root/ws/devel/lib/fast_livo/fastlivo_mapping" > "$check/node.log" 2>&1 &
pids+=("$!")
setsid python3 -u - "$check/messages.txt" > "$check/sub.log" 2>&1 <<'PY' &
import sys, rospy
from nav_msgs.msg import Odometry
out=open(sys.argv[1], 'x', buffering=1)
def receive(msg):
    p, q = msg.pose.pose.position, msg.pose.pose.orientation
    print(msg.header.stamp.to_nsec(), p.x,p.y,p.z,q.x,q.y,q.z,q.w, file=out)
rospy.init_node('publication_audit')
rospy.Subscriber('/aft_mapped_to_init', Odometry, receive, queue_size=1000)
rospy.spin()
PY
pids+=("$!")
for i in {1..30}; do
    rostopic info /aft_mapped_to_init 2>/dev/null | grep -q /publication_audit && break
    sleep .25
done
rosbag play -d 1 -u 4 "$bag" --topics /camera/color/image_raw/compressed /livox/mid360/lidar /livox/mid360/imu > "$check/play.log" 2>&1
sleep 1
python3 - "$check" <<'PY'
import sys
from pathlib import Path
import numpy as np
root=Path(sys.argv[1])
states={int(s[13]):np.array(s[1:8],float) for line in (root/'state.txt').open() if (s:=line.split())[8]=='V'}
wire=[row.split() for row in (root/'messages.txt').open()]
stamps=[int(row[0]) for row in wire]
assert len(wire)>10 and all(a<b for a,b in zip(stamps,stamps[1:]))
assert set(stamps)==set(states)
err=max(np.max(np.abs(states[int(row[0])]-np.array(row[1:],float))) for row in wire)
assert err<1e-7
print(f'{len(wire)} VIO posteriors, strictly increasing raw RGB headers, max component error {err:.3g}')
PY
