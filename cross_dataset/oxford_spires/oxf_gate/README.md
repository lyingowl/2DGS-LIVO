# OXF-GATE — source-continuity pose reference (CPU, experimental)

Approved card: `docs/graduation/oxf_cpu_diagnostics_prereg.md` §OXF-GATE.
Architect landing: `docs/arch/oxf_gate_landing.md`.

## What changed (fixed thresholds only)

The read-only measurement source
`output/cross_dataset/oxford_spires/integration/source/repo` is **not** edited.

```
oxf_gate_pose_continuity.py   # canonical CPU state machine
build_workcopy.py             # deterministic patch/workcopy builder + assembly
oxf_gate.patch                # unified diff vs the read-only source
workcopy/scene/__init__.py                    # the three patched files
workcopy/scene/oxf_gate_pose_continuity.py
workcopy/train_slam.py
tests/test_oxf_gate_continuity.py             # 28 fixtures on the patched build
tests/provider_trace_probe.py                 # one-build provider trace dumper
tests/test_legacy_equivalence.py              # original vs patched default-off
trace_global8.py                              # real 2529-frame replay
```

The option is Oxford-only, `[OXF-GATE, experimental]`, default **off**
(`oxf_gate_source_continuity=False`).  Thresholds are exactly the approved
values and are not scaled or relaxed at runtime: max jump 2 m, max rotation
45°, min motion 0.1 m / 5°, rate interval 1.4285714286 s.  There is no
automatic reset, no pending/anomaly confirmation and no time-based allowance.

* **source reference** = last source-observed train pose.  It advances when the
  frame is a real finite train source and the jump to it is within the fixed
  2 m / 45° limits.  It advances before min-motion/rate, so a *training
  admission* gap cannot freeze it.  A frame outside the fixed limits is a real
  source anomaly: it advances nothing and is rejected.
* **train reference** = last really admitted training camera; min-motion uses
  it, the rate limit keeps the existing last accepted train source stamp, and
  it advances only after a real training append.

A single source spike costs one rejected frame: the next frame is again within
2 m of the untouched source reference and is accepted.  A source stream that
really stays >2 m away can still stop the run — that boundary is reported, not
fixed by relaxing the gate.

## Runnable assembly

```
python cross_dataset/oxford_spires/oxf_gate/build_workcopy.py --write
python cross_dataset/oxford_spires/oxf_gate/build_workcopy.py --assemble /tmp/wc
```

`--assemble DIR` materialises the **complete** importable repo: every file is
an independent `shutil.copy2` copy (never a hard link), except the three patched
files.  Only repository files are copied — no bag, no model, no output.  The
assembler is non-destructive: it refuses a target that already exists in any
form (directory, file or symlink) and any target equal to, inside, or an
ancestor of the read-only source, leaving both paths untouched (no `rmtree`).
The fixture tests run against this assembled copy, so the reported tests use
the full assembly path, not a partial package.  `--check` must print
`workcopy/patch consistent`; `patch -p1 --dry-run` applies cleanly to a fresh
copy of the read-only source.

## Results

`output/cross_dataset/oxford_spires/diagnostics/oxf_gate/`:

* `trace_global8.csv` – per-frame old/new decision, cause, steps, source advance
* `trace_global8_summary.json` – counts, first outlier, last references

Real trace inside the 137.6984055 s cutoff (2529 KF):

| | legacy | OXF-GATE |
|---|---|---|
| accepted | 87 | 95 |
| outlier | 181 | 0 |
| low_motion | 143 | 150 |
| rate_limit | 2118 | 2284 |

Legacy lock reproduced exactly: last accepted `cam0:1710256791.027395847`,
first outlier `cam0:1710256792.777376606` step = 2.200147 m (console 2.200).
The source step at that frame is 0.429 m over 0.35 s, so the 2.2 m is a
frozen-admission-reference false jump, not a source discontinuity.

## Tests

```
python cross_dataset/oxford_spires/oxf_gate/tests/test_oxf_gate_continuity.py   # 28
python cross_dataset/oxford_spires/oxf_gate/tests/test_legacy_equivalence.py   # 24
python cross_dataset/oxford_spires/oxf_gate/tests/test_assemble_safety.py      # 15
```

No CUDA initialisation, no ROS runtime (module surface stub only), no network.
`test_legacy_equivalence.py` compares the **unpatched original build** against
the **patched build with the option off** in separate processes, including
test frames, `_a6_cache_observation` arguments, probe events, low motion, rate
limit, malformed identity and a real outlier.
