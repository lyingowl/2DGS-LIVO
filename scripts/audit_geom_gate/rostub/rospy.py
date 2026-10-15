"""Minimal rospy stand-in for offline-replay runs (no ROS install present).

Only the API surface train_slam.py / ros_bridge.py / scene/__init__.py touch is
provided. train_slam._install_offline_rospy_fallbacks() overrides the log
helpers and is_shutdown() on the replay path, so these bodies matter only for
imports and for the rare call that happens before that installer runs.
"""

import time as _time


def _fmt(msg, args):
    if args:
        try:
            return msg % args
        except TypeError:
            return ' '.join([str(msg), *[str(a) for a in args]])
    return str(msg)


def loginfo(msg, *args, **kwargs):
    print('[INFO] ' + _fmt(msg, args))


def logwarn(msg, *args, **kwargs):
    print('[WARN] ' + _fmt(msg, args))


def logerr(msg, *args, **kwargs):
    print('[ERROR] ' + _fmt(msg, args))


def logdebug(msg, *args, **kwargs):
    pass


def loginfo_throttle(period, msg, *args, **kwargs):
    loginfo(msg, *args)


def logwarn_throttle(period, msg, *args, **kwargs):
    logwarn(msg, *args)


def logerr_throttle(period, msg, *args, **kwargs):
    logerr(msg, *args)


def logdebug_throttle(period, msg, *args, **kwargs):
    pass


def is_shutdown():
    return False


def init_node(name=None, **kwargs):
    return None


def get_param(name, default=None):
    return default


class ROSException(Exception):
    pass


class Time:
    def __init__(self, secs=0.0, nsecs=0):
        self.secs = int(secs)
        self.nsecs = int(nsecs) + int((secs - int(secs)) * 1e9)

    @classmethod
    def now(cls):
        return cls(_time.time())

    @classmethod
    def from_sec(cls, s):
        return cls(float(s))

    def to_sec(self):
        return self.secs + self.nsecs * 1e-9

    def __sub__(self, other):
        return Duration(self.to_sec() - other.to_sec())

    def __lt__(self, other):
        return self.to_sec() < other.to_sec()

    def __le__(self, other):
        return self.to_sec() <= other.to_sec()

    def __repr__(self):
        return 'Time(%.6f)' % self.to_sec()


class Duration:
    def __init__(self, secs=0.0):
        self.secs = int(secs)
        self.nsecs = int((secs - int(secs)) * 1e9)

    def to_sec(self):
        return self.secs + self.nsecs * 1e-9


class Rate:
    def __init__(self, hz):
        self.period = 1.0 / max(1e-6, float(hz))

    def sleep(self):
        _time.sleep(self.period)


class Publisher:
    def __init__(self, name, cls, queue_size=1, **kwargs):
        self.name = name
        self.cls = cls

    def publish(self, msg):
        return None

    def unregister(self):
        return None


class Subscriber:
    def __init__(self, name, cls, callback=None, **kwargs):
        self.name = name

    def unregister(self):
        return None
