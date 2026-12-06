#!/usr/bin/env python3
"""Build isolated Oxford Spires workcopy for SEED-OXF-R1 with seeded pointcloud RNG."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.slam_pose_r1.build_oxf_pose_workcopy import (  # noqa: E402
    _replace_once,
    assemble_oxf_pose_workcopy,
)

INIT_ANCHOR = "        self._opt               = opt\n"
INIT_PATCH = (
    "        self._opt               = opt\n"
    "        _pc_seed = getattr(slam_args, 'seed', None) if slam_args is not None else None\n"
    "        self._sample_rng = np.random.default_rng(None if _pc_seed is None else int(_pc_seed))\n"
)

SAMPLE_OLD = (
    "        rng = np.random.default_rng()\n"
    "        keep_mask = rng.random(len(xyz)) < keep_prob\n"
)
SAMPLE_NEW = (
    "        keep_mask = self._sample_rng.random(len(xyz)) < keep_prob\n"
)


def _patch_pointcloud_seed(scene_init_path: Path) -> str:
    txt = scene_init_path.read_text(encoding="utf-8")
    txt = _replace_once(txt, INIT_ANCHOR, INIT_PATCH, "seed_oxf_pc_rng_init")
    txt = _replace_once(txt, SAMPLE_OLD, SAMPLE_NEW, "seed_oxf_pc_rng_sample")
    scene_init_path.write_text(txt, encoding="utf-8")
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()


def verify_workcopy_seed_patch(workcopy: Path) -> Dict[str, Any]:
    scene_init = Path(workcopy) / "scene" / "__init__.py"
    txt = scene_init.read_text(encoding="utf-8")
    has_rng = "self._sample_rng = np.random.default_rng(" in txt
    uses_rng = "self._sample_rng.random(len(xyz)) < keep_prob" in txt
    old_unseeded = "rng = np.random.default_rng()" in txt
    ok = has_rng and uses_rng and not old_unseeded
    if not ok:
        raise RuntimeError(f"SEED-OXF workcopy seed patch verification failed in {scene_init}")
    return {"ok": True, "scene_init": str(scene_init), "sha256": hashlib.sha256(txt.encode("utf-8")).hexdigest()}


def assemble_seed_oxf_workcopy(dest: Path) -> Dict[str, Any]:
    """Assemble isolated Oxford workcopy layered on SLAM-POSE-R1 with seeded _sample_rng."""
    dest = Path(dest).resolve()
    res = assemble_oxf_pose_workcopy(dest)
    sha = _patch_pointcloud_seed(dest / "scene" / "__init__.py")
    verify_workcopy_seed_patch(dest)
    return {**res, "schema": "seed-oxf-r1-workcopy-v1", "scene_init_sha256": sha}


if __name__ == "__main__":
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Build SEED-OXF-R1 isolated workcopy")
    ap.add_argument("--dest", required=True)
    args = ap.parse_args()
    print(json.dumps(assemble_seed_oxf_workcopy(Path(args.dest)), indent=2))
