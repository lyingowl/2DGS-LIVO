"""CPU-only check that calibrated intrinsics map to the rasterizer pixels."""

import ast
import math
from pathlib import Path

import numpy as np
import torch


def _load_projection():
    source_path = Path(__file__).resolve().parents[1] / 'utils' / 'graphics_utils.py'
    module = ast.parse(source_path.read_text(encoding='utf-8'))
    node = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == 'getProjectionMatrix')
    namespace = {'torch': torch, 'math': math}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source_path), 'exec'), namespace)
    return namespace['getProjectionMatrix']


def main():
    get_projection = _load_projection()
    width, height, fx, fy, cx, cy = 640, 480, 607.8, 607.9, 328.8, 245.5
    projection = get_projection(0.01, 100.0, 2 * math.atan(width / (2 * fx)), 2 * math.atan(height / (2 * fy)))
    projection[0, 2] = 2 * ((cx + 0.5) / width - 0.5)
    projection[1, 2] = 2 * ((cy + 0.5) / height - 0.5)

    # This is the CUDA rasterizer's NDC-to-pixel convention.
    point = torch.tensor([0.0, 0.0, 4.0, 1.0])
    clip = projection @ point
    ndc = clip[:3] / clip[3]
    pixel = (ndc[:2] + 1) * torch.tensor([width, height]) * 0.5 - 0.5
    np.testing.assert_allclose(pixel.numpy(), [cx, cy], atol=1e-5)

    # Recover the calibrated K exactly through the same ndc-to-pixel map.
    assert abs(float(projection[0, 0]) * width * 0.5 - fx) < 1e-3
    assert abs(float(projection[1, 1]) * height * 0.5 - fy) < 1e-3
    print('camera principal-point projection CPU test passed')


if __name__ == '__main__':
    main()
