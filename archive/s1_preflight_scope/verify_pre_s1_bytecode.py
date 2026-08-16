"""Verify train_slam.pre_s1.py is instruction-identical to the pre-edit
train_slam.py captured in __pycache__/train_slam.cpython-39.pyc.

The pyc is an independent artifact: compiled 2026-08-01 (before any
S1-preflight edits on 2026-08-16) from source with mtime 2026-07-30. If the
reconstructed source compiles to instruction-identical bytecode (co_code etc.;
line-number metadata co_firstlineno/co_lnotab excluded because the pyc was
built from a slightly different whitespace layout), then the reconstruction
faithfully reproduces the pre-edit logic, and the diff
pre_s1 vs current is exactly the S1-preflight change set.

Run from anywhere:
    conda run -n gs_env python archive/s1_preflight_scope/verify_pre_s1_bytecode.py
"""
import marshal
import sys
import types
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent.parent
PYC = ROOT / '__pycache__' / 'train_slam.cpython-39.pyc'
RECONSTRUCTED = SCRIPT_DIR / 'train_slam.pre_s1.py'

# attrs compared at instruction level; line-number metadata excluded
_ATTRS = ('co_argcount', 'co_posonlyargcount', 'co_kwonlyargcount',
          'co_nlocals', 'co_stacksize', 'co_flags', 'co_code',
          'co_names', 'co_varnames', 'co_freevars', 'co_cellvars')


def load_pyc_code(path):
    with open(path, 'rb') as f:
        f.read(16)  # header: magic(4) flags(4) mtime(4) size(4)
        return marshal.load(f)


def code_attrs(co):
    return tuple(getattr(co, a) for a in _ATTRS) + (
        tuple(code_attrs(c) if isinstance(c, types.CodeType) else c
              for c in co.co_consts),
    )


def compare_code(a, b, path='<root>', errors=None):
    if errors is None:
        errors = []
    if type(a) is not type(b):
        errors.append(f'{path}: type mismatch {type(a)} vs {type(b)}')
        return errors
    if isinstance(a, types.CodeType):
        for attr in _ATTRS:
            if getattr(a, attr) != getattr(b, attr):
                errors.append(f'{path}: {attr} differs')
        if len(a.co_consts) != len(b.co_consts):
            errors.append(f'{path}: co_consts length {len(a.co_consts)} vs {len(b.co_consts)}')
        else:
            for i, (ca, cb) in enumerate(zip(a.co_consts, b.co_consts)):
                compare_code(ca, cb, f'{path}.co_consts[{i}]', errors)
    elif a != b:
        errors.append(f'{path}: value differs {a!r} vs {b!r}')
    return errors


def main():
    pyc_code = load_pyc_code(PYC)
    with open(RECONSTRUCTED, 'r', encoding='utf-8') as f:
        src = f.read()
    compiled = compile(src, str(RECONSTRUCTED), 'exec')

    errors = compare_code(compiled, pyc_code)
    if errors:
        print('BYTECODE DIFFERENCES FOUND (instruction level):')
        for e in errors[:50]:
            print('  -', e)
        print(f'total: {len(errors)}')
        return 1
    print('OK: reconstructed source compiles to bytecode identical to the')
    print(f'    pre-edit pyc ({PYC}, embedded source mtime 2026-07-30 10:25).')
    print('    Compared: co_argcount/posonly/kwonly/nlocals/stacksize/flags/')
    print('    co_code/names/varnames/freevars/cellvars + all nested co_consts.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
