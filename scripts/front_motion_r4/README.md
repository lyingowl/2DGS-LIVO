# FRONT-MOTION-R4 Reproduction Scripts

Pure-CPU offline evaluation of the four preregistered frontend fixes `(U, A, Z, H)`:
- `U`: Unblock `two=True` (`median_reproj_px > 2.5`) across axial fallback paths.
- `A`: Adaptive smooth background sampling (`20x20 -> 10x10 -> >=5 px spaced depth-valid PnP inliers`) + `cells_8x6 >= 3` guard.
- `Z`: Stereo-physics `z^2` axial threshold scaling + horizon-scaled foreground consistency cap.
- `H`: Causal dual-horizon `H1 (dk=3)` + `H2 (dk=9)` 3-hop chain LK & endpoint PnP.

## Run Checks & Evaluation

```bash
python3 -m py_compile scripts/front_motion_r4/*.py
python3 -m scripts.front_motion_r4.test_r4
python3 -m scripts.front_motion_r4.score_r4
```

To rebuild isolated validation data / causal hops from rosbags, see `prepare_r4.py` (`backfill_known` and `select_val4`) and `docs/graduation/front_motion_r4_prereg.md`.
