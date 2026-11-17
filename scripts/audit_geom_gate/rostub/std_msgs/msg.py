"""std_msgs stub."""


class Header:
    def __init__(self, seq=0, stamp=None, frame_id=''):
        self.seq = seq
        self.stamp = stamp
        self.frame_id = frame_id


class ColorRGBA:
    def __init__(self):
        self.r = 0.0
        self.g = 0.0
        self.b = 0.0
        self.a = 1.0


class String:
    """Minimal std_msgs/String stand-in: ``data`` defaults to ``''``.

    Only the constructor/default contract used by the CPU production test is
    provided; this is not a new message framework.
    """

    def __init__(self, data=''):
        self.data = data
