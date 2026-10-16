import rospy
import numpy as np
import torch
from sensor_msgs.msg import Image, PointCloud2
from nav_msgs.msg import Odometry
import message_filters
from queue import Queue
import struct
import threading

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
                 pose_chain: str = 'lidar_legacy', T_imu_lidar=None):
        self._verbose_logs = bool(verbose_logs)
        # [E-S6-R3/P1] 位姿链门控；默认 lidar_legacy 时 odom_to_matrix 走改动前原式
        if pose_chain not in POSE_CHAIN_CHOICES:
            raise ValueError(f'[pose_chain] unknown pose_chain={pose_chain!r}')
        if pose_chain == 'imu_fastlivo' and T_imu_lidar is None:
            raise ValueError('[pose_chain] imu_fastlivo requires T_imu_lidar (no identity fallback)')
        self.pose_chain = pose_chain
        self.T_imu_lidar = None if T_imu_lidar is None else np.asarray(T_imu_lidar, dtype=np.float64)
        self._T_lidar_imu = None if self.T_imu_lidar is None else np.linalg.inv(self.T_imu_lidar)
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

        # 时间对齐配置：'header' 使用消息头时间（默认），'recv' 使用接收时刻，'offset' 使用 header+time_offset_sec
        self.time_alignment_mode = rospy.get_param('~time_alignment_mode', 'header')
        self.time_offset_sec = rospy.get_param('~time_offset_sec', 0.0)

        # [T0] 点云链路永久计数器：run_002 录制截断后按 plan.md §7.11.6 T0 要求加入，
        # 用于在下一次录制中区分「发布端停发 / 队列满静默丢弃 / 消费端停摆」。
        # 各分支含义见 docs/stage1/run002_cloud_truncation_rootcause.md 的检测指南。
        self._init_pc_stats()

        # 2. 同步订阅器：Image + Odometry
        # 使用 message_filters.Subscriber 包装原始订阅器
        self.img_sub = message_filters.Subscriber(self.image_topic, Image)
        self.odom_sub = message_filters.Subscriber(self.odom_topic, Odometry)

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

    def img_to_numpy(self, img_msg):
        """替代 cv_bridge: 将 sensor_msgs/Image 转换为 RGB numpy 数组"""
        # 假设输入是 rgb8 或 bgr8
        height = img_msg.height
        width = img_msg.width
        
        # 将字节流转换为 numpy 数组
        img_np = np.frombuffer(img_msg.data, dtype=np.uint8).reshape(height, width, -1)
        
        # 如果是 BGR (OpenCV 默认)，转换为 RGB
        if img_msg.encoding == 'bgr8':
            img_np = img_np[:, :, ::-1]
            
        return img_np.copy()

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

    def sync_callback(self, img_msg, odom_msg):
        """同步回调：当图像和位姿对齐时触发"""
        if not self._first_image_logged:
            rospy.loginfo(
                '[SLAMDataBridge] First image received: topic=%s width=%d height=%d encoding=%s step=%d frame_id=%s',
                self.image_topic, img_msg.width, img_msg.height, img_msg.encoding,
                img_msg.step, img_msg.header.frame_id,
            )
            self._first_image_logged = True

        img_ts = img_msg.header.stamp.to_sec()
        odom_ts = odom_msg.header.stamp.to_sec()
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

        data = {
            'image': img_rgb,        # (H, W, 3)
            'pose': pose_m,         # (4, 4)
            'ts': chosen_ts,
            'header_ts': img_ts,
            'odom_header_ts': odom_ts,
            'recv_ts': recv_ts,
            'time_mode': self.time_alignment_mode,
        }
        
        if not self.keyframe_queue.full():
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
            with self._kf_lock:
                self._kf_stats['offered'] += 1
                self._kf_stats['dropped_queue_full'] += 1
            rospy.logwarn_throttle(
                1.0,
                '[SLAMDataBridge] keyframe queue full (max=%d). Dropping frame ts=%.6f header=%.6f recv=%.6f',
                self.keyframe_queue.maxsize, chosen_ts, img_ts, recv_ts,
            )

    def pc_callback(self, pc_msg):
        # [T0] 计数器：所有分支都必须留下可审计的痕迹。
        self._pc_stats['received'] += 1
        self._pc_stats['last_recv_wall'] = rospy.Time.now().to_sec()

        if pc_msg.point_step <= 0 or len(pc_msg.data) == 0:
            self._pc_stats['invalid_empty'] += 1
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
            self._pc_stats['missing_fields'] += 1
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
        recv_ts = rospy.Time.now().to_sec()

        pc_data = {
            'xyz':       xyz,   # 全局坐标
            'rgb':       rgb,
            'normals':   normals,
            'count':     n,
            'ts':        ts,
            'header_ts': ts,
            'recv_ts':   recv_ts,
        }

        # [T0] 入队不再静默：满队列丢弃必须计数并留下节流告警。
        # run_002 期间队列长期处于饱和状态（写盘滞后 0→60s 单调增长），
        # 此分支是点云从未被录制的主要丢失路径之一。
        if not self.pointcloud_queue.full():
            self.pointcloud_queue.put(pc_data)
            self._pc_stats['enqueued'] += 1
            if self._verbose_logs:
                rospy.loginfo(f"Parsed {n} points (RGB: {has_rgb}, Normals: {has_normals})")
        else:
            self._pc_stats['dropped_queue_full'] += 1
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

    def get_lidar_depth_with_metadata(self, query_ts, pose, K, H, W, max_dt=0.3):
        """Return projected depth together with nearest-cloud timing metadata.

        The legacy :meth:`get_lidar_depth_at` API deliberately remains depth-only.
        ``cloud_ts`` and ``dt`` are ``None`` when no cloud is available; when the
        nearest cloud exceeds ``max_dt``, the timestamps are still returned so
        callers can log the rejection reason.
        """
        with self._pc_cache_lock:
            if not self._pc_cache:
                return None, None, None
            # The dict and its arrays are immutable after pc_callback creates it.
            best = min(self._pc_cache, key=lambda x: abs(x['ts'] - query_ts))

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
            return None, dt, best['ts']

        points_np = best['xyz']   # (N, 3) world coords
        points_t  = torch.from_numpy(points_np).float().cuda()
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
        return depth, dt, best['ts']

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
