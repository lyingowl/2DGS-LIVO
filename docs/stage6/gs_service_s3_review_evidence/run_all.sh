#!/usr/bin/env bash
# CPU-only recount for GS-S3 review. No GPU, no training, no rendering.
set -u
cd "$(dirname "$0")"
PY=/home/zcyf/anaconda3/envs/gs_env/bin/python
$PY recount_service.py > recount_service.log 2>&1
$PY recount_rgb_bins.py > recount_rgb_bins.log 2>&1
$PY recount_fps5s.py > recount_fps5s.log 2>&1
$PY recount_iter_segments.py > recount_iter_segments.log 2>&1
$PY recount_extend_overlap.py > recount_extend_overlap.log 2>&1
$PY check_lazy_trim_equivalence.py > check_lazy_trim_equivalence.log 2>&1
# CPU unit tests re-run by the reviewer (run from repo root):
#   scripts/test_gs_s3_poll_fastpath.py, test_gs_s3_resource_nvml.py,
#   test_gs_s3_legacy_snapshot.py, test_gs_s3_ledger.py  -> *.cpu.log
