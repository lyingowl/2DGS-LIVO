"""ctypes binding for the SVC-D5 standalone C++ dynamic-cloud core."""
from __future__ import annotations

import ctypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class DcConfig(ctypes.Structure):
    _fields_ = [
        ('voxel_size', ctypes.c_double),
        ('roi_min', ctypes.c_double),
        ('roi_max', ctypes.c_double),
        ('free_window', ctypes.c_double),
        ('free_min_scans', ctypes.c_int64),
        ('endpoint_guard', ctypes.c_double),
        ('candidate_radius', ctypes.c_double),
        ('candidate_min_points', ctypes.c_int64),
        ('confirm_hits', ctypes.c_int64),
        ('confirm_window', ctypes.c_double),
        ('min_dt', ctypes.c_double),
        ('min_span', ctypes.c_double),
        ('pause_frames', ctypes.c_int64),
        ('max_cells', ctypes.c_int64),
        ('cell_ttl', ctypes.c_double),
        ('max_rays_per_scan', ctypes.c_int64),
    ]


class DcCellTrace(ctypes.Structure):
    _fields_ = [
        ('present', ctypes.c_int64),
        ('ix', ctypes.c_int32), ('iy', ctypes.c_int32), ('iz', ctypes.c_int32),
        ('seed', ctypes.c_int64),
        ('n_free_rays', ctypes.c_int64),
        ('first_free_ray_index', ctypes.c_int64),
        ('n_occ_points', ctypes.c_int64),
        ('first_occ_point_index', ctypes.c_int64),
        ('candidate', ctypes.c_int64),
        ('confirmed_before', ctypes.c_int64),
        ('confirmed_after', ctypes.c_int64),
        ('hit_n_before', ctypes.c_int64),
        ('hit_n_after', ctypes.c_int64),
        ('free_n_after', ctypes.c_int64),
        ('hit_n_final', ctypes.c_int64),
        ('occupied_this_scan', ctypes.c_int64),
        ('last_occ_scan', ctypes.c_int64),
        ('last_occ', ctypes.c_double),
        ('free_scan_ids', ctypes.c_int64 * 4),
        ('free_ts', ctypes.c_double * 4),
        ('hit_scan_ids', ctypes.c_int64 * 8),
        ('hit_ts', ctypes.c_double * 8),
    ]


class DcStats(ctypes.Structure):
    _fields_ = [
        ('n_input_points', ctypes.c_int64),
        ('n_roi_points', ctypes.c_int64),
        ('n_seeds', ctypes.c_int64),
        ('n_candidate_cells', ctypes.c_int64),
        ('n_confirmed_cells', ctypes.c_int64),
        ('n_candidate_points', ctypes.c_int64),
        ('n_confirmed_points', ctypes.c_int64),
        ('n_unknown_cells', ctypes.c_int64),
        ('n_revoked', ctypes.c_int64),
        ('n_revoked_frame', ctypes.c_int64),
        ('n_evicted', ctypes.c_int64),
        ('n_tracked_cells', ctypes.c_int64),
        ('n_occupied_cells', ctypes.c_int64),
        ('n_high_conf_free_cells', ctypes.c_int64),
        ('n_rays_cast', ctypes.c_int64),
        ('n_ray_cells', ctypes.c_int64),
        ('n_truncated_conf_pts', ctypes.c_int64),
        ('n_truncated_cand_pts', ctypes.c_int64),
        ('n_truncated_conf_cells', ctypes.c_int64),
        ('n_truncated_cand_cells', ctypes.c_int64),
        ('ray_ms', ctypes.c_double),
        ('candidate_ms', ctypes.c_double),
        ('confirm_ms', ctypes.c_double),
        ('total_ms', ctypes.c_double),
        ('origin_x', ctypes.c_double),
        ('origin_y', ctypes.c_double),
        ('origin_z', ctypes.c_double),
        ('obs_time', ctypes.c_double),
        ('scan_id', ctypes.c_int64),
    ]


DEFAULT_CONFIG = dict(
    voxel_size=0.1,
    roi_min=0.8,
    roi_max=20.0,
    free_window=1.0,
    free_min_scans=2,
    endpoint_guard=0.2,
    candidate_radius=0.2,
    candidate_min_points=3,
    confirm_hits=3,
    confirm_window=0.5,
    min_dt=0.01,
    min_span=0.05,
    pause_frames=2,
    max_cells=300000,
    cell_ttl=2.0,
    max_rays_per_scan=4096,
)


class DynamicCloudCore:
    def __init__(self, lib_path=None, **overrides):
        lib_path = Path(lib_path) if lib_path else (
            ROOT / 'output/s6/tmr_preflight/dynamic_cloud_d5/bin/libdynamic_cloud_core.so')
        if not lib_path.is_file():
            raise FileNotFoundError('C++ core not built: %s' % lib_path)
        self.lib = ctypes.CDLL(str(lib_path))
        self.lib.dc_create.restype = ctypes.c_void_p
        self.lib.dc_create.argtypes = [ctypes.POINTER(DcConfig)]
        self.lib.dc_destroy.argtypes = [ctypes.c_void_p]
        self.lib.dc_reset.argtypes = [ctypes.c_void_p]
        self.lib.dc_clear_dynamic.argtypes = [ctypes.c_void_p]
        self.lib.dc_set_trace_cell.argtypes = [ctypes.c_void_p, ctypes.c_int32,
                                               ctypes.c_int32, ctypes.c_int32]
        self.lib.dc_clear_trace_cell.argtypes = [ctypes.c_void_p]
        self.lib.dc_trace_cell.restype = ctypes.c_int
        self.lib.dc_trace_cell.argtypes = [ctypes.c_void_p,
                                          ctypes.POINTER(DcCellTrace)]
        self.lib.dc_process.restype = ctypes.c_int
        self.lib.dc_process.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_float), ctypes.c_int64,
            ctypes.POINTER(ctypes.c_double), ctypes.c_double, ctypes.c_int64,
            ctypes.POINTER(ctypes.c_float), ctypes.c_int64, ctypes.POINTER(ctypes.c_int64),
            ctypes.POINTER(ctypes.c_float), ctypes.c_int64, ctypes.POINTER(ctypes.c_int64),
            ctypes.POINTER(ctypes.c_int32), ctypes.c_int64, ctypes.POINTER(ctypes.c_int64),
            ctypes.POINTER(ctypes.c_int32), ctypes.c_int64, ctypes.POINTER(ctypes.c_int64),
            ctypes.POINTER(DcStats),
        ]
        cfg = dict(DEFAULT_CONFIG)
        cfg.update(overrides)
        self.config = DcConfig(**cfg)
        self.handle = self.lib.dc_create(ctypes.byref(self.config))
        if not self.handle:
            raise RuntimeError('dc_create failed')
        self.max_conf_pts = 40000
        self.max_cand_pts = 80000
        self.max_cells_out = 20000
        self._conf_pts = (ctypes.c_float * (3 * self.max_conf_pts))()
        self._cand_pts = (ctypes.c_float * (3 * self.max_cand_pts))()
        self._conf_cells = (ctypes.c_int32 * (3 * self.max_cells_out))()
        self._cand_cells = (ctypes.c_int32 * (3 * self.max_cells_out))()
        self._stats = DcStats()
        self._n_conf_pts = ctypes.c_int64(0)
        self._n_cand_pts = ctypes.c_int64(0)
        self._n_conf_cells = ctypes.c_int64(0)
        self._n_cand_cells = ctypes.c_int64(0)

    def close(self):
        if self.handle:
            self.lib.dc_destroy(self.handle)
            self.handle = None

    def reset(self):
        self.lib.dc_reset(self.handle)

    def clear_dynamic(self):
        """Drop candidate/confirmed votes but keep free and occupancy history."""
        self.lib.dc_clear_dynamic(self.handle)

    def set_trace_cell(self, ix, iy, iz):
        self.lib.dc_set_trace_cell(self.handle, int(ix), int(iy), int(iz))

    def clear_trace_cell(self):
        self.lib.dc_clear_trace_cell(self.handle)

    def trace_cell(self):
        out = DcCellTrace()
        if not self.lib.dc_trace_cell(self.handle, ctypes.byref(out)):
            return None
        row = {name: getattr(out, name) for name, _ in out._fields_}
        row['free_scan_ids'] = list(row['free_scan_ids'])
        row['free_ts'] = list(row['free_ts'])
        row['hit_scan_ids'] = list(row['hit_scan_ids'])
        row['hit_ts'] = list(row['hit_ts'])
        return row

    def config_dict(self):
        return {name: getattr(self.config, name) for name, _ in self.config._fields_}

    def process(self, points, origin, obs_time, scan_id):
        import numpy as np
        arr = np.ascontiguousarray(points, dtype=np.float32)
        n = int(arr.shape[0])
        flat = arr.reshape(-1)
        ptr = flat.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
        org = (ctypes.c_double * 3)(float(origin[0]), float(origin[1]), float(origin[2]))
        rc = self.lib.dc_process(
            self.handle, ptr, n, org, float(obs_time), int(scan_id),
            self._conf_pts, self.max_conf_pts, ctypes.byref(self._n_conf_pts),
            self._cand_pts, self.max_cand_pts, ctypes.byref(self._n_cand_pts),
            self._conf_cells, self.max_cells_out, ctypes.byref(self._n_conf_cells),
            self._cand_cells, self.max_cells_out, ctypes.byref(self._n_cand_cells),
            ctypes.byref(self._stats))
        if rc != 0:
            raise RuntimeError('dc_process failed rc=%d' % rc)
        s = self._stats
        conf_pts = np.ctypeslib.as_array(self._conf_pts)[:3 * self._n_conf_pts.value].reshape(-1, 3).copy()
        cand_pts = np.ctypeslib.as_array(self._cand_pts)[:3 * self._n_cand_pts.value].reshape(-1, 3).copy()
        conf_cells = np.ctypeslib.as_array(self._conf_cells)[:3 * self._n_conf_cells.value].reshape(-1, 3).copy()
        cand_cells = np.ctypeslib.as_array(self._cand_cells)[:3 * self._n_cand_cells.value].reshape(-1, 3).copy()
        stats = {name: getattr(s, name) for name, _ in s._fields_}
        return {'confirmed_points': conf_pts, 'candidate_points': cand_pts,
                'confirmed_cells': conf_cells, 'candidate_cells': cand_cells,
                'stats': stats}
