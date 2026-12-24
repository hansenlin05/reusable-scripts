#!/usr/bin/env python3
"""Role-scoped assertion library for printable and derived deliverables.

Design rules:
- Required terms come from each document's own role, never from a sibling file.
- Forbidden terms hold only retired or forbidden wording; overlap with any
  required term is a configuration error, not a failed artifact.
- Last-page character thresholds are per role, so a normal pagination tail is
  not mistaken for a blank page.
- Shape contract fields (page target, font floor, density floor) are explicit.

Usage:
  python assert_lib.py --role compact_itinerary --pdf path/to.pdf \
      --required "term1,term2" --forbidden "old1,old2"
  python assert_lib.py --role template --md a.md --docx a.docx
"""
import argparse
import json
import re
import sys
from pathlib import Path

# Shape contracts by document role. Thresholds are defaults and can be overridden.
PROFILES = {
    "compact_itinerary": {"min_font_pt": 8.5, "target_pages": (2, 2), "min_last_page_chars": 600},
    "detailed_itinerary": {"min_font_pt": 8.5, "target_pages": None, "min_last_page_chars": 80},
    "packing_list": {"min_font_pt": 8.5, "target_pages": None, "min_last_page_chars": 80},
    "safety_card": {"min_font_pt": 8.0, "target_pages": None, "min_last_page_chars": 400},
    "sop": {"min_font_pt": 8.0, "target_pages": None, "min_last_page_chars": 80},
    "template": {"min_font_pt": 8.0, "target_pages": None, "min_last_page_chars": 80},
}

# High-confidence revision traces only. Narrow this list if a role legitimately uses one.
DEFAULT_FORBIDDEN = ("本轮改了什么", "不再采用", "现口径", "旧记录", "生成口径")


def build_profile(role, required=(), forbidden=(), target_pages=None,
                  min_last_page_chars=None, min_font_pt=None):
    """Validate a role-scoped assertion profile and return it as a dict."""
    if role not in PROFILES:
        raise ValueError("unknown role: {} (known: {})".format(role, ", ".join(sorted(PROFILES))))
    profile = dict(PROFILES[role])
    profile["role"] = role
    profile["required"] = [str(x).strip() for x in required if str(x).strip()]
    profile["forbidden"] = [str(x).strip() for x in forbidden if str(x).strip()]
    if target_pages is not None:
        profile["target_pages"] = tuple(target_pages)
    if min_last_page_chars is not None:
        profile["min_last_page_chars"] = int(min_last_page_chars)
    if min_font_pt is not None:
        profile["min_font_pt"] = float(min_font_pt)

    # Guard against self-inflicted failures from copied assertion sets.
    for req in profile["required"]:
        for bad in profile["forbidden"]:
            if req in bad or bad in req:
                raise ValueError(
                    "assertion config error: forbidden '{}' overlaps required '{}'".format(bad, req)
                )
    return profile


def check_text(text, profile):
    """Check required and forbidden terms against extracted text."""
    errors = []
    for req in profile["required"]:
        if req not in text:
            errors.append("MISSING required: " + req)
    for bad in profile["forbidden"]:
        if bad in text:
            errors.append("FOUND forbidden: " + bad)
    return errors


def check_pdf(pdf_path, profile):
    """Check rendered PDF layer: page count, per-page text, A4 size, thresholds."""
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    pages = list(reader.pages)
    counts = [len((p.extract_text() or "").strip()) for p in pages]
    text = "\n".join(p.extract_text() or "" for p in pages)
    errors = check_text(text, profile)

    if not pages:
        errors.append("PDF has no pages")
    else:
        bounds = profile["target_pages"]
        if bounds and not (bounds[0] <= len(pages) <= bounds[1]):
            errors.append("page count {} outside target {}".format(len(pages), bounds))
        if counts and counts[-1] < profile["min_last_page_chars"]:
            errors.append(
                "last page {} chars below role floor {}".format(
                    counts[-1], profile["min_last_page_chars"]
                )
            )
        for idx, page in enumerate(pages, 1):
            box = page.mediabox
            w, h = float(box.width), float(box.height)
            if not (abs(w - 595.28) <= 4 and abs(h - 841.89) <= 4):
                errors.append("page {} not A4: {:.1f}x{:.1f} pt".format(idx, w, h))
            if counts[idx - 1] == 0:
                errors.append("page {} is empty".format(idx))

    stats = {"pages": len(pages), "page_chars": counts, "total_chars": sum(counts)}
    return errors, stats


def md_parity_lines(md_text):
    """Normalize Markdown source lines to expected DOCX paragraph text."""
    out = []
    for line in md_text.splitlines():
        s = line.strip()
        if not s or s in ("---", "***", "___"):
            continue
        if s.startswith(">"):
            continue
        s = re.sub(r"^#{1,6}\s+", "", s)
        s = re.sub(r"^[-*]\s+\[[ xX]\]\s+", "", s)
        s = re.sub(r"^[-*]\s+", "", s)
        s = re.sub(r"^\d+\.\s+", "", s)
        s = s.replace("**", "").replace("☑", "").replace("☐", "")
        if s:
            out.append(s)
    return out


def docx_paragraph_texts(docx_path):
    from docx import Document

    doc = Document(str(docx_path))
    return [p.text.strip() for p in doc.paragraphs if p.text.strip()]


def check_docx_parity(md_path, docx_path):
    """Check that every content line of the MD source survives in the DOCX."""
    expected = md_parity_lines(Path(md_path).read_text(encoding="utf-8"))
    actual = docx_paragraph_texts(docx_path)
    actual_join = "\n".join(actual)
    missing = [line for line in expected if line not in actual_join]
    return missing, {"expected_lines": len(expected), "docx_paragraphs": len(actual)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", required=True, choices=sorted(PROFILES))
    parser.add_argument("--pdf", help="rendered PDF to check")
    parser.add_argument("--md", help="Markdown source for parity check")
    parser.add_argument("--docx", help="generated DOCX for parity check")
    parser.add_argument("--required", default="", help="comma-separated required terms")
    parser.add_argument("--forbidden", default="", help="comma-separated forbidden terms")
    parser.add_argument("--use-default-forbidden", action="store_true")
    parser.add_argument("--target-pages", help="min:max, overriding the role default")
    parser.add_argument("--min-last-page-chars", type=int)
    parser.add_argument("--min-font-pt", type=float)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    forbidden = list(DEFAULT_FORBIDDEN) if args.use_default_forbidden else []
    forbidden += [x for x in args.forbidden.split(",") if x.strip()]
    target_pages = None
    if args.target_pages:
        a, b = args.target_pages.split(":")
        target_pages = (int(a), int(b))

    try:
        profile = build_profile(
            args.role,
            required=[x for x in args.required.split(",") if x.strip()],
            forbidden=forbidden,
            target_pages=target_pages,
            min_last_page_chars=args.min_last_page_chars,
            min_font_pt=args.min_font_pt,
        )
    except ValueError as exc:
        print("CONFIG ERROR: " + str(exc))
        return 1

    errors = []
    stats = {}
    if args.pdf:
        pdf_errors, stats = check_pdf(args.pdf, profile)
        errors.extend(pdf_errors)
    if args.md and args.docx:
        missing, parity = check_docx_parity(args.md, args.docx)
        stats["parity"] = parity
        errors.extend("PARITY missing: " + line[:80] for line in missing)
    if not args.pdf and not (args.md and args.docx):
        print("CONFIG ERROR: provide --pdf or both --md and --docx")
        return 1

    result = {"role": args.role, "ok": not errors, "errors": errors, "stats": stats}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for err in errors:
            print("FAIL " + err)
        if not errors:
            print("PASS {} {}".format(args.role, json.dumps(stats, ensure_ascii=False)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
