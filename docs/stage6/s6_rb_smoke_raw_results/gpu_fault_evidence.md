# rb_smoke GPU fault evidence (2026-09-22)

## 1. First smoke attempt (09:23:58–09:26:49)

- Command: `scripts/s6_run_online.py --run-id rb_smoke --mode smoke --clock-mode sim
  --verbose-logs --render-breakdown --no-rviz`
- At 09:24:14, ~4 s after `rosbag play` started, the point-cloud ingest thread raised:

```
RuntimeError: CUDA error: CUDA-capable device(s) is/are busy or unavailable
CUDA kernel errors might be asynchronously reported at some other API call ...
  File ".../scene/cameras.py", line 56, in __init__
    self.world_view_transform = torch.tensor(getWorld2View2(...)).transpose(0, 1).cuda()
```

- Kernel log at the same second:

```
[二 9月 22 09:24:14 2026] NVRM: GPU at PCI:0000:01:00: GPU-d01b4f52-...
[二 9月 22 09:24:14 2026] NVRM: Xid (PCI:0000:01:00): 31, pid=810, name=modprobe,
  Ch 00000002, intr 00000000. MMU Fault: ENGINE HOST2 HUBCLIENT_ESC faulted @
  0x1_01010000. Fault is of type FAULT_PDE ACCESS_TYPE_VIRT_READ
```

- The runner timed out waiting for `Data flowing. Starting training loop.` and
  stopped all nodes; training never reached iteration 0.

## 2. Second smoke attempt (09:27:14–09:30:04)

- Same command. This time the *first* CUDA operation in the ingest thread failed:

```
[ERROR] [1790040449.142639, 1732437229.784075]: [PointCloudProvider] cloud processing
raised (thread kept alive): RuntimeError: CUDA unknown error - this may be due to an
incorrectly set up environment, e.g. changing env variable CUDA_VISIBLE_DEVICES after
program start. Setting the available devices to be zero.
```

- No Xid line was emitted for this attempt: the GPU was already wedged.

## 3. Post-run CUDA probe (independent of train_slam)

```
$ conda run --no-capture-output -n gs_env python -c \
    "import torch; print(torch.cuda.device_count()); x=torch.randn(100,100,device='cuda'); x@x"
1
RuntimeError: CUDA unknown error - ... Setting the available devices to be zero.
```

`nvidia-smi` still enumerates the device (`NVIDIA GeForce RTX 3060 Laptop GPU`,
6144 MiB) but no process can create a CUDA context.

## 4. Interpretation and required recovery

- This is a host/driver-level GPU fault, not a train_slam.py error: the failing
  call is the first `.cuda()` in the camera ingest thread, and an unrelated
  minimal `torch.zeros(1, device='cuda')` fails identically after the run.
- The 535.230.02 driver needs a module reload or reboot to clear the faulted
  channel. `sudo` is not available to this session, so recovery is a user action.
- No `[TIMING]`/`[TIMING_SUB]` samples exist for either attempt; `T1_epoch` is
  `null` in `s6_run_meta.json`. These attempts are therefore **not** a
  T-S6-7b diagnostic run and must not be analyzed as one.
