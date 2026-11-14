"""Resumable asset download for CROSS-D1, with a durable byte ledger.

Stages:
  big     bag0 + TLS via aria2c (8 connections, resumable)
  small   small text/json assets via curl
  nvs     selected NVS ZIP entries (cam0 images, transforms) via HTTP Range
  panels  official Splatfacto render panels (in/out) via HTTP Range

Every network fetch is checked against the manifest size from asset_probe.json;
nothing is deleted on failure.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "cross_dataset" / "oxford_spires"
DOWN = OUT / "assets" / "downloads"
LEDGER = OUT / "download_ledger.json"

sys.path.insert(0, str(ROOT))
from cross_dataset.oxford_spires import assets, status  # noqa: E402

PROBE = OUT / "asset_probe.json"


def probe() -> dict:
    return json.loads(PROBE.read_text())


def ledger_update(**kv):
    d = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    d.setdefault("schema", "cross-d1-download-ledger-v1")
    d.update(kv)
    d["utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    d["free"] = status.disk()
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(d, indent=2))


def have(dest: Path, want: int) -> bool:
    return dest.exists() and dest.stat().st_size == want


def aria2_one(name: str, url: str, want: int, dest: Path) -> dict:
    if have(dest, want):
        return {"name": name, "status": "already_complete", "bytes": want, "path": str(dest)}
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "aria2c", "-c", "-x8", "-s8", "-k4M", "--file-allocation=none",
        "--summary-interval=30", "--console-log-level=warn", "--auto-file-renaming=false",
        "--allow-overwrite=false", "-d", str(dest.parent), "-o", dest.name, url,
    ]
    log = OUT / "logs" / f"aria2_{name}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    # aria2 only reads lowercase *_proxy variables; inherit the approved uppercase ones.
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        if k in env and k.lower() not in env:
            env[k.lower()] = env[k]
    with log.open("ab") as f:
        rc = subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT, env=env)
    got = dest.stat().st_size if dest.exists() else 0
    return {"name": name, "status": "ok" if got == want else f"rc={rc} size={got}/{want}",
            "bytes": got, "path": str(dest), "log": str(log)}


def cmd_big():
    p = probe()
    jobs = [
        ("bag0", p["heads"]["bag0"]["url"], p["heads"]["bag0"]["content_length"], DOWN / "bag0.bag"),
        ("tls_pcd", p["heads"]["tls_pcd"]["url"], p["heads"]["tls_pcd"]["content_length"], DOWN / "merged-cloud-1cm.pcd"),
    ]
    results = []
    # run the two big transfers concurrently so a single slow connection does not serialize them
    with cf.ThreadPoolExecutor(2) as ex:
        futs = {ex.submit(aria2_one, n, u, w, d): n for n, u, w, d in jobs}
        for f in cf.as_completed(futs):
            r = f.result()
            results.append(r)
            print(json.dumps(r))
            ledger_update(last=r)
    ledger_update(big=results)


def cmd_small():
    p = probe()
    DOWN.mkdir(parents=True, exist_ok=True)
    res = {}
    for name, fn in (("gt_tum", "gt-tum.txt"), ("sensor_yaml", "sensor.yaml"), ("colmap_transforms", "transforms_colmap.json")):
        dest = DOWN / fn
        want = p["heads"][name]["content_length"]
        if have(dest, want):
            res[name] = {"bytes": want, "status": "already"}
            continue
        r = subprocess.run(["curl", "-sS", "-L", "--retry", "3", "-C", "-", "-o", str(dest), p["heads"][name]["url"]], capture_output=True, text=True)
        got = dest.stat().st_size if dest.exists() else 0
        res[name] = {"bytes": got, "want": want, "rc": r.returncode, "stderr": r.stderr[-300:]}
        if want and got != want:
            res[name]["status"] = "size_mismatch"
    ledger_update(small=res)
    print(json.dumps(res, indent=1))


def _fetch_entry(zipname: str, entry: dict, dest: Path) -> dict:
    try:
        r = assets.read_zip_entry(zipname, entry, dest)
        return {"entry": entry["name"], "status": "ok", "bytes": r["bytes"], "path": str(dest)}
    except Exception as e:  # noqa: BLE001
        return {"entry": entry["name"], "status": f"error:{type(e).__name__}:{e}"}


def _run_entries(zipname: str, entries: list, dest_root: Path, prefix: str, workers: int = 8):
    dest_root.mkdir(parents=True, exist_ok=True)
    results = []
    done = 0
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {}
        for e in entries:
            rel = e["name"].split(f"{prefix}/", 1)[-1] if prefix else e["name"]
            futs[ex.submit(_fetch_entry, zipname, e, dest_root / rel)] = e
        for f in cf.as_completed(futs):
            r = f.result()
            results.append(r)
            done += 1
            if done % 25 == 0:
                ledger_update(progress={"stage": prefix, "done": done, "total": len(entries)})
                print(f"{prefix}: {done}/{len(entries)}", flush=True)
    ok = [r for r in results if r["status"] == "ok"]
    bad = [r for r in results if r["status"] != "ok"]
    return {"stage": prefix, "ok": len(ok), "bad": len(bad), "bytes": sum(r["bytes"] for r in ok), "errors": bad[:20]}


def cmd_nvs():
    p = probe()
    es = p["zip_nvs"]["entries"]
    want = [e for e in es if (e["name"].endswith(".json") or ("cam0_" in e["name"] and e["name"].endswith(".jpg")))]
    dest = OUT / "assets" / "nvs" / "nvs_keble_04"
    r = _run_entries("nvs_zip", want, dest, "nvs_keble_04")
    ledger_update(nvs=r)
    print(json.dumps(r, indent=1))


def cmd_panels():
    p = probe()
    es = p["zip_results"]["entries"]
    out = {}
    for tag, short in (("splatfacto-in-2024", "splatfacto_in"), ("splatfacto-out-2024", "splatfacto_out")):
        want = [e for e in es if tag in e["name"] and "/renders/eval_img_" in e["name"]]
        dest = OUT / "assets" / "official_baseline" / "renders" / short
        r = _run_entries("keble_results", want, dest, "")
        out[short] = r
        ledger_update(panels=out)
        print(json.dumps(r, indent=1))


def cmd_report():
    p = probe()
    def du(path: Path):
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0
    print(json.dumps({"downloads": du(DOWN), "nvs": du(OUT / "assets" / "nvs"),
                      "panels": du(OUT / "assets" / "official_baseline" / "renders"),
                      "total_new": du(OUT), "free": status.disk()}, indent=1))
    ledger_update(report={"downloads": du(DOWN), "nvs": du(OUT / "assets" / "nvs"),
                         "panels": du(OUT / "assets" / "official_baseline" / "renders"),
                         "total_new": du(OUT)})


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["big", "small", "nvs", "panels", "report"])
    a = ap.parse_args(argv)
    {"big": cmd_big, "small": cmd_small, "nvs": cmd_nvs, "panels": cmd_panels, "report": cmd_report}[a.stage]()


if __name__ == "__main__":
    main()
