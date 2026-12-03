"""Scoring, parity check, 2^4 factorial, and preregistered gate evaluation for FRONT-MOTION-R4."""
import csv
import hashlib
import itertools
import json
from collections import Counter
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from scripts.front_motion_r4.paired_r4 import (
    R4Config,
    precompute_dataset_geom,
    score_dataset_geom,
)

LOCK_PATH = Path("output/graduation/front_motion_r4/label_lock.json")
ACTIVE_OUT = Path("research/experiments/closed/FRONT-MOTION-R4")
OUTPUT_ROOT = Path("output/graduation/front_motion_r4")


def verify_label_lock(lock_path: Path = LOCK_PATH) -> Dict[str, Any]:
    """Verify SHA-256 digests of frozen blind validation CSVs before any R4 scoring."""
    if not lock_path.exists():
        raise FileNotFoundError(f"Missing blind label lock: {lock_path}")
    lock = json.loads(lock_path.read_text())
    for name, info in lock["datasets"].items():
        csv_path = Path(info["path"])
        actual = hashlib.sha256(csv_path.read_bytes()).hexdigest()
        if actual != info["sha256"]:
            raise AssertionError(f"Label lock SHA-256 mismatch for {name}: {actual} != {info['sha256']}")
    return lock


def load_pts(points_json: Path, labels_csv: Optional[Path]) -> List[Dict[str, Any]]:
    raw = json.loads(points_json.read_text())
    pts = raw if isinstance(raw, list) else raw["chosen"]
    if labels_csv is None:
        return pts
    with labels_csv.open() as f:
        labels = list(csv.DictReader(f))
    assert len(pts) == len(labels), (points_json, len(pts), len(labels))
    out = []
    for p, lbl in zip(pts, labels):
        assert p["id"] == lbl["id"] and lbl["label"] in ("static", "moving", "unknown")
        row = dict(p)
        row["label"] = lbl["label"]
        out.append(row)
    return out


def dataset_specs() -> Dict[str, Dict[str, Any]]:
    r1 = Path("output/graduation/front_motion_r1")
    r2 = Path("output/graduation/front_motion_r2")
    r3 = Path("output/graduation/front_motion_r3")
    r4 = OUTPUT_ROOT
    c3 = Path("research/experiments/closed/FRONT-MOTION-R3")
    kh = r4 / "known_hops"
    return {
        "d03_diag": dict(
            group="known",
            root=r2 / "dev",
            masks=r1 / "masks",
            hops=kh / "d03_diag",
            pts=r1 / "scored_points.json",
            labels=None,
            r3_csv=c3 / "d03_diag_points.csv",
        ),
        "d02_diag": dict(
            group="known",
            root=r2,
            masks=r2 / "masks",
            hops=kh / "d02_diag",
            pts=r2 / "points.json",
            labels=Path("scripts/front_motion_r2/labels.csv"),
            r3_csv=c3 / "d02_diag_points.csv",
        ),
        "d03_new": dict(
            group="known",
            root=r3 / "d03_new",
            masks=r3 / "d03_new/masks",
            hops=kh / "d03_new",
            pts=r3 / "d03_new/points.json",
            labels=Path("scripts/front_motion_r3/d03_new_labels.csv"),
            r3_csv=c3 / "d03_new_points.csv",
        ),
        "d01_new": dict(
            group="known",
            root=r3 / "d01_new",
            masks=r3 / "d01_new/masks",
            hops=kh / "d01_new",
            pts=r3 / "d01_new/points.json",
            labels=Path("scripts/front_motion_r3/d01_new_labels.csv"),
            r3_csv=c3 / "d01_new_points.csv",
        ),
        "d03_val4": dict(
            group="primary",
            root=r4 / "d03_val4",
            masks=r4 / "d03_val4/masks",
            hops=r4 / "d03_val4/hops",
            pts=r4 / "d03_val4/points.json",
            labels=Path("scripts/front_motion_r4/d03_val4_labels.csv"),
            r3_csv=None,
        ),
        "d01_val4": dict(
            group="primary",
            root=r4 / "d01_val4",
            masks=r4 / "d01_val4/masks",
            hops=r4 / "d01_val4/hops",
            pts=r4 / "d01_val4/points.json",
            labels=Path("scripts/front_motion_r4/d01_val4_labels.csv"),
            r3_csv=None,
        ),
        "d02_val4": dict(
            group="secondary",
            root=r4 / "d02_val4",
            masks=r4 / "d02_val4/masks",
            hops=r4 / "d02_val4/hops",
            pts=r4 / "d02_val4/points.json",
            labels=Path("scripts/front_motion_r4/d02_val4_labels.csv"),
            r3_csv=None,
        ),
    }


def _point_components(root: Path, maskdir: Path, pts: List[Dict[str, Any]]) -> Tuple[Dict[int, str], Dict[str, int]]:
    samples = {int(r["stamp"]): r["id"] for r in json.loads((root / "samples.json").read_text())}
    comps = {}
    pt_reg = {}
    for p in pts:
        st = int(p["stamp"])
        if st not in comps:
            comps[st] = cv2.connectedComponents(cv2.imread(str(maskdir / f"{st}.png"), 0))[1]
        j = int(comps[st][int(float(p["y"])), int(float(p["x"]))])
        assert j > 0, (p["id"], st)
        pt_reg[p["id"]] = j
    return samples, pt_reg


def build_point_rows(
    root: Path,
    maskdir: Path,
    pts: List[Dict[str, Any]],
    logs_r4: Dict[str, Any],
    logs_r3: Dict[str, Any],
    logs_u2d: Dict[str, Any],
) -> List[Dict[str, Any]]:
    samples, pt_reg = _point_components(root, maskdir, pts)
    rows = []
    for p in pts:
        st = int(p["stamp"])
        j = pt_reg[p["id"]]
        f4 = logs_r4[str(st)]
        f3 = logs_r3[str(st)]
        fu = logs_u2d[str(st)]
        r4 = f4["regions"][j - 1]
        r3 = f3["regions"][j - 1]
        ru = fu["regions"][j - 1]
        rows.append(
            dict(
                id=p["id"],
                frame=samples[st],
                stamp=st,
                region=j,
                label=p["label"],
                x=p["x"],
                y=p["y"],
                two_h1=int(r4["two"]),
                two_h2=int(r4["two_h2"]),
                two_h2_3px=int(r4["two_h2_3px"]),
                h1_axial=int(r4["axial"]),
                h2_axial=int(r4["axial_h2"]),
                h1_joint=int(r4["joint_h1"]),
                h2_joint=int(r4["joint_h2"]),
                r4_joint=int(r4["joint"]),
                r4_joint_3px_sens=int(r4["joint_h1"] or r4["two_h2_3px"] or r4["axial_h2"]),
                r3_new_joint=int(r3["joint"]),
                r3_new_axial=int(r3["axial"]),
                r3_new_reason=r3["reason"],
                u2d_h1_joint=int(ru["joint_h1"]),
                reason_h1=r4["reason"],
                bg_pairs_h1=f4["h1"]["bg_pairs"],
                bg_tier_h1=f4["h1"]["bg_meta"]["tier"],
                cells8x6_h1=f4["h1"]["spatial"]["cells_8x6"],
                cells16x12_h1=f4["h1"]["spatial"]["cells_16x12"],
                bias_h1=f4["h1"]["bias"],
                sigma_glob_h1=f4["h1"]["sigma_glob"],
                sigma_rel_h1=f4["h1"]["sigma_rel"],
                dz_h1=r4.get("dz"),
                thresh_h1=r4.get("threshold"),
                dom_term_h1=r4.get("dominant_term"),
                fg_raw_h1=r4.get("fg_pairs_raw", 0),
                fg_filt_h1=r4.get("fg_pairs_filt", 0),
                bg_pairs_h2=f4["h2"]["bg_pairs"],
                bg_tier_h2=f4["h2"].get("bg_meta", {}).get("tier", "none"),
                cells8x6_h2=f4["h2"].get("spatial", {}).get("cells_8x6", 0),
                bias_h2=f4["h2"].get("bias"),
                sigma_glob_h2=f4["h2"].get("sigma_glob"),
                sigma_rel_h2=f4["h2"].get("sigma_rel"),
                dz_h2=r4.get("dz_h2"),
                thresh_h2=r4.get("threshold_h2"),
                dom_term_h2=r4.get("dominant_term_h2"),
                fg_raw_h2=r4.get("fg_pairs_raw_h2", 0),
                fg_filt_h2=r4.get("fg_pairs_filt_h2", 0),
                tracks_h1=r4.get("tracks", 0),
                pix_h1=r4.get("pix"),
                pix_h2=r4.get("pix_h2"),
            )
        )
    return rows


def summarize_col(rows: List[Dict[str, Any]], col: str) -> Dict[str, Any]:
    out = {}
    for lbl in ("static", "moving", "unknown"):
        grp = [r for r in rows if r["label"] == lbl]
        cut = [r for r in grp if r[col]]
        out[lbl] = dict(
            cut=len(cut),
            n=len(grp),
            cut_regions=len({(r["stamp"], r["region"]) for r in cut}),
            regions=len({(r["stamp"], r["region"]) for r in grp}),
            cut_frames=len({r["stamp"] for r in cut}),
            frames=len({r["stamp"] for r in grp}),
        )
    return out


def frame_telemetry(logs: Dict[str, Any], key: str) -> Dict[str, Any]:
    frames = [v[key] for v in logs.values()]
    pose_frames = [f for f in frames if f["pose"]]
    valid_bg = [f for f in pose_frames if f["bg_valid"]]
    tiers = Counter(f.get("bg_meta", {}).get("tier", "none") for f in pose_frames)
    holdouts = [f["holdout_reproj_med"] for f in pose_frames if f.get("holdout_reproj_med") is not None]
    surv = [
        f["chain_stats"]["survived_rt"] / f["chain_stats"]["seeds"]
        for f in frames
        if f.get("chain_stats") and f["chain_stats"]["seeds"] > 0
    ]
    return dict(
        total_frames=len(frames),
        pose_frames=len(pose_frames),
        bg_valid_frames=len(valid_bg),
        bg_pairs_med=float(np.median([f["bg_pairs"] for f in pose_frames])) if pose_frames else 0.0,
        bg_pairs_min=int(min([f["bg_pairs"] for f in pose_frames])) if pose_frames else 0,
        cells_8x6_med=float(np.median([f["spatial"]["cells_8x6"] for f in pose_frames])) if pose_frames else 0.0,
        cells_16x12_med=float(np.median([f["spatial"]["cells_16x12"] for f in pose_frames])) if pose_frames else 0.0,
        bg_tiers=dict(tiers),
        bias_abs_med=float(np.median([abs(f["bias"]) for f in valid_bg])) if valid_bg else None,
        sigma_glob_med=float(np.median([f["sigma_glob"] for f in valid_bg])) if valid_bg else None,
        sigma_rel_med=float(np.median([f["sigma_rel"] for f in valid_bg if f["sigma_rel"] is not None])) if valid_bg else None,
        runtime_ms_med=float(np.median([f.get("runtime_ms", 0.0) for f in frames])) if frames else 0.0,
        runtime_ms_p95=float(np.percentile([f.get("runtime_ms", 0.0) for f in frames], 95)) if frames else 0.0,
        holdout_reproj_med=float(np.median(holdouts)) if holdouts else None,
        chain_survival_med=float(np.median(surv)) if surv else None,
    )


def verify_known_parity(name: str, rows: List[Dict[str, Any]], r3_csv: Path) -> None:
    """Assert 100% parity of R4Config(0,0,0,0) with archived FRONT-MOTION-R3 new baseline."""
    with r3_csv.open() as f:
        ref = list(csv.DictReader(f))
    assert len(rows) == len(ref), (name, len(rows), len(ref))
    for r, o in zip(rows, ref):
        assert r["id"] == o["id"] and r["label"] == o["label"]
        assert int(r["two_h1"]) == int(o["two"]), (name, r["id"])
        assert int(r["r3_new_axial"]) == int(o["new_axial"]), (name, r["id"])
        assert int(r["r3_new_joint"]) == int(o["new_joint"]), (name, r["id"])
        assert r["r3_new_reason"] == o["new_reason"], (name, r["id"], r["r3_new_reason"], o["new_reason"])


def analyze_dataset(
    name: str, spec: Dict[str, Any], geom: Dict[str, Any], out_dir: Optional[Path] = None
) -> Dict[str, Any]:
    pts = load_pts(spec["pts"], spec["labels"])
    logs_r3 = score_dataset_geom(geom, R4Config(False, False, False, False))
    logs_u2d = score_dataset_geom(geom, R4Config(True, False, False, False))
    logs_r4 = score_dataset_geom(geom, R4Config(True, True, True, True))
    rows = build_point_rows(spec["root"], spec["masks"], pts, logs_r4, logs_r3, logs_u2d)
    if spec["r3_csv"] is not None:
        verify_known_parity(name, rows, spec["r3_csv"])
    if out_dir is not None and rows:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / f"{name}_points.csv").open("w") as f:
            w = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    c_r4 = summarize_col(rows, "r4_joint")
    c_r3 = summarize_col(rows, "r3_new_joint")
    c_u2d = summarize_col(rows, "two_h1")
    c_u1h1 = summarize_col(rows, "u2d_h1_joint")
    c_h1 = summarize_col(rows, "h1_joint")
    c_sens = summarize_col(rows, "r4_joint_3px_sens")

    reg_r3 = {(r["stamp"], r["region"]) for r in rows if r["label"] == "moving" and r["r3_new_joint"]}
    reg_u2d = {(r["stamp"], r["region"]) for r in rows if r["label"] == "moving" and r["two_h1"]}
    reg_h1 = {(r["stamp"], r["region"]) for r in rows if r["label"] == "moving" and r["h1_joint"]}
    reg_h2_2d = {(r["stamp"], r["region"]) for r in rows if r["label"] == "moving" and r["two_h2"]}
    reg_h2_ax = {(r["stamp"], r["region"]) for r in rows if r["label"] == "moving" and r["h2_axial"]}
    reg_r4 = {(r["stamp"], r["region"]) for r in rows if r["label"] == "moving" and r["r4_joint"]}

    by_comp: Dict[Tuple[int, int], set] = {}
    for r in rows:
        by_comp.setdefault((r["stamp"], r["region"]), set()).add(r["label"])
    frame_lookup = {(r["stamp"], r["region"]): f"{r['frame']}-R{r['region']}" for r in rows}
    mixed = [f"{frame_lookup[k]}:{sorted(v)}" for k, v in sorted(by_comp.items()) if len(v) > 1]

    s, m, u = c_r4["static"], c_r4["moving"], c_r4["unknown"]
    cuts = s["cut"] + m["cut"] + u["cut"]
    prereq = s["n"] >= 3 and m["n"] >= 3 and cuts > 0
    gates = dict(
        prereq=prereq,
        static=s["n"] >= 3 and (s["n"] - s["cut"]) * 4 >= s["n"] * 3,
        moving=m["n"] >= 3 and m["cut"] * 3 >= m["n"] * 2,
        risk=cuts > 0 and 3 * (s["cut"] + u["cut"]) <= cuts,
        gate4a_retain_r3=reg_r3.issubset(reg_r4),
        gate4b_local_gain=len(reg_r4 - reg_u2d) > 0,
    )
    flips_r3_r4 = [
        f"{r['id']}({r['frame']}-R{r['region']},{r['label']}):{r['r3_new_joint']}->{r['r4_joint']}"
        for r in rows
        if r["r3_new_joint"] != r["r4_joint"]
    ]
    return dict(
        name=name,
        group=spec["group"],
        n_points=len(rows),
        frames=len({r["stamp"] for r in rows}),
        mixed_components=mixed,
        counts=dict(r3_new=c_r3, u2d_h1=c_u2d, u1a0z0h0_h1=c_u1h1, h1_full=c_h1, r4=c_r4, r4_h2_3px=c_sens),
        telemetry=dict(h1=frame_telemetry(logs_r4, "h1"), h2=frame_telemetry(logs_r4, "h2")),
        dom_terms_h1=dict(Counter(r["dom_term_h1"] for r in rows if r["dom_term_h1"])),
        dom_terms_h2=dict(Counter(r["dom_term_h2"] for r in rows if r["dom_term_h2"])),
        region_sets=dict(
            r3_new=len(reg_r3),
            u2d_h1=len(reg_u2d),
            h1_full=len(reg_h1),
            r4=len(reg_r4),
            gain_r4_over_u2d=sorted(frame_lookup[k] for k in (reg_r4 - reg_u2d)),
            gain_h1_axial_over_u2d=sorted(frame_lookup[k] for k in (reg_h1 - reg_u2d)),
            gain_h2_2d_over_u2d=sorted(frame_lookup[k] for k in (reg_h2_2d - reg_u2d)),
            gain_h2_axial_over_u2d=sorted(frame_lookup[k] for k in (reg_h2_ax - reg_u2d)),
            gain_r4_over_h1_full=sorted(frame_lookup[k] for k in (reg_r4 - reg_h1)),
            lost_vs_r3_new=sorted(frame_lookup[k] for k in (reg_r3 - reg_r4)),
        ),
        flips_r3_to_r4=flips_r3_r4,
        gates=gates,
        inconclusive=not prereq,
        rows=rows,
    )


def run_factorial_known(known_geoms: Dict[str, Dict[str, Any]], specs: Dict[str, Any]) -> Dict[str, Any]:
    """Compute all 16 (U,A,Z,H) configs and sequential rollout ladder on the 192 known points."""
    table = []
    for u, a, z, h in itertools.product((False, True), repeat=4):
        cfg = R4Config(u, a, z, h)
        agg = {l: dict(cut=0, n=0, cut_regions=0, regions=0) for l in ("static", "moving", "unknown")}
        for name, gm in known_geoms.items():
            pts = load_pts(specs[name]["pts"], specs[name]["labels"])
            logs = score_dataset_geom(gm, cfg)
            _, pt_reg = _point_components(specs[name]["root"], specs[name]["masks"], pts)
            rows = []
            for p in pts:
                st = int(p["stamp"])
                j = pt_reg[p["id"]]
                rows.append(dict(stamp=st, region=j, label=p["label"], j=int(logs[str(st)]["regions"][j - 1]["joint"])))
            c = summarize_col(rows, "j")
            for lbl in agg:
                for k in ("cut", "n", "cut_regions", "regions"):
                    agg[lbl][k] += c[lbl][k]
        s, m, unk = agg["static"], agg["moving"], agg["unknown"]
        cuts = s["cut"] + m["cut"] + unk["cut"]
        table.append(
            dict(
                tag=cfg.tag,
                static_kept=f"{s['n']-s['cut']}/{s['n']}",
                static_cut=s["cut"],
                moving_cut=f"{m['cut']}/{m['n']}",
                moving_cut_n=m["cut"],
                moving_regions_cut=f"{m['cut_regions']}/{m['regions']}",
                unknown_cut=unk["cut"],
                risk=round((s["cut"] + unk["cut"]) / cuts, 4) if cuts else 0.0,
            )
        )
    ladder_tags = ["U0A0Z0H0", "U1A0Z0H0", "U1A1Z0H0", "U1A1Z1H0", "U1A1Z1H1"]
    ladder = [next(r for r in table if r["tag"] == t) for t in ladder_tags]
    return dict(factorial_16=table, rollout_ladder=ladder)


def evaluate_promotion_r4(val_results: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Evaluate frozen Gate 1-4 (primary windows) + Secondary safety gate (D02-val4)."""
    prim = [val_results["d03_val4"], val_results["d01_val4"]]
    sec = val_results["d02_val4"]
    prim_ok = all(
        r["gates"]["prereq"]
        and r["gates"]["static"]
        and r["gates"]["moving"]
        and r["gates"]["risk"]
        and r["gates"]["gate4a_retain_r3"]
        for r in prim
    )
    gate4b = any(r["gates"]["gate4b_local_gain"] for r in prim)
    sec_s = sec["counts"]["r4"]["static"]
    sec_ok = True if sec_s["n"] < 3 else (sec["gates"]["static"] and sec["gates"]["risk"])
    return dict(
        primary_windows_ok=prim_ok,
        gate4b_net_gain_any_primary=gate4b,
        secondary_d02_applicable=(sec_s["n"] >= 3),
        secondary_d02_safe=sec_ok,
        qualifies=bool(prim_ok and gate4b and sec_ok),
    )


def landmark_traces(known_results: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    targets = [
        ("d03_diag", "F11"),
        ("d03_diag", "F14"),
        ("d03_diag", "F15"),
        ("d02_diag", "F28"),
    ]
    traces = []
    for ds, fr in targets:
        for r in known_results[ds]["rows"]:
            if r["frame"] != fr:
                continue
            traces.append(
                {
                    k: r[k]
                    for k in (
                        "id",
                        "frame",
                        "region",
                        "label",
                        "r3_new_joint",
                        "r4_joint",
                        "two_h1",
                        "two_h2",
                        "h1_axial",
                        "h2_axial",
                        "bg_pairs_h1",
                        "bg_tier_h1",
                        "bg_pairs_h2",
                        "dz_h1",
                        "thresh_h1",
                        "dz_h2",
                        "thresh_h2",
                        "dom_term_h1",
                        "dom_term_h2",
                    )
                }
            )
    return traces


def run_all(out_dir: Path = ACTIVE_OUT) -> Dict[str, Any]:
    lock = verify_label_lock()
    specs = dataset_specs()
    known_geoms = {}
    known_res = {}
    for name, sp in specs.items():
        if sp["group"] == "known":
            gm = precompute_dataset_geom(sp["root"], sp["masks"], sp["hops"])
            known_geoms[name] = gm
            known_res[name] = analyze_dataset(name, sp, gm, out_dir=out_dir)

    fact = run_factorial_known(known_geoms, specs)
    landmarks = landmark_traces(known_res)

    val_res = {}
    for name, sp in specs.items():
        if sp["group"] != "known":
            gm = precompute_dataset_geom(sp["root"], sp["masks"], sp["hops"])
            val_res[name] = analyze_dataset(name, sp, gm, out_dir=out_dir)

    promo = evaluate_promotion_r4(val_res)
    summary = dict(
        label_lock=lock,
        known_parity_passed=True,
        known_summary={k: {x: v[x] for x in ("counts", "telemetry", "region_sets", "gates")} for k, v in known_res.items()},
        factorial=fact,
        landmarks=landmarks,
        validation={k: {x: v[x] for x in ("n_points", "frames", "mixed_components", "counts", "telemetry", "dom_terms_h1", "dom_terms_h2", "region_sets", "flips_r3_to_r4", "gates", "inconclusive")} for k, v in val_res.items()},
        promotion=promo,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(summary, indent=2) + "\n"
    (out_dir / "summary.json").write_text(text)
    (OUTPUT_ROOT / "summary.json").write_text(text)
    print("KNOWN_PARITY_PASSED: 192/192 points matched FRONT-MOTION-R3 new baseline")
    print("ROLLOUT_LADDER:")
    for row in fact["rollout_ladder"]:
        print(" ", row)
    for k, v in val_res.items():
        print(f"VAL[{k}]: r3_new={v['counts']['r3_new']} | r4={v['counts']['r4']} | gates={v['gates']} | gain_vs_u2d={v['region_sets']['gain_r4_over_u2d']}")
    print("PROMOTION_R4:", promo)
    return summary


if __name__ == "__main__":
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else ACTIVE_OUT
    run_all(dest)
