#!/usr/bin/env bash
# Causal isolated multi-sequence replay runner for FRONT-BASE-R1 (roscore port 17353).
set -eo pipefail

repo="${1:-/home/zcyf/Project/2d-gaussian-splatting}"
root="$repo/output/graduation/front_base_r1"
m3dgr_bags="/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets"
oxford_bag="$repo/output/cross_dataset/oxford_spires/assets/downloads/bag0.bag"
bin="$root/ws/devel/lib/fast_livo/front_replay"
src="$root/ws/src/fast_livo"

source "$root/ws/devel/setup.bash"
export ROS_MASTER_URI="http://127.0.0.1:17353"
export ROS_IP="127.0.0.1"
export ROS_HOME="$root/ros"
export ROS_LOG_DIR="$root/ros/log"
export OMP_NUM_THREADS=4
mkdir -p "$ROS_LOG_DIR"

if rosparam list >/dev/null 2>&1; then
    echo "ERROR: ROS master port 17353 already occupied"
    exit 1
fi

setsid roscore -p 17353 > "$root/master.log" 2>&1 &
master=$!
trap 'kill -TERM -- "-$master" 2>/dev/null || true; wait "$master" || true' EXIT

ready=false
for _ in $(seq 1 40); do
    if rosparam list >/dev/null 2>&1; then
        ready=true
        break
    fi
    sleep 0.25
done
"$ready" || { echo "ERROR: roscore failed to start"; exit 1; }

clear_ns() {
    for ns in /common /vio /lio /imu /time_offset /preprocess /extrin_calib /local_map /uav /publish /evo /dynamic_cleanup /laserMapping /front; do
        rosparam delete "$ns" >/dev/null 2>&1 || true
    done
}

run_arm() {
    local seq="$1" bag="$2" cfg_main="$3" cfg_cam="$4" img_topic="$5" max_dur="$6" tmo="$7"
    local arm="$8" scale="$9" th="${10}" img="${11}" pub="${12}"
    local out="$root/$seq/$arm"
    mkdir -p "$out"
    clear_ns
    rosparam load "$cfg_main" /
    rosparam load "$cfg_cam" /laserMapping
    rosparam set /common/img_en "$img"
    rosparam set /vio/outlier_threshold "$th"
    rosparam set /laserMapping/scale "$scale"
    rosparam set /front "{publish: $pub, visual: false, laser: false, trace: '$out/state.txt', diag_log: '$out/diag.txt', img_bag_topic: '$img_topic', max_duration_sec: $max_dur}"
    rosparam dump "$out/params.yaml"
    echo "$(date -u -Iseconds) [$seq/$arm] start (scale=$scale th=$th img=$img pub=$pub)"
    set +e
    timeout "$tmo" "$bin" "$bag" > "$out/run.log" 2>&1
    local rc=$?
    set -e
    echo "$rc" > "$out/exit_code.txt"
    echo "$(date -u -Iseconds) [$seq/$arm] exit=$rc lines=$(wc -l < "$out/state.txt" 2>/dev/null || echo 0)"
}

for seq in Dynamic01 Dynamic02 Dynamic03; do
    bag="$m3dgr_bags/${seq}.bag"
    cfg_m="$src/config/m3dgr_mid360.yaml"
    cfg_c="$src/config/camera_pinhole_m3dgr.yaml"
    topic="/camera/color/image_raw/compressed"
    run_arm "$seq" "$bag" "$cfg_m" "$cfg_c" "$topic" "400.0" "360" "A_raw"            "0.5" "1000" "1" "false"
    run_arm "$seq" "$bag" "$cfg_m" "$cfg_c" "$topic" "400.0" "360" "B_lio"            "0.5" "1000" "0" "false"
    run_arm "$seq" "$bag" "$cfg_m" "$cfg_c" "$topic" "400.0" "360" "C_th150"          "0.5" "150"  "1" "true"
    run_arm "$seq" "$bag" "$cfg_m" "$cfg_c" "$topic" "400.0" "360" "D_fullres_th1000" "1.0" "1000" "1" "true"
    run_arm "$seq" "$bag" "$cfg_m" "$cfg_c" "$topic" "400.0" "360" "E_fullres_th150"  "1.0" "150"  "1" "true"
done

oxf_m="$src/config/oxford_spires.yaml"
oxf_c="$src/config/camera_fisheye_oxford.yaml"
oxf_topic="/alphasense_driver_ros/cam0/debayered/image/compressed"
run_arm "Oxford_keble_04" "$oxford_bag" "$oxf_m" "$oxf_c" "$oxf_topic" "300.0" "900" "A_raw"   "1.0" "78"  "1" "false"
run_arm "Oxford_keble_04" "$oxford_bag" "$oxf_m" "$oxf_c" "$oxf_topic" "300.0" "900" "B_lio"   "1.0" "78"  "0" "false"
run_arm "Oxford_keble_04" "$oxford_bag" "$oxf_m" "$oxf_c" "$oxf_topic" "300.0" "900" "C_th150" "1.0" "150" "1" "true"

echo "ALL_FRONT_BASE_R1_ARMS_FINISHED"
