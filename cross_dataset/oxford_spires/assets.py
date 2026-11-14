"""Public-asset probing for CROSS-D1: HF API, HEAD, HTTP Range, ZIP central dir, ROS bag index.

Read-only network access to the public Oxford Spires dataset.  No credentials are
read or written; requests inherits the environment's approved proxy settings.
"""
from __future__ import annotations

import json
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import requests

REPO = "ori-drs/oxford_spires_dataset"
HF = f"https://huggingface.co/datasets/{REPO}"
RESOLVE = f"{HF}/resolve/main"
API = f"https://huggingface.co/api/datasets/{REPO}"

S = requests.Session()
S.headers.update({"User-Agent": "cross-d1-probe/1.0"})

FILES = {
    "bag0": "sequences/2024-03-12-keble-college-04/raw/rosbag/1710256650_2024-03-12-15-17-31_0.bag",
    "bag1": "sequences/2024-03-12-keble-college-04/raw/rosbag/1710256650_2024-03-12-15-26-05_1.bag",
    "tls_pcd": "ground_truth_map/keble-college/merged-cloud-1cm.pcd",
    "gt_tum": "sequences/2024-03-12-keble-college-04/processed/trajectory/gt-tum.txt",
    "nvs_zip": "novel_view_synthesis_benchmark/training_data/nvs_keble_04.zip",
    "nvs_readme": "novel_view_synthesis_benchmark/README.md",
    "keble_results": "novel_view_synthesis_benchmark/results/results_trained_models_keble.zip",
    "colmap_transforms": "sequences/2024-03-12-keble-college-04/processed/colmap/transforms_colmap.json",
    "colmap_transforms_scaled": "sequences/2024-03-12-keble-college-04/processed/colmap/transforms_colmap_scaled.json",
    "colmap_sparse_zip": "sequences/2024-03-12-keble-college-04/processed/colmap/sparse.zip",
    "colmap_images_zip": "sequences/2024-03-12-keble-college-04/processed/colmap/images.zip",
    "sensor_yaml": "https://raw.githubusercontent.com/ori-drs/oxford_spires_dataset/main/configs/sensor.yaml",
    "recon_gt_cloud": "reconstruction_benchmark/2024-03-12-keble-college-04/gt_cloud_merged.pcd",
    "recon_nerfacto": "reconstruction_benchmark/2024-03-12-keble-college-04/nerfacto_cloud_metric_gt_frame_error.pcd",
    "recon_openmvs": "reconstruction_benchmark/2024-03-12-keble-college-04/openmvs_dense_cloud_gt_frame_error_0.05.pcd",
}


def resolve_url(name: str) -> str:
    p = FILES[name]
    return p if p.startswith("http") else f"{RESOLVE}/{p}"


@dataclass
class HeadInfo:
    name: str
    url: str
    status: int = 0
    final_url_host: str = ""
    content_length: Optional[int] = None
    etag: str = ""
    x_linked_etag: str = ""
    x_linked_size: Optional[int] = None
    accept_ranges: str = ""
    content_type: str = ""
    error: str = ""

    def as_dict(self):
        return self.__dict__.copy()


def head(name: str, timeout=45) -> HeadInfo:
    url = resolve_url(name)
    hi = HeadInfo(name=name, url=url)
    try:
        r = S.head(url, allow_redirects=True, timeout=timeout)
        hi.status = r.status_code
        if r.history:
            from urllib.parse import urlparse

            hi.final_url_host = urlparse(r.url).netloc
        hi.content_length = int(r.headers["Content-Length"]) if r.headers.get("Content-Length") else None
        hi.etag = r.headers.get("ETag", "")
        hi.x_linked_etag = r.headers.get("X-Linked-Etag", "")
        ls = r.headers.get("X-Linked-Size")
        hi.x_linked_size = int(ls) if ls else None
        hi.accept_ranges = r.headers.get("Accept-Ranges", "")
        hi.content_type = r.headers.get("Content-Type", "")
        if r.status_code >= 400:
            hi.error = f"HTTP {r.status_code}"
    except Exception as e:  # noqa: BLE001
        hi.error = f"{type(e).__name__}: {e}"
    return hi


def ranged_get(name: str, start: int, end: int, timeout=60) -> tuple[int, bytes, dict]:
    """Inclusive byte range [start, end]."""
    r = S.get(resolve_url(name), headers={"Range": f"bytes={start}-{end}"}, timeout=timeout)
    return r.status_code, r.content, dict(r.headers)


def fetch_json(name: str, timeout=60) -> Optional[dict]:
    r = S.get(resolve_url(name), timeout=timeout)
    r.raise_for_status()
    return r.json()


def fetch_text(name: str, timeout=60, max_bytes: Optional[int] = None) -> str:
    if max_bytes is None:
        r = S.get(resolve_url(name), timeout=timeout)
        r.raise_for_status()
        return r.text
    st, body, _ = ranged_get(name, 0, max_bytes - 1)
    if st not in (200, 206):
        raise RuntimeError(f"range fetch failed HTTP {st}")
    return body.decode("utf-8", "replace")


# ---------------------------------------------------------------- ZIP central dir
def _zip_eocd(buf: bytes):
    idx = buf.rfind(b"PK\x05\x06")
    if idx < 0:
        return None
    (sig, disk, cd_disk, n_disk, n_total, cd_size, cd_off, clen) = struct.unpack_from("<IHHHHIIH", buf, idx)
    return {
        "eocd_offset_in_tail": idx,
        "entries_total": n_total,
        "cd_size": cd_size,
        "cd_offset": cd_off,
        "comment_len": clen,
    }


def _zip64_locator(buf: bytes):
    idx = buf.rfind(b"PK\x06\x07")
    if idx < 0:
        return None
    sig, disk, off, total = struct.unpack_from("<IIQI", buf, idx)
    return {"z64_eocd_offset": off, "total_disks": total}


def zip_central_directory(name: str, tail_bytes: int = 256 * 1024, timeout=90) -> dict:
    hi = head(name)
    if not hi.content_length:
        return {"error": "no content-length", "head": hi.as_dict()}
    total = hi.content_length
    start = max(0, total - tail_bytes)
    st, tail, hdrs = ranged_get(name, start, total - 1, timeout=timeout)
    out = {
        "file": name,
        "total_bytes": total,
        "range_status": st,
        "content_range": hdrs.get("Content-Range", ""),
        "range_supported": st == 206,
    }
    if st != 206 or len(tail) != total - start:
        out["error"] = f"range not honored: status={st} got={len(tail)}"
        return out
    eocd = _zip_eocd(tail)
    if not eocd:
        out["error"] = "EOCD not found in tail"
        return out
    out["eocd"] = eocd
    cd_off, cd_size, n_total = eocd["cd_offset"], eocd["cd_size"], eocd["entries_total"]
    if cd_off == 0xFFFFFFFF or cd_size == 0xFFFFFFFF or n_total == 0xFFFF:
        loc = _zip64_locator(tail)
        out["zip64_locator"] = loc
        if loc:
            # zip64 EOCD is 56 bytes, immediately before locator
            idx = tail.rfind(b"PK\x06\x06")
            if idx >= 0:
                (_, size, _vm, _vn, disk, cd_disk, n_disk, n_tot, cd_sz, cd_ofs) = struct.unpack_from(
                    "<IQHHIIQQQQ", tail, idx
                )
                cd_off, cd_size, n_total = cd_ofs, cd_sz, n_tot
                out["zip64_eocd"] = {"entries": n_total, "cd_size": cd_size, "cd_offset": cd_off}
    out["central_directory"] = {"offset": cd_off, "size": cd_size, "entries": n_total}
    st2, cd, hdrs2 = ranged_get(name, cd_off, cd_off + cd_size - 1, timeout=timeout)
    out["cd_range_status"] = st2
    if st2 != 206:
        out["error"] = f"central dir range failed: {st2}"
        return out
    entries = []
    p = 0
    while p + 46 <= len(cd) and cd[p : p + 4] == b"PK\x01\x02":
        (
            sig, vm, vn, flags, method, mtime, mdate, crc, csize, usize, nlen, elen, clen,
            disk, iattr, eattr, lho,
        ) = struct.unpack_from("<IHHHHHHIIIHHHHHII", cd, p)
        nm = cd[p + 46 : p + 46 + nlen].decode("utf-8", "replace")
        extra = cd[p + 46 + nlen : p + 46 + nlen + elen]
        # ZIP64 extra field 0x0001
        if 0xFFFFFFFF in (csize, usize, lho):
            q = 0
            while q + 4 <= len(extra):
                hid, hlen = struct.unpack_from("<HH", extra, q)
                if hid == 0x0001:
                    vals = []
                    r = q + 4
                    for v in (usize, csize, lho):
                        if v == 0xFFFFFFFF and r + 8 <= q + 4 + hlen:
                            vals.append(struct.unpack_from("<Q", extra, r)[0])
                            r += 8
                        else:
                            vals.append(v)
                    usize, csize, lho = vals
                    break
                q += 4 + hlen
        entries.append(
            {
                "name": nm,
                "compress_size": csize,
                "file_size": usize,
                "method": method,
                "crc32": f"{crc:08x}",
                "flags": flags,
                "header_offset": lho,
            }
        )
        p += 46 + nlen + elen + clen
    out["entries"] = entries
    out["entries_parsed"] = len(entries)
    out["total_uncompressed"] = sum(e["file_size"] for e in entries)
    out["total_compressed"] = sum(e["compress_size"] for e in entries)
    return out


def read_zip_entry(
    name: str,
    entry: dict,
    dest: Path,
    timeout=120,
    verify_crc: bool = True,
) -> dict:
    """Fetch one ZIP entry over HTTP Range and write it to *dest*.

    Uses the central-directory header offset (not streaming) so only the bytes of
    the selected entry move over the network.
    """
    import zlib

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    off = entry["header_offset"]
    st, lh, _ = ranged_get(name, off, off + 30 + 4096 - 1, timeout=timeout)
    if st != 206 or lh[:4] != b"PK\x03\x04":
        raise RuntimeError(f"local header read failed status={st}")
    (sig, ver, flags, method, mt, md, crc, csize, usize, nlen, elen) = struct.unpack_from("<IHHHHHIIIHH", lh, 0)
    data_off = off + 30 + nlen + elen
    csize = entry["compress_size"]  # central directory is authoritative
    st2, payload, hdrs = ranged_get(name, data_off, data_off + csize - 1, timeout=timeout)
    if st2 != 206 or len(payload) != csize:
        raise RuntimeError(f"entry payload read failed status={st2} n={len(payload)} want={csize}")
    if method == 0:
        raw = payload
    elif method == 8:
        raw = zlib.decompress(payload, -15)
    else:
        raise RuntimeError(f"unsupported compression method {method}")
    got_crc = zlib.crc32(raw) & 0xFFFFFFFF
    want_crc = entry.get("crc32")
    want_crc = int(want_crc, 16) if isinstance(want_crc, str) else (want_crc or crc)
    if verify_crc and got_crc != want_crc:
        raise RuntimeError(f"crc mismatch {got_crc:08x} != {want_crc:08x}")
    dest.write_bytes(raw)
    return {
        "entry": entry["name"],
        "bytes": len(raw),
        "compressed_bytes": csize,
        "method": method,
        "crc32": f"{got_crc:08x}",
        "path": str(dest),
    }


# ---------------------------------------------------------------- ROS bag v2 index
def _bag_record(buf: bytes, pos: int):
    if pos + 4 > len(buf):
        return None
    (hlen,) = struct.unpack_from("<I", buf, pos)
    if pos + 4 + hlen + 4 > len(buf):
        return None
    header = buf[pos + 4 : pos + 4 + hlen]
    (dlen,) = struct.unpack_from("<I", buf, pos + 4 + hlen)
    data_start = pos + 4 + hlen + 4
    data = buf[data_start : data_start + dlen]
    return header, data, data_start + dlen


def _bag_fields(header: bytes) -> dict:
    fields, p = {}, 0
    while p + 4 <= len(header):
        (flen,) = struct.unpack_from("<I", header, p)
        f = header[p + 4 : p + 4 + flen]
        eq = f.find(b"=")
        fields[f[:eq].decode("ascii", "replace")] = f[eq + 1 :]
        p += 4 + flen
    return fields


def bag_index(name: str, timeout=90) -> dict:
    hi = head(name)
    if not hi.content_length:
        return {"error": "no content-length"}
    total = hi.content_length
    # header record at file start
    st, headbuf, _ = ranged_get(name, 0, min(total - 1, 4096), timeout=timeout)
    out = {"file": name, "total_bytes": total, "head_range_status": st}
    if not headbuf.startswith(b"#ROSBAG V2.0\n"):
        out["error"] = "not a ROS bag v2.0"
        return out
    rec = _bag_record(headbuf, len(b"#ROSBAG V2.0\n"))
    if not rec:
        out["error"] = "bag header record truncated"
        return out
    fields = _bag_fields(rec[0])
    # ROS bag v2: bag-header (op=0x03) carries index_pos/conn_count/chunk_count in
    # its *header fields*; the record data is padding.
    index_pos = struct.unpack_from("<Q", fields["index_pos"], 0)[0]
    conn_count = struct.unpack_from("<I", fields["conn_count"], 0)[0]
    chunk_count = struct.unpack_from("<I", fields["chunk_count"], 0)[0]
    out.update({"op": fields.get("op", b"")[0], "index_pos": index_pos, "conn_count": conn_count, "chunk_count": chunk_count})
    # index region -> EOF.  Read in chunks bounded to 16 MiB.
    span = total - index_pos
    out["index_span_bytes"] = span
    limit = min(span, 16 * 1024 * 1024)
    st2, idxbuf, hdrs2 = ranged_get(name, index_pos, index_pos + limit - 1, timeout=timeout)
    out["index_range_status"] = st2
    if st2 != 206:
        out["error"] = f"index range failed {st2}"
        return out
    topics, tmin, tmax, n_msgs, n_chunks = {}, None, None, 0, 0
    p = 0
    while p < len(idxbuf):
        r = _bag_record(idxbuf, p)
        if not r:
            break
        h, d, nxt = r
        f = _bag_fields(h)
        op = f.get("op", b"\x00")[0]
        if op == 0x07:  # CONNECTION
            cid = struct.unpack_from("<I", f.get("conn", b"\0\0\0\0"))[0]
            df = _bag_fields(r[1])
            topics[cid] = {
                "topic": f.get("topic", b"").decode("utf-8", "replace"),
                "type": df.get("type", b"").decode("utf-8", "replace"),
                "md5sum": df.get("md5sum", b"").decode("ascii", "replace"),
            }
        elif op == 0x06:  # CHUNK_INFO: bag v2 time = (uint32 sec, uint32 nsec)
            sec_s, nsec_s = struct.unpack_from("<II", f["start_time"], 0)
            sec_e, nsec_e = struct.unpack_from("<II", f["end_time"], 0)
            start_t = sec_s * 10**9 + nsec_s
            end_t = sec_e * 10**9 + nsec_e
            cnt = struct.unpack_from("<I", f["count"], 0)[0]
            n_chunks += 1
            n_msgs += cnt
            tmin = start_t if tmin is None else min(tmin, start_t)
            tmax = end_t if tmax is None else max(tmax, end_t)
        p = nxt
    out.update(
        {
            "topics": topics,
            "chunk_infos_parsed": n_chunks,
            "messages_in_index": n_msgs,
            "bag_start_sec": None if tmin is None else tmin / 1e9,
            "bag_end_sec": None if tmax is None else tmax / 1e9,
            "duration_sec": None if tmin is None else round((tmax - tmin) / 1e9, 3),
            "index_parsed_fraction": round(p / span, 4) if span else None,
        }
    )
    return out


def dataset_meta(timeout=90) -> dict:
    r = S.get(API, timeout=timeout)
    r.raise_for_status()
    d = r.json()
    return {
        "id": d.get("id"),
        "sha": d.get("sha"),
        "last_modified": d.get("lastModified"),
        "private": d.get("private"),
        "gated": d.get("gated"),
        "license": (d.get("cardData") or {}).get("license"),
        "siblings": len(d.get("siblings", [])),
    }


def tree(path: str, timeout=90) -> list:
    r = S.get(f"https://huggingface.co/api/datasets/{REPO}/tree/main/{path}", params={"recursive": "true", "expand": "true"}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output/cross_dataset/oxford_spires/asset_probe.json")
    ap.add_argument("--skip-bag", action="store_true")
    a = ap.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    outp = root / a.out
    outp.parent.mkdir(parents=True, exist_ok=True)
    probe = {"schema": "cross-d1-asset-probe-v1", "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    probe["dataset"] = dataset_meta()
    probe["heads"] = {}
    for n in FILES:
        probe["heads"][n] = head(n).as_dict()

    # Range support spot checks on the three large assets.
    probe["range_checks"] = {}
    for n, nbytes in (("bag0", 16), ("tls_pcd", 16), ("nvs_zip", 16)):
        st, body, h = ranged_get(n, 0, nbytes - 1)
        probe["range_checks"][n] = {
            "status": st,
            "content_range": h.get("Content-Range", ""),
            "bytes": len(body),
            "first_hex": body[:16].hex(),
        }

    probe["nvs_readme"] = fetch_text("nvs_readme")
    probe["sensor_yaml"] = fetch_text("sensor_yaml")
    st, gt_head, _ = ranged_get("gt_tum", 0, 2047)
    probe["gt_tum_first_2k"] = gt_head.decode("utf-8", "replace")

    probe["nvs_tree"] = tree("novel_view_synthesis_benchmark/training_data")
    probe["zip_nvs"] = zip_central_directory("nvs_zip")
    probe["zip_results"] = zip_central_directory("keble_results")

    # Extract the official reference metrics/configs (small entries) for provenance.
    official_dir = outp.parent / "assets" / "official_baseline"
    official = {}
    rz = probe["zip_results"].get("entries", [])
    by = {e["name"]: e for e in rz}
    for name, ent in by.items():
        if not name.endswith(("config.yml", "eval_results.json")):
            continue
        if not any(k in name for k in ("splatfacto-in", "splatfacto-out", "splatfacto-big-in", "splatfacto-big-out", "nerfacto-out")):
            continue
        dest = official_dir / name.replace("/", "__")
        try:
            r = read_zip_entry("keble_results", ent, dest)
            official[name] = r
        except Exception as e:  # noqa: BLE001
            official[name] = {"error": str(e)}
    probe["official_baseline_entries"] = official

    if not a.skip_bag:
        probe["bag0"] = bag_index("bag0")
        probe["bag1"] = bag_index("bag1")
    outp.write_text(json.dumps(probe, indent=2))
    print(outp)


if __name__ == "__main__":
    main()
