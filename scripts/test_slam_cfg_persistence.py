"""S1-preflight CPU regression test: effective calibration must be persisted.

plan.md §6.3.3: using ``config/pinhole_m3dgr.yaml`` and a 320x240 input, the
values recorded into ``slam_cfg.json`` must correspond to the 607.8-series
calibration scaled by 0.5 (fx≈303.9), never the legacy 458.654-series argparse
defaults (reviewer B-3).

This test is intentionally pure CPU (no torch/rospy/CUDA imports) so it can
run in a clean interpreter and is not hostage to a GPU or a ROS master.

Run:
    python scripts/test_slam_cfg_persistence.py [--output_dir <dir>]
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.calib_utils import build_calibration_record, build_slam_cfg_payload, load_calib_yaml

CALIB_YAML = ROOT / 'config' / 'pinhole_m3dgr.yaml'

# 权威标定（FAST-LIVO2 camera_pinhole_m3dgr.yaml 数值一致，见 S0.2-R1）
YAML_FX = 607.79772949218
YAML_FY = 607.83526613281
YAML_CX = 328.79772949218
YAML_CY = 245.53321838378
YAML_W = 640
YAML_H = 480

# 旧 argparse 默认值（EuRoC 系），必须绝不出现在新产物中。
# 注意 LEGACY_H=480 与合法 YAML_H=480 相同，不能作为泄漏判据；泄漏判据只用
# 与 M3DGR 标定不同的数值（fx/fy/cx/cy 和 width）。
LEGACY_FX = 458.654
LEGACY_FY = 457.296
LEGACY_CX = 367.215
LEGACY_CY = 248.375
LEGACY_W = 752

LEGACY_LEAK_MARKERS = (LEGACY_FX, LEGACY_FY, LEGACY_CX, LEGACY_CY, LEGACY_W)

INPUT_W = 320
INPUT_H = 240
SCALE = 0.5  # 320/640 = 240/480，与 scene._keyframe_to_camera 的 sx/sy 同式


def _make_slam_args():
    """Mirror train_slam argparse defaults (calib_yaml default path)."""
    return SimpleNamespace(
        fx=LEGACY_FX, fy=LEGACY_FY, cx=LEGACY_CX, cy=LEGACY_CY,
        img_width=LEGACY_W, img_height=480,
        calib_yaml=str(CALIB_YAML),
    )


def _build_record():
    args = _make_slam_args()
    return build_calibration_record(
        args.fx, args.fy, args.cx, args.cy, args.img_width, args.img_height,
        calib_yaml=args.calib_yaml,
        yaml_values=load_calib_yaml(str(CALIB_YAML)),
        input_size=(INPUT_W, INPUT_H),
    )


def test_yaml_values_are_607_8_series():
    values = load_calib_yaml(str(CALIB_YAML))
    assert abs(values['fx'] - YAML_FX) < 1e-6, values['fx']
    assert abs(values['fy'] - YAML_FY) < 1e-6, values['fy']
    assert abs(values['cx'] - YAML_CX) < 1e-6, values['cx']
    assert abs(values['cy'] - YAML_CY) < 1e-6, values['cy']
    assert values['width'] == YAML_W and values['height'] == YAML_H


def test_record_uses_yaml_not_legacy_defaults():
    rec = _build_record()
    eff = rec['effective']
    assert abs(eff['fx'] - YAML_FX) < 1e-6, f"effective fx={eff['fx']} != {YAML_FX}"
    assert abs(eff['fy'] - YAML_FY) < 1e-6, f"effective fy={eff['fy']} != {YAML_FY}"
    assert abs(eff['cx'] - YAML_CX) < 1e-6, f"effective cx={eff['cx']} != {YAML_CX}"
    assert abs(eff['cy'] - YAML_CY) < 1e-6, f"effective cy={eff['cy']} != {YAML_CY}"
    assert eff['img_width'] == YAML_W and eff['img_height'] == YAML_H
    # 原始 yaml 值被保留且不被再次缩放（不重复应用 scale:0.5）
    assert rec['yaml_values']['fx'] == YAML_FX
    assert rec['input_size'] == {'width': INPUT_W, 'height': INPUT_H}
    assert abs(rec['scale']['sx'] - SCALE) < 1e-9
    assert abs(rec['scale']['sy'] - SCALE) < 1e-9


def test_renderer_intrinsics_are_scaled_once():
    rec = _build_record()
    ri = rec['renderer_intrinsics']
    assert abs(ri['fx'] - YAML_FX * SCALE) < 1e-6, f"renderer fx={ri['fx']}"
    assert abs(ri['fy'] - YAML_FY * SCALE) < 1e-6, f"renderer fy={ri['fy']}"
    assert abs(ri['cx'] - YAML_CX * SCALE) < 1e-6, f"renderer cx={ri['cx']}"
    assert abs(ri['cy'] - YAML_CY * SCALE) < 1e-6, f"renderer cy={ri['cy']}"
    assert ri['img_width'] == INPUT_W and ri['img_height'] == INPUT_H
    # top_level 必须是最终 renderer 内参（含缩放），否则双重缩放
    assert rec['top_level'] == ri
    # 缩放后不再是 458.654 系
    assert abs(ri['fx'] - LEGACY_FX) > 10.0


def test_payload_contains_no_legacy_values():
    args = _make_slam_args()
    rec = _build_record()
    payload = build_slam_cfg_payload(
        vars(args), calibration=rec,
        optimization={'iterations': 30000}, git_commit='test-commit',
    )
    dumped = json.dumps(payload)
    for legacy in LEGACY_LEAK_MARKERS:
        assert str(legacy) not in dumped, f"legacy value {legacy} leaked into payload"
    assert abs(payload['fx'] - YAML_FX * SCALE) < 1e-6
    assert payload['img_width'] == INPUT_W and payload['img_height'] == INPUT_H
    assert payload['calibration']['yaml_values']['fx'] == YAML_FX
    assert payload['calibration']['scale']['sx'] == SCALE


def _write_minimal_output(output_dir: Path) -> Path:
    args = _make_slam_args()
    rec = _build_record()
    try:
        commit = subprocess.check_output(
            ['git', 'rev-parse', 'HEAD'], cwd=str(ROOT), text=True).strip()
    except Exception:
        commit = 'unknown'
    payload = build_slam_cfg_payload(
        vars(args), calibration=rec,
        optimization={'iterations': 30000}, git_commit=commit,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = output_dir / 'slam_cfg.json'
    with open(cfg_path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    provenance = {
        'generated_by': 'scripts/test_slam_cfg_persistence.py',
        'command': ' '.join(sys.argv),
        'git_commit': commit,
        'seed': 0,
        'gpu': 'n/a (CPU-only config persistence check)',
        'calib_yaml': str(CALIB_YAML),
        'input_size': {'width': INPUT_W, 'height': INPUT_H},
        'expected_renderer_fx': YAML_FX * SCALE,
    }
    with open(output_dir / 'provenance.json', 'w', encoding='utf-8') as f:
        json.dump(provenance, f, indent=2, sort_keys=True)
    return cfg_path


def test_minimal_output_roundtrip(output_dir: Path):
    cfg_path = _write_minimal_output(output_dir)
    with open(cfg_path, 'r', encoding='utf-8') as f:
        reread = json.load(f)
    assert abs(reread['fx'] - YAML_FX * SCALE) < 1e-6, f"roundtrip fx={reread['fx']}"
    assert abs(reread['fy'] - YAML_FY * SCALE) < 1e-6
    assert abs(reread['cx'] - YAML_CX * SCALE) < 1e-6
    assert abs(reread['cy'] - YAML_CY * SCALE) < 1e-6
    assert reread['img_width'] == INPUT_W and reread['img_height'] == INPUT_H
    assert reread['calibration']['effective']['fx'] == YAML_FX
    assert reread['calibration']['yaml_values']['fx'] == YAML_FX
    assert reread['calibration']['renderer_intrinsics']['fx'] == YAML_FX * SCALE
    dumped = json.dumps(reread)
    for legacy in LEGACY_LEAK_MARKERS:
        assert str(legacy) not in dumped, f"legacy value {legacy} leaked into roundtrip"
    assert (output_dir / 'provenance.json').exists()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output_dir', type=str,
                        default=str(ROOT / 'output' / 'S1_preflight_cfgcheck'),
                        help='Minimal output directory for slam_cfg.json')
    args = parser.parse_args()
    output_dir = Path(args.output_dir)

    test_yaml_values_are_607_8_series()
    test_record_uses_yaml_not_legacy_defaults()
    test_renderer_intrinsics_are_scaled_once()
    test_payload_contains_no_legacy_values()
    test_minimal_output_roundtrip(output_dir)

    print('PASS: effective calibration (607.8-series x 0.5 -> fx=%.4f) recorded; '
          'no legacy 458.654-series values; slam_cfg.json written to %s'
          % (YAML_FX * SCALE, output_dir / 'slam_cfg.json'))
