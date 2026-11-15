#!/usr/bin/env python3
"""Code-health metrics for the Architect checkpoint (see research/code_health.md).

Usage: python research/tools/code_metrics.py [--json]
Reports size of the core entry files, longest functions, CLI flag count and
script inventory. Pure static analysis (ast); no CUDA/ROS imports.
"""
import ast, glob, json, os, re, sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
CORE = ['train_slam.py', 'ros_bridge.py', 'replay_bridge.py', 'scene/__init__.py',
        'scene/gaussian_model.py', 'gaussian_renderer/__init__.py']

def longest_funcs(path, top=3):
    try:
        tree = ast.parse(open(path, encoding='utf-8').read())
    except Exception:
        return []
    fs = [(n.end_lineno - n.lineno + 1, n.name) for n in ast.walk(tree)
          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return sorted(fs, reverse=True)[:top]

m = {'core': {}, 'scripts': {}}
for f in CORE:
    p = os.path.join(ROOT, f)
    if not os.path.exists(p):
        continue
    src = open(p, encoding='utf-8').read()
    m['core'][f] = {'lines': src.count('\n') + 1,
                    'add_argument': len(re.findall(r'add_argument\(', src)),
                    'longest_funcs': longest_funcs(p)}
sc = os.listdir(os.path.join(ROOT, 'scripts'))
m['scripts'] = {'entries': len(sc),
                'tests': sum(1 for s in sc if s.startswith('test_')),
                'runners': sum(1 for s in sc if 'runner' in s)}
m['utils_modules'] = len(glob.glob(os.path.join(ROOT, 'utils', '*.py')))
if '--json' in sys.argv:
    print(json.dumps(m, ensure_ascii=False, indent=1))
else:
    for f, d in m['core'].items():
        print(f"{f:34} lines={d['lines']:6} flags={d['add_argument']:4} longest={d['longest_funcs'][:2]}")
    print('scripts/', m['scripts'], 'utils modules', m['utils_modules'])
