#!/usr/bin/env python3
"""Thin R4 opt-in entry wrapper for prepare_b1_r1.py --r4."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import prepare_b1_r1  # noqa: E402


if __name__ == '__main__':
    raise SystemExit(prepare_b1_r1.main(['--r4', *sys.argv[1:]]))
