#!/usr/bin/env bash
# Causal isolated multi-sequence replay runner for FRONT-ZERO-R2 (roscore port 17355).
set -eo pipefail

mode="${1:-parity}"  # parity | cpu_outdoor | single
shift || true
repo="/home/zcyf/Project/2d-gaussian-splatting"
root="$repo/output/graduation/front_zero_r2"
m3dgr_bags="/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2/datasets"
oxford_bag="$repo/output/cross_dataset/oxford_spires/assets/downloads/bag0.bag"
bin="$root/ws/devel/lib/fast_livo/front_replay"
src="$root/ws/src/fast_livo"
gs_py="/home/zcyf/anaconda3/envs/surfel_splatting/bin/python"
gs_srv="$repo/scripts/front_zero_r2/causal_2dgs_server.py"

source "$root/ws/devel/setup.bash"
export ROS_MASTER_URI="http://127.0.0.1:17355"
export ROS_IP="127.0.0.1"
export ROS_HOME="$root/ros"
export ROS_LOG_DIR="$root/ros/log"
export OMP_NUM_THREADS=4
mkdir -p "$ROS_LOG_DIR"

if rosparam list >/dev/null 2>&1; then
    echo "ERROR: ROS master port 17355 already occupied"
    exit 1
fi

setsid roscore -p 17355 > "$root/master.log" 2>&1 &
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

seq_cfg() {
    case "$1" in
        Dynamic01|Dynamic02|Dynamic03)
            echo "$m3dgr_bags/${1}.bag|$src/config/m3dgr_mid360.yaml|$src/config/camera_pinhole_m3dgr.yaml|/camera/color/image_raw/compressed|400.0|150|m3dgr"
            ;;
        Oxford_keble_04)
            echo "$oxford_bag|$src/config/oxford_spires.yaml|$src/config/camera_fisheye_oxford.yaml|/alphasense_driver_ros/cam0/debayered/image/compressed|300.0|78|oxford"
            ;;
        *)
            echo "UNKNOWN_SEQ:$1" >&2; exit 1
            ;;
    esac
}

run_arm() {
    local seq="$1" arm="$2" scale="$3" th="$4" pub="$5" vio_r="$6" ncc="$7" lio_r="$8" lio_c="$9" map_p="${10}" map_res="${11}" use_gs="${12}" tmo="${13}"
    IFS='|' read -r bag cfg_main cfg_cam img_topic max_dur _def_th profile <<< "$(seq_cfg "$seq")"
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
        sock="/tmp/fzr2_${seq}_${arm}.sock"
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

    rosparam set /front "{publish: $pub, visual: false, laser: false, trace: '$out/state.txt', diag_log: '$out/diag.txt', img_bag_topic: '$img_topic', max_duration_sec: $max_dur, zero_vio_robust: $vio_r, zero_vio_delta: 10.0, zero_vio_ncc_thre: $ncc, zero_lio_robust: $lio_r, zero_lio_cauchy_c: $lio_c, zero_lio_map_protect: $map_p, zero_lio_map_res_m: $map_res, zero_2dgs_socket: '$sock', zero_gs_alpha_thr: 0.65, zero_gs_depth_gap: 0.25, zero_gs_edge_thr: 0.30, zero_gs_max_depth_m: 25.0}"
    rosparam dump "$out/params.yaml"
    echo "$(date -u -Iseconds) [$seq/$arm] start (scale=$scale th=$th ncc=$ncc lio_r=$lio_r c=$lio_c map_p=$map_p res=$map_res gs=$use_gs)"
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

run_cpu_set() {
    local seq="$1" th="$2" tmo="$3"
    run_arm "$seq" "R2_ncc25"          "1.0" "$th" "true" "true" "0.25" "false" "3.5" "false" "0.15" "false" "$tmo"
    run_arm "$seq" "R2_lio_tail"       "1.0" "$th" "true" "true" "0.25" "true"  "3.5" "false" "0.15" "false" "$tmo"
    run_arm "$seq" "R2_lio_tail_mprot" "1.0" "$th" "true" "true" "0.25" "true"  "3.5" "true"  "0.15" "false" "$tmo"
}

if [[ "$mode" == "parity" ]]; then
    run_arm "Dynamic02" "Z0_parity" "0.5" "1000" "false" "false" "0.5" "false" "2.0" "false" "0.10" "false" "360"
elif [[ "$mode" == "cpu_outdoor" ]]; then
    run_cpu_set "Dynamic03"       "150" "360"
    run_cpu_set "Oxford_keble_04" "78"  "900"
elif [[ "$mode" == "single" ]]; then
    # Args: seq arm ncc lio_r lio_c map_p map_res use_gs tmo
    seq="$1" arm="$2" ncc="$3" lio_r="$4" lio_c="$5" map_p="$6" map_res="$7" use_gs="$8" tmo="$9"
    th="150"; [[ "$seq" == "Oxford_keble_04" ]] && th="78"
    run_arm "$seq" "$arm" "1.0" "$th" "true" "true" "$ncc" "$lio_r" "$lio_c" "$map_p" "$map_res" "$use_gs" "$tmo"
else
    echo "Unknown mode: $mode" >&2; exit 1
fi

echo "FRONT_ZERO_R2_DONE_${mode}"
