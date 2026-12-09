"""Run-aware text replacement in a .docx file.

Edits are listed in a JSON file. Each edit must hit the expected number of
times before the output file is written. Paragraph edits keep the formatting
of the first text run. Run edits keep the formatting of the whole run, which
matters for equations and other mixed-format lines.
"""
import argparse
import json
import zipfile
import xml.etree.ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
Q = lambda tag: "{%s}%s" % (W, tag)
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"

# Change these defaults or pass the same names on the command line.
SRC = "input.docx"
DST = "output.docx"
EDITS_FILE = "edits.json"

ET.register_namespace("w", W)


def para_text(para):
    return "".join(node.text or "" for node in para.iter(Q("t")))


def set_para_text(para, new_text):
    runs = [r for r in para.findall(Q("r")) if r.find(Q("t")) is not None]
    if not runs:
        raise ValueError("paragraph has no text run")
    first = runs[0]
    nodes = list(first.findall(Q("t")))
    nodes[0].text = new_text
    nodes[0].set(XML_SPACE, "preserve")
    for node in nodes[1:]:
        node.text = ""
    for run in runs[1:]:
        for node in run.findall(Q("t")):
            node.text = ""


def replace_in_runs(para, old, new):
    for node in para.iter(Q("t")):
        if node.text and old in node.text:
            node.text = node.text.replace(old, new)
            return True
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--dst", default=DST)
    ap.add_argument("--edits", default=EDITS_FILE)
    args = ap.parse_args()

    with open(args.edits, encoding="utf-8") as f:
        edits = json.load(f)

    with zipfile.ZipFile(args.src) as z:
        document = z.read("word/document.xml")
        other_parts = {n: z.read(n) for n in z.namelist() if n != "word/document.xml"}

    root = ET.fromstring(document)
    paras = list(root.iter(Q("p")))

    for item in edits:
        label = item["label"]
        old = item["old"]
        new = item["new"]
        expected = int(item.get("expected", 1))
        mode = item.get("mode", "paragraph")
        hits = 0

        for para in paras:
            text = para_text(para)
            if old not in text:
                continue
            if mode == "run":
                if not replace_in_runs(para, old, new):
                    raise ValueError(label + ": phrase spans several runs; use paragraph mode")
                if old in para_text(para):
                    raise ValueError(label + ": old phrase still present in the paragraph")
            elif mode == "paragraph":
                set_para_text(para, text.replace(old, new))
            else:
                raise ValueError(label + ": unknown mode " + mode)
            hits += 1

        if hits != expected:
            raise ValueError(label + ": expected %d hit(s), got %d" % (expected, hits))
        print("OK %s (%d)" % (label, hits))

    new_document = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    with zipfile.ZipFile(args.dst, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in other_parts.items():
            out.writestr(name, data)
        out.writestr("word/document.xml", new_document)
    print("written: " + args.dst)


if __name__ == "__main__":
    main()
