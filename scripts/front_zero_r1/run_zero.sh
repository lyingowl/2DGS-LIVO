#!/usr/bin/env bash
# Causal isolated multi-sequence replay runner for FRONT-ZERO-R1 (roscore port 17354).
set -eo pipefail

mode="${1:-all}"   # parity | cpu | gpu | all
repo="${2:-/home/zcyf/Project/2d-gaussian-splatting}"
root="$repo/output/graduation/front_zero_r1"
m3dgr_bags="/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets"
oxford_bag="$repo/output/cross_dataset/oxford_spires/assets/downloads/bag0.bag"
bin="$root/ws/devel/lib/fast_livo/front_replay"
src="$root/ws/src/fast_livo"
gs_py="/home/zcyf/anaconda3/envs/surfel_splatting/bin/python"
gs_srv="$repo/scripts/front_zero_r1/causal_2dgs_server.py"

source "$root/ws/devel/setup.bash"
export ROS_MASTER_URI="http://127.0.0.1:17354"
export ROS_IP="127.0.0.1"
export ROS_HOME="$root/ros"
export ROS_LOG_DIR="$root/ros/log"
export OMP_NUM_THREADS=4
mkdir -p "$ROS_LOG_DIR"

if rosparam list >/dev/null 2>&1; then
    echo "ERROR: ROS master port 17354 already occupied"
    exit 1
fi

setsid roscore -p 17354 > "$root/master.log" 2>&1 &
master=$!
srv_pid=""
cleanup() {
    if [[ -n "$srv_pid" ]]; then
        kill -TERM "$srv_pid" 2>/dev/null || true
        wait "$srv_pid" 2>/dev/null || true
    fi
    kill -TERM -- "-$master" 2>/dev/null || true
    wait "$master" 2>/dev/null || true
}
trap cleanup EXIT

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
    local arm="$8" scale="$9" th="${10}" pub="${11}" vio_r="${12}" lio_r="${13}" map_p="${14}" profile="${15}" use_gs="${16}"
    local out="$root/$seq/$arm"
    mkdir -p "$out"
    clear_ns
    rosparam load "$cfg_main" /
    rosparam load "$cfg_cam" /laserMapping
    rosparam set /common/img_en 1
    rosparam set /vio/outlier_threshold "$th"
    rosparam set /laserMapping/scale "$scale"

    local sock=""
    srv_pid=""
    if [[ "$use_gs" == "true" ]]; then
        sock="/tmp/fzr1_${seq}_${arm}.sock"
        rm -f "$out/gs_stats.ready" "$out/gs_stats.json" "$sock"
        PYTHONUNBUFFERED=1 "$gs_py" "$gs_srv" --socket "$sock" --profile "$profile" --stats_out "$out/gs_stats.json" > "$out/gs_server.log" 2>&1 &
        srv_pid=$!
        for _ in $(seq 1 120); do
            kill -0 "$srv_pid" 2>/dev/null || { echo "ERROR: 2DGS server died early for $seq/$arm"; cat "$out/gs_server.log"; exit 1; }
            [[ -S "$sock" && -f "$out/gs_stats.ready" ]] && break
            sleep 0.5
        done
        [[ -S "$sock" ]] || { echo "ERROR: 2DGS socket failed for $seq/$arm"; cat "$out/gs_server.log"; exit 1; }
    fi

    rosparam set /front "{publish: $pub, visual: false, laser: false, trace: '$out/state.txt', diag_log: '$out/diag.txt', img_bag_topic: '$img_topic', max_duration_sec: $max_dur, zero_vio_robust: $vio_r, zero_vio_delta: 10.0, zero_vio_ncc_thre: 0.5, zero_lio_robust: $lio_r, zero_lio_cauchy_c: 2.0, zero_lio_map_protect: $map_p, zero_lio_map_res_m: 0.10, zero_2dgs_socket: '$sock', zero_gs_alpha_thr: 0.85, zero_gs_depth_gap: 0.25, zero_gs_edge_thr: 0.25}"
    rosparam dump "$out/params.yaml"
    echo "$(date -u -Iseconds) [$seq/$arm] start (scale=$scale th=$th vio_r=$vio_r lio_r=$lio_r gs=$use_gs)"
    set +e
    timeout "$tmo" "$bin" "$bag" > "$out/run.log" 2>&1
    local rc=$?
    set -e
    echo "$rc" > "$out/exit_code.txt"
    if [[ -n "$srv_pid" ]]; then
        for _ in $(seq 1 40); do
            kill -0 "$srv_pid" 2>/dev/null || break
            sleep 0.25
        done
        kill -TERM "$srv_pid" 2>/dev/null || true
        wait "$srv_pid" 2>/dev/null || true
        srv_pid=""
    fi
    echo "$(date -u -Iseconds) [$seq/$arm] exit=$rc lines=$(wc -l < "$out/state.txt" 2>/dev/null || echo 0)"
}

m3_m="$src/config/m3dgr_mid360.yaml"
m3_c="$src/config/camera_pinhole_m3dgr.yaml"
m3_t="/camera/color/image_raw/compressed"
oxf_m="$src/config/oxford_spires.yaml"
oxf_c="$src/config/camera_fisheye_oxford.yaml"
oxf_t="/alphasense_driver_ros/cam0/debayered/image/compressed"

if [[ "$mode" == "parity" || "$mode" == "all" ]]; then
    run_arm "Dynamic02" "$m3dgr_bags/Dynamic02.bag" "$m3_m" "$m3_c" "$m3_t" "400.0" "360" "Z0_parity" "0.5" "1000" "false" "false" "false" "false" "m3dgr" "false"
fi

if [[ "$mode" == "cpu" || "$mode" == "all" ]]; then
    for seq in Dynamic01 Dynamic02 Dynamic03; do
        run_arm "$seq" "$m3dgr_bags/${seq}.bag" "$m3_m" "$m3_c" "$m3_t" "400.0" "360" "Z1_vio_robust"     "1.0" "150" "true" "true" "false" "false" "m3dgr" "false"
        run_arm "$seq" "$m3dgr_bags/${seq}.bag" "$m3_m" "$m3_c" "$m3_t" "400.0" "360" "Z2_lio_vio_robust" "1.0" "150" "true" "true" "true"  "true"  "m3dgr" "false"
    done
    run_arm "Oxford_keble_04" "$oxford_bag" "$oxf_m" "$oxf_c" "$oxf_t" "300.0" "900" "Z1_vio_robust"     "1.0" "78" "true" "true" "false" "false" "oxford" "false"
    run_arm "Oxford_keble_04" "$oxford_bag" "$oxf_m" "$oxf_c" "$oxf_t" "300.0" "900" "Z2_lio_vio_robust" "1.0" "78" "true" "true" "true"  "true"  "oxford" "false"
fi

if [[ "$mode" == "gpu" || "$mode" == "all" ]]; then
    for seq in Dynamic01 Dynamic02 Dynamic03; do
        run_arm "$seq" "$m3dgr_bags/${seq}.bag" "$m3_m" "$m3_c" "$m3_t" "400.0" "600" "Z3_2dgs_prior" "1.0" "150" "true" "true" "false" "false" "m3dgr" "true"
    done
    run_arm "Oxford_keble_04" "$oxford_bag" "$oxf_m" "$oxf_c" "$oxf_t" "300.0" "1200" "Z3_2dgs_prior" "1.0" "78" "true" "true" "false" "false" "oxford" "true"
fi

echo "FRONT_ZERO_R1_DONE_${mode}"
