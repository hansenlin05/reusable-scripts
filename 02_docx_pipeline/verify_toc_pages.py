"""Check cached Word page numbers against a rendered PDF.

Reads table-of-contents and list entries from a .docx and checks each cached
page number against the first matching heading in a rendered PDF. The front
matter often uses roman numerals, so the PDF page offset must be stated.
Text extraction can split hyphenated words or glue a title to its page
number. Those cases are reported as skips, not silently counted as matches.
"""
import argparse
import re
import zipfile
import xml.etree.ElementTree as ET

try:
    from pypdf import PdfReader
except ImportError:
    from PyPDF2 import PdfReader

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
Q = lambda tag: "{%s}%s" % (W, tag)

# Change these defaults or pass the same names on the command line.
DOCX = "input.docx"
PDF = "input.pdf"
OFFSET = 0
START_PHYSICAL = 1


def para_text(para):
    return "".join(node.text or "" for node in para.iter(Q("t")))


def parse_entries(root):
    toc, lists = [], []
    in_list = False
    for para in root.iter(Q("p")):
        text = para_text(para).strip()
        if not text:
            continue
        raw = ET.tostring(para, encoding="unicode")
        match = re.match(r"^(.*?)[\t ]*(\d+)$", text)
        if "PAGEREF" in raw and match:
            toc.append((match.group(1).strip(), int(match.group(2))))
        if text == "List of Tables" or text == "List of Figures":
            in_list = True
            continue
        if in_list and text.startswith("1 Introduction"):
            in_list = False
        if in_list and match and len(match.group(1).strip()) > 5:
            lists.append((match.group(1).strip(), int(match.group(2))))
    return toc, lists


def normalise(text):
    text = re.sub(r"\s+", "", text)
    return text.lower().replace("\u2010", "-")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--docx", default=DOCX)
    ap.add_argument("--pdf", default=PDF)
    ap.add_argument("--offset", type=int, default=OFFSET,
                    help="front-matter pages; displayed page = physical page - offset")
    ap.add_argument("--start", type=int, default=START_PHYSICAL,
                    help="first physical page to search, 1-based")
    args = ap.parse_args()

    with zipfile.ZipFile(args.docx) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    toc, lists = parse_entries(root)

    reader = PdfReader(args.pdf)
    pages = [normalise(p.extract_text() or "") for p in reader.pages]

    mismatches = 0
    for tag, entries in (("TOC", toc), ("LIST", lists)):
        for title, cached in entries:
            key = normalise(title)[:40]
            found = next((i for i in range(args.start, len(pages) + 1)
                          if key in pages[i - 1]), None)
            if found is None:
                print("SKIP %s %r cached %d" % (tag, title, cached))
                continue
            displayed = found - args.offset
            ok = displayed == cached
            if not ok:
                mismatches += 1
            print("%s %s %r cached %d actual %d" %
                  ("OK  " if ok else "DIFF", tag, title, cached, displayed))
    print("---")
    print("entries %d, mismatch %d" % (len(toc) + len(lists), mismatches))


if __name__ == "__main__":
    main()
