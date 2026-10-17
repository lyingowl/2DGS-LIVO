"""Task-local ROS master helpers for the D5 smoke test and the one real run."""
from __future__ import annotations

import os
import signal
import socket
import subprocess
import time
from pathlib import Path


def ros_env(port):
    env = os.environ.copy()
    env['ROS_MASTER_URI'] = 'http://127.0.0.1:%d' % int(port)
    env['ROS_IP'] = '127.0.0.1'
    env['ROS_HOSTNAME'] = '127.0.0.1'
    ros_py = '/opt/ros/noetic/lib/python3/dist-packages'
    if ros_py not in env.get('PYTHONPATH', ''):
        env['PYTHONPATH'] = ros_py + (':' + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    return env


def wait_master(port, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(('127.0.0.1', int(port)), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def start_roscore(port, log_path):
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = open(path, 'w')
    proc = subprocess.Popen(
        ['roscore', '-p', str(int(port))], env=ros_env(port),
        stdout=stream, stderr=subprocess.STDOUT, preexec_fn=os.setsid)
    if not wait_master(port):
        stop_process(proc)
        raise RuntimeError('ROS master did not start on port %d; see %s' % (port, path))
    return proc, stream


def stop_process(proc, timeout=10.0):
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGINT)
    except OSError:
        try:
            proc.terminate()
        except OSError:
            return
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            pass
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            pass
