# FRONT-BASE-R1 Reproduction Scripts

Isolated pure-CPU multi-sequence `FAST-LIVO2` localization baseline & zero-semantic residual profiler (`0` core SLAM edits).

## Sequence & Arms
- M3DGR `Dynamic01`, `Dynamic02`, `Dynamic03`: `A_raw`, `B_lio`, `C_th150`, `D_fullres_th1000`, `E_fullres_th150`
- Static guardrail `Oxford_keble_04` (first `300 s`): `A_raw`, `B_lio`, `C_th150`

## Run Checks & Replay
```bash
python3 -m py_compile scripts/front_base_r1/*.py
python3 -m scripts.front_base_r1.test_base -v
bash scripts/front_base_r1/run_base.sh
python3 -m scripts.front_base_r1.evaluate_base
```
