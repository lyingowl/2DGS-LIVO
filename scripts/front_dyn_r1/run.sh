#!/usr/bin/env bash
# Usage: bash scripts/front_dyn_r1/run.sh /absolute/experiment/root Dynamic02 /absolute/dataset/dir
set -eo pipefail
root=$1
sequence=$2
bags=$3
source "$root/ws/devel/setup.bash"
export ROS_MASTER_URI=http://127.0.0.1:17349 ROS_IP=127.0.0.1
export ROS_HOME="$root/ros" ROS_LOG_DIR="$root/ros/log" OMP_NUM_THREADS=4
mkdir -p "$ROS_LOG_DIR"
attempt=$(mktemp -d "$root/${sequence}.XXXXXX")
exec > >(tee "$attempt/ledger.log") 2>&1
if rosparam list >/dev/null 2>&1; then echo "master port occupied"; exit 1; fi
setsid roscore -p 17349 > "$attempt/master.log" 2>&1 &
master=$!
trap 'kill -TERM -- "-$master" 2>/dev/null || true; wait "$master" || true' EXIT
ready=false
for i in {1..40}; do
    if rosparam list >/dev/null 2>&1; then ready=true; break; fi
    sleep 0.25
done
"$ready" || exit 1
source_dir="$root/ws/src/fast_livo"
rosparam load "$source_dir/config/m3dgr_mid360.yaml"
rosparam load "$source_dir/config/camera_pinhole_m3dgr.yaml" /laserMapping
for arm in A B C78 C150 C300 Dvisual Dlaser Dboth; do
    mkdir "$attempt/$arm"
    visual=false; laser=false; publish=true; img=1; threshold=150
    case "$arm" in
        A) publish=false; threshold=1000 ;;
        B) publish=false; threshold=1000; img=0 ;;
        C*) threshold=${arm#C} ;;
        Dvisual) visual=true ;;
        Dlaser) laser=true ;;
        Dboth) visual=true; laser=true ;;
    esac
    rosparam set /front "{publish: $publish, visual: $visual, laser: $laser, trace: '$attempt/$arm/state.txt', regions: '$root/regions.txt'}"
    rosparam set /common/img_en "$img"
    rosparam set /vio/outlier_threshold "$threshold"
    rosparam dump "$attempt/$arm/params.yaml"
    echo "$(date -u -Iseconds) $arm start"
    if timeout 300 "$root/ws/devel/lib/fast_livo/front_replay" "$bags/$sequence.bag" > "$attempt/$arm/run.log" 2>&1; then
        echo "$(date -u -Iseconds) $arm exit 0"
    else
        rc=$?
        echo "$(date -u -Iseconds) $arm exit $rc"
        exit "$rc"
    fi
done
