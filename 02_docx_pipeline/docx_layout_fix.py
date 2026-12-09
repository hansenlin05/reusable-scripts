#!/usr/bin/env python3
"""Apply checked style spacing and paragraph alignment fixes to a Word file."""

import argparse
import json
import zipfile
import xml.etree.ElementTree as ET

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def load_parts(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def save_parts(path, parts):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)


def ptext(p):
    return ''.join((t.text or '') for t in p.iter(W + 't')).strip()


def pstyle(p):
    pr = p.find(W + 'pPr')
    if pr is None:
        return None
    st = pr.find(W + 'pStyle')
    return st.get(W + 'val') if st is not None else None


def ensure_ppr(p):
    pr = p.find(W + 'pPr')
    if pr is None:
        pr = ET.Element(W + 'pPr')
        p.insert(0, pr)
    return pr


def matches(p, rule):
    text = ptext(p)
    if not text.startswith(rule.get('prefix', '')):
        return False
    if 'style' in rule and pstyle(p) != rule['style']:
        return False
    if rule.get('not_ends_digit') and text[-1:].isdigit():
        return False
    if 'require_suffix' in rule and not text.endswith(rule['require_suffix']):
        return False
    if rule.get('require_pageref'):
        instr = ''.join((t.text or '') for t in p.iter(W + 'instrText'))
        if 'PAGEREF' not in instr:
            return False
    return True


def apply_styles(parts, changes):
    root = ET.fromstring(parts['word/styles.xml'])
    for change in changes:
        hits = 0
        for s in root.findall(W + 'style'):
            if s.get(W + 'styleId') != change['style']:
                continue
            sp = s.find(W + 'pPr').find(W + 'spacing')
            assert sp is not None, 'style has no spacing: %s' % change['style']
            assert sp.get(W + 'line') == change['from'], 'unexpected line value in %s: %r' % (
                change['style'], sp.get(W + 'line'))
            sp.set(W + 'line', change['to'])
            hits += 1
        assert hits == 1, 'style hits %d: %s' % (hits, change['style'])
        print('OK style %s line %s -> %s' % (change['style'], change['from'], change['to']))
    parts['word/styles.xml'] = ET.tostring(root, encoding='utf-8', xml_declaration=True)


def apply_paragraphs(parts, align_rules, line_rules):
    root = ET.fromstring(parts['word/document.xml'])
    paras = list(root.iter(W + 'p'))

    for rule in align_rules:
        found = [p for p in paras if matches(p, rule)]
        assert len(found) == rule.get('expected', 1), 'align hits %d for %r' % (
            len(found), rule.get('prefix'))
        for p in found:
            pr = ensure_ppr(p)
            for child in list(pr):
                if child.tag in (W + 'ind', W + 'jc'):
                    pr.remove(child)
            ind = ET.SubElement(pr, W + 'ind')
            ind.set(W + 'firstLine', rule.get('firstLine', '0'))
            jc = ET.SubElement(pr, W + 'jc')
            jc.set(W + 'val', rule.get('jc', 'left'))
        print('OK align %r (%d)' % (rule.get('prefix')[:40], len(found)))

    for rule in line_rules:
        found = [p for p in paras if matches(p, rule)]
        assert len(found) == rule.get('expected', 1), 'line hits %d for %r' % (
            len(found), rule.get('prefix'))
        for p in found:
            pr = ensure_ppr(p)
            sp = pr.find(W + 'spacing')
            assert sp is not None and sp.get(W + 'line') == rule['from'], 'unexpected spacing in %r' % ptext(p)[:40]
            sp.set(W + 'line', rule['to'])
        print('OK line %r (%d)' % (rule.get('prefix')[:40], len(found)))

    parts['word/document.xml'] = ET.tostring(root, encoding='utf-8', xml_declaration=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--dst', required=True)
    ap.add_argument('--config', required=True, help='JSON with style_line, align, and line lists')
    args = ap.parse_args()

    config = json.load(open(args.config, encoding='utf-8'))
    parts = load_parts(args.src)
    ET.register_namespace('w', W[1:-1])
    apply_styles(parts, config.get('style_line', []))
    apply_paragraphs(parts, config.get('align', []), config.get('line', []))
    save_parts(args.dst, parts)
    print('written:', args.dst)


if __name__ == '__main__':
    main()
