import rospy
import numpy as np
import torch
from sensor_msgs.msg import Image, PointCloud2
from nav_msgs.msg import Odometry
from std_msgs.msg import String
import message_filters
from queue import Queue
import struct
import threading
import time
from collections import OrderedDict
from utils.tmr_flow import emit, ShutdownIncomplete
from utils.tmr_handshake import BagRecordProvenanceReader, topic_key
from utils.evidence_clock import build_evidence, new_clock_domain
from utils import service_runtime_probe as svc_runtime

# SVC-F2: every cloud callback gets a stable evidence id and the receive time
# is stamped here, in the actual ROS receive entry, before conversion/queueing.
# This process-wide domain is what makes a monotonic age meaningful.
PROCESS_CLOCK_DOMAIN = new_clock_domain()
_PROCESS_EVIDENCE_SEQ = 0
_PROCESS_EVIDENCE_LOCK = threading.Lock()


def next_evidence_id() -> str:
    global _PROCESS_EVIDENCE_SEQ
    with _PROCESS_EVIDENCE_LOCK:
        _PROCESS_EVIDENCE_SEQ += 1
        seq = _PROCESS_EVIDENCE_SEQ
    return 'ev-%s-%d' % (PROCESS_CLOCK_DOMAIN, seq)

# ─────────────────────────────────────────────────────────────────────────────
# [E-S6-R3/P1] 位姿链门控（默认 lidar_legacy = 改动前行为，逐字节不变）
#   lidar_legacy : w2c = T_cl · inv(T_wo)，把里程计当作 LiDAR 位姿（历史行为）
#   imu_fastlivo : w2c = T_cl · T_li · inv(T_wi)，与 FAST-LIVO2 vio.cpp:30-33,57-58
#                  一致（Rci=Rcl*Rli, Pci=Rcl*Pli+Pcl；里程计为 IMU 位姿）
# T_imu_lidar 语义：p_imu = R·p_lidar + t（FAST-LIVO2 extrin_calib.extrinsic_R/T）
# ─────────────────────────────────────────────────────────────────────────────
POSE_CHAIN_CHOICES = ('lidar_legacy', 'imu_fastlivo')


def _as_imu_lidar_4x4(R, t, source):
    R = np.asarray(R, dtype=np.float64).reshape(3, 3)
    t = np.asarray(t, dtype=np.float64).reshape(3)
    if not np.all(np.isfinite(R)) or not np.all(np.isfinite(t)):
        raise ValueError(f'[pose_chain] non-finite T_imu_lidar from {source}')
    if abs(np.linalg.det(R) - 1.0) > 1e-3 or np.abs(R @ R.T - np.eye(3)).max() > 1e-3:
        raise ValueError(f'[pose_chain] T_imu_lidar rotation from {source} is not orthonormal')
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t
    return T


def load_imu_lidar_extrinsic(fastlivo_config='', calib_yaml=''):
    """Return (T_imu_lidar 4x4, source_str). Raises on any failure (never identity fallback).

    Priority: FAST-LIVO2 config (extrin_calib.extrinsic_R/T, the values that actually
    produced the odometry) > calib yaml `T_imu_lidar`. If both are given, they must agree
    (max abs diff <= 1e-9), otherwise raise.
    """
    import yaml
    found = []
    if fastlivo_config:
        with open(fastlivo_config) as f:
            cfg = yaml.safe_load(f) or {}
        ext = cfg.get('extrin_calib') or {}
        if 'extrinsic_R' not in ext or 'extrinsic_T' not in ext:
            raise ValueError(f'[pose_chain] {fastlivo_config} has no extrin_calib.extrinsic_R/T')
        found.append((_as_imu_lidar_4x4(ext['extrinsic_R'], ext['extrinsic_T'], fastlivo_config),
                      f'fastlivo_config:{fastlivo_config}'))
    if calib_yaml:
        with open(calib_yaml) as f:
            cfg = yaml.safe_load(f) or {}
        if 'T_imu_lidar' in cfg:
            M = np.asarray(cfg['T_imu_lidar'], dtype=np.float64)
            if M.shape != (4, 4):
                raise ValueError(f'[pose_chain] T_imu_lidar in {calib_yaml} is not 4x4')
            found.append((_as_imu_lidar_4x4(M[:3, :3], M[:3, 3], calib_yaml),
                          f'calib_yaml:{calib_yaml}'))
    if not found:
        raise ValueError('[pose_chain] imu_fastlivo needs T_imu_lidar: pass --pose_chain_fastlivo_config '
                         'or a --calib_yaml containing T_imu_lidar (no identity fallback)')
    if len(found) == 2 and np.abs(found[0][0] - found[1][0]).max() > 1e-9:
        raise ValueError(f'[pose_chain] T_imu_lidar mismatch between {found[0][1]} and {found[1][1]}')
    return found[0]


def compose_w2c(T_lidar_camera, T_world_body, pose_chain='lidar_legacy', T_imu_lidar=None):
    """World->camera from odometry pose T_world_body (4x4)."""
    if pose_chain == 'lidar_legacy':
        return T_lidar_camera @ np.linalg.inv(T_world_body)
    if pose_chain == 'imu_fastlivo':
        if T_imu_lidar is None:
            raise ValueError('[pose_chain] imu_fastlivo requires T_imu_lidar')
        return T_lidar_camera @ np.linalg.inv(T_imu_lidar) @ np.linalg.inv(T_world_body)
    raise ValueError(f'[pose_chain] unknown pose_chain={pose_chain!r}')


class SLAMDataBridge:
    def __init__(self, T_lidar_camera=np.eye(4), verbose_logs: bool = False,
                 pose_chain: str = 'lidar_legacy', T_imu_lidar=None, flow=None,
                 bag_provenance_file=None, bag_run_id=None, bag_sha256=None,
                 pair_live=None, image_preprocess=None, dst_intrinsics=None,
                 oxford_profile=None, oxford_split_index=None,
                 oxford_recorder=None, cred_adapter=None):
        self._flow = flow
        self._cred_adapter = cred_adapter
        # [PAIR-LIVE-1] execution provenance.  None means completely OFF: no
        # receive tap, no per-message metadata, no file.  The recorder only
        # reads message fields; it never rewrites payload/header/seq.
        self._pair_live = pair_live
        self._pair_live_error_count = 0
        self._pair_live_last_error = None
        # GS-S4: the R3 camera-admission boundary consumes record-level
        # provenance.  Keep the receive tap available when a bag sidecar exists
        # even without the R4 ledger (probe mode); R4 events are still emitted
        # only when ``flow`` is present.
        if flow is not None or bag_provenance_file:
            self._flow_inputs = OrderedDict()
            self._flow_lock = threading.RLock()
        # PF1 record-level sidecar: one declared boundary per published bag
        # record.  Independent of ROS headers/ATS; the reader matches per-topic
        # publication order and returns None on a run/hash mismatch.
        self._bag_provenance = (
            BagRecordProvenanceReader(bag_provenance_file, run_id=bag_run_id,
                                      bag_sha256=bag_sha256)
            if bag_provenance_file else None)
        self._verbose_logs = bool(verbose_logs)
        # [E-S6-R3/P1] 位姿链门控；默认 lidar_legacy 时 odom_to_matrix 走改动前原式
        if pose_chain not in POSE_CHAIN_CHOICES:
            raise ValueError(f'[pose_chain] unknown pose_chain={pose_chain!r}')
        if pose_chain == 'imu_fastlivo' and T_imu_lidar is None:
            raise ValueError('[pose_chain] imu_fastlivo requires T_imu_lidar (no identity fallback)')
        self.pose_chain = pose_chain
        self.T_imu_lidar = None if T_imu_lidar is None else np.asarray(T_imu_lidar, dtype=np.float64)
        self._T_lidar_imu = None if self.T_imu_lidar is None else np.linalg.inv(self.T_imu_lidar)
        self._init_image_preprocess(image_preprocess, dst_intrinsics)
        # 1. 缓存队列：存放处理后的 Tensor/Numpy 数据
        self.T_lidar_camera = T_lidar_camera  # LiDAR 到 Camera 的固定变换矩阵 (根据实际安装调整)
        self._pose_lock = threading.Lock()
        self.keyframe_queue = Queue(maxsize=32)
        self.pointcloud_queue = Queue(maxsize=500)
        self._kf_lock = threading.Lock()
        self._init_kf_stats()

        # 话题名可通过 ROS 参数覆盖，默认值保持与当前代码一致
        self.image_topic = rospy.get_param('~image_topic', '/rgb_img')
        self.odom_topic = rospy.get_param('~odom_topic', '/aft_mapped_to_init')
        self.cloud_topic = rospy.get_param('~cloud_topic', '/cloud_registered')

        # 带时间戳的点云缓存，用于与 keyframe 做最近邻时间对齐
        # 只保留最近 N 帧，防止内存无限增长
        self._pc_cache = []          # list of (ts: float, pc_data: dict)
        self._pc_cache_maxlen = 30
        self._pc_cache_lock = threading.Lock()

        # RUN-END-A: callback admission gate.  Subscriptions are unregistered
        # first, then this gate waits for callbacks that already started.  A
        # callback arriving after the gate closes is counted and returns before
        # touching the flow ledger, reader or any queue.
        self._callback_cond = threading.Condition(threading.Lock())
        self._callbacks_active = 0
        self._accepting_callbacks = True
        self._late_callbacks = {}
        self._stop_lock = threading.Lock()
        self._stopped = False
        self._stop_timeout_sec = None

        # 时间对齐配置：'header' 使用消息头时间（默认），'recv' 使用接收时刻，'offset' 使用 header+time_offset_sec
        self.time_alignment_mode = rospy.get_param('~time_alignment_mode', 'header')
        self.time_offset_sec = rospy.get_param('~time_offset_sec', 0.0)

        # Oxford explicit profile.  None = legacy path, unchanged.
        self._oxford = None
        self._oxford_split = oxford_split_index
        self._oxford_recorder = oxford_recorder
        self._dst_intrinsics = dict(dst_intrinsics) if dst_intrinsics else None
        self._last_image_source_ts = None
        self._last_cloud_source_ts = None
        self._oxford_stats = dict(
            image_received=0, image_unknown_uid=0, image_test=0,
            cloud_received=0, cloud_unknown_uid=0, cloud_heldout_uid=0,
            cloud_rejected_points=0, cloud_accepted=0,
            meta_received=0, meta_invalid=0, cloud_meta_conflict=0,
            cloud_pending=0, cloud_pending_flushed=0,
            cloud_pending_expired=0, cloud_duplicate=0,
        )
        if oxford_profile:
            from utils.oxford_source import SourceMetaCache
            self._oxford = dict(oxford_profile)
            self._oxford_meta = SourceMetaCache(
                capacity=int(self._oxford.get('meta_cache_capacity', 4096)))
            topic = str(self._oxford.get('source_meta_topic',
                                         '/slam_2dgs/source_meta'))
            self._oxford_meta_sub = rospy.Subscriber(
                topic, String, self._oxford_meta_callback, queue_size=200)
            rospy.loginfo('[SLAMDataBridge] Oxford profile enabled: split=%s '
                          'meta_topic=%s recorder=%s',
                          getattr(self._oxford_split, 'path', None),
                          topic, oxford_recorder is not None)
            # Cross-topic ordering: a cloud may arrive before its sidecar.
            # Bounded pending (16 clouds / 0.25 s wall), never a blind match.
            self._oxford_pending = OrderedDict()
            self._oxford_pending_lock = threading.Lock()
            self._oxford_pending_limit = 16
            self._oxford_pending_ttl = 0.25
            self._oxford_seen_clouds = OrderedDict()

        # [T0] 点云链路永久计数器：run_002 录制截断后按 plan.md §7.11.6 T0 要求加入，
        # 用于在下一次录制中区分「发布端停发 / 队列满静默丢弃 / 消费端停摆」。
        # 各分支含义见 docs/stage1/run002_cloud_truncation_rootcause.md 的检测指南。
        self._init_pc_stats()

        # 2. 同步订阅器：Image + Odometry
        # 使用 message_filters.Subscriber 包装原始订阅器
        self.img_sub = message_filters.Subscriber(self.image_topic, Image)
        self.odom_sub = message_filters.Subscriber(self.odom_topic, Odometry)

        # Register before ATS so receive is observed before a synchronous match.
        # With a bag sidecar this tap also runs in R3-only probe mode (flow is
        # None); it then records provenance without writing R4 events.
        if flow is not None or self._bag_provenance is not None:
            self.img_sub.registerCallback(lambda msg: self._flow_receive('rgb', msg))
            self.odom_sub.registerCallback(lambda msg: self._flow_receive('odom', msg))
        # [PAIR-LIVE-1] Receive tap must run before ATS, otherwise a synchronous
        # match can release the message object first.  It is registered after
        # the R4 flow tap and before ApproximateTimeSynchronizer.
        if pair_live is not None:
            self.img_sub.registerCallback(lambda msg: self._pair_receive('rgb', msg))
            self.odom_sub.registerCallback(lambda msg: self._pair_receive('odom', msg))

        # ApproximateTimeSynchronizer: 允许时间戳有微小差异 (slop 单位为秒)
        self.ts = message_filters.ApproximateTimeSynchronizer(
            [self.img_sub, self.odom_sub],
            queue_size=10,
            slop=0.05
        )
        self.ts.registerCallback(self.sync_callback)

        # 3. 异步订阅：PointCloud2 (独立频率更新)
        self.pc_sub = rospy.Subscriber(self.cloud_topic, PointCloud2, self.pc_callback)

        self._first_image_logged = False
        rospy.loginfo(
            "GS-SLAM Bridge Initialized. image_topic=%s odom_topic=%s cloud_topic=%s",
            self.image_topic, self.odom_topic, self.cloud_topic,
        )
        rospy.loginfo("[SLAMDataBridge] time_alignment_mode=%s time_offset_sec=%.6f", self.time_alignment_mode, self.time_offset_sec)

    def _init_pc_stats(self):
        """[T0] Initialize point-cloud pipeline counters (also used by CPU tests)."""
        self._pc_stats = {
            'received': 0,            # pc_callback 收到的消息总数
            'invalid_empty': 0,       # point_step<=0 或 data 为空的坏消息
            'missing_fields': 0,      # 缺 x/y/z 字段的消息
            'enqueued': 0,            # 成功进入 pointcloud_queue 的数量
            'dropped_queue_full': 0,  # 因队列满被静默丢弃的数量（run_002 主要丢失路径之一）
            'dropped_source_identity': 0,  # Oxford: whole cloud rejected for unknown/heldout colour source
            'last_recv_wall': None,   # 最近一次收到消息的 wall time
        }

    def _init_kf_stats(self):
        """[T-M4] Keyframe hand-off counters.

        ``sync_callback`` fires for every synchronised image/odom pair, and a full
        ``keyframe_queue`` silently drops that frame.  Without these cumulative
        counters the live runs cannot say whether the trainer kept up with the
        sensor: the per-drop warning is throttled to 1/s, so log lines undercount.
        Single writer thread (the ROS callback queue); the metrics logger only reads.
        """
        self._kf_stats = {
            'offered': 0,             # 通过时间同步、进入入队判断的帧总数
            'enqueued': 0,            # 成功进入 keyframe_queue 的数量
            'dropped_queue_full': 0,  # 队列满被丢弃：训练侧跟不上输入的直接证据
        }

    def kf_stats(self):
        with self._kf_lock:
            stats = dict(self._kf_stats)
        stats['queue_size'] = self.keyframe_queue.qsize()
        return stats

    def kf_stats_summary(self) -> str:
        s = getattr(self, '_kf_stats', {})
        return ('kf_offered={} kf_enqueued={} kf_drop_full={}'
                .format(s.get('offered', 0), s.get('enqueued', 0),
                        s.get('dropped_queue_full', 0)))

    def _oxford_cloud_key(self, pc_msg):
        from utils.oxford_source import cloud_uid_from_header
        return cloud_uid_from_header(pc_msg.header, pc_msg.width, pc_msg.height)

    def _oxford_pending_gc(self, now=None):
        if not getattr(self, '_oxford', None):
            return
        now = time.monotonic() if now is None else now
        expired = []
        with self._oxford_pending_lock:
            for key, item in list(self._oxford_pending.items()):
                if now - item[1] > self._oxford_pending_ttl:
                    expired.append(self._oxford_pending.pop(key))
        for _item in expired:
            self._oxford_stats['cloud_pending_expired'] += 1
            self._oxford_stats['cloud_unknown_uid'] += 1

    def _oxford_seen_cloud(self, key, now=None):
        if not hasattr(self, '_oxford_seen_clouds'):
            return False
        now = time.monotonic() if now is None else now
        if key in self._oxford_seen_clouds:
            return True
        self._oxford_seen_clouds[key] = now
        while len(self._oxford_seen_clouds) > 512:
            self._oxford_seen_clouds.popitem(last=False)
        return False

    def _oxford_pending_take(self, key):
        with self._oxford_pending_lock:
            return self._oxford_pending.pop(key, None)

    def _oxford_image_identity(self, img_msg):
        """Return (uid, split, meta) for the actual /rgb_img source header."""
        from utils.oxford_source import cam0_uid_from_stamp
        stamp = img_msg.header.stamp
        if int(stamp.secs) <= 0 and int(stamp.nsecs) <= 0:
            return None, 'unknown', None
        uid = cam0_uid_from_stamp(stamp)
        meta = self._oxford_meta.get('image', uid)
        if self._oxford_split is None:
            return uid, 'unknown', meta
        split, _reason = self._oxford_split.classify(uid)
        return uid, split, meta

    def _oxford_meta_source_time(self, kind, uid):
        meta = self._oxford_meta.get(kind, uid) if uid else None
        return meta

    def _oxford_meta_callback(self, msg):
        """Cache one bounded source-metadata record; never infer missing data."""
        from utils.oxford_source import parse_source_meta
        meta = parse_source_meta(getattr(msg, 'data', None))
        if meta is None:
            self._oxford_stats['meta_invalid'] += 1
            return
        pending = None
        with self._oxford_pending_lock:
            if meta.get('kind') == 'cloud':
                previous = self._oxford_meta.get('cloud', meta.get('id'))
                if (previous is not None and
                        previous.get('color_source_uid') != meta.get('color_source_uid')):
                    self._oxford_stats['cloud_meta_conflict'] += 1
                    self._oxford_stats['cloud_unknown_uid'] += 1
                    return
            self._oxford_meta.put(meta)
            self._oxford_stats['meta_received'] += 1
            if meta.get('kind') == 'cloud':
                pending = self._oxford_pending.pop(meta.get('id'), None)
        if pending is not None:
            self._oxford_stats['cloud_pending_flushed'] += 1
            _msg, _recv, _mono, _ros = pending
            self._pc_callback_impl(_msg, _oxford_from_pending=True,
                                   _oxford_recv_mono_ns=_mono,
                                   _oxford_recv_ros=_ros)

    def oxford_stats(self):
        if getattr(self, '_oxford', None):
            self._oxford_pending_gc()
        out = dict(self._oxford_stats)
        # Current gauge, read under the same lock as insert/take.  The
        # ``cloud_pending`` counter above remains cumulative (events offered).
        if hasattr(self, '_oxford_pending_lock'):
            with self._oxford_pending_lock:
                out['cloud_pending_count'] = len(self._oxford_pending)
        else:
            out['cloud_pending_count'] = 0
        out['last_image_source_ts'] = self._last_image_source_ts
        out['last_cloud_source_ts'] = self._last_cloud_source_ts
        if self._oxford is not None:
            out['meta_cache'] = self._oxford_meta.stats()
        if self._oxford_recorder is not None:
            out['replay'] = self._oxford_recorder.stats()
        return out

    def _init_image_preprocess(self, image_preprocess=None, dst_intrinsics=None):
        """Initialize optional dataset-specific image preprocessing branch.

        When ``image_preprocess`` is None or mode is 'none', no preprocessing is
        applied and ``img_to_numpy`` behaves identically to the legacy path.
        """
        self._image_preprocess_mode = None
        self._remap_x = None
        self._remap_y = None
        self._preprocess_dst_size = None
        if not image_preprocess:
            return
        mode = str(image_preprocess.get('mode', 'none') or 'none').strip().lower()
        if mode in ('', 'none'):
            return
        if mode != 'fisheye_to_pinhole':
            raise ValueError(f'[SLAMDataBridge] unsupported image_preprocess mode={mode!r}')

        import cv2
        src_scale = float(image_preprocess.get('src_scale', 1.0))
        K_src = np.array([
            [float(image_preprocess['src_fx']) * src_scale, 0.0, float(image_preprocess['src_cx']) * src_scale],
            [0.0, float(image_preprocess['src_fy']) * src_scale, float(image_preprocess['src_cy']) * src_scale],
            [0.0, 0.0, 1.0],
        ], dtype=np.float64)
        D_src = np.array([
            float(image_preprocess.get('k1', 0.0)),
            float(image_preprocess.get('k2', 0.0)),
            float(image_preprocess.get('k3', 0.0)),
            float(image_preprocess.get('k4', 0.0)),
        ], dtype=np.float64)

        dst = dst_intrinsics or {}
        dst_w = int(image_preprocess.get('dst_width', dst.get('width')))
        dst_h = int(image_preprocess.get('dst_height', dst.get('height')))
        dst_fx = float(image_preprocess.get('dst_fx', dst.get('fx')))
        dst_fy = float(image_preprocess.get('dst_fy', dst.get('fy')))
        dst_cx = float(image_preprocess.get('dst_cx', dst.get('cx', (dst_w - 1) * 0.5)))
        dst_cy = float(image_preprocess.get('dst_cy', dst.get('cy', (dst_h - 1) * 0.5)))
        K_dst = np.array([
            [dst_fx, 0.0, dst_cx],
            [0.0, dst_fy, dst_cy],
            [0.0, 0.0, 1.0],
        ], dtype=np.float64)

        self._remap_x, self._remap_y = cv2.fisheye.initUndistortRectifyMap(
            K_src, D_src, np.eye(3), K_dst, (dst_w, dst_h), cv2.CV_32FC1
        )
        self._preprocess_dst_size = (dst_w, dst_h)
        self._image_preprocess_mode = 'fisheye_to_pinhole'
        rospy.loginfo(
            '[SLAMDataBridge] image_preprocess=fisheye_to_pinhole src=%sx%s -> dst=%dx%d fx=%.1f fy=%.1f',
            image_preprocess.get('src_width', '?'), image_preprocess.get('src_height', '?'),
            dst_w, dst_h, dst_fx, dst_fy,
        )

    def _preprocess_image(self, img_rgb):
        """Apply configured image preprocessing (no-op when disabled)."""
        mode = getattr(self, '_image_preprocess_mode', None)
        if mode == 'fisheye_to_pinhole':
            import cv2
            return cv2.remap(
                img_rgb,
                self._remap_x,
                self._remap_y,
                interpolation=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0),
            )
        return img_rgb

    def img_to_numpy(self, img_msg):
        """替代 cv_bridge: 将 sensor_msgs/Image 转换为 RGB numpy 数组"""
        # 假设输入是 rgb8 或 bgr8
        height = img_msg.height
        width = img_msg.width
        
        # One production conversion shared with the offline identity index.
        # The declared row stride is validated/rejected there, never ignored.
        from utils.image_identity import ros_image_to_rgb
        img_rgb = ros_image_to_rgb(height, width, img_msg.data, img_msg.encoding,
                                   getattr(img_msg, 'step', None))
        return self._preprocess_image(img_rgb)

    def odom_to_matrix(self, odom_msg):
        """将 nav_msgs/Odometry 转换为 4x4 变换矩阵 (World -> Camera)"""
        p = odom_msg.pose.pose.position
        q = odom_msg.pose.pose.orientation

        if self._verbose_logs:
            rospy.logwarn_throttle(2.0,
                '[ODOM_RAW] position xyz=[%.3f %.3f %.3f]',
                p.x, p.y, p.z)
        
        # 计算旋转矩阵 (Quaternion to Rotation Matrix)
        # 这里使用公式手动转换，避免依赖额外的库
        x, y, z, w = q.x, q.y, q.z, q.w
        R = np.array([
            [1 - 2*y**2 - 2*z**2, 2*x*y - 2*z*w, 2*x*z + 2*y*w],
            [2*x*y + 2*z*w, 1 - 2*x**2 - 2*z**2, 2*y*z - 2*x*w],
            [2*x*z - 2*y*w, 2*y*z + 2*x*w, 1 - 2*x**2 - 2*y**2]
        ])
        
        T_world_lidar = np.eye(4)
        T_world_lidar[:3, :3] = R
        T_world_lidar[:3, 3] = [p.x, p.y, p.z]

        with self._pose_lock:
            if self.pose_chain == 'imu_fastlivo':
                # [E-S6-R3/P1] 里程计为 IMU 位姿：w2c = T_cl · T_li · inv(T_wi)
                self.T_world_camera = self.T_lidar_camera @ self._T_lidar_imu @ np.linalg.inv(T_world_lidar)
            else:
                self.T_world_camera = self.T_lidar_camera @ np.linalg.inv(T_world_lidar)

        return self.T_world_camera
    
    def get_latest_pc(self):
        """返回最新一帧点云数据，供入队时绑定用"""
        with self._pc_cache_lock:
            if not self._pc_cache:
                return None
            return self._pc_cache[-1]   # 最新一帧

    def _enter_callback(self, kind):
        with self._callback_cond:
            if not self._accepting_callbacks:
                self._late_callbacks[kind] = self._late_callbacks.get(kind, 0) + 1
                return False
            self._callbacks_active += 1
            return True

    def _leave_callback(self):
        with self._callback_cond:
            self._callbacks_active -= 1
            if self._callbacks_active <= 0:
                self._callback_cond.notify_all()

    def _run_callback(self, kind, fn, *args, **kwargs):
        if not self._enter_callback(kind):
            return None
        try:
            return fn(*args, **kwargs)
        finally:
            self._leave_callback()

    def callback_stats(self):
        with self._callback_cond:
            return dict(accepting=bool(self._accepting_callbacks),
                        active=int(self._callbacks_active),
                        late=dict(self._late_callbacks),
                        late_total=sum(self._late_callbacks.values()),
                        stopped=bool(self._stopped),
                        stop_timeout_sec=self._stop_timeout_sec,
                        semantics='late callbacks are admitted=False and never touch flow/reader/queues')

    def stop_accepting(self, timeout=5.0):
        """Stop new ROS callbacks and drain callbacks already in flight.

        Idempotent.  The timeout covers only callback drain; it never extends
        the optimization budget.  On expiry a ShutdownIncomplete is raised so
        the caller must not close the ledger/reader under an active writer.
        """
        timeout = float(timeout)
        if timeout < 0 or not (timeout == timeout):
            raise ValueError('timeout must be finite and non-negative')
        with self._stop_lock:
            if not self._stopped:
                self._stopped = True
                self._stop_timeout_sec = timeout
                with self._callback_cond:
                    self._accepting_callbacks = False
                for name in ('img_sub', 'odom_sub', 'pc_sub'):
                    subscription = getattr(self, name, None)
                    if subscription is not None:
                        try:
                            subscription.unregister()
                        except Exception:
                            pass
            with self._callback_cond:
                deadline = time.monotonic() + timeout
                while self._callbacks_active > 0:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ShutdownIncomplete(
                            'bridge_callback_drain_timeout active=%d timeout=%.3fs'
                            % (self._callbacks_active, timeout))
                    self._callback_cond.wait(remaining)
            return self.callback_stats()

    def _pair_recorder_failure(self, where, exc):
        """A recorder fault must never break ATS or the acceptance path.

        The fault is recorded as invalid evidence instead; a partially
        recorded run cannot be frozen as a valid reference.
        """
        self._pair_live_error_count += 1
        self._pair_live_last_error = '%s: %s: %s' % (
            str(where), type(exc).__name__, str(exc)[:400])
        recorder = getattr(self, '_pair_live', None)
        if recorder is not None:
            try:
                recorder.record_error(where, exc)
            except Exception:
                pass
        try:
            rospy.logwarn_throttle(
                2.0, '[PAIR-LIVE] recorder fault at %s: %s (evidence invalid)',
                where, exc)
        except Exception:
            pass
        return None

    def _pair_receive(self, kind, msg):
        """[PAIR-LIVE-1] Copy-only receive tap under the RUN-END callback gate.

        A callback arriving after ``stop_accepting`` is counted by
        ``_run_callback`` and never reaches the recorder, so the bounded cache
        cannot grow after shutdown.  Any recorder exception is contained here:
        the ATS still receives the untouched message.
        """
        recorder = getattr(self, '_pair_live', None)
        if recorder is None:
            return None
        try:
            return self._run_callback('pair_receive_' + str(kind),
                                      recorder.observe, kind, msg)
        except Exception as exc:
            return self._pair_recorder_failure('observe_' + str(kind), exc)

    def pair_live_stats(self):
        recorder = getattr(self, '_pair_live', None)
        state = {}
        if recorder is not None:
            try:
                state = recorder.evidence_state()
            except Exception as exc:
                self._pair_recorder_failure('evidence_state', exc)
        return dict(
            recorder_errors=int(self._pair_live_error_count),
            last_error=self._pair_live_last_error,
            evidence_valid=bool(state.get('evidence_valid', True)
                                and self._pair_live_error_count == 0),
            recorder_state=state,
        )

    def _flow_receive(self, topic, msg):
        return self._run_callback('flow_receive_' + str(topic),
                                  self._flow_receive_impl, topic, msg)

    def _flow_receive_impl(self, topic, msg):
        with self._flow_lock:
            oid = (self._flow.new_occurrence(topic)
                   if self._flow is not None else None)
            old = self._flow_inputs.pop(id(msg), None)
            if old is not None and self._flow is not None:
                self._flow.event('sync_observation_lost', old[0], reason='receive_object_id_reused_after_ATS_release')
            provenance = (self._bag_provenance.next(
                              topic, msg.header.stamp.to_sec(),
                              header_seq=getattr(getattr(msg, 'header', None),
                                                'seq', None))
                          if self._bag_provenance is not None else None)
            self._flow_inputs[id(msg)] = (oid, topic, provenance)
            if self._flow is not None:
                self._flow.event(topic+'_received', oid, source_time=msg.header.stamp.to_sec(),
                                 source_publication_time=(None if provenance is None else provenance.get('publication_time')),
                                 bag_progress_sec=(None if provenance is None else provenance.get('bag_progress_sec')),
                                 provenance_scope=(None if provenance is None else provenance.get('scope')))
            # Only IDs are retained, bounded independently of the ATS queue.
            # ATS offers no timeout callback; do not invent timeout semantics.
            while len(self._flow_inputs) > 64:
                old, kind = self._flow_inputs.popitem(last=False)[1][:2]
                if self._flow is not None:
                    self._flow.event('sync_observation_lost', old, topic=kind,
                                     reason='receive_tap_cache_eviction; ATS outcome not directly observable')
            return oid

    def sync_callback(self, img_msg, odom_msg):
        return self._run_callback('sync_callback', self._sync_callback_impl,
                                  img_msg, odom_msg)

    def _sync_callback_impl(self, img_msg, odom_msg):
        """同步回调：当图像和位姿对齐时触发"""
        flow = getattr(self, '_flow', None)
        flow_id = None
        # D4: original image-pair receive stamp, before queueing/decoding.
        recv_mono_ns = time.monotonic_ns()
        # The receive-tap records are optional: flow may be disabled while the
        # PAIR-LIVE tap is on.  Keep the downstream provenance branch safe.
        rgb = None
        odom = None
        if getattr(self, '_flow_inputs', None) is not None:
            with self._flow_lock:
                rgb = self._flow_inputs.pop(id(img_msg), None)
                odom = self._flow_inputs.pop(id(odom_msg), None)
                flow_id = rgb[0] if rgb else None
                if flow is not None:
                    for pair, kind in ((rgb, 'rgb'), (odom, 'odom')):
                        flow.event('synced', pair[0] if pair else None, topic=kind,
                                   rgb_occurrence_id=flow_id,
                                   odom_occurrence_id=odom[0] if odom else None,
                                   missing_receive_tap=pair is None)
        if not self._first_image_logged:
            rospy.loginfo(
                '[SLAMDataBridge] First image received: topic=%s width=%d height=%d encoding=%s step=%d frame_id=%s',
                self.image_topic, img_msg.width, img_msg.height, img_msg.encoding,
                img_msg.step, img_msg.header.frame_id,
            )
            self._first_image_logged = True

        img_ts = img_msg.header.stamp.to_sec()
        odom_ts = odom_msg.header.stamp.to_sec()
        _cred = getattr(self, '_cred_adapter', None)
        if _cred is not None and _cred.enabled and not _cred.accept_odom_stamp(int(odom_msg.header.stamp.to_nsec())):
            return
        recv_ts = rospy.Time.now().to_sec()
        ts_delta = img_ts - odom_ts
        if self._verbose_logs:
            rospy.loginfo_throttle(
                2.0,
                '[SLAMDataBridge] sync ts: img_header=%.6f odom_header=%.6f recv_now=%.6f delta=%.6f s',
                img_ts, odom_ts, recv_ts, ts_delta,
            )

        img_rgb = self.img_to_numpy(img_msg)
        pose_m = self.odom_to_matrix(odom_msg)

        if self._verbose_logs and not hasattr(self, '_pose_debug_done'):
            self._pose_debug_done = True
            T = pose_m
            rospy.logwarn('[POSE_DEBUG] pose[0]: %s', T)
            rospy.logwarn('[POSE_DEBUG] translation norm: %.4f', np.linalg.norm(T[:3,3]))
            rospy.logwarn('[POSE_DEBUG] det(R): %.6f', np.linalg.det(T[:3,:3]))

        if self._verbose_logs:
            rospy.loginfo_throttle(1.0,
                '[pose] translation: %.3f %.3f %.3f',
                pose_m[0,3], pose_m[1,3], pose_m[2,3]
            )
        
        # 依据配置选择对齐时间戳
        if self.time_alignment_mode == 'recv':
            chosen_ts = recv_ts
        elif self.time_alignment_mode == 'offset':
            chosen_ts = img_ts + float(self.time_offset_sec)
        else:
            chosen_ts = img_ts

        # [PAIR-LIVE-1] Record the actual ATS-selected pair before enqueue; the
        # provider's low-motion/flush/accept/reject decisions attach to this id.
        # This is read-only: image_rgb and pose_m are the values already used by
        # the production path, and no message field is modified.
        pair_live_id = None
        if getattr(self, '_pair_live', None) is not None:
            try:
                pair_live_id = self._pair_live.record_pair(
                    img_msg, odom_msg, image_rgb=img_rgb, w2c=pose_m,
                    chosen_ts=chosen_ts, recv_ts=recv_ts,
                    time_mode=self.time_alignment_mode)
            except Exception as exc:
                self._pair_recorder_failure('record_pair', exc)
                pair_live_id = None

        data = {
            'image': img_rgb,        # (H, W, 3)
            'pose': pose_m,         # (4, 4)
            'ts': chosen_ts,
            'header_ts': img_ts,
            'odom_header_ts': odom_ts,
            'recv_ts': recv_ts,
            'rgb_recv_mono_ns': recv_mono_ns,
            'time_mode': self.time_alignment_mode,
        }
        if flow is not None:
            data['flow_occurrence_id'] = flow_id
        if pair_live_id is not None:
            data['pair_live_id'] = pair_live_id
        # Record-level boundary of the exact RGB bag record that produced this
        # camera; odom provenance stays separate and is not mixed into the
        # camera identity.  Message-internal composition is left unknown.
        if rgb is not None and len(rgb) > 2 and rgb[2] is not None:
            data['input_provenance'] = rgb[2]
        else:
            data['input_provenance'] = None

        # Oxford explicit profile: bind the actual source identity of the image
        # that the frontend used for VIO.  Test frames stay available to the
        # provider's holdout list, but they never enter training/history/replay.
        if self._oxford is not None:
            self._oxford_stats['image_received'] += 1
            uid, split, meta = self._oxford_image_identity(img_msg)
            if uid is None:
                self._oxford_stats['image_unknown_uid'] += 1
                emit(flow, 'policy_reject', data, reason='oxford_missing_source_uid')
                return
            if split == 'unknown':
                self._oxford_stats['image_unknown_uid'] += 1
                emit(flow, 'policy_reject', data, reason='oxford_unknown_source_uid')
                return
            if split == 'test':
                self._oxford_stats['image_test'] += 1
            self._last_image_source_ts = float(img_ts)
            publication_ns = (int(meta.get('publication_ns', 0))
                              if meta else 0)
            data['oxford'] = {
                'source_uid': uid,
                'split': split,
                'source_header_ns': int(img_msg.header.stamp.to_nsec()),
                'publication_ns': publication_ns,
                'image_domain': 'fisheye_raw',
                'replay_schema': 'oxford-a6-replay-v1',
            }
            if self._oxford_recorder is not None:
                K = self._dst_intrinsics
                if K:
                    try:
                        self._oxford_recorder.save_keyframe(
                            data, K, image_np=img_rgb)
                    except Exception as exc:
                        rospy.logwarn_throttle(
                            5.0,
                            '[SLAMDataBridge] Oxford replay keyframe failed: %s', exc)

        if not self.keyframe_queue.full():
            data['queue_enqueue_mono_ns'] = time.monotonic_ns()
            emit(flow, 'enqueued', data, topic='rgb', queue_size=self.keyframe_queue.qsize()+1)
            self.keyframe_queue.put(data)
            with self._kf_lock:
                self._kf_stats['offered'] += 1
                self._kf_stats['enqueued'] += 1
            if self._verbose_logs:
                rospy.loginfo_throttle(
                    2.0,
                    '[SLAMDataBridge] keyframe enqueue: qsize=%d mode=%s ts=%.6f header=%.6f recv=%.6f',
                    self.keyframe_queue.qsize(), self.time_alignment_mode, chosen_ts, img_ts, recv_ts,
                )
        else:
            emit(flow, 'drop_full', data, topic='rgb')
            if pair_live_id is not None:
                try:
                    self._pair_live.note_decision(
                        pair_live_id, 'dropped', reason='keyframe_queue_full')
                except Exception as exc:
                    self._pair_recorder_failure('decision_dropped', exc)
            with self._kf_lock:
                self._kf_stats['offered'] += 1
                self._kf_stats['dropped_queue_full'] += 1
            rospy.logwarn_throttle(
                1.0,
                '[SLAMDataBridge] keyframe queue full (max=%d). Dropping frame ts=%.6f header=%.6f recv=%.6f',
                self.keyframe_queue.maxsize, chosen_ts, img_ts, recv_ts,
            )

    def pc_callback(self, pc_msg):
        return self._run_callback('pc_callback', self._pc_callback_impl, pc_msg)

    def _pc_callback_impl(self, pc_msg, _oxford_from_pending=False,
                          _oxford_recv_mono_ns=None, _oxford_recv_ros=None):
        # SVC-F2: stamp the actual receive entry before parsing/conversion and
        # before the cloud can be queued.  Never re-stamp on camera selection.
        # A cloud held for its sidecar keeps the ORIGINAL receive stamps.
        evidence_recv_mono_ns = (time.monotonic_ns() if _oxford_recv_mono_ns is None
                                 else int(_oxford_recv_mono_ns))
        evidence_id = next_evidence_id()
        evidence_clock_domain = PROCESS_CLOCK_DOMAIN
        evidence_stream_id = str(getattr(self, 'cloud_topic', '') or '')
        svc_runtime.bump('cloud_recv')
        _ox_key = None
        if getattr(self, '_oxford', None):
            self._oxford_pending_gc()
            _ox_key = self._oxford_cloud_key(pc_msg)
            if not _oxford_from_pending:
                if self._oxford_seen_cloud(_ox_key):
                    self._oxford_stats['cloud_duplicate'] += 1
                    return
                # Cache check and pending insert are one critical section with
                # the meta callback's put+take; no gap can lose a matching pair.
                with self._oxford_pending_lock:
                    if self._oxford_meta.get('cloud', _ox_key) is None:
                        if _ox_key in self._oxford_pending:
                            self._oxford_stats['cloud_duplicate'] += 1
                            return
                        if len(self._oxford_pending) >= self._oxford_pending_limit:
                            # Evict the oldest; it is unknown, not matched later.
                            self._oxford_pending.popitem(last=False)
                            self._oxford_stats['cloud_pending_expired'] += 1
                            self._oxford_stats['cloud_unknown_uid'] += 1
                        self._oxford_pending[_ox_key] = (
                            pc_msg, time.monotonic(), evidence_recv_mono_ns,
                            rospy.Time.now().to_sec())
                        self._oxford_stats['cloud_pending'] += 1
                        return
        flow = getattr(self, '_flow', None)
        flow_id = flow.new_occurrence('cloud') if flow is not None else None
        cloud_provenance = (self._bag_provenance.next(
                                self.cloud_topic, pc_msg.header.stamp.to_sec(),
                                header_seq=getattr(getattr(pc_msg, 'header', None),
                                                  'seq', None))
                            if self._bag_provenance is not None else None)
        if flow is not None:
            flow.event('cloud_received', flow_id, source_time=pc_msg.header.stamp.to_sec(),
                       source_publication_time=(None if cloud_provenance is None else cloud_provenance.get('publication_time')),
                       bag_progress_sec=(None if cloud_provenance is None else cloud_provenance.get('bag_progress_sec')),
                       provenance_scope=(None if cloud_provenance is None else cloud_provenance.get('scope')))
        # [T0] 计数器：所有分支都必须留下可审计的痕迹。
        self._pc_stats['received'] += 1
        self._pc_stats['last_recv_wall'] = (rospy.Time.now().to_sec()
                                            if _oxford_recv_ros is None
                                            else float(_oxford_recv_ros))

        if pc_msg.point_step <= 0 or len(pc_msg.data) == 0:
            if flow is not None:
                flow.event('bridge_invalid', flow_id, reason='invalid_empty')
            self._pc_stats['invalid_empty'] += 1
            svc_runtime.bump('cloud_invalid')
            rospy.logwarn_throttle(2.0,
                '[SLAMDataBridge] Empty/invalid pointcloud: point_step=%d data_len=%d width=%d height=%d',
                pc_msg.point_step, len(pc_msg.data), pc_msg.width, pc_msg.height)
            return

        field_map = {f.name: f.offset for f in pc_msg.fields}

        if 'rgb' in field_map and self._verbose_logs and not hasattr(self, '_rgb_debug_done'):
            self._rgb_debug_done = True
            offset = field_map['rgb']
            raw_4bytes = bytes(pc_msg.data[offset:offset+4])
            import struct
            as_uint32 = struct.unpack_from('I', pc_msg.data, offset)[0]
            as_float  = struct.unpack_from('f', pc_msg.data, offset)[0]
            r = (as_uint32 >> 16) & 0xFF
            g = (as_uint32 >>  8) & 0xFF
            b =  as_uint32        & 0xFF
            rospy.logwarn('[RGB_RAW] bytes=%s uint32=%d float=%.6f r=%d g=%d b=%d',
                        list(raw_4bytes), as_uint32, as_float, r, g, b)

        if not all(k in field_map for k in ('x', 'y', 'z')):
            if flow is not None:
                flow.event('bridge_invalid', flow_id, reason='missing_xyz')
            self._pc_stats['missing_fields'] += 1
            svc_runtime.bump('cloud_invalid')
            rospy.logwarn_throttle(2.0, '[SLAMDataBridge] Missing xyz fields: %s', sorted(field_map.keys()))
            return

        has_rgb     = 'rgb' in field_map
        has_normals = all(k in field_map for k in ('normal_x', 'normal_y', 'normal_z'))

        n   = len(pc_msg.data) // pc_msg.point_step
        raw = np.frombuffer(pc_msg.data, dtype=np.uint8).reshape(n, pc_msg.point_step)

        # XYZ
        xyz = raw[:, field_map['x']:field_map['x']+12].view(np.float32).reshape(n, 3).copy()

        # RGB：PCL把uint32 reinterpret_cast成float32存储，需要反向转回uint32
        if has_rgb:
            rgb_bytes  = raw[:, field_map['rgb']:field_map['rgb']+4].copy()
            rgb_packed = rgb_bytes.view(np.uint32).reshape(n)
            r = ((rgb_packed >> 16) & 0xFF).astype(np.float32) / 255.0
            g = ((rgb_packed >>  8) & 0xFF).astype(np.float32) / 255.0
            b = ( rgb_packed        & 0xFF).astype(np.float32) / 255.0
            rgb = np.stack([r, g, b], axis=1)
        else:
            rgb = np.full((n, 3), 0.5, dtype=np.float32)

        # 法向量
        if has_normals:
            normals = raw[:, field_map['normal_x']:field_map['normal_x']+12].view(np.float32).reshape(n, 3).copy()
        else:
            normals = np.zeros((n, 3), dtype=np.float32)

        # 调试日志
        normal_norms = np.linalg.norm(normals, axis=1)
        valid_normals = int((normal_norms > 0.1).sum())

        non_gray = int((np.std(rgb, axis=1) > 0.02).sum())

        # 时间戳必须在入队前算好：pointcloud_queue 是 PointCloudProvider/
        # ReplayRecorder 的数据来源，之前这里 ts 是在 put() 之后才计算，
        # 导致录制的 replay 点云 ts 全部退化成默认值 0.0，
        # offline 回放时"最近点云"匹配完全失效。
        ts      = pc_msg.header.stamp.to_sec()
        recv_ts = (rospy.Time.now().to_sec() if _oxford_recv_ros is None
                   else float(_oxford_recv_ros))

        pc_data = {
            'xyz':       xyz,   # 全局坐标
            'rgb':       rgb,
            'normals':   normals,
            'count':     n,
            'ts':        ts,
            'header_ts': ts,
            'recv_ts':   recv_ts,
            'recv_mono_ns': int(evidence_recv_mono_ns),
            'evidence_id': evidence_id,
            'clock_domain': evidence_clock_domain,
            'stream_id': evidence_stream_id,
            'evidence_source_ts': float(ts),
        }
        pc_data['evidence'] = build_evidence(
            evidence_id, evidence_recv_mono_ns, evidence_clock_domain, ts,
            evidence_stream_id)
        if flow is not None:
            pc_data['flow_occurrence_id'] = flow_id
        pc_data['input_provenance'] = cloud_provenance

        # Oxford explicit profile: prove the colour source of this world cloud
        # before it can enter the persistent queue, bootstrap, extend, cache or
        # replay.  Unknown/held-out colour source rejects the whole cloud.
        if self._oxford is not None:
            from utils.oxford_source import cloud_source_gate, cloud_uid_from_header
            self._oxford_stats['cloud_received'] += 1
            # roscpp overwrites header.seq; bind with the serialized header
            # stamp/frame/dimensions instead, identical to the C++ producer.
            cloud_uid = cloud_uid_from_header(pc_msg.header, pc_msg.width,
                                              pc_msg.height)
            meta = self._oxford_meta.get('cloud', cloud_uid)
            color_uid = (meta.get('color_source_uid') if meta else None) or None
            color_split = None
            if color_uid and self._oxford_split is not None:
                color_split, _reason = self._oxford_split.classify(color_uid)
            ox = {
                'source_uid': cloud_uid,
                'color_source_uid': color_uid,
                'color_source_split': color_split,
                'source_header_ns': int(meta.get('source_header_ns', 0)) if meta else 0,
                'publication_ns': int(meta.get('publication_ns', 0)) if meta else 0,
                'scan_begin_ns': int(meta.get('scan_begin_ns', 0)) if meta else 0,
                'scan_end_ns': int(meta.get('scan_end_ns', 0)) if meta else 0,
                'reference_ns': int(meta.get('source_header_ns', 0)) if meta else 0,
                'has_color': bool(meta.get('has_color', False)) if meta else False,
            }
            self._last_cloud_source_ts = float(ts)
            pc_data['oxford'] = ox
            ok, reason = cloud_source_gate(pc_data, self._oxford_split)
            if not ok:
                if reason == 'heldout_color_source_uid':
                    self._oxford_stats['cloud_heldout_uid'] += 1
                else:
                    self._oxford_stats['cloud_unknown_uid'] += 1
                self._oxford_stats['cloud_rejected_points'] += int(n)
                self._pc_stats['dropped_source_identity'] = (
                    self._pc_stats.get('dropped_source_identity', 0) + 1)
                emit(flow, 'bridge_invalid', pc_data, reason='oxford_' + str(reason))
                rospy.logwarn_throttle(
                    2.0,
                    '[SLAMDataBridge] Oxford cloud rejected: %s dropped_points=%d '
                    'cloud=%s color_uid=%s',
                    reason, n, cloud_uid, color_uid)
                return
            self._oxford_stats['cloud_accepted'] += 1
            if self._oxford_recorder is not None:
                try:
                    self._oxford_recorder.save_pointcloud(pc_data)
                except Exception as exc:
                    rospy.logwarn_throttle(
                        5.0,
                        '[SLAMDataBridge] Oxford replay cloud failed: %s', exc)

        # [T0] 入队不再静默：满队列丢弃必须计数并留下节流告警。
        # run_002 期间队列长期处于饱和状态（写盘滞后 0→60s 单调增长），
        # 此分支是点云从未被录制的主要丢失路径之一。
        if not self.pointcloud_queue.full():
            emit(flow, 'enqueued', pc_data, topic='cloud', point_count=n, source_time=ts, queue_size=self.pointcloud_queue.qsize()+1)
            self.pointcloud_queue.put(pc_data)
            self._pc_stats['enqueued'] += 1
            svc_runtime.bump('cloud_enqueued')
            if self._verbose_logs:
                rospy.loginfo(f"Parsed {n} points (RGB: {has_rgb}, Normals: {has_normals})")
        else:
            emit(flow, 'drop_full', pc_data, topic='cloud', point_count=n)
            self._pc_stats['dropped_queue_full'] += 1
            svc_runtime.bump('cloud_drop_full')
            rospy.logwarn_throttle(
                5.0,
                '[SLAMDataBridge] pointcloud_queue full (max=%d). Dropped cloud ts=%.6f count=%d. '
                'stats=%s',
                self.pointcloud_queue.maxsize, ts, n, self.pc_stats_summary(),
            )

        # [T0] 周期心跳：收到但未入队/消费停滞时，通过 received 与 enqueued 的差值
        # 以及 last_recv_wall 停摆时间即可在录制过程中直接定位故障层。
        if (self._pc_stats['received'] % 200) == 0:
            rospy.loginfo_throttle(
                10.0,
                '[SLAMDataBridge][PC_STATS] %s qsize=%d',
                self.pc_stats_summary(), self.pointcloud_queue.qsize(),
            )

        if self._verbose_logs:
            rospy.loginfo_throttle(2.0,
                '[SLAMDataBridge] pointcloud ts: header=%.6f recv_now=%.6f count=%d',
                ts, recv_ts, n)

        with self._pc_cache_lock:
            self._pc_cache.append(pc_data)
            if len(self._pc_cache) > self._pc_cache_maxlen:
                self._pc_cache.pop(0)

        if self._verbose_logs:
            rospy.logwarn_throttle(2.0,
                '[PC_DEBUG] xyz: min=[%.2f %.2f %.2f] max=[%.2f %.2f %.2f] '
                'mean=[%.2f %.2f %.2f] std=[%.2f %.2f %.2f]',
                xyz[:,0].min(), xyz[:,1].min(), xyz[:,2].min(),
                xyz[:,0].max(), xyz[:,1].max(), xyz[:,2].max(),
                xyz[:,0].mean(), xyz[:,1].mean(), xyz[:,2].mean(),
                xyz[:,0].std(), xyz[:,1].std(), xyz[:,2].std(),
            )
        
        if self._verbose_logs and not hasattr(self, '_coord_check_done') and hasattr(self, 'T_world_camera'):
            self._coord_check_done = True
            with self._pose_lock:
                T_wc = self.T_world_camera.copy()
            cam_pos_world = np.linalg.inv(T_wc)[:3, 3]   # c2w 的平移 = 相机在世界系的位置
            cloud_mean = xyz.mean(axis=0)
            dist = np.linalg.norm(cloud_mean - cam_pos_world)
            rospy.logwarn(
                '[COORD_CHECK] cloud_mean=[%.2f %.2f %.2f] cam_pos=[%.2f %.2f %.2f] dist=%.2f'
                ' -> dist 应接近场景深度(1~5m)',
                cloud_mean[0], cloud_mean[1], cloud_mean[2],
                cam_pos_world[0], cam_pos_world[1], cam_pos_world[2], dist,
            )

    def get_lidar_provenance(self, query_ts, max_dt=0.3):
        """Record-level provenance of the cloud matched to ``query_ts``.

        Returns ``None`` when no cloud is within ``max_dt`` or the cloud has no
        declared record boundary; the caller then treats the auxiliary depth as
        unknown instead of inventing a source.
        """
        with self._pc_cache_lock:
            if not self._pc_cache:
                return None
            best = min(self._pc_cache, key=lambda x: abs(x['ts'] - query_ts))
        if abs(best['ts'] - query_ts) > max_dt:
            return None
        return best.get('input_provenance')

    def get_lidar_depth_at(self, query_ts, pose, K, H, W, max_dt=0.3):
        """
        找到与 query_ts 时间最近的点云，投影成深度图返回。

        Parameters
        ----------
        query_ts : float        keyframe 的时间戳（秒）
        pose     : np.ndarray   (4,4) world->camera，来自该帧位姿
        K        : np.ndarray   (3,3) 相机内参
        H, W     : int          图像尺寸
        max_dt   : float        最大允许时间差（秒），超出则返回 None

        Returns
        -------
        depth : torch.Tensor (H, W) 或 None（无匹配点云时）
        """
        depth, _, _ = self.get_lidar_depth_with_metadata(
            query_ts, pose, K, H, W, max_dt=max_dt)
        return depth

    def get_lidar_depth_with_metadata(self, query_ts, pose, K, H, W, max_dt=0.3,
                                      return_evidence=False, return_binding=False, return_cpu_points=False):
        """Return projected depth together with nearest-cloud timing metadata.

        The legacy :meth:`get_lidar_depth_at` API deliberately remains depth-only.
        ``cloud_ts`` and ``dt`` are ``None`` when no cloud is available; when the
        nearest cloud exceeds ``max_dt``, the timestamps are still returned so
        callers can log the rejection reason.  With ``return_evidence=True`` a
        fourth value carries the cloud's receive-stamped evidence record (or
        ``None`` for legacy/replay data).

        With ``return_binding=True`` one additional value carries the *same*
        selected cache record's provenance and identity.  That binding is taken
        from the single ``best`` selection under ``_pc_cache_lock``; callers in
        the new SVC-D2 path must not run a second nearest-neighbour provenance
        lookup.  The legacy 3-value and 4-value contracts are unchanged when
        this opt-in is false.
        """
        lookup_start_mono_ns = time.monotonic_ns()
        with self._pc_cache_lock:
            if not self._pc_cache:
                values = [None, None, None]
                if return_evidence:
                    values.append(None)
                if return_binding:
                    values.append(None)
                if return_cpu_points: values.append(None)
                return tuple(values)
            # The dict and its arrays are immutable after pc_callback creates it.
            best = min(self._pc_cache, key=lambda x: abs(x['ts'] - query_ts))
        lookup_end_mono_ns = time.monotonic_ns()

        best_evidence = None
        if best.get('evidence_id') and best.get('recv_mono_ns') is not None:
            best_evidence = build_evidence(
                best['evidence_id'], best['recv_mono_ns'],
                best.get('clock_domain'), best['ts'],
                best.get('stream_id', ''), pair_source_ts=query_ts,
                pair_max_dt_sec=max_dt)

        provenance = best.get('input_provenance')
        binding = {
            'schema': 'tmr-lidar-cloud-binding-v1',
            'cloud_ts': float(best['ts']),
            'dt_sec': abs(float(best['ts']) - float(query_ts)),
            'evidence_id': best.get('evidence_id'),
            'stream_id': best.get('stream_id'),
            'clock_domain': best.get('clock_domain'),
            'recv_mono_ns': best.get('recv_mono_ns'),
            'pair_source_ts': float(query_ts),
            'lookup_start_mono_ns': lookup_start_mono_ns,
            'lookup_end_mono_ns': lookup_end_mono_ns,
            'depth_start_mono_ns': None,
            'depth_end_mono_ns': None,
            'input_provenance': (dict(provenance)
                                 if isinstance(provenance, dict) else provenance),
        }
        if isinstance(provenance, dict):
            # Compact stable identity for audit/joins; the full provenance stays
            # on this camera binding only, never on every dynamic cell.
            binding.update({
                'input_id': provenance.get('input_id'),
                'bag_run_id': provenance.get('bag_run_id'),
                'bag_sha256': provenance.get('bag_sha256'),
                'bag_record_index': provenance.get('bag_record_index'),
            })

        def _as_return(depth, pts_cpu=None):
            values = [depth, abs(best['ts'] - query_ts), best['ts']]
            if return_evidence:
                values.append(best_evidence)
            if return_binding:
                values.append(binding)
            if return_cpu_points: values.append(pts_cpu)
            return tuple(values)

        # 找时间最近的点云
        dt = abs(best['ts'] - query_ts)

        if self._verbose_logs:
            rospy.loginfo_throttle(
                2.0,
                '[SLAMDataBridge] lidar match: query_ts=%.6f cloud_ts=%.6f dt=%.6f s cache=%d',
                query_ts, best['ts'], dt, self._pc_cache_size(),
            )

        if dt > max_dt:
            rospy.logwarn_throttle(
                5.0,
                f'[SLAMDataBridge] No lidar cloud within {max_dt}s of keyframe '
                f'(closest dt={dt:.3f}s). Skipping depth map.'
            )
            return _as_return(None)

        binding['depth_start_mono_ns'] = time.monotonic_ns()
        points_np = best['xyz']   # (N, 3) world coords
        # D4_CACHE_CLEANUP: the zero-hit CUDA cache was removed after the run.
        # Keep the old log field for analysis compatibility, always false.
        points_t = torch.from_numpy(points_np).float().cuda()
        binding['depth_cuda_reused'] = False
        # pose 已经是 world->camera，直接使用，不再取逆
        pose_t    = torch.from_numpy(pose.astype(np.float32)).cuda()
        K_t       = torch.from_numpy(K).float().cuda()

        if self._verbose_logs:
            rospy.logwarn_throttle(3.0,
                '[LIDAR_COORD] points mean=[%.2f %.2f %.2f] '
                'pose_t(w2c)=[%.3f %.3f %.3f]',
                points_np[:,0].mean(), points_np[:,1].mean(), points_np[:,2].mean(),
                pose[0,3], pose[1,3], pose[2,3],
            )

        depth = project_lidar_to_depth(points_t, pose_t, K_t, H, W, verbose_logs=self._verbose_logs)
        binding['depth_end_mono_ns'] = time.monotonic_ns()
        binding['depth_cuda_pending'] = bool(depth is not None and depth.is_cuda)
        return _as_return(depth, points_np)

    def _pc_cache_size(self):
        with self._pc_cache_lock:
            return len(self._pc_cache)

    def pc_stats_summary(self) -> str:
        """[T0] One-line counter summary for logs and post-run forensics."""
        s = self._pc_stats
        return ('recv={received} enq={enqueued} drop_full={dropped_queue_full} '
                'invalid={invalid_empty} nofields={missing_fields}').format(**s)


def _zbuffer_min_depth(u, v, z, H, W):
    """Rasterize camera-space depths with a deterministic nearest-point z-buffer."""
    depth = torch.full((H, W), float('inf'), dtype=z.dtype, device=z.device)
    if z.numel() == 0:
        return depth

    # Advanced-index assignment does not reduce duplicate indices: the last
    # write wins. scatter_reduce keeps the closest surface for every pixel.
    linear_indices = v * W + u
    depth.flatten().scatter_reduce_(
        0, linear_indices, z, reduce='amin', include_self=True)
    return depth


def project_lidar_to_depth(points, pose, K, H, W, verbose_logs: bool = False):
    """
    points: (N, 3) 全局坐标（由 pc_callback 在存入前已转换）
    pose:   (4, 4) world->camera (w2c)
    K:      (3, 3) 相机内参
    """
    # 空点云保护
    if points.shape[0] == 0:
        return torch.full((H, W), float('inf'), dtype=points.dtype, device=points.device)

    # 转到相机坐标系
    pts_cam = (pose[:3, :3] @ points.mT + pose[:3, 3:4]).mT  # (N, 3)

    z = pts_cam[:, 2]
    valid = z > 0
    if verbose_logs:
        rospy.logwarn_throttle(3.0,
            '[PROJECT] points_global mean=[%.2f %.2f %.2f] '
            'pts_cam mean=[%.2f %.2f %.2f] '
            'front=%d/%d w2c_t=[%.3f %.3f %.3f]',
            points[:,0].mean(), points[:,1].mean(), points[:,2].mean(),
            pts_cam[:,0].mean() if valid.any() else 0,
            pts_cam[:,1].mean() if valid.any() else 0,
            pts_cam[:,2].mean() if valid.any() else 0,
            valid.sum().item(), points.shape[0],
            pose[0,3], pose[1,3], pose[2,3],
        )
    pts_cam = pts_cam[valid]
    z = z[valid]

    # 投影到像素
    uv = (K @ pts_cam.T).T
    uv = uv[:, :2] / uv[:, 2:3]

    u = uv[:, 0].long()
    v = uv[:, 1].long()

    # 过滤范围
    mask = (u >= 0) & (u < W) & (v >= 0) & (v < H)
    u, v, z = u[mask], v[mask], z[mask]

    return _zbuffer_min_depth(u, v, z, H, W)
