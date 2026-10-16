"""T-S6-3 online ROS closed-loop runner (plan.md §12 E-S6).

Executes one run of the five-terminal procedure programmatically:
  roscore -> FAST-LIVO2 -> train_slam.py (waits for data) -> rosbag play
  -> stabilize -> same-window parallel monitoring (rostopic hz / header stamps /
  TF / gpu_mem / rviz screenshot) -> graceful stop -> artifact collection.

Review §AW/§AX fixes:
  - bag starts as soon as the training node is waiting for data (no deadlock)
  - all monitors start at T1 and run in parallel inside the fixed window, each
    with recorded command/start/end/exit status (monitor_status.json)
  - gpu sampling is bounded by `timeout` and covers the whole window
  - provenance: FAST-LIVO2 HEAD+status+full diff+untracked files, GS git state,
    bag sha256, and a post-start ROS parameter/node snapshot

Clock mode:
  - `sim`  : /use_sim_time=true + `rosbag play --clock` (plan §12 requirement;
             works after the CameraProvider stale-gate clock fix)
  - `wall` : S0.1-proven fallback

T-S6-6 isolation arms (plan §12.2 gap: no "no FAST-LIVO2 co-tenant" baseline, no
GPU utilization sampling). Three arms, each a single-factor contrast:
  w1  livo on,  Dynamic01 live        -- reproduces run001/002/diag001 conditions
  w2  livo OFF, derived bag replayed  -- the no-co-tenant baseline
  w3  livo on,  derived bag replayed  -- co-tenant present, input held fixed
w3-w2 = net co-tenant effect (input fixed); w1-w3 = live-vs-replay input path
(co-tenant fixed). The derived bag is recorded during w1's own window so w2/w3
consume the identical message stream. Not using `--offline_replay_dir`: that
path flips DynamicVoxelMap to ordered=False (train_slam.py:2120) and disables the
online publish chain, so it is not a single-factor control.

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
      --run-id run001 --mode full --clock-mode sim
  conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
      --run-id s6_smoke --mode smoke --clock-mode sim --no-rviz
  # T-S6-6: w1 records the derived bag; w2/w3 replay it (w2 with --no-livo)
  conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
      --run-id iso_w1 --mode full --verbose-logs \
      --record-derived output/s6_iso/derived_w1.bag
  conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
      --run-id iso_w2 --mode full --verbose-logs --no-livo \
      --derived-bag output/s6_iso/derived_w1.bag
  conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
      --run-id iso_w3 --mode full --verbose-logs \
      --derived-bag output/s6_iso/derived_w1.bag
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROS_SETUP = '/opt/ros/noetic/setup.bash'
LIVO_SETUP = '/home/zcyf/Project/FAST_LIVO2_ws/devel/setup.bash'
LIVO_SRC = '/home/zcyf/Project/FAST_LIVO2_ws/src/FAST-LIVO2'
BAG = f'{LIVO_SRC}/datasets/Dynamic01.bag'
CALIB = 'config/pinhole_m3dgr.yaml'
TOPICS = ['render', 'render_gt', 'lidar_overlay', 'dynamic_voxels']
DERIVED_TOPICS = ['/rgb_img', '/aft_mapped_to_init', '/cloud_registered']
BASE_ENV = dict(os.environ, ROS_HOSTNAME='127.0.0.1',
                ROS_MASTER_URI='http://127.0.0.1:11311')


def log(msg):
    print(f'[s6-run] {time.strftime("%H:%M:%S")} {msg}', flush=True)


def spawn(cmd, log_path, env=None):
    f = open(log_path, 'w')
    p = subprocess.Popen(['bash', '-c', cmd], stdout=f, stderr=subprocess.STDOUT,
                         env=env or BASE_ENV, cwd=str(REPO), start_new_session=True)
    return {'cmd': cmd, 'proc': p, 'file': f, 'log': str(log_path),
            'start': time.time(), 'end': None, 'rc': None}


def finish(m, timeout):
    try:
        m['rc'] = m['proc'].wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(m['proc'].pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        m['rc'] = 'killed'
    m['file'].close()
    m['end'] = time.time()
    return m


def start(cmd, log_path, env=None):
    m = spawn(cmd, log_path, env=env)
    log(f'started pid={m["proc"].pid}: {cmd[:110]}')
    return m


def _descendants(pid):
    children = {}
    for d in os.listdir('/proc'):
        if not d.isdigit():
            continue
        try:
            with open(f'/proc/{d}/stat') as f:
                ppid = int(f.read().rsplit(')', 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            continue
        children.setdefault(ppid, []).append(int(d))
    out, todo = [], [pid]
    while todo:
        for c in children.get(todo.pop(), []):
            out.append(c)
            todo.append(c)
    return out


def _alive(pid):
    try:
        with open(f'/proc/{pid}/stat') as f:
            return f.read().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError:
        return False


def stop(m, name, int_timeout=8.0, kill_timeout=5.0):
    if m is None:
        return
    # conda run 拉起的孙进程可能不在 bash 的进程组内，且可能卡死不响应 INT/TERM，
    # 所以先记下整棵进程树，最后逐个确认退出。
    tree = _descendants(m['proc'].pid)
    if m['proc'].poll() is None:
        try:
            os.killpg(os.getpgid(m['proc'].pid), signal.SIGINT)
        except ProcessLookupError:
            pass
    for pid in tree:
        try:
            os.kill(pid, signal.SIGINT)
        except ProcessLookupError:
            pass
    t0 = time.time()
    while time.time() - t0 < int_timeout and (
            m['proc'].poll() is None or any(_alive(p) for p in tree)):
        time.sleep(0.3)
    if m['proc'].poll() is None:
        try:
            os.killpg(os.getpgid(m['proc'].pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
    leftovers = [p for p in tree if _alive(p)]
    for pid in leftovers:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    t0 = time.time()
    while time.time() - t0 < kill_timeout and any(_alive(p) for p in leftovers):
        time.sleep(0.2)
    still = [p for p in leftovers if _alive(p)]
    extra = f' force_killed={leftovers}' if leftovers else ''
    extra += f' STILL_ALIVE={still}' if still else ''
    log(f'stopped {name} rc={m["proc"].poll()}{extra}')


def port_in_use(port, host='127.0.0.1'):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
        except OSError:
            return True
    return False


def ros(cmd, timeout=30, cwd=None):
    return subprocess.run(['bash', '-c', f'source {ROS_SETUP} && {cmd}'],
                          capture_output=True, text=True, timeout=timeout,
                          env=BASE_ENV, cwd=cwd or str(REPO))


def wait_for(pred, timeout, desc, interval=1.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                log(f'ready: {desc} ({time.time()-t0:.1f}s)')
                return True
        except Exception:
            pass
        time.sleep(interval)
    log(f'TIMEOUT waiting for {desc} after {timeout}s')
    return False


def wait_for_log(path, pattern, timeout):
    def pred():
        if not Path(path).exists():
            return False
        return pattern in Path(path).read_text(errors='ignore')
    return wait_for(pred, timeout, f'log pattern {pattern!r} in {Path(path).name}')


def rosnode_present(name):
    return name in ros('rosnode list', timeout=10).stdout


def sha256_file(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def capture_provenance(raw_dir, model_dir):
    g = subprocess.run(
        ['bash', '-c',
         f'FL={LIVO_SRC}; {{ echo "== HEAD =="; git -C $FL rev-parse HEAD; '
         f'echo "== status --short =="; git -C $FL status --short; '
         f'echo "== tracked diff =="; git -C $FL diff; }}'],
        capture_output=True, text=True, timeout=60)
    (raw_dir / 'fastlivo2_git.txt').write_text(g.stdout + g.stderr)
    # untracked configs/launch used at runtime: list + contents + sha256
    untracked = subprocess.run(
        ['bash', '-c', f'git -C {LIVO_SRC} ls-files --others --exclude-standard'],
        capture_output=True, text=True, timeout=30).stdout.split()
    with open(raw_dir / 'fastlivo2_untracked.txt', 'w') as f:
        for rel in untracked:
            p = Path(LIVO_SRC) / rel
            f.write(f'== {rel} ==\n')
            if p.exists() and p.stat().st_size < 200000:
                f.write(p.read_text(errors='ignore'))
                f.write(f'\nsha256: {sha256_file(p)}\n\n')
            else:
                f.write('(binary or missing)\n\n')
    gs = subprocess.run(
        ['bash', '-c', f'cd {REPO}; {{ echo "== HEAD =="; git rev-parse HEAD; '
                       f'echo "== status --short =="; git status --short; '
                       f'echo "== diff --stat =="; git diff --stat; }}'],
        capture_output=True, text=True, timeout=60)
    (raw_dir / 'gs_git.txt').write_text(gs.stdout + gs.stderr)
    d = ros('rosparam dump /dev/stdout', timeout=30)
    (raw_dir / 'ros_params.yaml').write_text(d.stdout)
    n = ros('echo "== /use_sim_time =="; rosparam get /use_sim_time; '
            'echo "== rosnode list =="; rosnode list; '
            'echo "== rostopic list =="; rostopic list', timeout=30)
    (raw_dir / 'ros_graph.txt').write_text(n.stdout + n.stderr)


RVIZ_CFG = """Panels:
  - Class: rviz/Displays
    Name: Displays
Visualization Manager:
  Class: ""
  Displays:
    - Class: rviz/Image
      Enabled: true
      Image Topic: /slam_2dgs/render
      Name: render
    - Class: rviz/Image
      Enabled: true
      Image Topic: /slam_2dgs/render_gt
      Name: render_gt
    - Class: rviz/Image
      Enabled: true
      Image Topic: /slam_2dgs/lidar_overlay
      Name: lidar_overlay
    - Class: rviz/PointCloud2
      Enabled: true
      Name: dynamic_voxels
      Topic: /slam_2dgs/dynamic_voxels
      Style: Points
      Size (Pixels): 6
      Color Transformer: FlatColor
      Color: 255; 0; 0
    - Class: rviz/TF
      Enabled: true
      Name: TF
    - Class: rviz/Grid
      Enabled: true
      Name: Grid
  Global Options:
    Fixed Frame: camera_init
    Background Color: 48; 48; 48
  Tools: []
Window Geometry:
  Height: 1000
  Width: 1600
  Displays:
    collapsed: false
  Hide Left Dock: false
"""


def take_screenshot(raw_dir):
    shot = raw_dir / 'rviz_screenshot.png'
    for c in [f'gnome-screenshot -f {shot}',
              f'xwd -display {os.environ.get("DISPLAY", ":1")} -root -out {raw_dir}/shot.xwd']:
        try:
            subprocess.run(['bash', '-c', c], capture_output=True, text=True, timeout=30,
                           env=dict(BASE_ENV, DISPLAY=os.environ.get('DISPLAY', ':1')))
            if shot.exists() and shot.stat().st_size > 0:
                log(f'screenshot via {c.split()[0]}')
                return True
        except Exception as e:
            log(f'screenshot attempt failed: {e}')
    log('screenshot unavailable')
    return False


def assemble_monitor_outputs(raw_dir, monitors):
    with open(raw_dir / 'rostopic_hz.txt', 'w') as out:
        for t in TOPICS:
            out.write(f'=== /slam_2dgs/{t} ===\n')
            p = raw_dir / f'_hz_{t}.log'
            if p.exists():
                out.write(p.read_text(errors='ignore'))
            out.write('\n')
    with open(raw_dir / 'stamp_check.txt', 'w') as out:
        for t in TOPICS:
            out.write(f'=== /slam_2dgs/{t} ===\n')
            p = raw_dir / f'_stamp_{t}.log'
            if p.exists():
                out.write(p.read_text(errors='ignore'))
            out.write('\n')
    with open(raw_dir / 'tf_check.txt', 'w') as out:
        p = raw_dir / '_tf_echo.log'
        if p.exists():
            for line in p.read_text(errors='ignore').splitlines():
                if 'frame_id' in line or 'child_frame_id' in line:
                    out.write(line.strip() + '\n')
    vf = ros('timeout 12 rosrun tf view_frames', timeout=30, cwd=str(raw_dir))
    with open(raw_dir / 'tf_check.txt', 'a') as out:
        out.write('\n== view_frames ==\n')
        out.write(vf.stdout[-1500:] + vf.stderr[-800:])
    for t in TOPICS:
        (raw_dir / f'_hz_{t}.log').unlink(missing_ok=True)
        (raw_dir / f'_stamp_{t}.log').unlink(missing_ok=True)
    (raw_dir / '_tf_echo.log').unlink(missing_ok=True)
    (raw_dir / 'shot.xwd').unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-id', default='run001')
    ap.add_argument('--mode', choices=['smoke', 'full'], default='full')
    ap.add_argument('--measure-sec', type=float, default=0.0)
    ap.add_argument('--stabilize-sec', type=float, default=0.0)
    ap.add_argument('--hz-sec', type=float, default=0.0)
    ap.add_argument('--stamp-sec', type=float, default=45.0)
    ap.add_argument('--clock-mode', choices=['sim', 'wall'], default='sim',
                    help='sim = /use_sim_time + rosbag --clock (plan §12); wall = S0.1 fallback')
    ap.add_argument('--no-rviz', dest='with_rviz', action='store_false', default=True)
    ap.add_argument('--verbose-logs', action='store_true', default=False,
                    help='T-S6-5 diagnostic: add --verbose_slam_logs for per-stage [TIMING] lines')
    ap.add_argument('--render-breakdown', action='store_true', default=False,
                    help='T-S6-7b diagnostic: add --enable_render_breakdown for render/other '
                         'sub-timers, nested GPU sync timing and sub_sync_count (implies '
                         '--verbose-logs because IterSubProfile is verbose-gated)')
    ap.add_argument('--vectorized-dedup', action='store_true', default=False,
                    help='E-S6-R2 O2b Arm V: add --use_vectorized_dedup (numpy voxel-hash '
                         'dedup; slightly different dedup-radius semantics)')
    ap.add_argument('--lockfree-dedup', action='store_true', default=False,
                    help='E-S6-R2 O2b Arm D: add --lockfree_dedup (dedup outside gaussians_lock '
                         'with epoch recheck + atomic commit)')
    ap.add_argument('--epoch-dedup', action='store_true', default=False,
                    help='E-S6-R2 phase 3: add --use_epoch_dedup (Arm D alias of --lockfree-dedup)')
    ap.add_argument('--timing-detail', action='store_true', default=False,
                    help='E-S6-R2 Task-O3: add --enable_timing_detail (CUDA-event raster/'
                         'backward + optimizer host timer; requires --render-breakdown)')
    ap.add_argument('--timing-detail-sample-every', type=int, default=4,
                    help='E-S6-R2 Task-O3: CUDA-event read every N iterations (default 4)')
    ap.add_argument('--prep-call-detail', action='store_true', default=False,
                    help='E-S6-R2 Task-O4b: add --enable_prep_call_detail (in-prep call-level '
                         'sub-timers -> separate prep_calls.csv; requires --timing-detail)')
    ap.add_argument('--prep-calls-flush-every', type=int, default=200,
                    help='E-S6-R2 Task-O4b: flush prep_calls.csv every N rows (default 200)')
    ap.add_argument('--frame-identity-probe', action='store_true', default=False,
                    help='T-S6-R3-Q0: add --frame_identity_probe_path (diagnostic-only online '
                         'frame-identity JSONL; default OFF, no production behavior change)')
    ap.add_argument('--prequential-eval', action='store_true', default=False,
                    help='T-S6-R3-Q1: add --prequential_eval (sequential hold-out; default OFF)')
    ap.add_argument('--prequential-window-size', type=int, default=32,
                    help='T-S6-R3-Q1: window-level summary aggregation size (default 32)')
    ap.add_argument('--prequential-mask-dir', type=str, default='',
                    help='T-S6-R3-Q1: frozen 3-class mask pack directory (0/1/2). Empty = '
                         'full-only mode (live PSNR_full).')
    ap.add_argument('--prequential-point-cloud-ingest', action='store_true', default=False,
                    help='E-S6-R3 Task-G1 supplement: add --prequential_point_cloud_ingest '
                         '(序贯点云摄入：bootstrap只用第一帧前的点云，后续点云按帧时间戳序贯extend)')
    ap.add_argument('--record-replay', action='store_true', default=False,
                    help='T-S6-R3-Q0: add --record_replay_dir replay (archives processed keyframes '
                         'for annotation/identity cross-checks; default OFF)')
    ap.add_argument('--reuse-screenspace-buffer', action='store_true', default=False,
                    help='E-S6-R2 Task-O4c V1: add --reuse_screenspace_buffer (gated buffer '
                         'reuse ablation arm)')
    ap.add_argument('--screenspace-buffer-no-add', action='store_true', default=False,
                    help='E-S6-R2 Task-O4c V2 (conditional): add --screenspace_buffer_no_add '
                         '(reuse + drop the +0; needs its own M1)')
    ap.add_argument('--use-masked-adam', action='store_true', default=False,
                    help='E-S6-R3 Task-S1: add --use_masked_adam (masked Adam optimizer ablation)')
    ap.add_argument('--eval-wall-sec', type=float, nargs='+', default=None,
                    help='E-S6-R3 G3: add --eval_wall_sec (wall-clock aligned eval points, seconds)')
    ap.add_argument('--eval-wall-fast', action='store_true', default=False,
                    help='E-S6-R3 G4: add --eval_wall_fast (wall evals: test split only, no LPIPS)')
    ap.add_argument('--disable-iter-eval', action='store_true', default=False,
                    help='E-S6-R3 G3: pass --test_iterations 999999999 so iteration-triggered eval '
                         'does not desync wall-clock-aligned arms')
    ap.add_argument('--exact-vectorized-dedup', action='store_true', default=True,
                    help='E-S6-R3 G2: numpy 3x3x3 dedup, loop-equivalent; default ON since G4 '
                         '(kept so older command lines stay valid)')
    ap.add_argument('--loop-dedup', dest='exact_vectorized_dedup', action='store_false',
                    help='E-S6-R3 G4: pass --loop_dedup to train_slam (pre-G4 Python loop dedup)')
    ap.add_argument('--freeze-map', action='store_true', default=False,
                    help='E-S6-R3 gap ablation: add --freeze_map_after_bootstrap (attribution only; '
                         'changes training semantics, not a deliverable config)')
    ap.add_argument('--pose-chain', choices=['lidar_legacy', 'imu_fastlivo'], default='lidar_legacy',
                    help='E-S6-R3/P1: pass --pose_chain to train_slam (default lidar_legacy: flag omitted, '
                         'command unchanged). imu_fastlivo also passes --pose_chain_fastlivo_config.')
    ap.add_argument('--pose-chain-fastlivo-config', default=f'{LIVO_SRC}/config/m3dgr_mid360.yaml',
                    help='E-S6-R3/P1: FAST-LIVO2 yaml holding extrin_calib.extrinsic_R/T; only used '
                         'with --pose-chain imu_fastlivo')
    ap.add_argument('--seed', type=int, default=None,
                    help='E-S6-R2 §BJ follow-up: pass --seed N to train_slam '
                         '(default: omit, train_slam default 0)')
    ap.add_argument('--no-livo', dest='with_livo', action='store_false', default=True,
                    help='T-S6-6 w2: do not launch FAST-LIVO2 (no co-tenant control). '
                         'Requires --derived-bag, since without FAST-LIVO2 the only source '
                         'of /rgb_img, /aft_mapped_to_init and /cloud_registered is the bag.')
    ap.add_argument('--derived-bag', default='',
                    help='T-S6-6: replay these derived topics instead of Dynamic01; '
                         'implies the FAST-LIVO2 co-tenant is absent unless also --with-livo')
    ap.add_argument('--record-derived', default='',
                    help='T-S6-6 w1: also record /rgb_img, /aft_mapped_to_init and '
                         '/cloud_registered to this path during the measurement window')
    ap.add_argument('--train-extra-args', default='',
                    help='T-M4: raw flags appended verbatim to the train_slam.py command. '
                         'Used to turn on the T-M1 measurement entry and exactly one T-M4 '
                         'budget gate per arm, without teaching this runner about every '
                         'train_slam flag. Keep it a single shell word list, e.g. '
                         '("--train-extra-args", "--new_frame_priority_n 5").')
    args = ap.parse_args()

    if args.derived_bag and not Path(args.derived_bag).exists():
        raise SystemExit(f'--derived-bag not found: {args.derived_bag}')
    if not args.with_livo and not args.derived_bag:
        raise SystemExit('--no-livo needs --derived-bag; nothing else would produce '
                         'the three input topics')
    play_bag = args.derived_bag or BAG
    # train_slam 的 network_gui 固定绑 127.0.0.1:6009，上一个 run 残留会让本 run 启动即失败。
    if port_in_use(6009):
        raise SystemExit('port 6009 already in use (stale train_slam from a previous run?); '
                         'refusing to start')

    smoke = args.mode == 'smoke'
    measure_sec = args.measure_sec or (25 if smoke else 120)
    stabilize_sec = args.stabilize_sec or (6 if smoke else 10)
    hz_sec = args.hz_sec or (15 if smoke else 45)

    model_dir = REPO / 'output/s6' / args.run_id
    raw_dir = REPO / 'docs/stage6' / f's6_{args.run_id}_raw_results'
    model_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    log_dir = raw_dir / '_logs'
    log_dir.mkdir(exist_ok=True)
    # [T-S6-R3-Q0] keep bulky per-node logs out of git; artifacts stay in raw_dir
    ignore = raw_dir / '.gitignore'
    if not ignore.exists():
        ignore.write_text('_logs/\n')

    procs = {}
    monitors = {}
    ts_cmd = ''
    run_notes = {'run_id': args.run_id, 'mode': args.mode, 'clock_mode': args.clock_mode,
                 'bag': play_bag, 'source_bag': BAG,
                 'with_livo': args.with_livo, 'derived_bag': args.derived_bag,
                 'record_derived': args.record_derived,
                 'verbose_logs': args.verbose_logs, 'render_breakdown': args.render_breakdown,
                 'vectorized_dedup': args.vectorized_dedup,
                 'exact_vectorized_dedup': args.exact_vectorized_dedup,
                 'eval_wall_sec': args.eval_wall_sec,
                 'disable_iter_eval': args.disable_iter_eval,
                 'eval_wall_fast': args.eval_wall_fast,
                 'lockfree_dedup': args.lockfree_dedup, 'epoch_dedup': args.epoch_dedup, 'seed': args.seed,
                 'use_masked_adam': args.use_masked_adam,
                 'freeze_map': args.freeze_map,
                 # T-M4: the per-arm measurement flags and budget gate live here, so an
                 # archived raw_results directory records exactly what that arm ran.
                 'train_extra_args': args.train_extra_args,
                 'pose_chain': args.pose_chain,
                 'pose_chain_fastlivo_config': (args.pose_chain_fastlivo_config
                                                if args.pose_chain == 'imu_fastlivo' else ''),
                 'timing_detail': args.timing_detail, 'prep_call_detail': args.prep_call_detail,
                 'frame_identity_probe': args.frame_identity_probe,
                 'prequential_eval': args.prequential_eval,
                 'prequential_window_size': args.prequential_window_size,
                 'prequential_mask_dir': args.prequential_mask_dir,
                 'prequential_point_cloud_ingest': args.prequential_point_cloud_ingest,
                 'record_replay': args.record_replay,
                 'reuse_screenspace_buffer': args.reuse_screenspace_buffer,
                 'screenspace_buffer_no_add': args.screenspace_buffer_no_add,
                 'timing_detail_sample_every': args.timing_detail_sample_every,
                 'measure_sec': measure_sec, 'stabilize_sec': stabilize_sec,
                 'hz_sec': hz_sec, 'stamp_sec': args.stamp_sec,
                 'started_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                 'T0_epoch': None, 'T1_epoch': None, 'end_epoch': None}
    try:
        bag_ok = False
        for attempt in range(1, 4):
            info = ros(f'timeout 30 rosbag info {play_bag} 2>&1 | head -5', timeout=45)
            if 'duration' in info.stdout:
                bag_ok = True
                log('bag pre-check: ' + info.stdout.replace('\n', ' | ')[:170])
                break
            log(f'bag pre-check attempt {attempt}/3 failed: ' + info.stdout[:140])
            time.sleep(10)
        if not bag_ok:
            raise SystemExit('bag pre-check failed after retries; aborting')
        st = os.stat(play_bag)
        run_notes['bag_size'] = st.st_size
        run_notes['bag_mtime'] = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st.st_mtime))
        run_notes['bag_sha256'] = sha256_file(play_bag)
        (raw_dir / 'bag_sha256.txt').write_text(
            f'{run_notes["bag_sha256"]}  {play_bag}\nsize={st.st_size}\n'
            + ('' if play_bag == BAG else f'source_bag={BAG}\n'))

        # T-S6-6: a derived bag must outlast stabilize+measure, or the arm silently
        # starves mid-window and the FPS median describes a dead input.
        if args.derived_bag:
            # rosbag info prints "duration: 2:26s (146s)"; take the parenthesised seconds
            m = re.search(r'duration:\s*[\d:.]+s\s*\((\d+(?:\.\d+)?)s\)', info.stdout)
            if m is None:
                m = re.search(r'duration:\s*(\d+(?:\.\d+)?)s', info.stdout)
            dur = float(m.group(1)) if m else None
            run_notes['derived_bag_duration_sec'] = dur
            need = stabilize_sec + measure_sec + 10.0
            if dur is None or dur < need:
                raise SystemExit(
                    f'derived bag too short: duration={dur}s < needed {need:.0f}s '
                    f'(stabilize {stabilize_sec:.0f} + measure {measure_sec:.0f} + 10 margin). '
                    f'Re-record it with --record-derived over a full-length w1 run.')
            log(f'derived bag duration {dur:.1f}s covers the {need:.0f}s window')

        procs['roscore'] = start('source %s && exec roscore' % ROS_SETUP,
                                 log_dir / 'roscore.log')
        if not wait_for(lambda: ros('rosnode list', timeout=10).returncode == 0, 30, 'roscore'):
            raise SystemExit('roscore failed')
        if args.clock_mode == 'sim':
            r = ros('rosparam set /use_sim_time true', timeout=10)
            log(f'/use_sim_time=true set (rc={r.returncode})')

        if args.with_livo:
            procs['livo'] = start(
                f'source {ROS_SETUP} && source {LIVO_SETUP} && '
                f'exec roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false',
                log_dir / 'fastlivo.log')
            if not wait_for(lambda: rosnode_present('/laserMapping'), 60, 'FAST-LIVO2 /laserMapping'):
                raise SystemExit('FAST-LIVO2 launch failed')
        else:
            log('T-S6-6 w2: FAST-LIVO2 intentionally NOT launched (no-co-tenant control)')

        ts_cmd = (f'cd {REPO} && conda run --no-capture-output -n gs_env python -u train_slam.py '
                  f'-s dummy -m {model_dir} --calib_yaml {CALIB} '
                  f'--dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and '
                  f'--dynamic_voxel_frame_id camera_init --publish_dynamic_voxels '
                  f'--fps_log_interval_sec 5 --fps_window_sec 5'
                  + (' --frame_identity_probe_path frame_identity_probe.jsonl'
                     f' --frame_identity_probe_run_id {args.run_id}'
                     if args.frame_identity_probe else '')
                  + (' --prequential_eval'
                     f' --prequential_window_size {args.prequential_window_size}'
                     f' --prequential_run_id {args.run_id}'
                     if args.prequential_eval else '')
                  + (f' --prequential_mask_dir {args.prequential_mask_dir}'
                     if (args.prequential_eval and args.prequential_mask_dir) else '')
                  + (' --prequential_point_cloud_ingest' if args.prequential_point_cloud_ingest else '')
                  + (' --record_replay_dir replay' if args.record_replay else '')
                  + (' --verbose_slam_logs' if (args.verbose_logs or args.render_breakdown) else '')
                  + (' --enable_render_breakdown' if args.render_breakdown else '')
                  + (' --use_vectorized_dedup' if args.vectorized_dedup else '')
                  + ('' if args.exact_vectorized_dedup else ' --loop_dedup')
                  + ((' --eval_wall_sec ' + ' '.join(f'{s:g}' for s in args.eval_wall_sec))
                     if args.eval_wall_sec else '')
                  + (' --test_iterations 999999999' if args.disable_iter_eval else '')
                  + (' --eval_wall_fast' if args.eval_wall_fast else '')
                  + (' --lockfree_dedup' if args.lockfree_dedup else '')
                  + (' --use_epoch_dedup' if args.epoch_dedup else '')
                  + (' --enable_timing_detail' if args.timing_detail else '')
                  + (f' --timing_detail_sample_every {args.timing_detail_sample_every}'
                     if args.timing_detail else '')
                  + (' --enable_prep_call_detail' if args.prep_call_detail else '')
                  + (f' --prep_calls_flush_every {args.prep_calls_flush_every}'
                     if args.prep_call_detail else '')
                  + (' --reuse_screenspace_buffer' if args.reuse_screenspace_buffer else '')
                  + (' --screenspace_buffer_no_add' if args.screenspace_buffer_no_add else '')
                  + (' --use_masked_adam' if args.use_masked_adam else '')
                  + (' --freeze_map_after_bootstrap' if args.freeze_map else '')
                  + (f' --seed {args.seed}' if args.seed is not None else '')
                  + (' ' + args.train_extra_args if args.train_extra_args else '')
                  + (f' --pose_chain imu_fastlivo --pose_chain_fastlivo_config {args.pose_chain_fastlivo_config}'
                     if args.pose_chain == 'imu_fastlivo' else ''))
        train_log = model_dir / 'train_stdout.log'
        procs['train'] = start(ts_cmd, train_log)
        if not wait_for_log(train_log, 'Waiting for first point cloud', 60):
            raise SystemExit('train_slam did not reach bootstrap wait')
        capture_provenance(raw_dir, model_dir)
        log(f'provenance captured -> {raw_dir}')

        if args.record_derived:
            Path(args.record_derived).parent.mkdir(parents=True, exist_ok=True)
            procs['rec'] = start(
                f'source {ROS_SETUP} && exec rosbag record -O {args.record_derived} '
                + ' '.join(DERIVED_TOPICS), log_dir / 'record.log')
            log(f'recording derived topics -> {args.record_derived}')

        procs['bag'] = start(
            f'source {ROS_SETUP} && exec rosbag play '
            + ('' if args.clock_mode == 'wall' else '--clock ')
            + f'-d 3 {play_bag}', log_dir / 'bag.log')
        time.sleep(6)
        if procs['bag']['proc'].poll() is not None:
            tail = (log_dir / 'bag.log').read_text(errors='ignore')[-400:]
            raise SystemExit(f'rosbag play exited early rc={procs["bag"]["proc"].poll()}: {tail}')
        if not wait_for_log(train_log, 'Data flowing. Starting training loop.', 150):
            raise SystemExit('train_slam never started the loop (no data?)')
        run_notes['T0_epoch'] = time.time()

        if args.with_rviz:
            rviz_cfg = raw_dir / 's6.rviz'
            rviz_cfg.write_text(RVIZ_CFG)
            procs['rviz'] = start(f'source {ROS_SETUP} && exec rviz -d {rviz_cfg}',
                                  log_dir / 'rviz.log',
                                  env=dict(BASE_ENV, DISPLAY=os.environ.get('DISPLAY', ':1')))

        time.sleep(stabilize_sec)
        run_notes['T1_epoch'] = time.time()
        log(f'steady window T1={run_notes["T1_epoch"]:.0f}; measuring {measure_sec}s '
            f'(hz {hz_sec}s, stamps {args.stamp_sec}s, gpu {measure_sec+30:.0f}s)')

        # ── same-window parallel monitoring (review §AW P1) ────────────────
        for t in TOPICS:
            monitors[f'hz_{t}'] = start(
                f'source {ROS_SETUP} && timeout {hz_sec} rostopic hz /slam_2dgs/{t}',
                raw_dir / f'_hz_{t}.log')
        for t in TOPICS:
            monitors[f'stamp_{t}'] = start(
                f'source {ROS_SETUP} && timeout {args.stamp_sec} '
                f'rostopic echo -n 10 /slam_2dgs/{t}/header',
                raw_dir / f'_stamp_{t}.log')
        monitors['tf'] = start(f'source {ROS_SETUP} && timeout 15 rostopic echo -n 40 /tf',
                               raw_dir / '_tf_echo.log')
        monitors['gpu'] = start(
            f'timeout {int(measure_sec + 30)} nvidia-smi --query-gpu=timestamp,memory.used '
            f'--format=csv -l 1', raw_dir / 'gpu_mem.csv')
        # T-S6-6: plan §12.2 names "缺 GPU 利用率采样" as a gap. Kept in a separate
        # file because s6_analyze_runs.gpu_peak() parses gpu_mem.csv positionally
        # and run001/002/diag001 share that format. Note this cannot retroactively
        # attribute run001/002 -- it only characterizes newly captured arms.
        monitors['gpu_util'] = start(
            f'timeout {int(measure_sec + 30)} nvidia-smi --query-gpu='
            f'timestamp,utilization.gpu,utilization.memory,memory.used '
            f'--format=csv -l 1', raw_dir / 'gpu_util.csv')

        if args.with_rviz:
            time.sleep(15)
            take_screenshot(raw_dir)

        elapsed = time.time() - run_notes['T1_epoch']
        if elapsed < measure_sec:
            log(f'waiting {measure_sec-elapsed:.0f}s to complete the steady window')
            time.sleep(measure_sec - elapsed)

        for name, m in monitors.items():
            finish(m, timeout=5.0 if name != 'gpu' else 2.0)
        assemble_monitor_outputs(raw_dir, monitors)
        status = {name: {'cmd': m['cmd'], 'start': m['start'], 'end': m['end'],
                         'rc': m['rc']} for name, m in monitors.items()}
        (raw_dir / 'monitor_status.json').write_text(json.dumps(status, indent=2))
        log('monitors finished; status -> monitor_status.json')

    finally:
        run_notes['end_epoch'] = time.time()
        for name in ['train', 'bag', 'rec', 'rviz', 'livo', 'roscore']:
            # The training process owns the T-M1 post-loop re-evaluation over every
            # frame it ever trained on. At the default 8 s grace that work is always
            # SIGKILLed, so the live runs would systematically lose their history and
            # final-quality numbers. Give train a minute and a half, everything else
            # the original short grace.
            stop(procs.get(name), name,
                 int_timeout=90.0 if name == 'train' else 8.0)
        for name in ['gpu', 'gpu_util']:
            if procs.get(name) and procs[name]['proc'].poll() is None:
                stop(procs[name], name)
        for name, m in monitors.items():
            if m['proc'].poll() is None:
                stop(m, f'monitor_{name}')
            if m['file'] and not m['file'].closed:
                m['file'].close()
        for name in ['fps_log.csv', 'loss_log.csv', 'slam_cfg.json', 'train_stdout.log',
                     'convergence_report.json', 'frame_identity_probe.jsonl',
                     'prequential_eval.csv', 'prequential_uid_map.csv',
                     'prequential_window_summary.csv', 'prequential_outcomes.csv',
                     'prequential_uid_map_summary.json',
                     # [T-M1/T-M4] measurement entry artifacts a live run must keep:
                     # per-frame scores keyed by RGB MD5, the per-frame lifecycle, the
                     # per-reason prune accounting and the renamed 5-sample logs.
                     'eval_frames.csv', 'frame_lifecycle.csv', 'eval_window_summary.csv',
                     'eval_log_5sample.csv', 'eval_log_5sample_metrics.csv',
                     'wall_eval_frames.csv', 'prune_log.csv']:
            src = model_dir / name
            if src.exists():
                shutil.copy2(src, raw_dir / name)
        replay_manifest = model_dir / 'replay' / 'manifest.jsonl'
        if replay_manifest.exists():
            shutil.copy2(replay_manifest, raw_dir / 'replay_manifest.jsonl')
        prep_csv = model_dir / 'prep_calls.csv'
        if prep_csv.exists():
            # E-S6-R2 Task-O4b: archive under the raw-results naming convention.
            shutil.copy2(prep_csv, raw_dir / f's6_{args.run_id}_prep_calls.csv')
        ss_stats = model_dir / 'screenspace_buffer_stats.json'
        if ss_stats.exists():
            # E-S6-R2 Task-O4c V1 audit (realloc_count etc.).
            shutil.copy2(ss_stats, raw_dir / 'screenspace_buffer_stats.json')
        masked_adam_stats = model_dir / 'masked_adam_stats.json'
        if masked_adam_stats.exists():
            # E-S6-R3 Task-S1 audit (optimizer step counts etc.).
            shutil.copy2(masked_adam_stats, raw_dir / 'masked_adam_stats.json')
        notes = [f'# T-S6-3 run notes（{args.run_id}）', '',
                 f'- 执行方式：agent 按用户指令用 `scripts/s6_run_online.py` 执行（五终端流程等价）；',
                 '  原始可视化（rviz 截图）仍建议人工复核。',
                 f'- 日期：{run_notes["started_at"]}',
                 f'- 时钟模式：{"sim（/use_sim_time=true + rosbag --clock）" if args.clock_mode == "sim" else "wall-clock"}',
                 f'- FAST-LIVO2 同机：{"是（已启动 /laserMapping）" if args.with_livo else "否（T-S6-6 w2 无同机租户对照，未启动）"}',
                 f'- 回放 bag：{play_bag}',
                 f'- bag sha256：{run_notes.get("bag_sha256")}']
        if play_bag != BAG:
            notes.append(
                f'- 派生 bag（录制自 w1 同窗）：时长 '
                f'{run_notes.get("derived_bag_duration_sec")}s，'
                f'与 w3 的唯一差别是 FAST-LIVO2 是否在跑')
        if args.record_derived:
            notes.append(f'- 本臂同时录制派生话题 -> {args.record_derived}')
        if args.frame_identity_probe:
            notes.append('- T-S6-R3-Q0 帧标识探针：`frame_identity_probe.jsonl`'
                         '（诊断专用，默认 OFF；记录每关键帧 uid/ts/header_ts/recv_ts/'
                         'lidar_cloud_ts/图像 MD5 及 drop/flush 事件）')
        if args.record_replay:
            notes.append('- T-S6-R3-Q0 keyframe 录制：`--record_replay_dir replay`'
                         '（`replay_manifest.jsonl` 已归档；原始 npz 在 output/ 下，未入 git）')
        if args.prequential_eval:
            notes.append('- T-S6-R3-Q1 序贯评测：`--prequential_eval`'
                         f'（window={args.prequential_window_size}，mask_dir='
                         f'{args.prequential_mask_dir or "<none: full-only>"}）；'
                         '`prequential_eval.csv` / `prequential_uid_map.csv` / '
                         '`prequential_window_summary.csv` 已归档')
        notes += [
                 f'- T0（Data flowing，epoch）：{run_notes["T0_epoch"]}',
                 f'- T1（稳态起点，epoch）：{run_notes["T1_epoch"]}',
                 f'- 结束（epoch）：{run_notes["end_epoch"]}',
                 f'- 测量配置：stabilize={stabilize_sec}s, measure={measure_sec}s, hz={hz_sec}s, '
                 f'stamps={args.stamp_sec}s（并行同窗）',
                 f'- FAST-LIVO2 provenance：fastlivo2_git.txt（HEAD+status+完整 diff）'
                 f'、fastlivo2_untracked.txt（未跟踪配置内容+sha256）',
                 f'- GS provenance：gs_git.txt；参数快照（训练节点启动后）：ros_params.yaml',
                 f'- 标定：{CALIB}（agent 已核对与 FAST-LIVO2 camera_pinhole_m3dgr.yaml 内参一致）',
                 f'- 命令：`{ts_cmd}`', '']
        (raw_dir / 'run_notes.md').write_text('\n'.join(notes))
        (raw_dir / 's6_run_meta.json').write_text(json.dumps(run_notes, indent=2))
        log(f'run finished; artifacts -> {raw_dir}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
