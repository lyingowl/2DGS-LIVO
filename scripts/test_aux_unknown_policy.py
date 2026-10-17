"""CPU-only counterexamples for KF-E AUX-UNK depth isolation.

Run with no CUDA visibility:
    CUDA_VISIBLE_DEVICES="" /home/zcyf/anaconda3/envs/gs_env/bin/python \
        scripts/test_aux_unknown_policy.py

These checks exercise the production helper called by the training loop and
statically pin the consumer guards.  They do not run a renderer or a GPU.
"""
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import train_slam  # noqa: E402


class _Ledger:
    def __init__(self, cloud='unknown', rgb='admitted'):
        self.cloud = cloud
        self.rgb = rgb

    def classify(self, topic, value):
        if topic == 'cloud':
            return {'status': self.cloud}
        if topic == 'rgb':
            return {'status': self.rgb}
        raise AssertionError('unexpected topic %r' % topic)


class _Probe:
    def __init__(self, cloud='unknown', rgb='admitted'):
        self.ledger = _Ledger(cloud=cloud, rgb=rgb)


class _FakeVoxelMap:
    def __init__(self):
        self.updates = 0
        self.latest_observation_ts = None

    def update(self, points, observation_ts):
        self.updates += 1
        self.latest_observation_ts = observation_ts


class _Cam:
    def __init__(self, depth, provenance, dt=0.01):
        self.lidar_depth = depth
        self.lidar_input_provenance = provenance
        self.lidar_depth_dt = dt
        self.lidar_cloud_ts = 123.0 if depth is not None else None


def _decision(cam, status, policy):
    return train_slam._aux_depth_call_decision(
        cam, policy=policy, use_lidar_depth=True, probe=_Probe(cloud=status))


def _source_ast():
    return ast.parse((ROOT / 'train_slam.py').read_text())


def _find_assignment(node, name):
    return [item for item in ast.walk(node)
            if isinstance(item, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in item.targets)]


def _if_with_test(node, text):
    return [item for item in ast.walk(node)
            if isinstance(item, ast.If) and text in ast.get_source_segment(
                (ROOT / 'train_slam.py').read_text(), item.test) or '']


def run():
    checks = []

    def check(name, condition, detail=None):
        if not condition:
            raise AssertionError('%s failed: %r' % (name, detail))
        checks.append(dict(name=name, ok=True, detail=detail))

    depth = object()
    cam = _Cam(depth, None)

    # 1. Frozen baseline is unchanged: unknown still skips under the default.
    d = _decision(cam, 'unknown', 'skip')
    check('unknown_skip_default', d['action'] == 'skip' and d['view'] is None, d)

    # 2. Candidate drops only depth for this call and continues RGB.
    d = _decision(cam, 'unknown', 'drop_depth_continue_rgb')
    check('unknown_drop_action', d['action'] == 'drop' and d['reason'] == 'unknown_provenance', d)
    check('unknown_drop_view_invalid',
          d['view']['depth'] is None and d['view']['dt'] == float('inf')
          and d['view']['cloud_ts'] is None and d['view']['provenance'] is None, d['view'])

    # 3. Future is still rejected under the candidate.
    d = _decision(cam, 'future', 'drop_depth_continue_rgb')
    check('future_still_skips', d['action'] == 'skip', d)

    # 4. Admitted keeps the real depth and timing gate unchanged.
    cam_adm = _Cam(depth, {'source_record_unique': True}, dt=0.02)
    d = _decision(cam_adm, 'admitted', 'drop_depth_continue_rgb')
    check('admitted_keeps_depth',
          d['action'] == 'use' and d['view']['depth'] is depth
          and d['view']['dt'] == 0.02, d)

    # 5. No bound depth (or depth loss OFF) is not an AUX unknown frame.
    d = _decision(_Cam(None, None), 'unknown', 'drop_depth_continue_rgb')
    check('no_depth_continues', d['action'] == 'use' and d['view']['depth'] is None, d)
    d = train_slam._aux_depth_call_decision(
        cam, policy='drop_depth_continue_rgb', use_lidar_depth=False,
        probe=_Probe('unknown'))
    check('depth_loss_off_continues', d['action'] == 'use' and d['view']['depth'] is None, d)

    # 6. The shared Camera is never mutated, and repeated calls are independent.
    cam_repeat = _Cam(depth, None, dt=0.03)
    before = (cam_repeat.lidar_depth, cam_repeat.lidar_input_provenance,
              cam_repeat.lidar_depth_dt, cam_repeat.lidar_cloud_ts)
    first = _decision(cam_repeat, 'unknown', 'drop_depth_continue_rgb')
    second = _decision(cam_repeat, 'admitted', 'drop_depth_continue_rgb')
    after = (cam_repeat.lidar_depth, cam_repeat.lidar_input_provenance,
             cam_repeat.lidar_depth_dt, cam_repeat.lidar_cloud_ts)
    check('camera_not_mutated', before == after and first['action'] == 'drop'
          and second['action'] == 'use' and second['view']['depth'] is depth,
          dict(before=before, after=after, first=first['action'], second=second['action']))

    # 7. Invalid policy is a hard error, not a silent fallback.
    try:
        _decision(cam, 'unknown', 'continue_with_unknown_depth')
    except ValueError:
        check('invalid_policy_rejected', True)
    else:
        raise AssertionError('invalid policy was accepted')

    # 7b. Execute the production consumption functions (not a mirror) with
    # CPU tensors.  Unknown depth must yield zero loss, empty mask/candidates,
    # zero voxel updates, while the production RGB loss still runs.
    import torch
    surf = torch.zeros(1, 4, 4)
    alpha = torch.ones(1, 4, 4)
    depth_loss = train_slam._compute_lidar_depth_loss(
        surf, None, alpha.squeeze(0), enabled=True)
    check('prod_depth_loss_zero', float(depth_loss['loss'].item()) == 0.0
          and depth_loss['valid_pixels'] == 0, depth_loss['loss'])
    mask_state = train_slam._compute_depth_dynamic_mask(
        surf, None, float('inf'), max_dt=0.1, enabled=True,
        detect_active=True, threshold=0.3, dilation=0,
        rendered_alpha=alpha.squeeze(0), min_alpha=0.5)
    check('prod_depth_mask_empty', mask_state['mask'] is None
          and float(mask_state['ratio'].item()) == 0.0
          and mask_state['valid_pixels'] == 0, mask_state)
    candidates = train_slam._compute_dynamic_candidates(
        None, None, float('inf'), max_dt=0.1, cam=None)
    check('prod_candidates_empty', isinstance(candidates, __import__('numpy').ndarray)
          and candidates.size == 0, candidates.shape)
    voxel_map = _FakeVoxelMap()
    updated = train_slam._update_dynamic_voxel_map(voxel_map, candidates, 123.0)
    check('prod_voxel_no_update', updated == 0 and voxel_map.updates == 0
          and voxel_map.latest_observation_ts is None, voxel_map.updates)
    image = torch.zeros(3, 4, 4)
    gt = torch.zeros(3, 4, 4)
    Ll1, rgb_loss = train_slam._compute_rgb_loss(
        image, gt, train_slam.l1_loss, train_slam.ssim, 0.2)
    check('prod_rgb_loss_runs', float(Ll1.item()) == 0.0
          and torch.isfinite(rgb_loss).item() and float(rgb_loss.item()) == 0.0,
          (Ll1.item(), rgb_loss.item()))

    # 7c. Production gate: future and invalid RGB never reach RGB training.
    future_cam = _Cam(depth, {'source_record_unique': True})
    gate_future = train_slam._aux_training_gate(
        future_cam, policy='drop_depth_continue_rgb', use_lidar_depth=True,
        probe=_Probe(cloud='future', rgb='admitted'))
    check('gate_future_skip', gate_future['action'] == 'skip'
          and gate_future['status'] == 'future', gate_future)
    gate_rgb = train_slam._aux_training_gate(
        future_cam, policy='drop_depth_continue_rgb', use_lidar_depth=True,
        probe=_Probe(cloud='unknown', rgb='unknown'))
    check('gate_rgb_invalid_skip', gate_rgb['action'] == 'skip_rgb'
          and gate_rgb['reason'] == 'unknown_or_future_rgb', gate_rgb)
    gate_unknown = train_slam._aux_training_gate(
        future_cam, policy='drop_depth_continue_rgb', use_lidar_depth=True,
        probe=_Probe(cloud='unknown', rgb='admitted'))
    check('gate_unknown_drop', gate_unknown['action'] == 'drop'
          and gate_unknown['view']['depth'] is None, gate_unknown['action'])

    # 8. Static production wiring: call-local view is created before the gate,
    #    consumed instead of the camera field, and multiframe cannot refill it.
    ast_root = _source_ast()
    assignments = _find_assignment(ast_root, '_aux_depth_view')
    check('local_view_initialized', len(assignments) >= 1)
    source = (ROOT / 'train_slam.py').read_text()
    check('consumer_uses_local_view',
          "lidar_depth = _aux_depth_view['depth']" in source
          and "lidar_depth_dt = float(_aux_depth_view['dt'])" in source)
    check('multiframe_guard',
          '_aux_depth_view is None' in source
          and "multiframe_integrated" in source)
    check('no_camera_depth_mutation',
          'cam.lidar_depth = None' not in source
          and 'viewpoint_cam.lidar_depth = None' not in source)
    check('default_policy_skip',
          "choices=('skip', 'drop_depth_continue_rgb'), default='skip'" in source)

    # 9. Drop branch must not `continue` (that would skip RGB).
    drop_nodes = [item for item in ast.walk(ast_root)
                  if isinstance(item, ast.If)
                  and "_aux_decision['action'] == 'drop'" in
                  (ast.get_source_segment(source, item.test) or '')]
    check('drop_branch_found', len(drop_nodes) == 1)
    check('drop_branch_has_no_continue',
          not any(isinstance(child, ast.Continue)
                  for child in ast.walk(drop_nodes[0])))

    # 10. Every production consumer guards invalid/dropped depth.
    for snippet in (
            "if not enabled or lidar_depth is None:",
            "if (not enabled or lidar_depth is None",
            "if (dynamic_mask is None or lidar_depth is None",
            "if len(candidates):",
            "voxel_map.update(candidates, observation_ts)"):
        check('guard:' + snippet[:42], snippet in source)
    check('depth_mask_uses_local_depth',
          '_compute_depth_dynamic_mask(' in source and 'surf_depth.squeeze(0), lidar_depth,' in source)
    check('depth_loss_uses_local_depth',
          'diff = gd[valid] - lidar_depth[valid]' in source)
    check('voxel_update_guarded',
          '_update_dynamic_voxel_map(' in source)

    for name in ('_compute_lidar_depth_loss(', '_compute_depth_dynamic_mask(',
                 '_compute_dynamic_candidates(', '_update_dynamic_voxel_map(',
                 '_compute_rgb_loss(', '_aux_training_gate('):
        check('production_use:' + name, name in source)

    # 11. Log fields are independent of the receipt contract.
    for field in ('aux_depth_unknown_drop', 'aux_depth_future_skip_total',
                  'aux_rgb_invalid_total', 'aux_effective_update_total'):
        check('log_field:' + field, "'%s'" % field in source)

    return dict(schema='tmr-kf-e-aux-unknown-cpu-v1', ok=True,
                checks=checks, n_checks=len(checks),
                cuda_visible_devices=__import__('os').environ.get('CUDA_VISIBLE_DEVICES'))


if __name__ == '__main__':
    result = run()
    print(json.dumps(result, indent=2, sort_keys=True, default=str))
