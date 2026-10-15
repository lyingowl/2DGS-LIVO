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
