"""Single ordered schema for the online ``loss_log.csv`` contract.

The historical writer built its header from one list and its rows from a
separate dictionary insertion order.  Eight AUX columns were present only in
the rows, so every field after ``lidar_valid_ratio`` was shifted by eight
columns (83 header cells vs 91 row cells).  This module makes one ordered
field tuple authoritative for both the header and every row.

Validation happens *before* the file is opened for append, so a missing key,
an extra key or an incompatible existing header cannot truncate or corrupt an
older file.
"""
from __future__ import annotations

import csv
import os
from typing import Iterable, Mapping, Sequence


class LossLogSchemaError(ValueError):
    """Raised when a loss-log schema or row does not match the contract."""


# The eight AUX fields that were historically written by the row but omitted
# from the header.  They sit immediately after ``lidar_valid_ratio``.
LOSS_LOG_AUX_FIELDS = (
    'aux_depth_policy',
    'aux_depth_unknown_drop',
    'aux_depth_unknown_drop_reason',
    'aux_depth_unknown_drop_total',
    'aux_depth_future_skip_total',
    'aux_depth_other_skip_total',
    'aux_rgb_invalid_total',
    'aux_effective_update_total',
)

# Fields up to and including ``lidar_valid_ratio`` (row indices 0..22 in the
# historical 91-cell row layout).
LOSS_LOG_PREFIX_FIELDS = (
    'iteration', 'loss', 'total_loss', 'l1_loss', 'dist_loss', 'normal_loss',
    'train_psnr', 'static_pixel_ratio', 'convergence_status',
    'lidar_depth_loss', 'lambda_depth', 'ema_loss', 'ema_dist', 'ema_normal',
    'view_uid', 'view_local_index', 'view_name', 'view_ts',
    'lidar_query_ts', 'lidar_cloud_ts', 'lidar_depth_dt', 'lidar_valid_pixels',
    'lidar_valid_ratio',
)

# Fields after the AUX block, through ``sub_other_sec``.  Optional render
# breakdown columns are inserted after this block, matching IterSubProfile.
LOSS_LOG_BODY_FIELDS = (
    'depth_dynamic_mask_ratio', 'depth_dynamic_error_p90', 'depth_detection_valid_pixels',
    'dynamic_candidate_points', 'confirmed_dynamic_voxels', 'source_to_publish_latency_sec',
    'dynamic_voxel_frontend_safe',
    'dynamic_voxel_dropped_invalid_ts', 'dynamic_voxel_accepted_out_of_order',
    'robust_mask_ratio', 'dynamic_mask_ratio', 'dynamic_mask_threshold',
    'dynamic_mask_abs_threshold', 'residual_mean', 'residual_p90', 'residual_max',
    'points', 'visible_points', 'visible_ratio', 'skipped', 'skip_reason',
    'budget_tag',
    'data_wait_sec', 'render_loss_sec', 'backward_sec', 'densify_merge_sec',
    'optimizer_step_sec', 'dynamic_prune_sec', 'iter_total_sec',
    'sub_raster_sec', 'sub_unpack_sec', 'sub_lidarprep_sec', 'sub_mask_sec',
    'sub_rgbloss_sec', 'sub_psnr_sec', 'sub_ssim_sec', 'sub_reg_sec',
    'sub_depthloss_sec', 'sub_other_sec',
)

LOSS_LOG_TAIL_FIELDS = (
    'voxel_update_hz', 'voxel_source_hz', 'voxel_expired_total', 'voxel_cells',
    'voxel_update_total', 'voxel_source_total', 'voxel_update_n_window',
    'voxel_source_n_window', 'voxel_rate_window_start', 'voxel_rate_elapsed_sec',
    'voxel_rate_now',
)


def build_loss_log_fields(metric_fields: Iterable[str],
                          breakdown_fields: Sequence[str] = (),
                          enable_breakdown: bool = False) -> tuple:
    """Return the one ordered production schema used by header and rows."""
    fields = list(LOSS_LOG_PREFIX_FIELDS)
    fields.extend(LOSS_LOG_AUX_FIELDS)
    fields.extend(LOSS_LOG_BODY_FIELDS)
    if enable_breakdown:
        fields.extend('sub_%s_sec' % name for name in breakdown_fields)
        fields.append('sub_sync_count')
    fields.extend(LOSS_LOG_TAIL_FIELDS)
    fields.extend(metric_fields)
    validate_loss_log_schema(fields)
    return tuple(fields)


def validate_loss_log_schema(fieldnames: Sequence[str]) -> None:
    """Reject duplicate/empty columns and a schema missing the 8 AUX fields."""
    names = list(fieldnames)
    if not names or any(not isinstance(name, str) or not name for name in names):
        raise LossLogSchemaError('loss-log schema must contain non-empty column names')
    if len(set(names)) != len(names):
        duplicates = sorted({name for name in names if names.count(name) > 1})
        raise LossLogSchemaError('duplicate loss-log columns: %s' % ', '.join(duplicates))
    missing = [name for name in LOSS_LOG_AUX_FIELDS if name not in names]
    if missing:
        raise LossLogSchemaError('loss-log schema missing AUX columns: %s'
                                 % ', '.join(missing))


def _validate_row(fieldnames: Sequence[str], row: Mapping) -> None:
    expected = set(fieldnames)
    actual = set(row)
    missing = sorted(expected - actual)
    extra = sorted(actual - expected)
    if missing or extra:
        raise LossLogSchemaError(
            'loss-log row does not match schema; missing=%s extra=%s'
            % (missing, extra))


def _read_header(path: str):
    with open(path, newline='', encoding='utf-8') as stream:
        reader = csv.reader(stream)
        try:
            return next(reader)
        except StopIteration:
            return None


def _check_existing_header(path: str, fieldnames: Sequence[str]) -> None:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return
    header = _read_header(path)
    if header != list(fieldnames):
        raise LossLogSchemaError(
            'existing loss-log header is incompatible; refusing to append or '
            'rewrite %s (expected %d columns, found %d)'
            % (path, len(fieldnames), 0 if header is None else len(header)))


def initialize_loss_log(path: str, fieldnames: Sequence[str]) -> None:
    """Create a new header or preserve an existing compatible log on resume.

    Existing files are checked before any write.  A compatible log is left
    byte-for-byte intact so the production startup call cannot erase history;
    an empty/new file receives its header.  Incompatible files are rejected.
    """
    validate_loss_log_schema(fieldnames)
    _check_existing_header(path, fieldnames)
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    with open(path, 'a', newline='', encoding='utf-8') as stream:
        csv.DictWriter(stream, fieldnames=list(fieldnames)).writeheader()


def append_loss_log_row(path: str, fieldnames: Sequence[str], row: Mapping) -> None:
    """Validate the full contract, then append exactly one ordered row."""
    validate_loss_log_schema(fieldnames)
    _validate_row(fieldnames, row)
    _check_existing_header(path, fieldnames)
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    write_header = (not os.path.exists(path)) or os.path.getsize(path) == 0
    with open(path, 'a', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(fieldnames),
                                extrasaction='raise')
        if write_header:
            writer.writeheader()
        writer.writerow(row)
