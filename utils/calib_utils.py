"""CPU-only calibration resolution and slam_cfg.json payload building.

S1-preflight (plan.md §6.3): the recorded ``slam_cfg.json`` must contain the
intrinsics that training actually uses (yaml-overridden values and their
per-frame scaling), never the pre-yaml argparse defaults (reviewer B-3).

This module intentionally stays free of torch / rospy / CUDA imports so the
regression test (``scripts/test_slam_cfg_persistence.py``) can run in a clean
CPU interpreter without a ROS master or GPU (plan.md §6.3.3 / §6.6).
"""

import os

import numpy as np

_CALIB_INTRINSIC_KEYS = ('fx', 'fy', 'cx', 'cy', 'width', 'height')


def load_calib_yaml(path):
    """Read the intrinsics section of a calibration yaml.

    Returns a dict with fx/fy/cx/cy/width/height plus, when present,
    ``T_lidar_camera`` as a float64 (4, 4) numpy array.  Only the intrinsics
    keys are JSON-safe; ``T_lidar_camera`` must not be dumped to JSON.
    """
    import yaml
    with open(path) as f:
        cfg = yaml.safe_load(f)
    result = {}
    if 'intrinsics' in cfg:
        intr = cfg['intrinsics']
        result.update({
            'fx': float(intr['fx']),
            'fy': float(intr['fy']),
            'cx': float(intr['cx']),
            'cy': float(intr['cy']),
            'width': int(intr['width']),
            'height': int(intr['height']),
        })
    if 'T_lidar_camera' in cfg:
        result['T_lidar_camera'] = np.array(cfg['T_lidar_camera'], dtype=np.float64)
    return result


def _scale_from_input_size(calib_width, calib_height, input_width, input_height):
    """Same per-frame scaling as ``scene._keyframe_to_camera`` (sx/sy)."""
    sx = float(input_width) / float(calib_width) if calib_width > 0 else 1.0
    sy = float(input_height) / float(calib_height) if calib_height > 0 else 1.0
    return sx, sy


def build_calibration_record(fx, fy, cx, cy, img_width, img_height,
                             calib_yaml=None, yaml_values=None, input_size=None):
    """Resolve and record the calibration that training actually uses.

    Precedence matches ``train_slam.training()``: ``--calib_yaml`` overrides
    the command-line fx/fy/cx/cy/img_width/img_height defaults.

    ``input_size`` is an optional ``(width, height)`` pair of the actual
    input images.  When provided, the per-frame scale (input/calib ratio,
    identical to ``scene._keyframe_to_camera``) is computed and the final
    renderer intrinsics are derived; the scale is recorded for traceability
    but never applied a second time (no double ``scale: 0.5``).

    Returns a JSON-safe dict:

      calib_yaml          absolute calibration path ('' if none)
      yaml_values         raw yaml intrinsics (JSON-safe) or None
      effective           yaml-overridden values handed to CameraProvider
      input_size          {width, height} or None
      scale               {sx, sy} from the input/calib ratio
      renderer_intrinsics effective x scale (or None when input_size is None)
      scale_source        human-readable provenance of the scale
      top_level           values written into the top-level fx/fy/cx/cy/
                          img_width/img_height fields of slam_cfg.json
    """
    if yaml_values is None and calib_yaml:
        yaml_values = load_calib_yaml(calib_yaml)
    if yaml_values is not None:
        fx = float(yaml_values.get('fx', fx))
        fy = float(yaml_values.get('fy', fy))
        cx = float(yaml_values.get('cx', cx))
        cy = float(yaml_values.get('cy', cy))
        img_width = int(yaml_values.get('width', img_width))
        img_height = int(yaml_values.get('height', img_height))

    safe_yaml = None
    if yaml_values is not None:
        safe_yaml = {k: yaml_values[k] for k in _CALIB_INTRINSIC_KEYS if k in yaml_values}

    effective = {
        'fx': float(fx), 'fy': float(fy),
        'cx': float(cx), 'cy': float(cy),
        'img_width': int(img_width), 'img_height': int(img_height),
    }

    input_width = input_height = None
    scale = {'sx': 1.0, 'sy': 1.0}
    renderer = None
    if input_size is not None:
        input_width, input_height = int(input_size[0]), int(input_size[1])
        sx, sy = _scale_from_input_size(img_width, img_height, input_width, input_height)
        scale = {'sx': sx, 'sy': sy}
        renderer = {
            'fx': float(fx) * sx, 'fy': float(fy) * sy,
            'cx': float(cx) * sx, 'cy': float(cy) * sy,
            'img_width': int(input_width), 'img_height': int(input_height),
        }

    record = {
        'calib_yaml': os.path.abspath(calib_yaml) if calib_yaml else '',
        'yaml_values': safe_yaml,
        'effective': effective,
        'input_size': ({'width': input_width, 'height': input_height}
                       if input_size is not None else None),
        'scale': scale,
        'renderer_intrinsics': renderer,
        'scale_source': (
            'per-frame scale = actual input image size / calibration size, '
            'applied exactly once in scene._keyframe_to_camera; recorded here '
            'for traceability and never re-applied (no double scale: 0.5)'
            if input_size is not None else
            'input image size unknown at config-write time; per-frame scale '
            'is applied at runtime in scene._keyframe_to_camera',
        ),
        'top_level': renderer if renderer is not None else effective,
    }
    return record


def build_slam_cfg_payload(slam_args_vars, calibration=None, optimization=None,
                           git_commit=None):
    """Build the exact dict that ``train_slam.prepare_output_and_logger``
    writes to ``slam_cfg.json``.

    ``slam_args_vars`` is ``vars(slam_args)``.  When ``calibration`` is given,
    the top-level fx/fy/cx/cy/img_width/img_height are overwritten with the
    recorded effective/renderer values so the pre-yaml argparse defaults can
    never leak into the file.
    """
    payload = dict(slam_args_vars)
    if calibration is not None:
        top = calibration['top_level']
        payload['fx'] = top['fx']
        payload['fy'] = top['fy']
        payload['cx'] = top['cx']
        payload['cy'] = top['cy']
        payload['img_width'] = top['img_width']
        payload['img_height'] = top['img_height']
        payload['calibration'] = calibration
    if optimization is not None:
        payload['optimization'] = optimization
    payload['git_commit_hash'] = git_commit or 'unknown'
    return payload
