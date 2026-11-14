#!/usr/bin/env python3
"""Build a paste-ready context pack for the web-Claude hypothesis round.

Usage
-----
  # 1) build the pack for the round that was just reviewed (e.g. GS-A8)
  python scripts/build_web_hypothesis_pack.py build --round a8

  # 2) after the web answer is saved, record usage in the registry
  python scripts/build_web_hypothesis_pack.py record --round a8 \
      --account Padlo --url https://claude.ai/chat/xxxx --mode new \
      --sent-chars 41000 --received-chars 15000

  # 3) mark an account's quota exhausted (until an ISO time) / show state
  python scripts/build_web_hypothesis_pack.py exhaust --account Padlo --until 2026-11-09T06:00
  python scripts/build_web_hypothesis_pack.py status

Document selection
-------------------
Review/report excerpts prefer ``docs/stage_sota/gs_<round>_{review,report}.md``.
When that file is absent, A8-style rounds fall back to
``gs_<round>_cpu_{review,report}.md``.  The excerpt is prefixed with its real
source path and whether it is a standard or CPU round.

Decision rule (reuse vs new conversation)
-----------------------------------------
Accounts are used in registry order (Padlo -> maryam). The first account that
is not marked exhausted is selected. Its latest open conversation is reused
when (chars already exchanged + this delta pack) <= MAX_CONV_CHARS and the
conversation has fewer than MAX_ROUNDS rounds; otherwise a new conversation is
started and the static context pack is prepended. Conversations are never
reused across accounts. Pure stdlib, read-only on project files except
docs/web_hypothesis/{out/,registry.json}.
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "docs" / "web_hypothesis"
REGISTRY = WEB / "registry.json"
STATIC = WEB / "context_pack.md"
OUT = WEB / "out"

MAX_CONV_CHARS = 150_000   # ~ conservative for claude.ai usage/quality
MAX_ROUNDS = 4
DELTA_CAP = 36_000         # chars for the per-round delta
CAPS = {"plan": 16_000, "review": 9_000, "report": 7_000, "audit": 4_000}


def now():
    return dt.datetime.now().replace(microsecond=0)


def load_registry():
    if REGISTRY.exists():
        return json.loads(REGISTRY.read_text(encoding="utf-8"))
    return {"accounts": [{"name": "Padlo", "exhausted_until": None},
                         {"name": "maryam", "exhausted_until": None}],
            "conversations": []}


def save_registry(reg):
    REGISTRY.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


def split_sections(text, level):
    """Return [(title, body_including_title)] split on headers of exactly `level`."""
    pat = re.compile(r"^%s (.+)$" % ("#" * level), re.M)
    idx = [(m.start(), m.group(1)) for m in pat.finditer(text)]
    out = []
    for i, (pos, title) in enumerate(idx):
        end = idx[i + 1][0] if i + 1 < len(idx) else len(text)
        out.append((title.strip(), text[pos:end].rstrip()))
    return out


def cap(text, n, label):
    if len(text) <= n:
        return text
    return text[:n] + f"\n\n…（{label} 已截断，原长 {len(text)} 字符）\n"


def read(path):
    p = ROOT / path
    return p.read_text(encoding="utf-8") if p.exists() else ""


def plan_part(round_id):
    text = read("plan.md")
    head = "\n".join(text.splitlines()[:4])
    secs = split_sections(text, 2)
    tag = f"GS-{round_id.upper()}"
    start = next((i for i, (t, _) in enumerate(secs) if tag in t), None)
    if start is None:
        return head + f"\n\n（plan.md 中未找到 {tag} 节）"
    body = "\n\n".join(b for _, b in secs[start:])   # reviewed round + later drafts
    return head + "\n\n" + cap(body, CAPS["plan"] - len(head), "plan.md 相关节")


def _round_doc(round_id, kind):
    """Prefer the standard ``gs_<round>_<kind>.md`` path.

    A8's CPU round uses ``gs_<round>_cpu_<kind>.md``.  Fall back to it only
    when the standard file has no content, and return the real path so the
    pack can label its source and whether it is a CPU round.
    """
    candidates = (
        (f"docs/stage_sota/gs_{round_id}_{kind}.md", "标准轮"),
        (f"docs/stage_sota/gs_{round_id}_cpu_{kind}.md", "CPU 分析轮"),
    )
    for path, nature in candidates:
        text = read(path)
        if text:
            return text, path, nature
    return "", None, None


def review_part(round_id):
    text, source, nature = _round_doc(round_id, "review")
    if not text:
        return "（本轮独审文件不存在）"
    keep = [b for t, b in split_sections(text, 2)
            if t.startswith("0") or any(k in t for k in ("阻断", "下一轮", "可采信", "裁定"))]
    body = cap("\n\n".join(keep) or text, CAPS["review"], "独审摘录")
    return f"（来源：{source}；性质：{nature}）\n\n{body}"


def report_part(round_id):
    text, source, nature = _round_doc(round_id, "report")
    if not text:
        return "（本轮报告不存在）"
    keys = ("Acceptance", "supports", "Failures", "裁定", "验收", "结论")
    keep = []
    for t, b in split_sections(text, 2) + split_sections(text, 3):
        if any(k in t for k in keys):
            keep.append(b)
    body = cap("\n\n".join(dict.fromkeys(keep)) or text, CAPS["report"], "报告摘录")
    return f"（来源：{source}；性质：{nature}）\n\n{body}"


def audit_part():
    text = read("plan_audit.md")
    m = re.search(r"^## AUDIT-\d+.*?(?=^## AUDIT-|\Z)", text, re.M | re.S)
    return cap(m.group(0).strip(), CAPS["audit"], "战略审核摘录") if m else "（无）"


def pick(reg, delta_chars):
    t = now()
    for acc in reg["accounts"]:
        until = acc.get("exhausted_until")
        if until and dt.datetime.fromisoformat(until) > t:
            continue
        convs = [c for c in reg["conversations"]
                 if c["account"] == acc["name"] and c.get("open", True)]
        if convs:
            c = convs[-1]
            used = c["sent_chars"] + c["received_chars"]
            if used + delta_chars <= MAX_CONV_CHARS and len(c["rounds"]) < MAX_ROUNDS:
                return acc["name"], "reuse", c
        return acc["name"], "new", None
    return None, "none", None


def cmd_build(a):
    r = a.round.lower()
    delta = "\n\n".join([
        f"# 本轮增量包：GS-{r.upper()} 之后的机制猜想请求（{now().isoformat()}）",
        "请基于此前的项目上下文（若本对话首次出现，则见上方静态包）与以下增量，按“输出格式”完成本轮猜想。"
        "只使用这里出现的已审数字；与早先轮次冲突时以本增量为准。",
        "## A. plan.md 当前状态与本轮/后续节\n\n" + plan_part(r),
        "## B. 独立审查（Reviewer）摘录\n\n" + review_part(r),
        "## C. Coder 报告摘录\n\n" + report_part(r),
        "## D. 外部战略审核意见（供参考，可反驳）\n\n" + audit_part(),
    ])
    delta = cap(delta, DELTA_CAP, "增量包")
    reg = load_registry()
    account, mode, conv = pick(reg, len(delta))
    if mode == "none":
        print(json.dumps({"mode": "none", "reason": "all accounts exhausted"}, ensure_ascii=False))
        return 2
    text = delta if mode == "reuse" else STATIC.read_text(encoding="utf-8") + "\n\n---\n\n" + delta
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"gs_{r}_pack_{mode}.md"
    out.write_text(text, encoding="utf-8")
    print(json.dumps({"mode": mode, "account": account,
                      "conversation_url": conv["url"] if conv else None,
                      "pack_file": str(out.relative_to(ROOT)), "pack_chars": len(text),
                      "save_answer_to": f"docs/stage_sota/gs_{r}_hypotheses_web.md"},
                     ensure_ascii=False, indent=2))
    return 0


def cmd_record(a):
    reg = load_registry()
    if a.mode == "new":
        for c in reg["conversations"]:
            if c["account"] == a.account:
                c["open"] = False
        reg["conversations"].append({"account": a.account, "url": a.url, "created": now().isoformat(),
                                     "open": True, "rounds": [], "sent_chars": 0, "received_chars": 0})
    conv = [c for c in reg["conversations"] if c["account"] == a.account and c.get("open", True)][-1]
    if a.url:
        conv["url"] = a.url
    conv["rounds"].append(a.round.lower())
    conv["sent_chars"] += a.sent_chars
    conv["received_chars"] += a.received_chars
    save_registry(reg)
    print(json.dumps(conv, ensure_ascii=False, indent=2))
    return 0


def cmd_exhaust(a):
    reg = load_registry()
    for acc in reg["accounts"]:
        if acc["name"] == a.account:
            acc["exhausted_until"] = a.until
    save_registry(reg)
    return 0


def cmd_clip_set(a):
    """Own the X11 clipboard with the file text for --hold seconds (run with '&')."""
    import tkinter
    text = (ROOT / a.file).read_text(encoding="utf-8") if not Path(a.file).is_absolute() \
        else Path(a.file).read_text(encoding="utf-8")
    r = tkinter.Tk(); r.withdraw()
    r.clipboard_clear(); r.clipboard_append(text); r.update()
    print(f"clipboard set: {len(text)} chars, holding {a.hold}s", flush=True)
    r.after(a.hold * 1000, r.destroy); r.mainloop()
    return 0


def cmd_clip_get(a):
    """Write current X11 clipboard text (e.g. after clicking claude.ai 'Copy') to --out."""
    import tkinter
    r = tkinter.Tk(); r.withdraw()
    text = r.clipboard_get(); r.destroy()
    out = ROOT / a.out if not Path(a.out).is_absolute() else Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(json.dumps({"saved": str(out), "chars": len(text)}, ensure_ascii=False))
    return 0


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)
    cs = sp.add_parser("clip-set"); cs.add_argument("--file", required=True); cs.add_argument("--hold", type=int, default=300)
    cg = sp.add_parser("clip-get"); cg.add_argument("--out", required=True)
    b = sp.add_parser("build"); b.add_argument("--round", required=True)
    r = sp.add_parser("record")
    r.add_argument("--round", required=True); r.add_argument("--account", required=True)
    r.add_argument("--mode", choices=["new", "reuse"], required=True); r.add_argument("--url", default="")
    r.add_argument("--sent-chars", type=int, required=True); r.add_argument("--received-chars", type=int, required=True)
    e = sp.add_parser("exhaust"); e.add_argument("--account", required=True); e.add_argument("--until", required=True)
    sp.add_parser("status")
    a = p.parse_args()
    if a.cmd == "status":
        print(json.dumps(load_registry(), ensure_ascii=False, indent=2)); return 0
    return {"build": cmd_build, "record": cmd_record, "exhaust": cmd_exhaust,
            "clip-set": cmd_clip_set, "clip-get": cmd_clip_get}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
