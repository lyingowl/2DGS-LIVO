#!/usr/bin/env python3
"""Check relative markdown links (excluding output/, submodules, worktrees).

Usage: python research/tools/check_links.py [--list]
Exit 1 if there are broken links not listed in known_broken_links.txt.
"""
import os, re, sys, urllib.parse

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
SKIP = {'output', '.git', 'submodules', 'worktrees', '__pycache__', '.pytest_cache',
        'third_party', 'external_baselines', 'node_modules'}
PAT = re.compile(r'\]\(([^)\s]+)\)')
known = set()
kp = os.path.join(os.path.dirname(__file__), 'known_broken_links.txt')
if os.path.exists(kp):
    known = {l.strip() for l in open(kp, encoding='utf-8') if l.strip() and not l.startswith('#')}

bad = []
total = 0
for d, ds, fs in os.walk(ROOT):
    ds[:] = [x for x in ds if x not in SKIP]
    for f in fs:
        if not f.endswith('.md'):
            continue
        p = os.path.join(d, f)
        try:
            text = open(p, encoding='utf-8').read()
        except Exception:
            continue
        for m in PAT.finditer(text):
            u = m.group(1)
            if re.match(r'(https?:|mailto:|#|file:)', u):
                continue
            path = urllib.parse.unquote(u.split('#')[0])
            if not path:
                continue
            total += 1
            if not os.path.exists(os.path.normpath(os.path.join(d, path))):
                bad.append(f"{os.path.relpath(p, ROOT)} -> {u}")
new = [b for b in bad if b not in known]
print(f"links={total} broken={len(bad)} new_broken={len(new)}")
for b in (bad if '--list' in sys.argv else new):
    print('  ', b)
sys.exit(1 if new else 0)
