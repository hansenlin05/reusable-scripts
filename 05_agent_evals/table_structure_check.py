"""Structural checks for DOCX tables.

Automates the "table layer" pitfall family (third-highest frequency): table
edits that survive in XML but produce wrong output when rendered — rows whose
logical width no longer matches the declared grid, tables that lost their
border definition, and fully empty tables left behind by a cleanup pass.

Checks per w:tbl in word/document.xml:
- Logical cell count per row (counting gridSpan) equals the tblGrid column
  count. A mismatch renders as a jagged table.
- Every table carries a w:tblBorders definition; borderless tables silently
  differ from the surrounding document.
- No table is completely empty.

Exit codes: 0 = clean, 1 = findings, 2 = nothing scannable.
"""
import argparse
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def logical_cells(row):
    """Count cells in a row, weighting gridSpan merges."""
    total = 0
    for cell in row.findall("{%s}tc" % W):
        span = cell.find(".//{%s}gridSpan" % W)
        width = int(span.get("{%s}val" % W)) if span is not None else 1
        total += width
    return total


def check_document(docx_path):
    """Return a list of finding strings for one DOCX."""
    findings = []
    with zipfile.ZipFile(docx_path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    for index, table in enumerate(root.iter("{%s}tbl" % W), start=1):
        grid = table.find("{%s}tblGrid" % W)
        columns = len(grid.findall("{%s}gridCol" % W)) if grid is not None else -1
        if columns < 0:
            findings.append("{}: table #{} has no tblGrid".format(docx_path, index))
        rows = table.findall("{%s}tr" % W)
        if not rows:
            findings.append("{}: table #{} is empty".format(docx_path, index))
            continue
        for row_no, row in enumerate(rows, start=1):
            cells = logical_cells(row)
            if columns >= 0 and cells != columns:
                findings.append(
                    "{}: table #{} row {} spans {} logical cells but grid declares {}".format(
                        docx_path, index, row_no, cells, columns
                    )
                )
        if table.find(".//{%s}tblBorders" % W) is None:
            findings.append(
                "{}: table #{} has no tblBorders definition (renders borderless)".format(
                    docx_path, index
                )
            )
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="+", help="DOCX files or directories")
    args = parser.parse_args()

    files = []
    for target in args.targets:
        if os.path.isfile(target) and target.lower().endswith(".docx"):
            files.append(target)
        elif os.path.isdir(target):
            for base, _, names in os.walk(target):
                files.extend(
                    os.path.join(base, n)
                    for n in sorted(names)
                    if n.lower().endswith(".docx")
                )
    files = sorted(set(files))
    if not files:
        print("SKIP table-structure: no .docx found in the given targets")
        return 2

    findings = []
    for path in files:
        try:
            findings.extend(check_document(path))
        except (zipfile.BadZipFile, ET.ParseError, KeyError) as exc:
            findings.append("{}: unreadable DOCX ({})".format(path, type(exc).__name__))

    for finding in findings:
        print("FIND  " + finding)
    if findings:
        print("{} finding(s) in {} file(s)".format(len(findings), len(files)))
        return 1
    print("PASS  table-structure: {} file(s) scanned, tables consistent".format(len(files)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
