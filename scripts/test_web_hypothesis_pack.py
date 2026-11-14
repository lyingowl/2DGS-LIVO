#!/usr/bin/env python3
"""Path-selection tests for scripts/build_web_hypothesis_pack.py.

Covers only the document wiring:
  * a standard round prefers gs_<r>_report.md / gs_<r>_review.md;
  * an A8-style CPU round falls back to gs_<r>_cpu_report.md /
    gs_<r>_cpu_review.md;
  * the emitted excerpt names the real source path and whether it is a
    standard or CPU round;
  * missing documents keep the previous markers.

Uses a temporary docs tree, so it does not read or rewrite any real report,
review, plan, or registry conversation.  No browser, GPU, training, rendering
or hashing.
"""
import importlib.util
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOD_PATH = ROOT / "scripts" / "build_web_hypothesis_pack.py"


def load_module():
    spec = importlib.util.spec_from_file_location(
        "build_web_hypothesis_pack_test", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def check(name, ok, detail):
    print(("[PASS] " if ok else "[FAIL] ") + name + " " + repr(detail))
    return bool(ok)


def main():
    mod = load_module()
    results = []
    with tempfile.TemporaryDirectory(prefix="web_pack_paths_") as td:
        temp_root = Path(td)
        docs = temp_root / "docs" / "stage_sota"
        mod.ROOT = temp_root

        # Standard round a7: both paths exist; the standard one must win.
        write(docs / "gs_a7_report.md",
              "# Standard A7 report\n\n## 0. 结论\nSTANDARD_A7_REPORT_BODY\n")
        write(docs / "gs_a7_review.md",
              "# Standard A7 review\n\n## 0. 裁定摘要\nSTANDARD_A7_REVIEW_BODY\n")
        write(docs / "gs_a7_cpu_report.md",
              "# CPU A7 report\n\n## 0. 结论\nA7_CPU_MUST_NOT_WIN\n")
        write(docs / "gs_a7_cpu_review.md",
              "# CPU A7 review\n\n## 0. 裁定摘要\nA7_CPU_REVIEW_MUST_NOT_WIN\n")

        rep = mod.report_part("a7")
        rev = mod.review_part("a7")
        results.append(check(
            "standard_report_preferred",
            "来源：docs/stage_sota/gs_a7_report.md" in rep
            and "性质：标准轮" in rep
            and "STANDARD_A7_REPORT_BODY" in rep
            and "A7_CPU_MUST_NOT_WIN" not in rep,
            rep[:120]))
        results.append(check(
            "standard_review_preferred",
            "来源：docs/stage_sota/gs_a7_review.md" in rev
            and "性质：标准轮" in rev
            and "STANDARD_A7_REVIEW_BODY" in rev
            and "A7_CPU_REVIEW_MUST_NOT_WIN" not in rev,
            rev[:120]))

        # A8 CPU-only round: no standard gs_a8_* file exists.
        write(docs / "gs_a8_cpu_report.md",
              "# A8 CPU report\n\n## 0. 结论\nA8_CPU_REPORT_BODY\n")
        write(docs / "gs_a8_cpu_review.md",
              "# A8 CPU review\n\n## 0. 裁定摘要\nA8_CPU_REVIEW_BODY\n")

        rep = mod.report_part("a8")
        rev = mod.review_part("a8")
        results.append(check(
            "a8_cpu_report_selected",
            "来源：docs/stage_sota/gs_a8_cpu_report.md" in rep
            and "性质：CPU 分析轮" in rep
            and "A8_CPU_REPORT_BODY" in rep,
            rep[:120]))
        results.append(check(
            "a8_cpu_review_selected",
            "来源：docs/stage_sota/gs_a8_cpu_review.md" in rev
            and "性质：CPU 分析轮" in rev
            and "A8_CPU_REVIEW_BODY" in rev,
            rev[:120]))

        # Missing documents retain the previous markers.
        results.append(check(
            "missing_markers_unchanged",
            mod.report_part("a99") == "（本轮报告不存在）"
            and mod.review_part("a99") == "（本轮独审文件不存在）",
            [mod.report_part("a99"), mod.review_part("a99")]))

    # Presence only: do not read the in-progress A8 CPU review here.
    actual_std = [
        ROOT / "docs/stage_sota/gs_a7_report.md",
        ROOT / "docs/stage_sota/gs_a7_review.md",
    ]
    actual_cpu = [
        ROOT / "docs/stage_sota/gs_a8_cpu_report.md",
        ROOT / "docs/stage_sota/gs_a8_cpu_review.md",
    ]
    results.append(check(
        "actual_standard_files_exist",
        all(p.exists() for p in actual_std),
        [str(p) for p in actual_std]))
    results.append(check(
        "actual_a8_cpu_files_exist",
        all(p.exists() for p in actual_cpu),
        [str(p) for p in actual_cpu]))

    failed = sum(1 for ok in results if not ok)
    print('{"n": %d, "failed": %d}' % (len(results), failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
