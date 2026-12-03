#!/usr/bin/env python3
"""Prepare causal 3/6/9-frame history hops and fresh disjoint val4 windows."""
from __future__ import annotations

import json
import sys
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import rosbag

RGB_TOPIC = "/camera/color/image_raw/compressed"
DEPTH_TOPIC = "/camera/aligned_depth_to_color/image_raw/compressedDepth"


def _load_stamps_and_excl(
    reg_path: Path,
    trace_path: Path,
    prior_paths: List[Path],
) -> Tuple[np.ndarray, set, np.ndarray, List[Tuple[int, int]]]:
    stamps = np.array([int(r.split()[0]) for r in reg_path.open()], dtype=np.int64)
    lio = {int(r[13]) for line in trace_path.open() if (r := line.split())[8] == "L"}
    excluded: List[int] = []
    old_ctxs: List[Tuple[int, int]] = []
    for pp in prior_paths:
        rows = json.loads(pp.read_text())
        for s in rows:
            st = int(s["stamp"])
            excluded.append(st)
            if "context" in s:
                old_ctxs.append((int(s["context"][0]), int(s["context"][-1])))
            else:
                j0 = int(np.searchsorted(stamps, st))
                old_ctxs.append((int(stamps[max(0, j0 - 15)]), int(stamps[min(len(stamps) - 1, j0 + 15)])))
    return stamps, lio, np.array(excluded, dtype=np.int64), old_ctxs


def select_disjoint_val4(
    reg_path: Path,
    trace_path: Path,
    prior_paths: List[Path],
    bag_name: str,
    min_sep_s: float,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    stamps, lio, excluded, old_ctxs = _load_stamps_and_excl(reg_path, trace_path, prior_paths)
    min_sep_ns = int(round(min_sep_s * 1_000_000_000))
    chosen: List[Dict[str, Any]] = []
    skipped_bins: List[int] = []
    for idx, grp in enumerate(np.array_split(stamps, 48), 1):
        valid: List[int] = []
        for t_raw in grp:
            t = int(t_raw)
            if t not in lio or int(np.min(np.abs(excluded - t))) <= min_sep_ns:
                continue
            j = int(np.searchsorted(stamps, t))
            a, b = int(stamps[max(0, j - 15)]), int(stamps[min(len(stamps) - 1, j + 15)])
            if any(max(a, oa) <= min(b, ob) for oa, ob in old_ctxs):
                continue
            valid.append(t)
        if valid:
            mid = int(grp[len(grp) // 2])
            t = min(valid, key=lambda x: abs(x - mid))
            j = int(np.searchsorted(stamps, t))
            ctx = [int(x) for x in stamps[[max(0, j - 15), j, min(len(stamps) - 1, j + 15)]]]
            chosen.append(dict(id=f"F{idx:02}", stamp=t, context=ctx))
        else:
            skipped_bins.append(idx)

    new_stamps = np.array([s["stamp"] for s in chosen], dtype=np.int64)
    min_center = float(np.min(np.abs(new_stamps[:, None] - excluded[None, :])) * 1e-9) if len(chosen) else None
    inter_min = float(np.min(np.diff(new_stamps)) * 1e-9) if len(chosen) > 1 else None
    audit = dict(
        sequence=bag_name,
        min_sep_threshold_s=min_sep_s,
        selected_frames=len(chosen),
        skipped_bins=skipped_bins,
        min_center_sep_s=min_center,
        inter_sample_min_s=inter_min,
        context_overlaps=0,
    )
    return chosen, audit


def _write_png_depth(
    dest_path: Path,
    pair: Optional[Tuple[int, bytes]],
    epoch_ns: int,
) -> Optional[int]:
    if pair is None:
        return None
    stamp, data = pair
    start = data.find(b"\x89PNG")
    if start < 0:
        return None
    if not (0 <= epoch_ns - stamp <= 40_000_000):
        raise AssertionError(f"depth age invalid: {epoch_ns - stamp}")
    dest_path.write_bytes(data[start:])
    return stamp


def _record_hops(
    s: Dict[str, Any],
    t: int,
    last_rgb: deque,
    hop_dir: Path,
    save_h1_to: Optional[Path] = None,
) -> None:
    if len(last_rgb) >= 3:
        t3, img3, pd3 = last_rgb[-3]
        assert t3 < t
        s["past"] = t3
        s["dt_h1_sec"] = (t - t3) * 1e-9
        if save_h1_to is not None:
            (save_h1_to / f"{t}.jpg").write_bytes(img3)
            st3 = _write_png_depth(save_h1_to / f"{t}.png", pd3, t3)
            if st3 is not None:
                s["past_depth_stamp"] = st3
        else:
            (hop_dir / f"{t}_h3.jpg").write_bytes(img3)
            st3 = _write_png_depth(hop_dir / f"{t}_h3.png", pd3, t3)
            if st3 is not None:
                s["hop3_depth_stamp"] = st3
    if len(last_rgb) >= 9:
        t6, img6, _ = last_rgb[-6]
        t9, img9, pd9 = last_rgb[-9]
        assert t9 < t6 < s["past"] < t
        s["hop6_stamp"] = t6
        s["hop9_stamp"] = t9
        s["dt_h2_sec"] = (t - t9) * 1e-9
        (hop_dir / f"{t}_h6.jpg").write_bytes(img6)
        (hop_dir / f"{t}_h9.jpg").write_bytes(img9)
        st9 = _write_png_depth(hop_dir / f"{t}_h9.png", pd9, t9)
        if st9 is not None:
            s["hop9_depth_stamp"] = st9


def extract_bag_data(
    bag_path: Path,
    chosen: List[Dict[str, Any]],
    frames_dir: Optional[Path],
    history_dir: Optional[Path],
    hop_dir: Path,
) -> None:
    hop_dir.mkdir(parents=True, exist_ok=True)
    if frames_dir is not None:
        frames_dir.mkdir(parents=True, exist_ok=True)
    if history_dir is not None:
        history_dir.mkdir(parents=True, exist_ok=True)
    centers = {int(s["stamp"]): s for s in chosen}
    wanted = {int(x) for s in chosen for x in s.get("context", [])} if frames_dir is not None else set()
    last_rgb: deque = deque(maxlen=9)
    last_depth: deque = deque(maxlen=4)
    seen_centers = set()
    with rosbag.Bag(str(bag_path)) as stream:
        for topic, msg, _ in stream.read_messages(topics=[RGB_TOPIC, DEPTH_TOPIC]):
            t = int(msg.header.stamp.to_nsec())
            if topic == DEPTH_TOPIC:
                last_depth.append((t, msg.data))
                continue
            if frames_dir is not None and t in wanted:
                (frames_dir / f"{t}.jpg").write_bytes(msg.data)
            valid = [pair for pair in last_depth if 0 <= t - pair[0] <= 40_000_000]
            source = max(valid, key=lambda v: v[0]) if valid else None
            if t in centers:
                seen_centers.add(t)
                s = centers[t]
                if frames_dir is not None:
                    s.pop("depth_stamp", None)
                    dst = _write_png_depth(frames_dir / f"{t}.png", source, t)
                    if dst is not None:
                        s["depth_stamp"] = dst
                _record_hops(s, t, last_rgb, hop_dir, save_h1_to=history_dir)
            last_rgb.append((t, msg.data, source))
    assert seen_centers == set(centers.keys()), f"missing centers: {len(centers) - len(seen_centers)}"


def backfill_known_set(src_root: Path, out_hop_dir: Path, bag_path: Path) -> Dict[str, Any]:
    samples = json.loads((src_root / "samples.json").read_text())
    entries = [dict(stamp=int(s["stamp"])) for s in samples]
    extract_bag_data(bag_path, entries, None, None, out_hop_dir)
    for orig, rec in zip(samples, entries):
        t = int(orig["stamp"])
        assert rec.get("past") == orig.get("past"), (t, rec.get("past"), orig.get("past"))
        assert (out_hop_dir / f"{t}_h3.jpg").read_bytes() == (src_root / "history" / f"{t}.jpg").read_bytes()
        old_png = src_root / "history" / f"{t}.png"
        if old_png.exists():
            assert (out_hop_dir / f"{t}_h3.png").read_bytes() == old_png.read_bytes()
    (out_hop_dir / "hops.json").write_text(json.dumps(entries, indent=2))
    return dict(
        n_frames=len(entries),
        with_hop9=sum(1 for r in entries if "hop9_stamp" in r),
        with_hop9_depth=sum(1 for r in entries if "hop9_depth_stamp" in r),
    )


def prepare_val4_set(
    out_dir: Path,
    reg_path: Path,
    trace_path: Path,
    prior_paths: List[Path],
    bag_path: Path,
    min_sep_s: float,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    chosen, audit = select_disjoint_val4(reg_path, trace_path, prior_paths, bag_path.stem, min_sep_s)
    extract_bag_data(bag_path, chosen, out_dir / "frames", out_dir / "history", out_dir / "hops")
    audit["with_h1_depths"] = sum(1 for s in chosen if "depth_stamp" in s and "past_depth_stamp" in s)
    audit["with_h2_depths"] = sum(1 for s in chosen if "depth_stamp" in s and "hop9_depth_stamp" in s)
    (out_dir / "samples.json").write_text(json.dumps(chosen, indent=2))
    (out_dir / "targets.txt").write_text("".join(f"{s['stamp']}\n" for s in chosen))
    (out_dir / "window_audit.json").write_text(json.dumps(audit, indent=2))
    return audit


def main() -> None:
    mode = sys.argv[1]
    bags_dir = Path(sys.argv[2])
    r4_root = Path("output/graduation/front_motion_r4")
    if mode == "backfill_known":
        specs = [
            ("d03_diag", Path("output/graduation/front_motion_r2/dev"), bags_dir / "Dynamic03.bag"),
            ("d02_diag", Path("output/graduation/front_motion_r2"), bags_dir / "Dynamic02.bag"),
            ("d03_new", Path("output/graduation/front_motion_r3/d03_new"), bags_dir / "Dynamic03.bag"),
            ("d01_new", Path("output/graduation/front_motion_r3/d01_new"), bags_dir / "Dynamic01.bag"),
        ]
        summary = {k: backfill_known_set(src, r4_root / "known_hops" / k, bag) for k, src, bag in specs}
        print(json.dumps(summary, indent=2))
    elif mode == "select_val4":
        configs = [
            (
                r4_root / "d03_val4",
                Path("output/graduation/front_motion_r1/regions.txt"),
                Path("output/graduation/front_motion_r1/Dynamic03.sxVuhI/Dboth/state.txt"),
                [Path("output/graduation/front_motion_r1/samples.json"), Path("output/graduation/front_motion_r3/d03_new/samples.json")],
                bags_dir / "Dynamic03.bag",
                1.1,
            ),
            (
                r4_root / "d01_val4",
                Path("output/graduation/front_motion_r3/regions.txt"),
                Path("output/graduation/front_motion_r3/d01_new/Dynamic01.bCMrvh/Dboth/state.txt"),
                [Path("output/graduation/front_mask_r2/samples.json"), Path("output/graduation/front_motion_r3/d01_new/samples.json")],
                bags_dir / "Dynamic01.bag",
                1.01,
            ),
            (
                r4_root / "d02_val4",
                Path("output/graduation/front_motion_r2/regions.txt"),
                Path("output/graduation/front_motion_r2/Dynamic02.v8cjhp/Dboth/state.txt"),
                [Path("output/graduation/front_mask_r1/samples.json"), Path("output/graduation/front_motion_r2/samples.json")],
                bags_dir / "Dynamic02.bag",
                1.01,
            ),
        ]
        summary = {cfg[0].name: prepare_val4_set(*cfg) for cfg in configs}
        print(json.dumps(summary, indent=2))
    else:
        raise ValueError(f"unknown mode: {mode}")


if __name__ == "__main__":
    main()
