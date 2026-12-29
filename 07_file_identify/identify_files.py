#!/usr/bin/env python3
"""identify_files.py - identify what files contain, propose rename candidates.

Read-only tool. For every file under the target paths it collects cheap
evidence (metadata first, text layer second, OCR flag when no text layer),
finds content duplicates by SHA-256, and writes a Markdown report with a
rename suggestion per file. It never renames or moves anything itself.

Evidence tiers (cheapest first):
1. extension, size, mtime (always)
2. PDF: pypdf metadata (title, producer, pages, creation date); Office
   (docx/xlsx/pptx): docProps/core.xml via stdlib zipfile; txt/md: first line
3. PDF text layer: first page text head. Empty text layer => "ocr-candidate"
   flag; OCR itself is out of scope here.

Token discipline: the report is written to a file; only the report is read
back, and per-file evidence is truncated so a directory audit stays small.

Usage:
  python identify_files.py <target> [more targets...] --out report.md
Options:
  --head N        chars of first-page text kept per file (default 400)
  --no-dups       skip the SHA-256 duplicate scan
"""

import argparse
import datetime
import hashlib
import io
import os
import re
import sys
import zipfile
from xml.etree import ElementTree

try:
    from pypdf import PdfReader
except ImportError:  # pypdf is optional; PDFs then fall back to metadata-less
    PdfReader = None

OFFICE_EXTS = {".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".pptm"}
TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".py", ".r", ".do", ".log"}
SKIP_DIRS = {".workbuddy", ".git", "__pycache__"}


def iter_files(targets):
    for target in targets:
        if os.path.isfile(target):
            yield target
            continue
        for root, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in sorted(files):
                yield os.path.join(root, name)


def iso_date(value):
    if not value:
        return ""
    match = re.search(r"(\d{4})[-/:]?(\d{2})[-/:]?(\d{2})", str(value))
    if not match:
        return ""
    year, month, day = match.groups()
    try:
        datetime.date(int(year), int(month), int(day))
    except ValueError:
        return ""
    return f"{year}-{month}-{day}"


def ascii_slug(text, limit=40):
    text = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
    return text[:limit].strip("_")


def first_words(text, limit=6):
    words = re.findall(r"[A-Za-z][A-Za-z0-9'/&-]{2,}", text or "")
    seen, kept = set(), []
    for word in words:
        key = word.lower()
        if key in seen:
            continue
        seen.add(key)
        kept.append(word)
        if len(kept) >= limit:
            break
    return " ".join(kept)


def pdf_evidence(path, head):
    if PdfReader is None:
        return "", "", ["pypdf missing"]
    flags = []
    try:
        reader = PdfReader(path)
        meta = reader.metadata or {}
        title = str(meta.get("/Title") or "")
        producer = str(meta.get("/Producer") or "")
        created = iso_date(meta.get("/CreationDate") or "")
        pages = len(reader.pages)
        text = ""
        for page in reader.pages[:2]:
            text = page.extract_text() or ""
            if text.strip():
                break
        snippet = re.sub(r"\s+", " ", text).strip()
        if not snippet:
            flags.append("ocr-candidate: no text layer")
        evidence = f"title={title!r} producer={producer!r} pages={pages}"
        if created:
            evidence += f" created={created}"
        if snippet:
            evidence += f" text[0:{head}]={snippet[:head]!r}"
        descriptor = title.strip() or first_words(snippet)
        return evidence, iso_date(created) or "", [descriptor, *flags]
    except Exception as exc:
        return f"pypdf error: {exc}", "", ["unreadable-pdf"]


def office_evidence(path):
    try:
        with zipfile.ZipFile(path) as archive:
            payload = archive.read("docProps/core.xml")
        root = ElementTree.fromstring(payload)
        ns = {"cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
              "dc": "http://purl.org/dc/elements/1.1/"}
        title = (root.findtext("dc:title", default_scope=ns) or "").strip()
        creator = (root.findtext("dc:creator", default_scope=ns) or "").strip()
        created = iso_date(root.findtext("dcterms:created", default_scope=ns))
        evidence = f"title={title!r} creator={creator!r}"
        if created:
            evidence += f" created={created}"
        return evidence, created, [title.strip() or creator.strip()]
    except Exception as exc:
        return f"zip error: {exc}", "", []


def text_evidence(path, head):
    try:
        with io.open(path, "r", encoding="utf-8", errors="replace") as handle:
            snippet = re.sub(r"\s+", " ", handle.read(head * 4)).strip()
        return f"head={snippet[:head]!r}", "", [first_words(snippet)]
    except Exception as exc:
        return f"read error: {exc}", "", []


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("targets", nargs="+", help="files or directories to audit")
    parser.add_argument("--out", required=True, help="report path (Markdown)")
    parser.add_argument("--head", type=int, default=400)
    parser.add_argument("--no-dups", action="store_true")
    args = parser.parse_args()

    rows, hashes = [], {}
    for path in iter_files(args.targets):
        ext = os.path.splitext(path)[1].lower()
        stat = os.stat(path)
        mtime = datetime.date.fromtimestamp(stat.st_mtime).isoformat()
        size = stat.st_size
        if ext == ".pdf":
            evidence, created, parts = pdf_evidence(path, args.head)
        elif ext in OFFICE_EXTS:
            evidence, created, parts = office_evidence(path)
        elif ext in TEXT_EXTS:
            evidence, created, parts = text_evidence(path, args.head)
        else:
            evidence, created, parts = "", "", []
        flags = [p for p in parts if p.endswith(")") or ":" in p or p in
                 ("ocr-candidate: no text layer", "unreadable-pdf", "pypdf missing")]
        descriptor = next((p for p in parts if p and p not in flags), "")
        date = created or mtime
        stem = ascii_slug(descriptor)
        suggestion = f"{date}_{stem}{ext}" if stem else "(keep - no descriptor)"
        if re.match(r"\d{4}-\d{2}-\d{2}", os.path.basename(path)):
            suggestion = "(already ISO-dated)"
        if not args.no_dups:
            hashes.setdefault(sha256_of(path), []).append(path)
        rows.append((path, size, mtime, evidence, flags, suggestion))

    lines = ["# 改名识别报告（identify_files.py，只读审计）", "",
             f"- 审计时间：{datetime.datetime.now().isoformat(timespec='seconds')}",
             f"- 目标：{', '.join(args.targets)}", f"- 文件数：{len(rows)}", ""]
    for path, size, mtime, evidence, flags, suggestion in rows:
        flag_text = f" ⚠{';'.join(flags)}" if flags else ""
        lines.append(f"## {path}")
        lines.append(f"- size={size}B mtime={mtime}")
        lines.append(f"- evidence: {evidence or '(none)'}{flag_text}")
        lines.append(f"- 建议: {suggestion}")
        lines.append("")
    dup_groups = [paths for paths in hashes.values() if len(paths) > 1]
    if dup_groups:
        lines.append("## SHA-256 重复组")
        for group in dup_groups:
            lines.append("- " + " == ".join(group))
        lines.append("")

    with io.open(args.out, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    dup_count = sum(len(g) - 1 for g in dup_groups)
    ocr_count = sum(1 for r in rows if "ocr-candidate: no text layer" in r[4])
    print(f"files={len(rows)} dup_extra={dup_count} ocr_candidates={ocr_count} report={args.out}")


if __name__ == "__main__":
    sys.exit(main())
