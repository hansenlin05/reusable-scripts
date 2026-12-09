# Word Document Text and Page Checks

## What this folder does

These scripts edit text in a Word file without rebuilding the file from scratch. They also check that the page numbers shown in the contents page still match a rendered PDF.

Five jobs are covered:

| Script | Job |
|---|---|
| `docx_text_edits.py` | Replace phrases with a checked number of hits |
| `docx_toc_backfill.py` | Correct one cached page number in a contents entry |
| `verify_toc_pages.py` | Compare cached page numbers with a rendered PDF |
| `docx_layout_fix.py` | Change style line spacing and paragraph alignment with hit-count checks |
| `audit_front_matter.py` | Report front-matter alignment, indentation, and unfilled placeholders |

## Why run-aware replacement matters

A Word paragraph is split into runs. A run is a stretch of text that shares one format. Rebuilding a whole paragraph into one run would erase italics, font changes, or mathematical formatting. The paragraph mode puts the new text in the first text run and clears the rest. The run mode changes one text node and leaves its format intact. Use the run mode for short phrases inside equations or mixed-format lines.

Every edit states how many times it should hit. The script stops before writing anything if a count is wrong. This catches stale edit lists and silent no-ops.

## Run the tools

Python 3. The edit scripts use the standard library. `verify_toc_pages.py` needs `pypdf` or `PyPDF2`.

```bash
cd 02_docx_pipeline

# phrase replacements
python docx_text_edits.py --src input.docx --dst output.docx --edits edits.json

# one contents page number
python docx_toc_backfill.py --src input.docx --dst output.docx \
  --title "4.2 Specification and equation" --page 8

# check all cached page numbers against the rendered PDF
python verify_toc_pages.py --docx input.docx --pdf input.pdf --offset 5 --start 6

# inspect front matter: style, alignment, indent, placeholders
python audit_front_matter.py --docx input.docx --body-heading "1 Introduction"

# style spacing and paragraph alignment from a checked config
python docx_layout_fix.py --src input.docx --dst output.docx --config layout.json
```

`layout.json` example:

```json
{
  "style_line": [
    {"style": "PaperCaption", "from": "240", "to": "360"}
  ],
  "align": [
    {"style": "PaperCaption", "prefix": "Table 1. Cross-country",
     "not_ends_digit": true, "jc": "left", "firstLine": "0"}
  ],
  "line": [
    {"prefix": "Notes. Standard errors", "from": "240", "to": "360"}
  ]
}
```

Rules accept `style`, `prefix`, `expected`, `require_suffix`, `not_ends_digit`, and `require_pageref`. Every rule defaults to one hit and stops before writing if the count is wrong. The `not_ends_digit` filter separates a body caption from a front-matter list entry with the same prefix and a trailing page number.

Input paths sit near the top of each script as defaults. They can also be passed on the command line as shown above.

## Edit file format

`docx_text_edits.py` reads a JSON list:

```json
[
  {
    "label": "short name for this edit",
    "old": "exact phrase to find",
    "new": "replacement phrase",
    "expected": 1,
    "mode": "paragraph"
  },
  {
    "label": "equation bound",
    "old": "2³",
    "new": "2²",
    "expected": 1,
    "mode": "run"
  }
]
```

`mode` is `paragraph` or `run`. `expected` defaults to 1. The label is only for the report.

## Page number checks

The contents page stores the shown page number inside a hidden field. After text is added or removed, the number can be stale until the document is opened in Word. `verify_toc_pages.py` compares that stored number with the first matching heading found in the PDF.

Front matter usually uses roman numerals. State how many physical pages come before page 1 with `--offset`, and where the search should begin with `--start`. Displayed page equals physical page minus the offset.

PDF text extraction can split a hyphenated word or join a title to its page number. Those entries appear as `SKIP` rather than a false mismatch. Check a skipped entry by hand before changing anything.

## Limits

- Exact phrases only. There is no fuzzy matching and no regular expression search.
- The run mode needs the whole phrase inside one Word text node. A phrase split across runs must use the paragraph mode.
- Page checks find the first matching heading. Repeated headings need manual review.
- Always keep a copy of the input file. The scripts write to a new output path and never overwrite the input.
