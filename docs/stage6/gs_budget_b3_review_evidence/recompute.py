#!/usr/bin/env python3
"""Independent reviewer recomputation of GS-B3 noise N and paired deltas.
Reads only raw endpoint_eval/per_image.csv files; does not import repo analysis code."""
import csv, json, sys
from collections import defaultdict

ROOT = "/home/zcyf/Project/2d-gaussian-splatting"
B1 = f"{ROOT}/output/s6/gs_budget_b1/attempts/attempt_20261102T031158Z/endpoint_eval/per_image.csv"
R1 = f"{ROOT}/output/s6/gs_budget_b3/r1/attempts/attempt_20261102T072758Z/endpoint_eval/per_image.csv"
R3 = f"{ROOT}/output/s6/gs_budget_b3/r3/attempts/attempt_20261102T073215Z/endpoint_eval/per_image.csv"
B2 = f"{ROOT}/output/s6/gs_budget_b2/attempts/attempt_20261102T053422Z/endpoint_eval/per_image.csv"

def load(p):
    rows = []
    with open(p) as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows

def key(r):
    return (r["image_md5"], round(float(r["source_time"]), 6))

def segment(prog):
    p = float(prog)
    if p < 35: return "[0,35)"
    if p < 70: return "[35,70)"
    if p < 105: return "[70,105)"
    return "[105,140)"

def blocks(rows):
    """Return dict name -> list of rows."""
    out = {}
    f40 = [r for r in rows if r["split"] == "fixed40"]
    last = [r for r in rows if r["split"] != "fixed40"]
    out["fixed40"] = f40
    out["last98"] = last
    out["f40_0_35"] = [r for r in f40 if segment(r["source_progress_sec"]) == "[0,35)"]
    out["f40_35_70"] = [r for r in f40 if segment(r["source_progress_sec"]) == "[35,70)"]
    out["f40_70_105"] = [r for r in f40 if segment(r["source_progress_sec"]) == "[70,105)"]
    out["f40_105_140"] = [r for r in f40 if segment(r["source_progress_sec"]) == "[105,140)"]
    out["tail43"] = [r for r in f40 if float(r["source_progress_sec"]) >= 125]
    return out

def pair_stats(cand_rows, ref_rows, label):
    cm = {key(r): r for r in cand_rows}
    rm = {key(r): r for r in ref_rows}
    # duplicate-key detection
    dup_c = len(cand_rows) - len(cm)
    dup_r = len(ref_rows) - len(rm)
    common = [k for k in cm if k in rm]
    miss = len(cm) - len(common)
    missing_c = len(rm) - len(common)
    d_psnr = [float(cm[k]["psnr"]) - float(rm[k]["psnr"]) for k in common]
    d_ssim = [float(cm[k]["ssim"]) - float(rm[k]["ssim"]) for k in common]
    n = len(common)
    res = {
        "label": label, "n": n,
        "dup_cand": dup_c, "dup_ref": dup_r,
        "only_cand": miss, "only_ref": missing_c,
        "mean_dpsnr": sum(d_psnr)/n if n else None,
        "N_psnr": sum(abs(x) for x in d_psnr)/n if n else None,
        "mean_dssim": sum(d_ssim)/n if n else None,
        "N_ssim": sum(abs(x) for x in d_ssim)/n if n else None,
        "cand_mean_psnr": sum(float(cm[k]["psnr"]) for k in common)/n if n else None,
        "ref_mean_psnr": sum(float(rm[k]["psnr"]) for k in common)/n if n else None,
        "cand_mean_ssim": sum(float(cm[k]["ssim"]) for k in common)/n if n else None,
        "ref_mean_ssim": sum(float(rm[k]["ssim"]) for k in common)/n if n else None,
    }
    if n:
        res["2N_psnr"] = 2*res["N_psnr"]
        res["2N_ssim"] = 2*res["N_ssim"]
        res["psnr_verdict"] = "no-conclusion" if abs(res["mean_dpsnr"]) < res["2N_psnr"] else "beyond"
        res["ssim_verdict"] = "no-conclusion" if abs(res["mean_dssim"]) < res["2N_ssim"] else "beyond"
    return res

def main():
    data = {"B1": load(B1), "R1": load(R1), "R3": load(R3), "B2": load(B2)}
    report = {"n_rows": {k: len(v) for k, v in data.items()}}

    # identity / no-leak check: fixed40 vs last98 disjoint, no overlap keys
    for name, rows in data.items():
        bl = blocks(rows)
        f40keys = {key(r) for r in bl["fixed40"]}
        l98keys = {key(r) for r in bl["last98"]}
        report.setdefault("identity", {})[name] = {
            "f40": len(bl["fixed40"]), "last98": len(bl["last98"]),
            "f40_last98_overlap_keys": len(f40keys & l98keys),
            "f40_seg_counts": {
                seg: sum(1 for r in bl["fixed40"] if segment(r["source_progress_sec"]) == seg)
                for seg in ["[0,35)", "[35,70)", "[70,105)", "[105,140)"]
            },
            "last98_seg_counts": {
                seg: sum(1 for r in bl["last98"] if segment(r["source_progress_sec"]) == seg)
                for seg in ["[0,35)", "[35,70)", "[70,105)", "[105,140)"]
            },
        }

    # noise: R1 vs B1, per block
    noise = {}
    b1b = blocks(data["B1"]); r1b = blocks(data["R1"])
    for blk in ["fixed40", "f40_0_35", "f40_35_70", "f40_70_105", "f40_105_140", "last98", "tail43"]:
        noise[blk] = pair_stats(r1b[blk], b1b[blk], f"R1-B1:{blk}")
    report["noise"] = noise

    # R3 vs B1 and vs R1 using the same R1 noise
    r3b = blocks(data["R3"]); b2b = blocks(data["B2"])
    comps = {}
    for blk in ["fixed40", "f40_0_35", "f40_35_70", "f40_70_105", "f40_105_140", "last98", "tail43"]:
        for refname, refb in [("B1", b1b), ("R1", r1b)]:
            s = pair_stats(r3b[blk], refb[blk], f"R3-{refname}:{blk}")
            # 2N gate from R1 noise on same block/unit
            s["gate_2N_psnr"] = noise[blk]["2N_psnr"]
            s["gate_2N_ssim"] = noise[blk]["2N_ssim"]
            if s["n"]:
                s["psnr_verdict"] = ("no-conclusion" if abs(s["mean_dpsnr"]) < s["gate_2N_psnr"] else "beyond")
                s["ssim_verdict"] = ("no-conclusion" if abs(s["mean_dssim"]) < s["gate_2N_ssim"] else "beyond")
            comps[f"{blk}__vs_{refname}"] = s
    report["comparisons"] = comps

    # B2 vs B1 reclassification
    b2c = {}
    for blk in ["fixed40", "last98", "tail43"]:
        s = pair_stats(b2b[blk], b1b[blk], f"B2-B1:{blk}")
        s["gate_2N_psnr"] = noise[blk]["2N_psnr"]
        s["gate_2N_ssim"] = noise[blk]["2N_ssim"]
        if s["n"]:
            s["psnr_verdict"] = ("no-conclusion" if abs(s["mean_dpsnr"]) < s["gate_2N_psnr"] else "beyond")
            s["ssim_verdict"] = ("no-conclusion" if abs(s["mean_dssim"]) < s["gate_2N_ssim"] else "beyond")
        b2c[blk] = s
    report["b2_reclass"] = b2c

    json.dump(report, sys.stdout, indent=1)

if __name__ == "__main__":
    main()
