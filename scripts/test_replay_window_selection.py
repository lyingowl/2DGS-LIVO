"""CPU check for replay keyframe-window time selection."""

import ast
import tempfile
from pathlib import Path

import numpy as np


def _load_helper():
    source = Path(__file__).resolve().parents[1] / 'replay_bridge.py'
    module = ast.parse(source.read_text(encoding='utf-8'))
    node = next(node for node in module.body if getattr(node, 'name', None) == 'replay_keyframe_time_range')
    namespace = {'Path': Path, 'np': np, '_load_manifest': lambda root: []}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), namespace)
    return namespace


def main():
    namespace = _load_helper()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / 'keyframes').mkdir()
        for idx, ts in enumerate((10.0, 11.0, 12.0, 13.0)):
            path = root / 'keyframes' / f'{idx:06d}.npz'
            np.savez(path, ts=np.float64(ts))
        entries = [{'type': 'keyframe', 'idx': idx, 'path': f'keyframes/{idx:06d}.npz'} for idx in range(4)]
        namespace['_load_manifest'] = lambda _: entries
        assert namespace['replay_keyframe_time_range'](str(root), 1, 2) == (11.0, 12.0)
        assert namespace['replay_keyframe_time_range'](str(root), 3, 0) == (13.0, 13.0)
    print('replay window selection CPU tests passed')


if __name__ == '__main__':
    main()
