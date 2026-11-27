# Laptop RTX 3060 6 GB GPU Emulation Architecture

- **Scope**: Desktop-to-laptop GPU hardware emulation harness for online 2DGS–FAST-LIVO2 experiments (starting with `SCHED-B2` Stage 1 paired GPU pilot).
- **Modules**:
  - Core library & CLI wrapper: [gpu_laptop_emu.py](../../utils/gpu_laptop_emu.py)
  - Verification suite: [sched_b2_gpu_profile_check.py](../../scripts/sched_b2_gpu_profile_check.py)
- **Date**: 2026-11-26

---

## 1. Hardware Delta & Parity Calibration

| Spec | Desktop Host GPU | Thesis Target GPU | Emulation Control |
| --- | --- | --- | --- |
| Model | NVIDIA GeForce RTX 3060 (Desktop) | NVIDIA GeForce RTX 3060 Laptop GPU | Same Ampere GA106 architecture (`compute_cap = 8.6`) |
| Physical VRAM (`nvidia-smi`) | `12288 MiB` (`12036.25 MiB` CUDA usable) | `6144 MiB` (~`6018 MiB` CUDA usable) | Hard per-process cap `fraction = 6144.0 / 12288.0 = 0.5000` (`6018.125 MiB` PyTorch allocator limit) |
| CUDA Cores | `3584` | `3840` | Compute parity achieved via clock cap below |
| Power Limit (TGP) | `170 W` default (`100 W` min / `170 W` max) | `~80–115 W` sustained TGP | Hardware lock target: `100 W` (`-pl 100`) |
| Graphics Boost Clock | Up to `2100 MHz` | `~1425–1550 MHz` sustained | Hardware lock target: `210–1455 MHz` (`-lgc 210,1455`) |
| Peak FP32 Compute Parity | `3584 × 1455 MHz × 2 = 10.43 TFLOPS` | `3840 × 1360–1425 MHz × 2 = 10.44–10.94 TFLOPS` | Matched within `~5%` under `100 W / 1455 MHz` lock |
| Reference Online Cadence | Unthrottled desktop higher | `OXF-FULL-B1-R4`: `9,624` steps / `467.67 s` (`~21–24 iter/s` median) | Opt-in `CalibratedStepPacer` (`default = 22.5 iter/s`, `44.444 ms/step`) when root lock is unavailable |

---

## 2. Host Runtime Environment Check (Verified)

- **Driver / CUDA**: NVIDIA Driver `535.261.03`, CUDA `12.2` (`nvidia-smi`), persistence mode `Disabled`, default power limit `170.00 W`, max graphics clock `2100 MHz`.
- **Python / PyTorch environments**:
  - Note: `/home/zcyf/anaconda3/envs/gs_env/bin/python` does **not** exist on this host.
  - Project conda environment: `/home/zcyf/anaconda3/envs/surfel_splatting/bin/python` — verified `torch 2.4.1+cu121`, `cuda=True`, `diff_surfel_rasterization` importable, `NVIDIA GeForce RTX 3060` (`total_memory = 12,620,922,880` bytes = `12036.25 MiB`).
  - System Python: `/usr/bin/python3` — verified `torch 2.4.1+cu121`, `cuda=True` (works inside sandbox without elevation for standalone GPU checks).
- **Hardware lock permission status**:
  - Non-root `nvidia-smi -i 0 -lgc 210,1455` exits with code `4` (`The current user does not have permission to change clocks for GPU 00000000:01:00.0.`).
  - Non-root `nvidia-smi -i 0 -pl 100` exits with code `4` (`Insufficient Permissions`).
  - `sudo -n true` exits with code `1` (interactive password required).
  - Therefore, root hardware lock is **unavailable without manual user elevation**; `LaptopGpuEmulator` honestly records `requires_root=True`, prints the exact 1-line `sudo` commands below, and falls back to userspace Layer 1 + Layer 3 + Layer 4.

---

## 3. Active Enforcement Layers

1. **Layer 1 — Strict 6 GB VRAM Ceiling (`apply_vram_ceiling`)**
   - Calls `torch.cuda.set_per_process_memory_fraction(6144.0 / total_mib, device=0)` using physical `12288.0 MiB` (`fraction = 0.5000`), yielding an exact `6018.125 MiB` PyTorch caching-allocator ceiling on `NVIDIA GeForce RTX 3060` (matching the usable allocator ceiling of a physical `6144 MiB` laptop GPU after CUDA runtime overhead).
   - Must execute **inside the training Python process before large CUDA allocations** (either by importing `apply_vram_ceiling` / `apply_from_env`, or by launching via `python -m utils.gpu_laptop_emu --run-script ...`).
   - Verified helper `verify_vram_ceiling()` confirms `<= 3000 MiB` succeeds while `> 6144 MiB` (`6200 MiB`) raises `torch.cuda.OutOfMemoryError`.

2. **Layer 2 — Optional Hardware Power & Clock Lock (`GpuHardwareLock`)**
   - First inspects `nvidia-smi` power limit; if the user already applied a `<= 105 W` lock externally, detects `external_hw_lock` and preserves it on exit without overwriting.
   - Otherwise attempts `nvidia-smi -i 0 -pl 100` and `nvidia-smi -i 0 -lgc 210,1455`, registering both `try/finally` and `atexit` restoration (`nvidia-smi -i 0 -rgc` and `nvidia-smi -i 0 -pl 170`).
   - If non-root returns permission error (`rc=4`), rolls back any partial state, sets `requires_root=True`, and prints the exact manual commands:
     - **Lock (run once before paired GPU arms)**:
       ```bash
       sudo nvidia-smi -i 0 -pm 1 && sudo nvidia-smi -i 0 -pl 100 && sudo nvidia-smi -i 0 -lgc 210,1455
       ```
     - **Restore (run after GPU arms finish)**:
       ```bash
       sudo nvidia-smi -i 0 -rgc && sudo nvidia-smi -i 0 -pl 170
       ```

3. **Layer 3 — Opt-In Calibrated Step Pacer (`CalibratedStepPacer`)**
   - Automatically engages **only** when `enable_pacing=True` AND hardware lock (`hw_lock` or `external_hw_lock`) is not active (unless `force_pacing=True`).
   - Wraps each optimization step (`pacer.begin_step()` / `pacer.end_step()`) with `torch.cuda.Event(enable_timing=True)` + wall-clock floor and sleeps only for the positive deficit below `1 / target_iter_per_sec` (`default = 22.5 iter/s` = `44.444 ms/step`, calibrated to `OXF-FULL-B1-R4` Laptop RTX 3060 6 GB `9,624` steps / `467.67 s`, `~21–24 iter/s` median).
   - Paired arms (`B0` and `B1`) MUST use the **exact same** `active_throttle_mode` and `target_iter_per_sec` so throughput deltas remain attributable to the algorithm.

4. **Layer 4 — Background 1 Hz GPU Telemetry (`GpuTelemetrySampler`)**
   - Polls `nvidia-smi` CSV at `1.0 s` interval on a daemon thread and flushes each record to `<telemetry_jsonl>`.
   - On stop/exit, writes `<summary_json>` containing `peak_vram_mib`, `median_vram_mib`, `median_graphics_clock_mhz`, `max_graphics_clock_mhz`, `median_power_w`, `max_power_w`, `gpu_util_pct`, `median_gpu_util_pct`, `max_gpu_util_pct`, `max_temp_c`, `active_throttle_mode`, `hw_lock`, `vram_cap`, and `pacer_summary`.

---

## 4. Verified Test Outputs (`scripts/sched_b2_gpu_profile_check.py`)

Command executed:
```bash
python3 scripts/sched_b2_gpu_profile_check.py --out-dir /tmp/sched_b2_gpu_profile_check
```

Verified results (`overall_passed: true`):

| Check | Outcome | Observed Evidence |
| --- | --- | --- |
| (a) VRAM ceiling (`6144 MiB`) | **PASS** | `fraction = 0.5` (`6144.0 / 12288.0`), `effective_allocator_limit_mib = 6018.125`; `3000 MiB` allocation succeeded (`peak_vram_mib = 3795.0 MiB` incl. baseline desktop context); `6200 MiB` allocation failed with `OutOfMemoryError` despite `10.98 GiB` physically free. |
| (b) 1 Hz telemetry JSONL + summary | **PASS** | `18` JSONL records written cleanly; `missing_summary_keys = []`; `peak_vram_mib = 3795.0`, `median_graphics_clock_mhz = 1777.0`, `max_graphics_clock_mhz = 1777.0`, `median_power_w = 45.34`, `max_power_w = 45.8`, `gpu_util_pct = 13.0`, `active_throttle_mode = "vram_cap_plus_pacing"`. |
| (c) Clock/power lock & restore | **PASS** | Non-root `pl_rc=4`, `lgc_rc=4` honestly recorded (`requires_root = true`); GPU baseline and post-check state verified unchanged at `power_limit_w = 170.0`, `max_graphics_clock_mhz = 2100.0`. |
| (d) Calibrated step pacer | **PASS** | `12` CUDA steps (`measured_median_iter_s = 972.258`) paced to `effective_median_iter_s = 22.424` (second `--run-script` run: `22.438`) against `target_iter_per_sec = 22.5` (`21–24 iter/s` target band). |
| (e) Code-health AST check | **PASS** | `40` functions/methods in [gpu_laptop_emu.py](../../utils/gpu_laptop_emu.py); longest function is `acquire` at `61` lines (`<= 150` budget). |

CLI wrapper smoke checks (`python3 -m utils.gpu_laptop_emu --print-sudo-cmd` and `--run-script`) also exited `0` and emitted valid `cli_sum.json`.

---

## 5. Usage for `SCHED-B2` (Arm B0 & Arm B1)

### Option A — In-Process CLI Wrapper (Recommended; zero `train_slam.py` edits required for VRAM cap + telemetry)

Run the target training script **in-process** via `--run-script` so `torch.cuda.set_per_process_memory_fraction(0.5, device=0)` executes before `train_slam.py` initializes CUDA, while `GpuHardwareLock` and 1 Hz `GpuTelemetrySampler` wrap the entire run:

```bash
/home/zcyf/anaconda3/envs/surfel_splatting/bin/python -m utils.gpu_laptop_emu \
  --device 0 \
  --vram-limit-mib 6144 \
  --telemetry-jsonl output/graduation/sched_b2/<arm>/gpu_telemetry.jsonl \
  --summary-json output/graduation/sched_b2/<arm>/gpu_telemetry_summary.json \
  --run-script <workcopy>/train_slam.py -- \
  <train_slam_args...>
```

- If the user has run the 1-line `sudo nvidia-smi` lock command beforehand, `active_throttle_mode` automatically records `"external_hw_lock"`.
- If running non-root without hardware lock, `active_throttle_mode` records `"vram_cap_only"` (or `"vram_cap_plus_pacing"` if the training loop calls `emu.pacer.begin_step()` / `end_step()`).

### Option B — Direct Python API (when step-level calibrated pacing is also desired)

```python
from utils.gpu_laptop_emu import LaptopGpuEmulator, apply_vram_ceiling

# Minimal VRAM-only guard at process startup (before CUDA allocations):
cap = apply_vram_ceiling(vram_limit_mib=6144.0, device=0)

# Or full context manager around training (with optional step pacing fallback):
with LaptopGpuEmulator(
    device=0,
    vram_limit_mib=6144.0,
    attempt_hw_lock=True,
    enable_pacing=True,          # opt-in; auto-disabled if hw_lock/external_hw_lock active
    pacing_iter_per_sec=22.5,    # OXF-FULL-B1-R4 Laptop RTX 3060 6 GB cadence
    telemetry_jsonl="output/graduation/sched_b2/<arm>/gpu_telemetry.jsonl",
    summary_json="output/graduation/sched_b2/<arm>/gpu_telemetry_summary.json",
) as emu:
    # Inside optimization step:
    emu.pacer.begin_step()
    # ... forward / backward / optimizer.step() ...
    emu.pacer.end_step()
```

### Option C — Subprocess Wrapper + Environment Variables

When wrapping a shell launcher (e.g., `train_b1_r1.sh`), use `-- <command...>`; the wrapper exports `GPU_EMU_ACTIVE=1`, `GPU_EMU_DEVICE=0`, `GPU_EMU_VRAM_LIMIT_MIB=6144.0`, `GPU_EMU_ENABLE_PACING`, `GPU_EMU_PACING_ITER_S`, and `GPU_EMU_THROTTLE_MODE`. The child Python process must call `apply_from_env()` before CUDA allocations to activate the per-process VRAM ceiling (note: subprocess wrapping alone cannot enforce `set_per_process_memory_fraction` inside a child process that never calls `apply_from_env()`).
