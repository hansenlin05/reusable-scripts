# Reusable Scripts

This repository holds scripts that can be used again in other projects. Each top-level folder has a number and an English name. The number keeps the folders in a stable order when new ones are added.

The first folder is `01_exam_mcq_strategy`. It checks past multiple-choice papers and in-class poll responses for clues that might help a student guess. A clue is kept only if it shows a stable gap from random guessing in one direction and points the same way when the questions are split into smaller groups. The tool reads four-option papers from Markdown and papers with other option counts from JSON.

The third folder is `03_agent_kb_sync`. It checks that the GitHub repositories, the deployed agent skill, and the cached mirror copies of the knowledge base still agree, and that no clone carries a plaintext token. It exits non-zero when anything is out of step. The same folder holds `build_mirrors.py`, which assembles the mirror copies from the source files so a rebuild cannot miss one.

Keep input paths near the top of a script. Describe the expected data in the folder README. Course papers, answer keys, and personal data do not belong in this repository.

The fourth folder is `04_ai_audit_harness`. It checks delivery rules that public AI-text scanners do not know about: language residue in English prose, source identifiers, provenance wording in commit history, spelling consistency, and dash use. It delegates comment and prose checks to existing tools when their paths are supplied. It never claims to identify authorship.

The fifth folder is `05_agent_evals`. It turns the highest-frequency pitfall families into executable checks that run against a deliverable before it is handed over: `render_risk_scan.py` flags OOXML structures with known rendering failures (bare math runs, missing section properties, leftover generation markers), `table_structure_check.py` verifies DOCX table grids and border definitions, and `snapshot_guard.py` enforces snapshot-before-edit on shared or synced files with hash records. `run_evals.py` runs all three against one target and aggregates PASS/FAIL/SKIP with the same exit-code contract as `03_agent_kb_sync/check_sync.py`. All four scripts use only the standard library.
