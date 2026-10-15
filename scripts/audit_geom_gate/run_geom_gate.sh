#!/bin/bash
# ARCHIVED COPY (plan.md §12.8.21.5 T-OR-4). The original lived at
# /tmp/run_geom_gate.sh and was the launcher used for the 2026-10-15
# "训练失效归因审查" geometry-gate arms A/B/C. Only two things differ here:
# PYTHONPATH now points at the rostub copy that lives next to this script, and
# the output dir is parameterised so the archived version cannot overwrite the
# original /tmp-era artifacts. See README.md in this directory for provenance
# and the environment versions the audit was run under.
#
# Single-variable validation of the two "offline 30k schedule constants transplanted
# into a 1k-5k online loop" hypotheses.
#
# Arm A is a faithful reproduction of output/s6/r3q1b_human_s1 (scripts/s6_run_q1b_future_aux.sh,
# seed 1) so that B and C each differ from A by exactly ONE flag. No repo file is modified;
# the ROS modules are satisfied by the rostub PYTHONPATH shim because this machine no
# longer has a ROS install.
cd /home/zcyf/Project/2d-gaussian-splatting || exit 1
source /home/zcyf/anaconda3/etc/profile.d/conda.sh
conda activate gs_env || exit 1

STUB_DIR=${STUB_DIR:-$PWD/scripts/audit_geom_gate/rostub}
OUT_ROOT=${OUT_ROOT:-output/rev_geom}

M=$PWD/docs/stage6/s6_r3q1_acceptance_pack/masks
BASE="-s dummy --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay --replay_ingest_every_n_iters 8 --iterations 5000 --test_every 0 --prequential_eval --prequential_mask_dir $M --prequential_mask_missing full_only --replay_holdout_cloud_mode exclude --loop_dedup --prequential_point_cloud_ingest --seed 1"

run () {
  local name="$1"; shift
  local O="$OUT_ROOT/$name"
  mkdir -p "$O"
  echo "[$(date '+%F %T')] START $name  extra: $*"
  PYTHONPATH=$STUB_DIR python -u train_slam.py $BASE -m "$O" "$@" > "$O/train.log" 2>&1
  echo "[$(date '+%F %T')] DONE  $name rc=$?"
}

run G_ctl_s1
run G_noopreset_s1 --opacity_reset_interval 100000
run G_normfrom0_s1 --lambda_normal_from_iter 0
echo ALL_DONE
