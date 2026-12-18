"""Render-risk scan for Office deliverables.

Automates the checks behind the "rendering" pitfall family (the highest-frequency
group in the pitfalls index): structural features of a DOCX/PPTX that look fine
in XML but break or degrade when the file is actually rendered. This scan is a
sentinel, not a replacement for opening the rendered output.

Checks (DOCX word/document.xml, PPTX slide XML):
- Math runs (m:oMath) that are not wrapped in m:oMathPara: certain Word
  builds render these as broken equations.
- Generation-residue markers left in text: timestamp placeholders,
  TODO/FIXME/PLACEHOLDER/Lorem tokens.
- Missing section properties (w:sectPr) in a DOCX body.

Exit codes: 0 = clean, 1 = findings, 2 = nothing scannable.
"""
import argparse
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"

RESIDUE = re.compile(
    r"_YYMMDDHHMMSS|TODO\b|FIXME\b|PLACEHOLDER\b|Lorem ipsum", re.IGNORECASE
)


def findings_for_xml(name, data):
    """Return a list of finding strings for one OOXML part."""
    out = []
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        return ["{}: XML parse error: {}".format(name, exc)]
    if name.endswith("document.xml"):
        for omath in root.iter("{%s}oMath" % M):
            # A bare m:oMath is legal inline math, but the recorded failure
            # mode is a display equation that lost its m:oMathPara wrapper.
            parent_map = {child: parent for parent in root.iter() for child in parent}
            parent = parent_map.get(omath)
            if parent is not None and not parent.tag.endswith("}oMathPara"):
                out.append(
                    "{}: m:oMath without m:oMathPara wrapper (render risk)".format(name)
                )
                break
        if root.find(".//{%s}sectPr" % W) is None:
            out.append("{}: no w:sectPr in body (layout may collapse)".format(name))
    texts = [node.text or "" for node in root.iter() if node.tag.endswith("}t")]
    joined = "\n".join(texts)
    hit = RESIDUE.search(joined)
    if hit:
        out.append("{}: generation-residue token {!r}".format(name, hit.group(0)))
    return out


def scan_office(path):
    """Scan one .docx/.pptx file, return findings."""
    found = []
    with zipfile.ZipFile(path) as archive:
        for entry in archive.namelist():
            if not (
                entry.startswith("word/document.xml")
                or entry.startswith("ppt/slides/slide")
            ) or not entry.endswith(".xml"):
                continue
            found.extend(findings_for_xml("{} :: {}".format(path, entry), archive.read(entry)))
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", nargs="+", help="office files or directories to scan")
    args = parser.parse_args()

    files = []
    for target in args.targets:
        import os
        if os.path.isfile(target) and target.lower().endswith((".docx", ".pptx")):
            files.append(target)
        elif os.path.isdir(target):
            for base, _, names in os.walk(target):
                files.extend(
                    os.path.join(base, n)
                    for n in sorted(names)
                    if n.lower().endswith((".docx", ".pptx"))
                )
    files = sorted(set(files))
    if not files:
        print("SKIP render-risk: no .docx/.pptx found in the given targets")
        return 2

    findings = []
    for path in files:
        try:
            findings.extend(scan_office(path))
        except zipfile.BadZipFile:
            findings.append("{}: not a valid OOXML zip".format(path))

    for finding in findings:
        print("FIND  " + finding)
    if findings:
        print("{} finding(s) in {} file(s); verify in rendered output".format(len(findings), len(files)))
        return 1
    print("PASS  render-risk: {} file(s) scanned, no structural render risks".format(len(files)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
