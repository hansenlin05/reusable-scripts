# Research Evidence Audit

`research_audit.py` checks the evidence layer of a local research log before its conclusions are propagated into deliverables. It uses only the Python standard library. Every command is report-only by default and exits 0; add `--strict` to turn detected anomalies into a non-zero exit code.

Four commands:

- `urls <file>` extracts URLs with line numbers and optionally checks HTTP liveness (`--offline` to extract only, `--limit` to cap online checks, `--timeout`, `--workers`). Placeholder URLs containing ellipses or angle brackets are reported as skipped rather than failed. HEAD falls back to a ranged GET on 403, 405, or 501.
- `fields <file>` reports source lines containing a URL whose surrounding window (`--window`, default 2 lines) lacks a visit date, evidence grade, or fact/inference/uncertainty marker. This is a coverage report, not a hard failure.
- `conflicts <path>` lists lines carrying conflict wording such as contradiction, mismatch, or reversal, with file and line references.
- `anchors --root <dir> --anchor <text>` checks where fact anchors appear across target files and reports zero-hit anchors. Repeat `--anchor` or supply `--anchors-file`.

`conflicts` and `anchors` skip `backup` and `tmp` directories by default so historical snapshots do not drown out active files. Add `--format json` for machine-readable output. `fields` is a coverage hint: historical summary tables may legitimately lack a per-line date, so review its rows rather than treating the count as a defect. Under `--strict`, HTTP 403 or 412 may reflect anti-bot protection rather than a dead link; confirm those rows before deleting a source.

Typical sequence before propagating a new external fact: run `conflicts` on the research log to confirm the conflict is recorded side by side, run `anchors` to list all files carrying the old value, then run `urls --strict` on the deliverable's source log to catch dead links.
