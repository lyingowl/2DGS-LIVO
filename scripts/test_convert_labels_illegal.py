"""F3 tests for scripts/s6_mdetector_convert_labels.py illegal-label handling.

Synthetic input in a tmp dir.  The pre-change script is expected as a copy at
the path given by env F3_ORIG_CONVERT (default /tmp/f3_convert_orig.py); the
legal-only comparison against it is skipped (and reported) if it is missing.

Run: python3 scripts/test_convert_labels_illegal.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
NEW = HERE / 's6_mdetector_convert_labels.py'
ORIG = Path(os.environ.get('F3_ORIG_CONVERT', '/tmp/f3_convert_orig.py'))
NEW_KEYS = {'illegal_label_counts', 'n_illegal_points_dropped',
            'allow_illegal_as_unknown'}


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        check.failed += 1


check.failed = 0


def make_input(root, labels_per_frame):
    cdir, ldir = root / 'clouds', root / 'labels'
    cdir.mkdir()
    ldir.mkdir()
    rng = np.random.RandomState(0)
    for i, lab in enumerate(labels_per_frame):
        n = len(lab)
        xyz = rng.uniform(1.0, 10.0, size=(n, 3)).astype(np.float32)
        np.savez(cdir / f'{i:06d}.npz', stamp=np.float64(100.0 + i), xyz=xyz)
        np.asarray(lab, dtype=np.int32).tofile(ldir / f'{i:06d}.label')
    return cdir, ldir


def run(script, cdir, ldir, out, *extra):
    return subprocess.run(
        [sys.executable, str(script), '--clouds', str(cdir), '--labels',
         str(ldir), '--out', str(out), *extra],
        capture_output=True, text=True)


def main():
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)

        # --- illegal values present ---------------------------------------
        a = tmp / 'illegal'
        a.mkdir()
        lab0 = [9, 251, 9, 0, 7, 7, 251, 9]       # illegal: 0 x1, 7 x2
        lab1 = [9, 9, 251, -1, 9, 251, 0, 9]      # illegal: -1 x1, 0 x1
        cdir, ldir = make_input(a, [lab0, lab1])

        r = run(NEW, cdir, ldir, a / 'out_default')
        print('--- default run stdout ---')
        print(r.stdout)
        print('--- default run stderr ---')
        print(r.stderr)
        print('returncode =', r.returncode)
        check('default: non-zero exit', r.returncode != 0)
        check('default: counts printed',
              '"0": 2' in r.stdout and '"7": 2' in r.stdout
              and '"-1": 1' in r.stdout)
        check('default: nothing written',
              not (a / 'out_default').exists()
              or not list((a / 'out_default').glob('*')))

        r = run(NEW, cdir, ldir, a / 'out_allow', '--allow-illegal-as-unknown')
        print('--- allow run stdout ---')
        print(r.stdout)
        check('allow: exit 0', r.returncode == 0)
        summ = json.loads(r.stdout)
        check('allow: illegal_label_counts == {-1:1, 0:2, 7:2}',
              summ['illegal_label_counts'] == {'-1': 1, '0': 2, '7': 2})
        check('allow: n_illegal_points_dropped == 5 (all inside validity filter)',
              summ['n_illegal_points_dropped'] == 5)
        n_static_expected = sum(1 for v in lab0 + lab1 if v == 9)
        n_dyn_expected = sum(1 for v in lab0 + lab1 if v == 251)
        check(f'allow: n_static_points == {n_static_expected} (illegal not static)',
              summ['n_static_points'] == n_static_expected)
        check(f'allow: n_dynamic_points == {n_dyn_expected}',
              summ['n_dynamic_points'] == n_dyn_expected)
        tot_pts = 0
        tot_static_in_npz = 0
        for i in (0, 1):
            with np.load(a / 'out_allow' / f'{i:06d}.npz') as d:
                tot_pts += len(d['xyz'])
                tot_static_in_npz += int((d['labels'] == 0).sum())
                check(f'allow: frame {i} xyz/labels same length',
                      len(d['xyz']) == len(d['labels']))
        check('allow: npz points == legal points only (illegal dropped)',
              tot_pts == n_static_expected + n_dyn_expected)
        check('allow: label==0 in npz equals legal static count only',
              tot_static_in_npz == n_static_expected)

        # --- only legal values: compare with the pre-change script --------
        b = tmp / 'legal'
        b.mkdir()
        legal = [[9, 251, 9, 9, 251, 9, 9, 9], [251, 251, 9, 9, 9, 9, 251, 9]]
        cdir, ldir = make_input(b, legal)
        rn = run(NEW, cdir, ldir, b / 'out_new')
        check('legal-only: new exit 0', rn.returncode == 0)
        if not ORIG.exists():
            print(f'SKIP legal-only byte comparison: {ORIG} missing')
        else:
            ro = run(ORIG, cdir, ldir, b / 'out_old')
            check('legal-only: old exit 0', ro.returncode == 0)
            names_o = sorted(p.name for p in (b / 'out_old').glob('*'))
            names_n = sorted(p.name for p in (b / 'out_new').glob('*'))
            check('legal-only: same file set', names_o == names_n)
            for nme in names_o:
                if nme == 'manifest.json':
                    continue
                same = (b / 'out_old' / nme).read_bytes() == \
                    (b / 'out_new' / nme).read_bytes()
                check(f'legal-only: {nme} byte-identical', same)
            mo = json.loads((b / 'out_old' / 'manifest.json').read_text())
            mn = json.loads((b / 'out_new' / 'manifest.json').read_text())
            check('legal-only: manifest frames byte-equal as data',
                  mo['frames'] == mn['frames'])
            sn = {k: v for k, v in mn['summary'].items() if k not in NEW_KEYS}
            check('legal-only: manifest summary equal after dropping the 3 new keys',
                  sn == mo['summary'])
            check('legal-only: new keys are empty/zero/false',
                  mn['summary']['illegal_label_counts'] == {}
                  and mn['summary']['n_illegal_points_dropped'] == 0
                  and mn['summary']['allow_illegal_as_unknown'] is False)

    print('FAILED' if check.failed else 'ALL PASSED', check.failed)
    return 1 if check.failed else 0


if __name__ == '__main__':
    sys.exit(main())
