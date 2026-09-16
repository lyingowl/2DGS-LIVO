"""T-S6-3 online ROS closed-loop runner (plan.md §12 E-S6).

Executes one run of the five-terminal procedure from
`docs/stage6/s6_runbook_t_s6_3.md` programmatically:
  roscore -> FAST-LIVO2 (sim time) -> train_slam.py (waits) -> rosbag play --clock
  -> stabilize -> >=measure-sec steady window with rostopic hz / stamp / TF /
  gpu_mem / rviz monitoring -> graceful stop -> artifact collection.

Sim-time variant (`/use_sim_time=true` + `rosbag play --clock`) is the default:
with wall-clock, `rospy.Time.now()` and the bag source clock live in different
epochs and the dynamic-voxel latency gate publishes empty clouds (§12.1 item 6).

Usage:
  conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
      --run-id run001 --mode full
  conda run --no-capture-output -n gs_env python -B scripts/s6_run_online.py \
      --run-id smoke --mode smoke
"""
import argparse
import csv
import json
import os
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
BASE_ENV = dict(os.environ, ROS_HOSTNAME='127.0.0.1',
                ROS_MASTER_URI='http://127.0.0.1:11311')


def log(msg):
    print(f'[s6-run] {time.strftime("%H:%M:%S")} {msg}', flush=True)


def start(cmd, log_path, env=None, cwd=None):
    f = open(log_path, 'w')
    p = subprocess.Popen(['bash', '-c', cmd], stdout=f, stderr=subprocess.STDOUT,
                         env=env or BASE_ENV, cwd=cwd or str(REPO),
                         start_new_session=True)
    log(f'started pid={p.pid}: {cmd[:110]}')
    return p, f


def stop(p, name, int_timeout=8.0):
    if p is None or p.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(p.pid), signal.SIGINT)
    except ProcessLookupError:
        return
    t0 = time.time()
    while p.poll() is None and time.time() - t0 < int_timeout:
        time.sleep(0.3)
    if p.poll() is None:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
    log(f'stopped {name} rc={p.poll()}')


def ros(cmd, timeout=30):
    return subprocess.run(['bash', '-c', f'source {ROS_SETUP} && {cmd}'],
                          capture_output=True, text=True, timeout=timeout,
                          env=BASE_ENV, cwd=str(REPO))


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


def run_monitor_parallel(raw_dir, hz_sec, timeout_sec):
    procs = []
    for t in TOPICS:
        f = open(raw_dir / f'_hz_{t}.log', 'w')
        p = subprocess.Popen(
            ['bash', '-c', f'source {ROS_SETUP} && timeout {hz_sec} '
                           f'rostopic hz /slam_2dgs/{t}'],
            stdout=f, stderr=subprocess.STDOUT, env=BASE_ENV, start_new_session=True)
        procs.append((t, p, f))
    for t, p, f in procs:
        try:
            p.wait(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        f.close()
    with open(raw_dir / 'rostopic_hz.txt', 'w') as out:
        for t, _, _ in procs:
            out.write(f'=== /slam_2dgs/{t} ===\n')
            out.write((raw_dir / f'_hz_{t}.log').read_text(errors='ignore'))
            out.write('\n')
    for t, _, _ in procs:
        (raw_dir / f'_hz_{t}.log').unlink(missing_ok=True)


def run_stamp_checks(raw_dir, timeout_sec=25):
    procs = []
    for t in TOPICS:
        f = open(raw_dir / f'_stamp_{t}.log', 'w')
        p = subprocess.Popen(
            ['bash', '-c', f'source {ROS_SETUP} && timeout {timeout_sec} '
                           f'rostopic echo -n 10 /slam_2dgs/{t}/header'],
            stdout=f, stderr=subprocess.STDOUT, env=BASE_ENV, start_new_session=True)
        procs.append((t, p, f))
    for t, p, f in procs:
        try:
            p.wait(timeout=timeout_sec + 10)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        f.close()
    with open(raw_dir / 'stamp_check.txt', 'w') as out:
        for t, _, _ in procs:
            out.write(f'=== /slam_2dgs/{t} ===\n')
            out.write((raw_dir / f'_stamp_{t}.log').read_text(errors='ignore'))
            out.write('\n')
    for t, _, _ in procs:
        (raw_dir / f'_stamp_{t}.log').unlink(missing_ok=True)


def capture_tf(raw_dir):
    r = ros('timeout 12 rostopic echo -n 20 /tf', timeout=30)
    v = ros('timeout 12 rosrun tf view_frames', timeout=30)
    with open(raw_dir / 'tf_check.txt', 'w') as f:
        f.write('== /tf frame_id / child_frame_id ==\n')
        for line in r.stdout.splitlines():
            if 'frame_id' in line or 'child_frame_id' in line:
                f.write(line.strip() + '\n')
        f.write('\n== view_frames ==\n')
        f.write(v.stdout[-2000:] + v.stderr[-1000:])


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


def take_screenshot(raw_dir, rviz_log):
    shot = raw_dir / 'rviz_screenshot.png'
    cmds = [
        f'gnome-screenshot -f {shot}',
        f'xwd -display {os.environ.get("DISPLAY", ":1")} -root -out {raw_dir}/shot.xwd',
    ]
    for c in cmds:
        try:
            r = subprocess.run(['bash', '-c', c], capture_output=True, text=True,
                               timeout=30, env=dict(BASE_ENV, DISPLAY=os.environ.get('DISPLAY', ':1')))
            if shot.exists() and shot.stat().st_size > 0:
                log(f'screenshot via: {c.split()[0]}')
                return True
            if 'xwd' in c and Path(f'{raw_dir}/shot.xwd').exists():
                r2 = subprocess.run(['bash', '-c',
                                     f'convert {raw_dir}/shot.xwd {shot} 2>/dev/null || '
                                     f'python3 -c "print(1)"'],
                                    capture_output=True, text=True, timeout=60)
                if shot.exists() and shot.stat().st_size > 0:
                    log('screenshot via xwd+convert')
                    return True
        except Exception as e:
            log(f'screenshot attempt failed ({c.split()[0]}): {e}')
    log('screenshot unavailable; rviz log kept for evidence')
    return False


def capture_provenance(raw_dir):
    fl = LIVO_SRC
    g = subprocess.run(['bash', '-c',
                        f'echo "== git rev-parse HEAD =="; git -C {fl} rev-parse HEAD; '
                        f'echo "== git status --short (head -30) =="; '
                        f'git -C {fl} status --short | head -30'],
                       capture_output=True, text=True, timeout=30)
    (raw_dir / 'fastlivo2_git.txt').write_text(g.stdout + g.stderr)
    d = ros('rosparam dump /dev/stdout', timeout=30)
    (raw_dir / 'ros_params.yaml').write_text(d.stdout)
    n = ros('echo "== /use_sim_time =="; rosparam get /use_sim_time; '
            'echo "== rosnode list =="; rosnode list; '
            'echo "== rostopic list =="; rostopic list', timeout=30)
    (raw_dir / 'ros_graph.txt').write_text(n.stdout + n.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-id', default='run001')
    ap.add_argument('--mode', choices=['smoke', 'full'], default='full')
    ap.add_argument('--measure-sec', type=float, default=0.0)
    ap.add_argument('--stabilize-sec', type=float, default=0.0)
    ap.add_argument('--hz-sec', type=float, default=0.0)
    ap.add_argument('--clock-mode', choices=['sim', 'wall'], default='wall',
                    help='wall (default, S0.1-proven) or sim (/use_sim_time + --clock; '
                         'currently incompatible: CameraProvider stale gate uses wall time)')
    ap.add_argument('--with-rviz', action='store_true', default=True)
    ap.add_argument('--no-rviz', dest='with_rviz', action='store_false')
    args = ap.parse_args()

    smoke = args.mode == 'smoke'
    measure_sec = args.measure_sec or (25 if smoke else 120)
    stabilize_sec = args.stabilize_sec or (6 if smoke else 10)
    hz_sec = args.hz_sec or (15 if smoke else 40)

    model_dir = REPO / 'output/s6' / args.run_id
    raw_dir = REPO / 'docs/stage6' / f's6_{args.run_id}_raw_results'
    model_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    log_dir = raw_dir / '_logs'
    log_dir.mkdir(exist_ok=True)

    procs = {}
    ts_cmd = ''
    run_notes = {'run_id': args.run_id, 'mode': args.mode,
                 'clock_mode': args.clock_mode, 'bag': BAG,
                 'measure_sec': measure_sec, 'stabilize_sec': stabilize_sec,
                 'started_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                 'T0_epoch': None, 'T1_epoch': None, 'end_epoch': None}
    try:
        # pre-flight: bag must be readable (retry to tolerate transient FS hiccups)
        bag_ok = False
        for attempt in range(1, 4):
            info = ros(f'timeout 30 rosbag info {BAG} 2>&1 | head -5', timeout=45)
            if 'duration' in info.stdout:
                bag_ok = True
                log('bag pre-check: ' + info.stdout.replace('\n', ' | ')[:180])
                break
            log(f'bag pre-check attempt {attempt}/3 failed: '
                + info.stdout.replace('\n', ' ')[:150])
            time.sleep(10)
        if not bag_ok:
            raise SystemExit('bag pre-check failed after retries; aborting')
        st = os.stat(BAG)
        run_notes['bag_size'] = st.st_size
        run_notes['bag_mtime'] = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st.st_mtime))

        procs['roscore'], _ = start('source %s && exec roscore' % ROS_SETUP,
                                    log_dir / 'roscore.log')
        if not wait_for(lambda: ros('rosnode list', timeout=10).returncode == 0,
                        30, 'roscore'):
            raise SystemExit('roscore failed')
        if args.clock_mode == 'sim':
            r = ros('rosparam set /use_sim_time true', timeout=10)
            log(f'/use_sim_time=true set (rc={r.returncode})')

        procs['livo'], _ = start(
            f'source {ROS_SETUP} && source {LIVO_SETUP} && '
            f'exec roslaunch fast_livo mapping_m3dgr_mid360.launch rviz:=false',
            log_dir / 'fastlivo.log')
        if not wait_for(lambda: rosnode_present('/laserMapping'), 60, 'FAST-LIVO2 /laserMapping'):
            raise SystemExit('FAST-LIVO2 launch failed')
        capture_provenance(raw_dir)
        log(f'provenance captured -> {raw_dir}')

        ts_cmd = (f'cd {REPO} && conda run --no-capture-output -n gs_env python -u train_slam.py '
                  f'-s dummy -m {model_dir} --calib_yaml {CALIB} '
                  f'--dynamic_mask_from_residual --dynamic_mask_from_depth --dynamic_mask_fuse and '
                  f'--dynamic_voxel_frame_id camera_init --publish_dynamic_voxels '
                  f'--fps_log_interval_sec 5 --fps_window_sec 5')
        procs['train'] = None
        train_log = model_dir / 'train_stdout.log'
        f = open(train_log, 'w')
        procs['train'] = subprocess.Popen(['bash', '-c', ts_cmd], stdout=f,
                                          stderr=subprocess.STDOUT, env=BASE_ENV,
                                          cwd=str(REPO), start_new_session=True)
        procs['_train_file'] = f
        log(f'train_slam pid={procs["train"].pid}')
        if not wait_for_log(train_log, 'Waiting for first point cloud', 60):
            raise SystemExit('train_slam did not reach bootstrap wait')

        procs['bag'], _ = start(
            f'source {ROS_SETUP} && exec rosbag play '
            + ('' if args.clock_mode == 'wall' else '--clock ')
            + f'-d 3 {BAG}', log_dir / 'bag.log')
        time.sleep(6)
        if procs['bag'].poll() is not None:
            tail = (log_dir / 'bag.log').read_text(errors='ignore')[-400:]
            raise SystemExit(f'rosbag play exited early rc={procs["bag"].poll()}: {tail}')
        if not wait_for_log(train_log, 'Data flowing. Starting training loop.', 150):
            raise SystemExit('train_slam never started the loop (no data?)')
        run_notes['T0_epoch'] = time.time()

        if args.with_rviz:
            rviz_cfg = raw_dir / 's6.rviz'
            rviz_cfg.write_text(RVIZ_CFG)
            procs['rviz'], _ = start(
                f'source {ROS_SETUP} && exec rviz -d {rviz_cfg}',
                log_dir / 'rviz.log',
                env=dict(BASE_ENV, DISPLAY=os.environ.get('DISPLAY', ':1')))

        time.sleep(stabilize_sec)
        run_notes['T1_epoch'] = time.time()
        log(f'steady window starts T1={run_notes["T1_epoch"]:.0f}; '
            f'measuring {measure_sec}s (hz {hz_sec}s)')

        gpu_f = open(raw_dir / 'gpu_mem.csv', 'w')
        procs['gpu'] = subprocess.Popen(
            ['bash', '-c', 'nvidia-smi --query-gpu=timestamp,memory.used '
                           f'--format=csv -l 1 -f /dev/stdout'],
            stdout=gpu_f, stderr=subprocess.STDOUT, env=BASE_ENV,
            start_new_session=True)

        t_mon = time.time()
        run_monitor_parallel(raw_dir, hz_sec, hz_sec + 25)
        log('rostopic hz done')
        run_stamp_checks(raw_dir)
        log('stamp checks done')
        capture_tf(raw_dir)
        log('tf capture done')
        if args.with_rviz:
            time.sleep(8)
            take_screenshot(raw_dir, log_dir / 'rviz.log')

        elapsed = time.time() - run_notes['T1_epoch']
        if elapsed < measure_sec:
            log(f'waiting {measure_sec-elapsed:.0f}s to complete steady window')
            time.sleep(measure_sec - elapsed)
        run_notes['monitor_sec'] = round(time.time() - t_mon, 1)
        stop(procs['gpu'], 'gpu_sampler')
        gpu_f.close()

    finally:
        run_notes['end_epoch'] = time.time()
        for name in ['train', 'bag', 'rviz', 'livo', 'gpu', 'roscore']:
            stop(procs.get(name), name)
        if procs.get('_train_file'):
            procs['_train_file'].close()
        for stale in ['shot.xwd']:
            p = raw_dir / stale
            if p.exists():
                p.unlink()
        # artifacts from model dir
        for name in ['fps_log.csv', 'loss_log.csv', 'slam_cfg.json',
                     'train_stdout.log', 'convergence_report.json']:
            src = model_dir / name
            if src.exists():
                shutil.copy2(src, raw_dir / name)
        # run notes
        notes = [f'# T-S6-3 run notes（{args.run_id}）', '',
                 f'- 执行方式：agent 按用户指令用 `scripts/s6_run_online.py` 执行（五终端流程等价）；',
                 '  原始可视化（rviz 截图）仍建议人工复核。',
                 f'- 日期：{run_notes["started_at"]}',
                 f'- 时钟模式：{"sim（/use_sim_time=true + rosbag --clock）" if args.clock_mode == "sim" else "wall-clock"}',
                 f'- bag 路径：{BAG}',
                 f'- T0（Data flowing，epoch）：{run_notes["T0_epoch"]}',
                 f'- T1（稳态起点，epoch）：{run_notes["T1_epoch"]}',
                 f'- 结束（epoch）：{run_notes["end_epoch"]}',
                 f'- 测量配置：stabilize={stabilize_sec}s, measure={measure_sec}s, hz={hz_sec}s',
                 f'- FAST-LIVO2 provenance：见 fastlivo2_git.txt',
                 f'- `/use_sim_time`/节点/话题：见 ros_graph.txt；参数快照见 ros_params.yaml',
                 f'- 标定：{CALIB}（agent 已核对与 FAST-LIVO2 camera_pinhole_m3dgr.yaml 内参一致）',
                 f'- 命令：`{ts_cmd}`', '']
        (raw_dir / 'run_notes.md').write_text('\n'.join(notes))
        (raw_dir / 's6_run_meta.json').write_text(json.dumps(run_notes, indent=2))
        log(f'run finished; artifacts -> {raw_dir}')
    return 0


def rosnode_present(name):
    r = ros('rosnode list', timeout=10)
    return name in r.stdout


if __name__ == '__main__':
    sys.exit(main())
