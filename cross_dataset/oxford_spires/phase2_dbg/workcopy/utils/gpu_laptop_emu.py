"""Laptop RTX 3060 6 GB GPU emulation utilities for desktop RTX 3060 12 GB hosts.

Provides four composable layers so desktop GPU experiments stay faithful to the
thesis laptop target (RTX 3060 Laptop 6 GB: 6144 MiB VRAM, 3840 CUDA cores,
~80-115 W TGP, sustained boost ~1425-1550 MHz):
1. Strict per-process 6144 MiB VRAM ceiling via torch.cuda.set_per_process_memory_fraction.
2. Optional hardware power/clock lock (100 W, 210-1455 MHz) with external-lock
   detection and guaranteed restore (-rgc, -pl 170) via finally/atexit.
3. Opt-in CUDA-event calibrated step pacer matching the OXF-FULL-B1-R4 Laptop
   RTX 3060 6 GB baseline (9,624 steps / 467.67 s, ~21-24 iter/s median).
4. Lightweight 1 Hz nvidia-smi CSV background telemetry sampler -> JSONL + summary JSON.
"""

from __future__ import annotations

import argparse
import atexit
import dataclasses
import json
import os
import runpy
import signal
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

LAPTOP_TARGET_VRAM_MIB: float = 6144.0
DEFAULT_TARGET_POWER_W: int = 100
DEFAULT_RESTORE_POWER_W: int = 170
DEFAULT_MIN_CLOCK_MHZ: int = 210
DEFAULT_MAX_CLOCK_MHZ: int = 1455
# OXF-FULL-B1-R4 Laptop RTX 3060 6 GB baseline: 9,624 steps in 467.67 s (~21-24 iter/s median)
DEFAULT_PACING_ITER_PER_SEC: float = 22.5
DEFAULT_TELEMETRY_INTERVAL_SEC: float = 1.0


@dataclasses.dataclass
class VramCapResult:
    """Result metadata from applying a per-process CUDA VRAM ceiling."""

    applied: bool
    device: int
    vram_limit_mib: float
    physical_total_mib: Optional[float]
    cuda_total_mib: float
    denominator_mib: float
    fraction: float
    effective_allocator_limit_mib: float
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class HardwareLockStatus:
    """Status of GPU hardware power/clock lock acquisition and restoration."""

    device: int
    attempted: bool
    acquired: bool
    external_lock_detected: bool
    requires_root: bool
    target_power_w: int
    target_min_clock_mhz: int
    target_max_clock_mhz: int
    restore_power_w: int
    initial_power_limit_w: Optional[float]
    initial_max_clock_mhz: Optional[float]
    active_power_limit_w: Optional[float]
    active_max_clock_mhz: Optional[float]
    restored: bool = False
    error: str = ""
    sudo_lock_command: str = ""
    sudo_restore_command: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


def get_sudo_lock_command(
    device: int = 0,
    power_w: int = DEFAULT_TARGET_POWER_W,
    min_clock_mhz: int = DEFAULT_MIN_CLOCK_MHZ,
    max_clock_mhz: int = DEFAULT_MAX_CLOCK_MHZ,
) -> str:
    """Return the exact 1-line sudo command to apply Laptop-equivalent GPU lock."""
    return (
        f"sudo nvidia-smi -i {int(device)} -pm 1 && "
        f"sudo nvidia-smi -i {int(device)} -pl {int(power_w)} && "
        f"sudo nvidia-smi -i {int(device)} -lgc {int(min_clock_mhz)},{int(max_clock_mhz)}"
    )


def get_sudo_restore_command(
    device: int = 0,
    restore_power_w: int = DEFAULT_RESTORE_POWER_W,
) -> str:
    """Return the exact 1-line sudo command to restore desktop default clocks/power."""
    return (
        f"sudo nvidia-smi -i {int(device)} -rgc && "
        f"sudo nvidia-smi -i {int(device)} -pl {int(restore_power_w)}"
    )


def _parse_float(value: str) -> Optional[float]:
    text = value.strip()
    if not text or text.upper() in {"N/A", "[N/A]", "NOT SUPPORTED"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _run_nvidia_smi(args: Sequence[str], timeout_sec: float = 5.0) -> Tuple[int, str, str]:
    cmd = ["nvidia-smi", *args]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except FileNotFoundError:
        return 127, "", "nvidia-smi not found in PATH"
    except subprocess.TimeoutExpired:
        return 124, "", f"nvidia-smi timed out after {timeout_sec}s"


def query_gpu_snapshot(device: int = 0) -> Optional[Dict[str, Any]]:
    """Query one CSV snapshot of GPU telemetry from nvidia-smi."""
    fields = (
        "timestamp,name,memory.used,memory.total,"
        "clocks.gr,clocks.max.gr,power.draw,power.limit,"
        "power.default_limit,utilization.gpu,temperature.gpu"
    )
    rc, out, _err = _run_nvidia_smi(
        [
            "-i",
            str(int(device)),
            f"--query-gpu={fields}",
            "--format=csv,noheader,nounits",
        ]
    )
    if rc != 0 or not out:
        return None
    first_line = out.splitlines()[0]
    parts = [p.strip() for p in first_line.split(",")]
    if len(parts) < 11:
        return None
    return {
        "wall_time_unix": time.time(),
        "nvidia_timestamp": parts[0],
        "gpu_name": parts[1],
        "vram_used_mib": _parse_float(parts[2]),
        "vram_total_mib": _parse_float(parts[3]),
        "graphics_clock_mhz": _parse_float(parts[4]),
        "max_graphics_clock_mhz": _parse_float(parts[5]),
        "power_draw_w": _parse_float(parts[6]),
        "power_limit_w": _parse_float(parts[7]),
        "power_default_limit_w": _parse_float(parts[8]),
        "gpu_util_pct": _parse_float(parts[9]),
        "temp_c": _parse_float(parts[10]),
    }


def query_clock_lock_state(device: int = 0) -> Dict[str, Optional[float]]:
    """Inspect nvidia-smi -q -d CLOCK,POWER to see current power limit and max clock."""
    snap = query_gpu_snapshot(device=device) or {}
    return {
        "power_limit_w": snap.get("power_limit_w"),
        "power_default_limit_w": snap.get("power_default_limit_w"),
        "graphics_clock_mhz": snap.get("graphics_clock_mhz"),
        "max_graphics_clock_mhz": snap.get("max_graphics_clock_mhz"),
        "vram_total_mib": snap.get("vram_total_mib"),
    }


def apply_vram_ceiling(
    vram_limit_mib: float = LAPTOP_TARGET_VRAM_MIB,
    device: int = 0,
    use_physical_total: bool = True,
) -> VramCapResult:
    """Enforce a strict per-process CUDA VRAM ceiling via PyTorch memory fraction.

    On a 12288 MiB desktop RTX 3060, `use_physical_total=True` computes
    `fraction = 6144.0 / 12288.0 = 0.5000`, giving a ~6018 MiB PyTorch caching
    allocator limit (matching the usable allocator budget of a physical 6144 MiB
    laptop GPU after CUDA context overhead and guaranteeing >6144 MiB fails OOM).
    """
    import torch

    if not torch.cuda.is_available():
        return VramCapResult(
            applied=False,
            device=int(device),
            vram_limit_mib=float(vram_limit_mib),
            physical_total_mib=None,
            cuda_total_mib=0.0,
            denominator_mib=0.0,
            fraction=1.0,
            effective_allocator_limit_mib=0.0,
            reason="CUDA is not available",
        )

    dev = int(device)
    props = torch.cuda.get_device_properties(dev)
    cuda_total_mib = float(props.total_memory) / (1024.0 * 1024.0)
    snap = query_gpu_snapshot(device=dev)
    physical_total_mib = snap["vram_total_mib"] if snap else None

    if use_physical_total and physical_total_mib and physical_total_mib >= cuda_total_mib:
        denominator_mib = float(physical_total_mib)
    else:
        denominator_mib = cuda_total_mib

    fraction = min(1.0, max(0.01, float(vram_limit_mib) / denominator_mib))
    torch.cuda.set_per_process_memory_fraction(fraction, device=dev)
    effective_mib = fraction * cuda_total_mib
    return VramCapResult(
        applied=True,
        device=dev,
        vram_limit_mib=float(vram_limit_mib),
        physical_total_mib=physical_total_mib,
        cuda_total_mib=round(cuda_total_mib, 3),
        denominator_mib=round(denominator_mib, 3),
        fraction=round(fraction, 6),
        effective_allocator_limit_mib=round(effective_mib, 3),
        reason="ok",
    )


def verify_vram_ceiling(
    vram_limit_mib: float = LAPTOP_TARGET_VRAM_MIB,
    safe_alloc_mib: float = 3000.0,
    over_alloc_mib: float = 6200.0,
    device: int = 0,
    apply_cap_first: bool = False,
) -> Dict[str, Any]:
    """Verify <= safe_alloc_mib succeeds and > vram_limit_mib triggers CUDA OOM."""
    import torch

    cap_result = None
    if apply_cap_first:
        cap_result = apply_vram_ceiling(vram_limit_mib=vram_limit_mib, device=device)

    dev_str = f"cuda:{int(device)}"
    torch.cuda.empty_cache()
    safe_ok = False
    safe_error = ""
    safe_bytes = int(safe_alloc_mib * 1024 * 1024)
    try:
        buf = torch.empty(safe_bytes, dtype=torch.uint8, device=dev_str)
        buf[0] = 1
        torch.cuda.synchronize(device)
        safe_ok = True
        del buf
    except Exception as exc:  # noqa: BLE001
        safe_error = f"{type(exc).__name__}: {exc}"
    finally:
        torch.cuda.empty_cache()

    over_oom = False
    over_error = ""
    over_bytes = int(over_alloc_mib * 1024 * 1024)
    try:
        buf_big = torch.empty(over_bytes, dtype=torch.uint8, device=dev_str)
        torch.cuda.synchronize(device)
        del buf_big
    except torch.cuda.OutOfMemoryError as exc:
        over_oom = True
        over_error = f"{type(exc).__name__}: {exc}"
    except RuntimeError as exc:
        if "out of memory" in str(exc).lower():
            over_oom = True
        over_error = f"{type(exc).__name__}: {exc}"
    finally:
        torch.cuda.empty_cache()

    return {
        "passed": bool(safe_ok and over_oom),
        "device": int(device),
        "vram_limit_mib": float(vram_limit_mib),
        "safe_alloc_mib": float(safe_alloc_mib),
        "safe_alloc_ok": safe_ok,
        "safe_error": safe_error,
        "over_alloc_mib": float(over_alloc_mib),
        "over_alloc_oom": over_oom,
        "over_error": over_error,
        "cap_result": cap_result.to_dict() if cap_result is not None else None,
    }


class GpuHardwareLock:
    """Context manager for optional nvidia-smi power/clock lock with guaranteed restore."""

    def __init__(
        self,
        device: int = 0,
        power_w: int = DEFAULT_TARGET_POWER_W,
        min_clock_mhz: int = DEFAULT_MIN_CLOCK_MHZ,
        max_clock_mhz: int = DEFAULT_MAX_CLOCK_MHZ,
        restore_power_w: int = DEFAULT_RESTORE_POWER_W,
        attempt_lock: bool = True,
        print_sudo_hint: bool = True,
    ) -> None:
        self.device = int(device)
        self.power_w = int(power_w)
        self.min_clock_mhz = int(min_clock_mhz)
        self.max_clock_mhz = int(max_clock_mhz)
        self.restore_power_w = int(restore_power_w)
        self.attempt_lock = bool(attempt_lock)
        self.print_sudo_hint = bool(print_sudo_hint)
        self._atexit_registered = False
        self._power_changed = False
        self._clock_changed = False
        self.status = HardwareLockStatus(
            device=self.device,
            attempted=False,
            acquired=False,
            external_lock_detected=False,
            requires_root=False,
            target_power_w=self.power_w,
            target_min_clock_mhz=self.min_clock_mhz,
            target_max_clock_mhz=self.max_clock_mhz,
            restore_power_w=self.restore_power_w,
            initial_power_limit_w=None,
            initial_max_clock_mhz=None,
            active_power_limit_w=None,
            active_max_clock_mhz=None,
            sudo_lock_command=get_sudo_lock_command(
                self.device, self.power_w, self.min_clock_mhz, self.max_clock_mhz
            ),
            sudo_restore_command=get_sudo_restore_command(
                self.device, self.restore_power_w
            ),
        )

    def _is_permission_error(self, rc: int, out: str, err: str) -> bool:
        combined = f"{out} {err}".lower()
        return rc == 4 or "permission" in combined or "root" in combined

    def acquire(self) -> HardwareLockStatus:
        """Detect an external lock or attempt to apply hardware power/clock limits."""
        before = query_clock_lock_state(self.device)
        self.status.initial_power_limit_w = before["power_limit_w"]
        self.status.initial_max_clock_mhz = before["max_graphics_clock_mhz"]
        self.status.active_power_limit_w = before["power_limit_w"]
        self.status.active_max_clock_mhz = before["max_graphics_clock_mhz"]

        if (
            before["power_limit_w"] is not None
            and before["power_limit_w"] <= float(self.power_w) + 5.0
        ):
            self.status.external_lock_detected = True
            return self.status

        if not self.attempt_lock:
            return self.status

        self.status.attempted = True
        pl_rc, pl_out, pl_err = _run_nvidia_smi(
            ["-i", str(self.device), "-pl", str(self.power_w)]
        )
        if pl_rc == 0:
            self._power_changed = True
            self._register_atexit()

        lgc_rc, lgc_out, lgc_err = _run_nvidia_smi(
            [
                "-i",
                str(self.device),
                "-lgc",
                f"{self.min_clock_mhz},{self.max_clock_mhz}",
            ]
        )
        if lgc_rc == 0:
            self._clock_changed = True
            self._register_atexit()

        if pl_rc == 0 and lgc_rc == 0:
            after = query_clock_lock_state(self.device)
            self.status.acquired = True
            self.status.active_power_limit_w = after["power_limit_w"]
            self.status.active_max_clock_mhz = after["max_graphics_clock_mhz"]
            return self.status

        self.release()
        perm_fail = self._is_permission_error(pl_rc, pl_out, pl_err) or (
            self._is_permission_error(lgc_rc, lgc_out, lgc_err)
        )
        self.status.requires_root = perm_fail
        self.status.error = (
            f"pl_rc={pl_rc} ({pl_out or pl_err}); lgc_rc={lgc_rc} ({lgc_out or lgc_err})"
        )
        if perm_fail and self.print_sudo_hint:
            print(
                "[gpu_laptop_emu] Hardware clock/power lock requires root. "
                f"To enable manually run:\n  {self.status.sudo_lock_command}\n"
                f"Restore after runs with:\n  {self.status.sudo_restore_command}",
                file=sys.stderr,
            )
        return self.status

    def _register_atexit(self) -> None:
        if not self._atexit_registered:
            atexit.register(self.release)
            self._atexit_registered = True

    def release(self) -> bool:
        """Restore clocks (-rgc) and power limit (-pl) if modified by this instance."""
        if not self._clock_changed and not self._power_changed:
            return True
        ok = True
        if self._clock_changed:
            rc, _out, _err = _run_nvidia_smi(["-i", str(self.device), "-rgc"])
            ok = ok and (rc == 0)
            self._clock_changed = False
        if self._power_changed:
            restore_w = (
                int(round(self.status.initial_power_limit_w))
                if self.status.initial_power_limit_w
                else self.restore_power_w
            )
            rc, _out, _err = _run_nvidia_smi(
                ["-i", str(self.device), "-pl", str(restore_w)]
            )
            ok = ok and (rc == 0)
            self._power_changed = False
        self.status.restored = ok
        return ok

    def __enter__(self) -> "GpuHardwareLock":
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.release()


class CalibratedStepPacer:
    """Opt-in per-iteration step pacer calibrated to Laptop RTX 3060 6 GB throughput.

    Measures each training step with CUDA events (when CUDA is active) and sleeps
    only for the positive deficit below `1 / target_iter_per_sec` so desktop runs
    without root hardware clock lock match the OXF-FULL-B1-R4 laptop step cadence.
    """

    def __init__(
        self,
        enabled: bool = False,
        target_iter_per_sec: float = DEFAULT_PACING_ITER_PER_SEC,
        device: int = 0,
        use_cuda_events: bool = True,
    ) -> None:
        self.enabled = bool(enabled)
        self.target_iter_per_sec = max(1e-3, float(target_iter_per_sec))
        self.target_step_sec = 1.0 / self.target_iter_per_sec
        self.device = int(device)
        self.use_cuda_events = bool(use_cuda_events)
        self._start_wall: Optional[float] = None
        self._start_event: Any = None
        self._end_event: Any = None
        self._measured_step_s: List[float] = []
        self._effective_step_s: List[float] = []
        self._total_sleep_s: float = 0.0
        self._paced_steps: int = 0

    def _cuda_ready(self) -> bool:
        if not self.use_cuda_events:
            return False
        try:
            import torch

            return bool(torch.cuda.is_available())
        except Exception:  # noqa: BLE001
            return False

    def begin_step(self) -> None:
        """Mark the start of one optimization step."""
        if not self.enabled:
            return
        self._start_wall = time.perf_counter()
        if self._cuda_ready():
            import torch

            self._start_event = torch.cuda.Event(enable_timing=True)
            self._end_event = torch.cuda.Event(enable_timing=True)
            self._start_event.record()
        else:
            self._start_event = None
            self._end_event = None

    def end_step(self) -> float:
        """Finish one optimization step, sleep for positive deficit, return sleep seconds."""
        if not self.enabled or self._start_wall is None:
            return 0.0
        if self._start_event is not None and self._end_event is not None:
            import torch

            self._end_event.record()
            torch.cuda.synchronize(self.device)
            gpu_elapsed_s = float(self._start_event.elapsed_time(self._end_event)) / 1000.0
            wall_elapsed_s = time.perf_counter() - self._start_wall
            elapsed_s = max(gpu_elapsed_s, wall_elapsed_s)
        else:
            elapsed_s = time.perf_counter() - self._start_wall

        deficit_s = self.target_step_sec - elapsed_s
        slept_s = 0.0
        if deficit_s > 0.0005:
            t_sleep0 = time.perf_counter()
            time.sleep(deficit_s)
            slept_s = time.perf_counter() - t_sleep0
            self._paced_steps += 1
            self._total_sleep_s += slept_s

        effective_s = time.perf_counter() - self._start_wall
        self._measured_step_s.append(elapsed_s)
        self._effective_step_s.append(effective_s)
        self._start_wall = None
        return slept_s

    def summary(self) -> Dict[str, Any]:
        """Return pacing telemetry summary."""
        med_meas = statistics.median(self._measured_step_s) if self._measured_step_s else 0.0
        med_eff = statistics.median(self._effective_step_s) if self._effective_step_s else 0.0
        return {
            "enabled": self.enabled,
            "target_iter_per_sec": round(self.target_iter_per_sec, 4),
            "target_step_ms": round(self.target_step_sec * 1000.0, 3),
            "steps": len(self._effective_step_s),
            "paced_steps": self._paced_steps,
            "total_sleep_s": round(self._total_sleep_s, 4),
            "measured_median_iter_s": round(1.0 / med_meas, 3) if med_meas > 0 else 0.0,
            "effective_median_iter_s": round(1.0 / med_eff, 3) if med_eff > 0 else 0.0,
        }


class GpuTelemetrySampler:
    """Background 1 Hz nvidia-smi CSV sampler writing JSONL and summary JSON."""

    def __init__(
        self,
        jsonl_path: Optional[str | Path] = None,
        summary_path: Optional[str | Path] = None,
        device: int = 0,
        interval_sec: float = DEFAULT_TELEMETRY_INTERVAL_SEC,
        active_throttle_mode: str = "unconfigured",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.jsonl_path = Path(jsonl_path) if jsonl_path else None
        self.summary_path = Path(summary_path) if summary_path else None
        self.device = int(device)
        self.interval_sec = max(0.2, float(interval_sec))
        self.active_throttle_mode = str(active_throttle_mode)
        self.metadata = dict(metadata or {})
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._samples: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self._start_time: Optional[float] = None
        self._stopped = False

    def start(self) -> None:
        """Start the background telemetry polling thread."""
        if self._thread is not None and self._thread.is_alive():
            return
        if self.jsonl_path is not None:
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            self.jsonl_path.write_text("", encoding="utf-8")
        self._stop_event.clear()
        self._stopped = False
        self._start_time = time.time()
        self._thread = threading.Thread(
            target=self._poll_loop,
            name=f"gpu-telemetry-dev{self.device}",
            daemon=True,
        )
        self._thread.start()

    def _poll_loop(self) -> None:
        fh = None
        if self.jsonl_path is not None:
            fh = self.jsonl_path.open("a", encoding="utf-8")
        try:
            while not self._stop_event.is_set():
                t0 = time.monotonic()
                snap = query_gpu_snapshot(device=self.device)
                if snap is not None:
                    snap["active_throttle_mode"] = self.active_throttle_mode
                    with self._lock:
                        self._samples.append(snap)
                    if fh is not None:
                        fh.write(json.dumps(snap, sort_keys=True) + "\n")
                        fh.flush()
                elapsed = time.monotonic() - t0
                wait_s = max(0.0, self.interval_sec - elapsed)
                self._stop_event.wait(wait_s)
        finally:
            if fh is not None:
                fh.close()

    def build_summary(self) -> Dict[str, Any]:
        """Compute aggregate summary statistics from collected samples."""
        with self._lock:
            samples = list(self._samples)

        def _vals(key: str) -> List[float]:
            return [float(s[key]) for s in samples if s.get(key) is not None]

        vram = _vals("vram_used_mib")
        clocks = _vals("graphics_clock_mhz")
        power = _vals("power_draw_w")
        util = _vals("gpu_util_pct")
        temp = _vals("temp_c")
        duration = (time.time() - self._start_time) if self._start_time else 0.0
        last = samples[-1] if samples else {}

        summary: Dict[str, Any] = {
            "device": self.device,
            "gpu_name": last.get("gpu_name", "unknown"),
            "sample_count": len(samples),
            "interval_sec": self.interval_sec,
            "duration_sec": round(duration, 3),
            "peak_vram_mib": round(max(vram), 2) if vram else None,
            "median_vram_mib": round(statistics.median(vram), 2) if vram else None,
            "vram_total_mib": last.get("vram_total_mib"),
            "median_graphics_clock_mhz": round(statistics.median(clocks), 2) if clocks else None,
            "max_graphics_clock_mhz": round(max(clocks), 2) if clocks else None,
            "min_graphics_clock_mhz": round(min(clocks), 2) if clocks else None,
            "median_power_w": round(statistics.median(power), 2) if power else None,
            "max_power_w": round(max(power), 2) if power else None,
            "power_limit_w": last.get("power_limit_w"),
            "gpu_util_pct": round(statistics.median(util), 2) if util else None,
            "median_gpu_util_pct": round(statistics.median(util), 2) if util else None,
            "max_gpu_util_pct": round(max(util), 2) if util else None,
            "mean_gpu_util_pct": round(statistics.mean(util), 2) if util else None,
            "max_temp_c": round(max(temp), 2) if temp else None,
            "active_throttle_mode": self.active_throttle_mode,
            "jsonl_path": str(self.jsonl_path) if self.jsonl_path else None,
        }
        if self.metadata:
            summary["metadata"] = self.metadata
            if "torch_cuda_peaks_mib" in self.metadata:
                summary["torch_cuda_peaks_mib"] = self.metadata["torch_cuda_peaks_mib"]
        return summary

    def stop(self) -> Dict[str, Any]:
        """Stop polling thread and write summary JSON if configured."""
        if not self._stopped:
            self._stop_event.set()
            if self._thread is not None:
                self._thread.join(timeout=max(2.0, self.interval_sec * 2.5))
            self._stopped = True
        summary = self.build_summary()
        if self.summary_path is not None:
            self.summary_path.parent.mkdir(parents=True, exist_ok=True)
            self.summary_path.write_text(
                json.dumps(summary, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        return summary

    def __enter__(self) -> "GpuTelemetrySampler":
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()


class LaptopGpuEmulator:
    """Unified context manager for Laptop RTX 3060 6 GB emulation."""

    def __init__(
        self,
        device: int = 0,
        vram_limit_mib: float = LAPTOP_TARGET_VRAM_MIB,
        apply_vram_cap: bool = True,
        attempt_hw_lock: bool = True,
        power_w: int = DEFAULT_TARGET_POWER_W,
        min_clock_mhz: int = DEFAULT_MIN_CLOCK_MHZ,
        max_clock_mhz: int = DEFAULT_MAX_CLOCK_MHZ,
        restore_power_w: int = DEFAULT_RESTORE_POWER_W,
        enable_pacing: bool = False,
        pacing_iter_per_sec: float = DEFAULT_PACING_ITER_PER_SEC,
        force_pacing: bool = False,
        telemetry_jsonl: Optional[str | Path] = None,
        summary_json: Optional[str | Path] = None,
        telemetry_interval_sec: float = DEFAULT_TELEMETRY_INTERVAL_SEC,
        print_sudo_hint: bool = True,
    ) -> None:
        self.device = int(device)
        self.vram_limit_mib = float(vram_limit_mib)
        self.apply_vram_cap = bool(apply_vram_cap)
        self.hw_lock = GpuHardwareLock(
            device=self.device,
            power_w=power_w,
            min_clock_mhz=min_clock_mhz,
            max_clock_mhz=max_clock_mhz,
            restore_power_w=restore_power_w,
            attempt_lock=attempt_hw_lock,
            print_sudo_hint=print_sudo_hint,
        )
        self._enable_pacing_requested = bool(enable_pacing)
        self._force_pacing = bool(force_pacing)
        self.pacer = CalibratedStepPacer(
            enabled=False,
            target_iter_per_sec=pacing_iter_per_sec,
            device=self.device,
        )
        self._telemetry_jsonl = telemetry_jsonl
        self._summary_json = summary_json
        self._telemetry_interval_sec = float(telemetry_interval_sec)
        self.vram_result: Optional[VramCapResult] = None
        self.telemetry: Optional[GpuTelemetrySampler] = None
        self.active_throttle_mode: str = "unconfigured"
        self.last_summary: Optional[Dict[str, Any]] = None

    def _resolve_throttle_mode(self) -> str:
        st = self.hw_lock.status
        if st.acquired:
            return "hw_lock"
        if st.external_lock_detected:
            return "external_hw_lock"
        if self.pacer.enabled:
            return "vram_cap_plus_pacing" if self.apply_vram_cap else "pacing_only"
        return "vram_cap_only" if self.apply_vram_cap else "telemetry_only"

    def start(self) -> "LaptopGpuEmulator":
        """Activate VRAM cap, hardware lock (or fallback pacer), and telemetry."""
        if self.apply_vram_cap:
            self.vram_result = apply_vram_ceiling(
                vram_limit_mib=self.vram_limit_mib,
                device=self.device,
            )
        st = self.hw_lock.acquire()
        hw_active = st.acquired or st.external_lock_detected
        self.pacer.enabled = bool(
            self._enable_pacing_requested and (self._force_pacing or not hw_active)
        )
        self.active_throttle_mode = self._resolve_throttle_mode()

        if self._telemetry_jsonl or self._summary_json:
            meta = {
                "vram_cap": self.vram_result.to_dict() if self.vram_result else None,
                "hw_lock": st.to_dict(),
                "pacer_config": self.pacer.summary(),
            }
            self.telemetry = GpuTelemetrySampler(
                jsonl_path=self._telemetry_jsonl,
                summary_path=self._summary_json,
                device=self.device,
                interval_sec=self._telemetry_interval_sec,
                active_throttle_mode=self.active_throttle_mode,
                metadata=meta,
            )
            self.telemetry.start()
        return self

    def stop(self) -> Dict[str, Any]:
        """Stop telemetry, flush summary (with final pacer & torch CUDA peaks), and restore GPU."""
        cuda_peaks = _collect_torch_cuda_peaks_mib(self.device)
        try:
            if self.telemetry is not None:
                self.telemetry.metadata["pacer_summary"] = self.pacer.summary()
                if cuda_peaks is not None:
                    self.telemetry.metadata["torch_cuda_peaks_mib"] = cuda_peaks
                self.last_summary = self.telemetry.stop()
            else:
                self.last_summary = {
                    "active_throttle_mode": self.active_throttle_mode,
                    "vram_cap": self.vram_result.to_dict() if self.vram_result else None,
                    "hw_lock": self.hw_lock.status.to_dict(),
                    "pacer_summary": self.pacer.summary(),
                    "torch_cuda_peaks_mib": cuda_peaks,
                }
        finally:
            self.hw_lock.release()
        return self.last_summary


    def __enter__(self) -> "LaptopGpuEmulator":
        return self.start()

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.stop()


def _collect_torch_cuda_peaks_mib(device: int = 0) -> Optional[Dict[str, float]]:
    try:
        import torch

        if not torch.cuda.is_available() or not torch.cuda.is_initialized():
            return None
        return {
            "max_allocated_mib": round(float(torch.cuda.max_memory_allocated(device)) / (1024.0 * 1024.0), 3),
            "max_reserved_mib": round(float(torch.cuda.max_memory_reserved(device)) / (1024.0 * 1024.0), 3),
        }
    except Exception:
        return None


def apply_from_env() -> Optional[VramCapResult]:
    """Apply VRAM ceiling from GPU_EMU_* environment variables if GPU_EMU_ACTIVE=1."""
    if os.environ.get("GPU_EMU_ACTIVE", "0").strip() not in {"1", "true", "TRUE", "yes"}:
        return None
    vram_mib = float(os.environ.get("GPU_EMU_VRAM_LIMIT_MIB", str(LAPTOP_TARGET_VRAM_MIB)))
    device = int(os.environ.get("GPU_EMU_DEVICE", "0"))
    return apply_vram_ceiling(vram_limit_mib=vram_mib, device=device)


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run a Python script or command under Laptop RTX 3060 6 GB GPU emulation.",
    )
    parser.add_argument("--device", type=int, default=0, help="CUDA GPU index (default: 0).")
    parser.add_argument(
        "--vram-limit-mib",
        type=float,
        default=LAPTOP_TARGET_VRAM_MIB,
        help="Strict per-process VRAM ceiling in MiB (default: 6144).",
    )
    parser.add_argument("--power-w", type=int, default=DEFAULT_TARGET_POWER_W)
    parser.add_argument("--min-clock-mhz", type=int, default=DEFAULT_MIN_CLOCK_MHZ)
    parser.add_argument("--max-clock-mhz", type=int, default=DEFAULT_MAX_CLOCK_MHZ)
    parser.add_argument("--restore-power-w", type=int, default=DEFAULT_RESTORE_POWER_W)
    parser.add_argument(
        "--no-hw-lock",
        action="store_true",
        help="Skip attempting nvidia-smi -pl/-lgc (still detects external lock).",
    )
    parser.add_argument(
        "--enable-pacing",
        action="store_true",
        help="Enable opt-in calibrated step pacing when hardware lock is unavailable.",
    )
    parser.add_argument(
        "--pacing-iter-s",
        type=float,
        default=DEFAULT_PACING_ITER_PER_SEC,
        help="Target median iter/s for calibrated pacing fallback (default: 22.5).",
    )
    parser.add_argument("--telemetry-jsonl", type=str, default=None)
    parser.add_argument("--summary-json", type=str, default=None)
    parser.add_argument(
        "--telemetry-interval-sec",
        type=float,
        default=DEFAULT_TELEMETRY_INTERVAL_SEC,
    )
    parser.add_argument(
        "--run-script",
        type=str,
        default=None,
        help="Run target Python script in-process so set_per_process_memory_fraction applies directly.",
    )
    parser.add_argument(
        "--print-sudo-cmd",
        action="store_true",
        help="Print the 1-line sudo nvidia-smi lock & restore commands and exit.",
    )
    parser.add_argument("cmd", nargs=argparse.REMAINDER, help="Command after '--' to execute.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint supporting in-process --run-script and subprocess '-- <cmd>' modes."""
    parser = _build_cli_parser()
    args = parser.parse_args(argv)
    if args.print_sudo_cmd:
        print(
            get_sudo_lock_command(
                args.device, args.power_w, args.min_clock_mhz, args.max_clock_mhz
            )
        )
        print(get_sudo_restore_command(args.device, args.restore_power_w))
        return 0

    cmd = list(args.cmd)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]

    emu = LaptopGpuEmulator(
        device=args.device,
        vram_limit_mib=args.vram_limit_mib,
        apply_vram_cap=bool(args.run_script),
        attempt_hw_lock=not args.no_hw_lock,
        power_w=args.power_w,
        min_clock_mhz=args.min_clock_mhz,
        max_clock_mhz=args.max_clock_mhz,
        restore_power_w=args.restore_power_w,
        enable_pacing=args.enable_pacing,
        pacing_iter_per_sec=args.pacing_iter_s,
        telemetry_jsonl=args.telemetry_jsonl,
        summary_json=args.summary_json,
        telemetry_interval_sec=args.telemetry_interval_sec,
    )

    def _handle_sig(signum: int, _frame: Any) -> None:
        emu.stop()
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    with emu:
        if args.run_script:
            script_path = str(Path(args.run_script).resolve())
            sys.argv = [script_path, *cmd]
            runpy.run_path(script_path, run_name="__main__")
            return 0
        if not cmd:
            print(json.dumps(emu.hw_lock.status.to_dict(), indent=2, sort_keys=True))
            return 0
        env = os.environ.copy()
        env["GPU_EMU_ACTIVE"] = "1"
        env["GPU_EMU_DEVICE"] = str(args.device)
        env["GPU_EMU_VRAM_LIMIT_MIB"] = str(args.vram_limit_mib)
        env["GPU_EMU_ENABLE_PACING"] = "1" if args.enable_pacing else "0"
        env["GPU_EMU_PACING_ITER_S"] = str(args.pacing_iter_s)
        env["GPU_EMU_THROTTLE_MODE"] = emu.active_throttle_mode
        proc = subprocess.run(cmd, env=env, check=False)
        return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
