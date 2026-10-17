"""One-slot, detached CPU render state; no optimizer or training restore API.

Every map writer must use the supplied map lock, including CUDA enqueue. This
helper synchronizes pending CUDA work while holding that lock. It deliberately
does not integrate epochs, input watermarks, or production scheduling (R3b).
The lease must cover saving/reloading/rendering, and callers must drop their
state references before releasing it. CPU storage does not provide a CPU rasterizer.
"""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import math
import os
import threading
import time
from types import SimpleNamespace

import torch


VERSION = 'tmr-render-snapshot-v1'
CONTENT_DIGEST_VERSION = 'tmr-map-content-v1'
DIGEST_PROTOCOL = 'tmr-digest-v2'
MAX_INVALID_ROWS = 32
DIAGNOSTIC_ENV = 'TMR_SNAPSHOT_DIAG_DIR'
FIELDS = ('_xyz', '_features_dc', '_features_rest', '_opacity', '_scaling', '_rotation')
STATE_FIELDS = ('map_epoch', 'iteration', 'cloud_ingest_seq', 'cloud_source_time_max',
                'rgb_update_seq', 'bag_progress_sec')


def state_digest(state):
    """Hash CPU tensor contents and render metadata, excluding timing observations."""
    digest = hashlib.sha256()
    metadata = {key: value for key, value in state.items() if key != 'tensors'}
    digest.update(json.dumps(metadata, sort_keys=True, allow_nan=False).encode())
    for name, tensor in sorted(state['tensors'].items()):
        if tensor.device.type != 'cpu' or tensor.requires_grad:
            raise ValueError('snapshot tensors must be detached CPU storage')
        digest.update(name.encode())
        digest.update(str((tuple(tensor.shape), tensor.dtype)).encode())
        digest.update(tensor.contiguous().numpy().tobytes())
    return digest.hexdigest()


def map_content_digest(state):
    """Stable map-content digest: tensors + SH/render config only.

    Deliberately excludes capture time, metadata timestamps, camera lists and
    evaluation row order.  The legacy ``state_digest`` is kept for old evidence.
    """
    digest = hashlib.sha256()
    digest.update(CONTENT_DIGEST_VERSION.encode())
    content = dict(
        active_sh_degree=int(state['active_sh_degree']),
        max_sh_degree=int(state['max_sh_degree']),
        n_gaussians=int(state['n_gaussians']),
        renderer={key: state['renderer'][key] for key in
                  ('compute_cov3D_python', 'depth_ratio', 'convert_SHs_python',
                   'debug', 'scaling_modifier')},
    )
    digest.update(json.dumps(content, sort_keys=True, allow_nan=False).encode())
    tensors = state['tensors']
    for name in sorted(tensors):
        tensor = tensors[name]
        if tensor.device.type != 'cpu' or tensor.requires_grad:
            raise ValueError('snapshot tensors must be detached CPU storage')
        digest.update(name.encode())
        digest.update(str((tuple(tensor.shape), str(tensor.dtype))).encode())
        digest.update(tensor.contiguous().numpy().tobytes())
    return digest.hexdigest()


def _tensor_failure_detail(name, tensor, expected_shape):
    """Collect bounded failure evidence only after a predicate has failed."""
    detail = {'field': name, 'expected_shape': list(expected_shape),
              'failed_predicates': []}

    def fail(reason):
        detail['failed_predicates'].append(reason)

    if not isinstance(tensor, torch.Tensor):
        fail('tensor_type')
        detail['tensor'] = {'type': type(tensor).__name__}
        return detail

    actual_shape = tuple(tensor.shape)
    dtype = tensor.dtype
    requires_grad = bool(tensor.requires_grad)
    device = tensor.device.type
    detail['tensor'] = {
        'shape': list(actual_shape),
        'dtype': str(dtype),
        'device': device,
        'requires_grad': requires_grad,
        'n_elements': int(tensor.numel()),
    }
    if actual_shape != expected_shape:
        fail('shape')
    if device != 'cpu':
        fail('device')
    if requires_grad:
        fail('requires_grad')
    if dtype != torch.float32:
        fail('dtype')

    finite_mask = None
    try:
        detached = tensor.detach()
        finite_mask = torch.isfinite(detached)
        if not bool(finite_mask.all()):
            fail('finite')
        finite_count = int(finite_mask.sum())
        detail['tensor']['finite_count'] = finite_count
        detail['tensor']['nonfinite_count'] = int(finite_mask.numel() - finite_count)
        if dtype.is_floating_point:
            detail['tensor']['nan_count'] = int(torch.isnan(detached).sum())
            detail['tensor']['posinf_count'] = int(torch.isposinf(detached).sum())
            detail['tensor']['neginf_count'] = int(torch.isneginf(detached).sum())
        flat = detached.reshape(-1)
        finite_values = flat[finite_mask.reshape(-1)]
        if finite_values.numel():
            detail['tensor']['finite_min'] = float(finite_values.min())
            detail['tensor']['finite_max'] = float(finite_values.max())
        else:
            detail['tensor']['finite_min'] = None
            detail['tensor']['finite_max'] = None
        invalid_flat = (~finite_mask).reshape(-1).nonzero(as_tuple=False).squeeze(1)
        detail['invalid_flat_indices'] = [
            int(value) for value in invalid_flat[:MAX_INVALID_ROWS].tolist()]
        detail['invalid_count'] = int(invalid_flat.numel())
        detail['invalid_indices_truncated'] = int(invalid_flat.numel()) > MAX_INVALID_ROWS
        if finite_mask.dim() > 1:
            detail['invalid_indices'] = [
                [int(value) for value in row]
                for row in (~finite_mask).nonzero(as_tuple=False)[:MAX_INVALID_ROWS].tolist()]
    except Exception as exc:
        detail['tensor']['finite_probe_error'] = type(exc).__name__ + ': ' + str(exc)
        fail('finite_probe')
        if 'nonfinite_count' not in detail['tensor']:
            detail['tensor']['finite_count'] = None
    return detail


def _diagnostic_json_safe(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _diagnostic_json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_diagnostic_json_safe(item) for item in value]
    return value


def _write_failure_diagnostic(detail, state, phase):
    directory = os.environ.get(DIAGNOSTIC_ENV)
    if not directory:
        return None
    metadata = state.get('metadata') or {}
    payload = {
        'schema': 'tmr-snapshot-tensor-diag-v1',
        'field': detail['field'],
        'failed_predicates': detail['failed_predicates'],
        'phase': phase,
        'iteration': metadata.get('iteration', state.get('iteration')),
        'map_epoch': metadata.get('map_epoch', state.get('map_epoch')),
        'capture_monotonic_ns': state.get('capture_monotonic_ns'),
        'tensor': detail['tensor'],
        'invalid_flat_indices': detail.get('invalid_flat_indices', []),
        'invalid_indices': detail.get('invalid_indices', []),
        'invalid_count': detail.get('invalid_count'),
        'invalid_indices_truncated': detail.get('invalid_indices_truncated'),
        'max_invalid_rows': MAX_INVALID_ROWS,
        'metadata': metadata,
    }
    try:
        os.makedirs(directory, exist_ok=True)
        iteration = payload['iteration'] if payload['iteration'] is not None else 'na'
        path = os.path.join(directory, 'render_snapshot_invalid_%s_%d.json'
                            % (iteration, time.monotonic_ns()))
        temporary = path + '.tmp'
        with open(temporary, 'w') as handle:
            json.dump(_diagnostic_json_safe(payload), handle, sort_keys=True,
                      allow_nan=False, default=str)
        os.replace(temporary, path)
        detail['diagnostic_path'] = path
    except Exception as exc:
        detail['diagnostic_write_error'] = type(exc).__name__ + ': ' + str(exc)
    return detail


def validate_state(state, *, phase=None):
    if state.get('version') != VERSION:
        raise ValueError('unsupported render snapshot version')
    if state['renderer'].get('scaling_modifier') != 1.0:
        raise ValueError('R3 diagnostic supports scaling_modifier=1.0 only')
    tensors = state['tensors']
    if set(tensors) != set(FIELDS) | {'background'}:
        raise ValueError('unexpected render snapshot tensors')
    n = state['n_gaussians']
    degree = state['max_sh_degree']
    shapes = {'_xyz': (n, 3), '_features_dc': (n, 1, 3),
              '_features_rest': (n, (degree + 1) ** 2 - 1, 3),
              '_opacity': (n, 1), '_scaling': (n, 2), '_rotation': (n, 4),
              'background': (3,)}
    if not 0 <= state['active_sh_degree'] <= degree:
        raise ValueError('invalid active SH degree')
    for name, shape in shapes.items():
        tensor = tensors[name]
        if (not isinstance(tensor, torch.Tensor) or tuple(tensor.shape) != shape
                or tensor.device.type != 'cpu' or tensor.requires_grad
                or tensor.dtype != torch.float32 or not torch.isfinite(tensor).all()):
            detail = _tensor_failure_detail(name, tensor, shape)
            _write_failure_diagnostic(detail, state, phase)
            error = ValueError('invalid render tensor: ' + name)
            error.diagnostic = detail
            raise error
    state_digest(state)


def save_state(state, path):
    validate_state(state)
    # Digest is verified on load. torch serialization is for trusted local input.
    torch.save({'digest': state_digest(state), 'state': state}, path)


def load_state(path):
    payload = torch.load(path, map_location='cpu', weights_only=False)
    validate_state(payload['state'])
    if payload['digest'] != state_digest(payload['state']):
        raise ValueError('render snapshot digest mismatch')
    return payload['state']


def render_inputs(state, device='cuda'):
    """Rebuild independent render-only inputs; never call training_setup/restore."""
    from scene.gaussian_model import GaussianModel
    validate_state(state)
    model = GaussianModel(state['max_sh_degree'])
    model.active_sh_degree = state['active_sh_degree']
    for name in FIELDS:
        setattr(model, name, state['tensors'][name].to(device=device, copy=True))
    config = state['renderer']
    pipe = SimpleNamespace(**{key: config[key] for key in
                              ('compute_cov3D_python', 'convert_SHs_python', 'depth_ratio', 'debug')})
    background = state['tensors']['background'].to(device=device, copy=True)
    return model, pipe, background


class RenderSnapshotSlot:
    """Reject overload rather than enqueueing another full map copy."""
    _process_lease = threading.Lock()

    def __init__(self):
        # All instances share the same run/process limit. A second helper must
        # never create a second in-flight CPU/GPU map.
        self._lease = self._process_lease

    @contextmanager
    def capture(self, model, map_lock, pipe, background, state_info, *, scaling_modifier=1.0,
                phase=None):
        if scaling_modifier != 1.0:
            raise ValueError('R3 diagnostic supports scaling_modifier=1.0 only')
        if not self._lease.acquire(blocking=False):
            raise RuntimeError('render snapshot already in flight')
        try:
            observations = {}
            wait_start = time.monotonic_ns()
            with map_lock:
                acquired = time.monotonic_ns()
                observations['lock_wait_ms'] = (acquired - wait_start) / 1e6
                tensors = {name: getattr(model, name) for name in FIELDS}
                tensors['background'] = background
                devices = {tensor.device for tensor in tensors.values() if tensor.is_cuda}
                sync_start = time.monotonic_ns()
                for device in devices:
                    torch.cuda.synchronize(device)
                observations['pre_copy_sync_ms'] = (time.monotonic_ns() - sync_start) / 1e6
                info = deepcopy(state_info())  # Read epoch and tensors under the same lock.
                missing = set(STATE_FIELDS) - set(info)
                if missing:
                    raise ValueError('missing state fields: ' + ','.join(sorted(missing)))
                state = dict(version=VERSION, metadata=info,
                             capture_monotonic_ns=time.monotonic_ns(),
                             n_gaussians=int(model._xyz.shape[0]),
                             active_sh_degree=int(model.active_sh_degree),
                             max_sh_degree=int(model.max_sh_degree),
                             renderer=dict(compute_cov3D_python=bool(pipe.compute_cov3D_python),
                                           depth_ratio=float(pipe.depth_ratio),
                                           convert_SHs_python=False, debug=False,
                                           scaling_modifier=float(scaling_modifier)))
                copy_start = time.monotonic_ns()
                # copy=True owns storage even for a CPU source; blocking copies
                # avoid GPU clones and complete before the shared lock is freed.
                state['tensors'] = {name: tensor.detach().to(device='cpu', copy=True)
                                    for name, tensor in tensors.items()}
                observations['copy_to_cpu_ms'] = (time.monotonic_ns() - copy_start) / 1e6
                sync_start = time.monotonic_ns()
                for device in devices:
                    torch.cuda.synchronize(device)
                observations['post_copy_sync_ms'] = (time.monotonic_ns() - sync_start) / 1e6
                observations['lock_held_ms'] = (time.monotonic_ns() - acquired) / 1e6
            check_start = time.monotonic_ns()
            validate_state(state, phase=phase)
            observations['validation_ms'] = (time.monotonic_ns() - check_start) / 1e6
            observations['cpu_tensor_bytes'] = sum(t.numel() * t.element_size()
                                                 for t in state['tensors'].values())
            yield state, observations
        finally:
            # Drop generator-owned CPU state before the run-wide slot reopens.
            # Callers likewise must close consumers and drop their own refs.
            state = None
            tensors = None
            self._lease.release()
