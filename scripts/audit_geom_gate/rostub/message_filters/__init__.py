"""message_filters stub (online ros_bridge path only; unused in replay)."""


def Subscriber(*args, **kwargs):
    raise RuntimeError('message_filters is stubbed out; ROS topics are unavailable')


class ApproximateTimeSynchronizer:
    def __init__(self, subs, queue_size, slop, **kwargs):
        self._subs = subs

    def registerCallback(self, cb, *args, **kwargs):
        self._cb = cb
