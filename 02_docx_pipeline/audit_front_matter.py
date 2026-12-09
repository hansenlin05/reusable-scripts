#!/usr/bin/env python3
"""Report front-matter indentation, alignment, spacing, and unfilled placeholders."""

import argparse
import re
import zipfile
import xml.etree.ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
PLACEHOLDER = re.compile(r'\[(?:to be supplied|insert|TODO|TBD)[^\]]*\]', re.I)


def ptext(p):
    return ''.join((t.text or '') for t in p.iter(W + 't')).strip()


def attrs(node):
    return {k.split('}')[1]: v for k, v in node.attrib.items()} if node is not None else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--docx', required=True)
    ap.add_argument('--body-heading', default='1 Introduction')
    args = ap.parse_args()

    with zipfile.ZipFile(args.docx) as z:
        root = ET.fromstring(z.read('word/document.xml'))

    paras = list(root.iter(W + 'p'))
    end = next((i for i, p in enumerate(paras) if ptext(p) == args.body_heading), len(paras))

    for i, p in enumerate(paras[:end], 1):
        text = ptext(p)
        if not text:
            continue
        pr = p.find(W + 'pPr')
        st = pr.find(W + 'pStyle') if pr is not None else None
        ind = pr.find(W + 'ind') if pr is not None else None
        jc = pr.find(W + 'jc') if pr is not None else None
        sp = pr.find(W + 'spacing') if pr is not None else None
        flags = []
        if PLACEHOLDER.search(text):
            flags.append('PLACEHOLDER')
        if ind is not None and attrs(ind).get('firstLine') not in (None, '0'):
            flags.append('firstLine=' + attrs(ind)['firstLine'])
        if ind is not None and attrs(ind).get('left'):
            flags.append('left=' + attrs(ind)['left'])
        print('%3d  style=%-20s jc=%-7s %-28s %s' % (
            i, st.get(W + 'val') if st is not None else '-',
            jc.get(W + 'val') if jc is not None else '-',
            ' '.join(flags), text[:60]))


if __name__ == '__main__':
    main()
