#!/bin/bash
set -e
cd /home/zcyf/Project/2d-gaussian-splatting
M=/home/zcyf/Project/2d-gaussian-splatting/docs/stage6/s6_r3q1_acceptance_pack/masks
for s in 0 1; do
  O=output/s6/r3q1b_human_s$s; mkdir -p $O
  echo "[$(date '+%F %T')] start s$s"
  conda run --no-capture-output -n gs_env python -u train_slam.py -s dummy -m $O --calib_yaml config/pinhole_m3dgr.yaml --offline_replay_dir output/s6/r3q0_ctl001/replay --replay_ingest_every_n_iters 8 --iterations 5000 --test_every 0 --prequential_eval --prequential_mask_dir $M --prequential_mask_missing full_only --prequential_run_id r3q1b_human_s$s --replay_holdout_cloud_mode exclude --loop_dedup --prequential_point_cloud_ingest --seed $s > $O/train.log 2>&1
  echo "[$(date '+%F %T')] done s$s rc=$?"
done
echo ALL_DONE
