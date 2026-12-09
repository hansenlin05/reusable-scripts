"""Backfill a cached page number in a Word table of contents.

Word stores the displayed page number inside a PAGEREF field. After a page
shift, the field result can be stale until Word updates the document. This
tool replaces that cached result without touching the field code itself.
"""
import argparse
import zipfile
import xml.etree.ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
Q = lambda tag: "{%s}%s" % (W, tag)

# Change these defaults or pass the same names on the command line.
SRC = "input.docx"
DST = "output.docx"
TITLE = "Heading to update"
PAGE = "1"

ET.register_namespace("w", W)


def para_text(para):
    return "".join(node.text or "" for node in para.iter(Q("t")))


def has_page_ref(para):
    return any("PAGEREF" in (node.text or "") for node in para.iter(Q("instrText")))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--dst", default=DST)
    ap.add_argument("--title", default=TITLE)
    ap.add_argument("--page", default=PAGE)
    args = ap.parse_args()

    with zipfile.ZipFile(args.src) as z:
        document = z.read("word/document.xml")
        other_parts = {n: z.read(n) for n in z.namelist() if n != "word/document.xml"}

    root = ET.fromstring(document)
    hits = 0
    for para in root.iter(Q("p")):
        text = para_text(para).strip()
        if not text.startswith(args.title) or not has_page_ref(para):
            continue
        nodes = [n for n in para.iter(Q("t")) if (n.text or "").strip()]
        if not nodes:
            raise ValueError("TOC entry has no text node: " + text)
        nodes[-1].text = args.page
        hits += 1

    if hits != 1:
        raise ValueError("expected 1 matching PAGEREF entry, got %d" % hits)
    print("OK %s -> page %s" % (args.title, args.page))

    new_document = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    with zipfile.ZipFile(args.dst, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in other_parts.items():
            out.writestr(name, data)
        out.writestr("word/document.xml", new_document)
    print("written: " + args.dst)


if __name__ == "__main__":
    main()
