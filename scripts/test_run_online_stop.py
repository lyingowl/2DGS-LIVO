"""Offline tests for s6_run_online.stop() / port_in_use(); no ROS, no GPU."""
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import s6_run_online as r  # noqa: E402

STUBBORN = ("import signal,socket,time;"
            "signal.signal(signal.SIGINT,signal.SIG_IGN);"
            "signal.signal(signal.SIGTERM,signal.SIG_IGN);"
            "s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);"
            "s.bind(('127.0.0.1',{port}));s.listen(1);time.sleep(600)")


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def wait_bound(port, sec=10):
    t0 = time.time()
    while time.time() - t0 < sec:
        if r.port_in_use(port):
            return True
        time.sleep(0.1)
    return False


def case(label, wrapper, port):
    m = r.spawn(wrapper.format(py=sys.executable, code=STUBBORN.format(port=port)),
                f'/tmp/test_stop_{label}.log')
    assert wait_bound(port), f'{label}: child never bound port {port}'
    tree = r._descendants(m['proc'].pid)
    assert tree, f'{label}: no descendants found'
    t0 = time.time()
    r.stop(m, label, int_timeout=1.0)
    dt = time.time() - t0
    alive = [p for p in tree if r._alive(p)]
    assert not alive, f'{label}: still alive {alive}'
    assert not r.port_in_use(port), f'{label}: port {port} still bound'
    m['file'].close()
    print(f'[{label}] OK tree={len(tree)} stop={dt:.1f}s port freed')


def main():
    # 1) 子进程忽略 INT/TERM，与 bash 同进程组（"; true" 阻止 bash 直接 exec）。
    case('same_pgrp', "{py} -c \"{code}\"; true", free_port())
    # 2) 孙进程用 setsid 脱离进程组，killpg 打不到它（复现 rb_diag030 的残留）。
    case('setsid_grandchild', "setsid {py} -c \"{code}\" & wait", free_port())
    # 3) bash 先退出、孙进程被 init 收养：stop() 事先记下的进程树仍能覆盖。
    case('orphaned', "setsid {py} -c \"{code}\" & sleep 30", free_port())

    port = free_port()
    assert not r.port_in_use(port)
    with socket.socket() as s:
        s.bind(('127.0.0.1', port))
        s.listen(1)
        assert r.port_in_use(port)
    print('[port_in_use] OK')
    print('ALL PASSED')


if __name__ == '__main__':
    main()
