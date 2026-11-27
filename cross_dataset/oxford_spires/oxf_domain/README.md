# OXF-DOMAIN — raw/processed evaluation-domain diagnostics (CPU, read-only)

Approved card: `docs/graduation/oxf_cpu_diagnostics_prereg.md` §OXF-DOMAIN.
Architect landing: `docs/arch/oxf_domain_landing.md`.

## Inputs (read-only)

* 128 fixed-prediction saved PNGs and their frozen per-frame metrics:
  `output/.../runs/20261113T_oxford_user_entry_global8/attempts/
  20261117T_oxf_entry_compensation1/eval_o2/{renders,per_image.csv}`
* official processed GT and per-frame PINHOLE K:
  `eval_prep/manifest_official_cam0_128.json`
* 87 actually admitted gradient cameras: `eval_prep/admitted_train.json`
  (+ `references.json` reviewed Sim3)
* frozen raw bag `assets/downloads/bag0.bag` (cam0 debayered compressed images,
  699-series raw K, integer OpenCV) and the frozen
  `projection/virtual_to_fisheye_maps.npz`

No model, pose, ROI, original image or original metric is modified.  No
neighbour substitution, no download, no new package, no paintwhite/oracle.

## Scripts

* `extract_raw_virtual.py` – offline bag reader (ROS Noetic system python;
  rosbag/cv2 only, no roscore/node).  Decodes the exact source UID frame and
  remaps it with the frozen maps to virtual320.  Writes
  `<diag>/raw_virtual/<uid>.npz` and `extract_report.json` with the missing list.
* `oxf_domain_diagnostics.py` – CPU analysis; writes `uid_coverage.csv`,
  `recompute_per_frame.csv`, `paired_domain.csv`, `geometry_per_frame.csv`,
  `domain_summary.json`.
* `tests/test_oxf_domain.py` – CPU fixtures: exact UID join, missing
  propagation, same-train-j joint condition, PSNR correspondence, 3/1 dB
  verdict thresholds, bins/angles.

```
PYTHONPATH=/opt/ros/noetic/lib/python3/dist-packages /usr/bin/python3 \
  cross_dataset/oxford_spires/oxf_domain/extract_raw_virtual.py \
  --uids output/cross_dataset/oxford_spires/diagnostics/oxf_domain/raw_uids.json \
  --out  output/cross_dataset/oxford_spires/diagnostics/oxf_domain/raw_virtual
python cross_dataset/oxford_spires/oxf_domain/oxf_domain_diagnostics.py
python cross_dataset/oxford_spires/oxf_domain/tests/test_oxf_domain.py
```

## Machine verdict and independent cutoff

Any failed correspondence gate (raw-input three-UID check **or** the
processed-domain ≤0.01 dB recomputation) forces
`verdict=not_measured`, `status=blocked`, `attributable=false`; the paired
delta is then marked `diagnostic_only=1` in `paired_domain.csv` and no 3/1 dB
band is emitted.  The consumed cutoff is derived only from this card's frozen
inputs (`first replay keyframe ts + phase_ledger.json source_watermark_sec`);
it never reads a GATE product, and a missing watermark yields `unknown`, never
`after`.

## Fixed denominators

The 128 test images (in 23 / out 105) stay the denominator.  Paired
raw/processed results are reported separately with their own `n`; missing raw
frames are listed one by one and never replace the 128-frame table.
