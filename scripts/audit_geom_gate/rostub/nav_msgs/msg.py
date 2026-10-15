"""nav_msgs stub: Odometry, used only by the online ros_bridge path."""

from std_msgs.msg import Header


class PoseWithCovariance:
    def __init__(self):
        self.pose = None
        self.covariance = [0.0] * 36


class TwistWithCovariance:
    def __init__(self):
        self.twist = None
        self.covariance = [0.0] * 36


class Odometry:
    def __init__(self):
        self.header = Header()
        self.child_frame_id = ''
        self.pose = PoseWithCovariance()
        self.twist = TwistWithCovariance()
