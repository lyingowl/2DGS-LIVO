"""Official NVS identity reconstruction for Oxford Spires Keble-04.

The released nerfstudio metadata is the source of truth:

* ``transforms_train.json`` (695 frames, filenames ``train_*``) is what the
  official "in-sequence" run loads with ``eval_mode=fraction``.  nerfstudio
  v1.1.4 ``get_train_eval_split_fraction`` takes an equidistant
  ``linspace(0, n-1, ceil(0.9*n))`` as train and the complement as eval.
  This is deterministic, not a random seed.
* ``transforms_train_eval.json`` (1007 frames) is loaded with
  ``eval_mode=filename``; frames whose basename contains ``eval`` are the
  official "out-of-sequence" (later lawn) evaluation set.

The dataparser sorts frames by the resolved image path, so camera folders are
grouped cam0, cam1, cam2 and timestamps ascend inside each camera.  Panel
``eval_img_{i:04d}.png`` produced by nerfstudio 1.1.4 is
``torch.cat([gt, pred], dim=1)`` at full image resolution (1000x534), i.e.
left half = GT, right half = prediction.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
NVS = ROOT / "output" / "cross_dataset" / "oxford_spires" / "assets" / "nvs" / "nvs_keble_04"


@dataclass
class Frame:
    file_path: str
    camera: str
    timestamp: float
    split: str  # "in" | "out"
    panel_index: int
    transform_matrix: list
    K: dict

    @property
    def name(self) -> str:
        return os.path.basename(self.file_path)


def _load(fn: str) -> dict:
    return json.loads((NVS / fn).read_text())


def _sorted_frames(meta: dict) -> list:
    frames = meta["frames"]
    paths = [f["file_path"] for f in frames]
    order = np.argsort(np.array(paths, dtype=object))
    return [frames[i] for i in order]


def _camera(path: str) -> str:
    for cam in ("cam0", "cam1", "cam2"):
        if f"_{cam}_" in path:
            return cam
    raise ValueError(path)


def _timestamp(path: str) -> float:
    stem = os.path.basename(path).rsplit(".", 1)[0]
    return float(stem.split("_", 1)[1])


def official_split_indices() -> dict:
    """Return sorted-path indices for the two official evaluation sets."""
    tr = _sorted_frames(_load("transforms_train.json"))
    te = _sorted_frames(_load("transforms_train_eval.json"))
    n = len(tr)
    n_train = int(np.ceil(n * 0.9))
    i_train = np.linspace(0, n - 1, n_train, dtype=int)
    i_in = np.setdiff1d(np.arange(n), i_train)
    i_out = [i for i, f in enumerate(te) if "eval" in os.path.basename(f["file_path"])]
    return {"train_frames": tr, "train_eval_frames": te, "in_indices": i_in.tolist(), "out_indices": i_out}


def build_identity_manifest(cameras=("cam0",)) -> dict:
    s = official_split_indices()
    tr, te = s["train_frames"], s["train_eval_frames"]
    out = {"schema": "cross-d1-identity-v1", "source": {
        "zip": "novel_view_synthesis_benchmark/training_data/nvs_keble_04.zip",
        "transforms_train_frames": len(tr), "transforms_train_eval_frames": len(te),
        "rule_in": "nerfstudio v1.1.4 get_train_eval_split_fraction(0.9) on sorted paths",
        "rule_out": "nerfstudio v1.1.4 get_train_eval_split_filename: basename contains 'eval'",
        "sort": "np.argsort over resolved file_path (camera folders grouped, timestamps ascending)",
        "panel_layout": "eval_img_{i:04d}.png = concat([GT, pred], dim=1), left GT, right pred (nerfstudio v1.1.4 base_pipeline/splatfacto)",
    }, "sets": {}}

    for split, frames, idxs in (("in", tr, s["in_indices"]), ("out", te, s["out_indices"])):
        entries = []
        for panel_i, fi in enumerate(idxs):
            f = frames[fi]
            cam = _camera(f["file_path"])
            if cam not in cameras:
                continue
            entries.append(Frame(
                file_path=f["file_path"], camera=cam, timestamp=_timestamp(f["file_path"]),
                split=split, panel_index=panel_i, transform_matrix=f["transform_matrix"],
                K={k: f[k] for k in ("fl_x", "fl_y", "cx", "cy", "w", "h")},
            ).__dict__)
        out["sets"][split] = entries

    # all-camera test identities, used for leakage exclusion bookkeeping
    out["all_test_identities"] = {
        "in": [f["file_path"] for i, f in enumerate(tr) if i in set(s["in_indices"])],
        "out": [te[i]["file_path"] for i in s["out_indices"]],
    }
    out["cam0_test_identities"] = {k: [e["file_path"] for e in v] for k, v in out["sets"].items()}
    out["counts"] = {k: {"total": len(v), "cam0": sum(e["camera"] == "cam0" for e in v)} for k, v in out["sets"].items()}
    out["counts"]["all_cameras"] = {"in": len(s["in_indices"]), "out": len(s["out_indices"])}
    return out


def panel_to_identity(split: str, manifest: dict | None = None) -> dict:
    m = manifest or build_identity_manifest(("cam0", "cam1", "cam2"))
    return {e["panel_index"]: e for e in m["sets"][split]}


def write_manifest(path: Path) -> dict:
    m = build_identity_manifest(("cam0", "cam1", "cam2"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(m, indent=2))
    return m


if __name__ == "__main__":
    p = ROOT / "output" / "cross_dataset" / "oxford_spires" / "identity_manifest.json"
    m = write_manifest(p)
    print(json.dumps(m["counts"], indent=1))
    print(p)
