#!/bin/bash
# GS-A1: run the three 3000-step arms serially on the single GPU.
# No retry: a failed arm is logged and the driver stops (plan startup-failure rule).
cd /home/zcyf/Project/2d-gaussian-splatting || exit 2
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python
LOG=output/stage_sota/gs_a1/logs
mkdir -p "$LOG"
: > "$LOG/arms_progress.log"
for arm in L SL PL; do
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) start $arm" >> "$LOG/arms_progress.log"
  "$PY" scripts/gs_a1_offline.py --arm "$arm" \
      --out-dir "output/stage_sota/gs_a1/$arm" --wall-limit 3600 \
      > "$LOG/$arm.stdout.log" 2> "$LOG/$arm.stderr.log"
  rc=$?
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) end $arm rc=$rc" >> "$LOG/arms_progress.log"
  if [ $rc -ne 0 ]; then
    echo "arm $arm failed rc=$rc; stopping (no retry)" >> "$LOG/arms_progress.log"
    exit $rc
  fi
done
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) all arms done" >> "$LOG/arms_progress.log"
