#!/bin/bash
# T-OR-3 (plan.md §12.8.21.5): acceptance re-measurement with the arm selected in T-OR-2.
#
# Command is scripts/s6_run_q1a_acceptance.sh verbatim, plus the selected arm parameter
# --opacity_reset_value 0.1 (R2) and the new run ids. Nothing else may change: §12.8.21.5
# forbids going back to re-pick an arm from acceptance results, and acceptance is run ONCE.
#
# One unavoidable environment difference from the 2026-10-13 r3q1a runs: this machine no
# longer has a ROS install, so train_slam.py:72's top-level `import rospy` is satisfied by
# the archived stub (scripts/audit_geom_gate/rostub, see its README). The offline replay path
# never touches ROS beyond logging, which _install_offline_rospy_fallbacks() overrides anyway,
# so the stub does not alter training semantics.
set -e
cd /home/zcyf/Project/2d-gaussian-splatting
M=/home/zcyf/Project/2d-gaussian-splatting/docs/stage6/s6_r3q1_acceptance_pack/masks
test "$(ls $M/kf*.png | wc -l)" -eq 40 || { echo "acceptance pack must hold 40 masks"; exit 1; }

export PYTHONPATH=/home/zcyf/Project/2d-gaussian-splatting/scripts/audit_geom_gate/rostub
source /home/zcyf/anaconda3/etc/profile.d/conda.sh
conda activate gs_env

for s in 0 1; do
  O=output/s6/r3q1c_human_s$s; mkdir -p $O
  echo "[$(date '+%F %T')] start s$s"
  python -u train_slam.py -s dummy -m $O --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay --replay_ingest_every_n_iters 8 --iterations 5000 --test_every 0 --prequential_eval --prequential_mask_dir $M --prequential_mask_missing full_only --prequential_run_id r3q1c_human_s$s --replay_holdout_cloud_mode exclude --loop_dedup --opacity_reset_value 0.1 --seed $s > $O/train.log 2>&1
  echo "[$(date '+%F %T')] done s$s rc=$?"
done
echo ALL_DONE
