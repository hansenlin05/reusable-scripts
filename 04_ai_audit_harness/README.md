# Pre-delivery Audit Harness

## What this does

One command checks the delivery rules that mature AI-text scanners do not cover. It is a layer over existing tools, not a detector and not a judge of authorship. A finding means a human should read the line.

Four checks run locally with the Python standard library only:

| Check | What it catches | Severity |
|---|---|---|
| cjk-prose | Chinese, Japanese or Korean characters inside English prose files | error |
| prose-punctuation | smart quotes and non-breaking spaces in English prose | error |
| phrase-dash | a dash used to connect phrases; word hyphens and numeric ranges are allowed | error |
| history | provenance wording in any commit subject or body in the git history | error |
| source-identifier | possible course codes left in a public document | warning |
| spelling | American spellings where the house style is Canadian | warning |

Two more checks are delegated to mature scanners when their paths are supplied. A missing tool is reported as skipped, never as passing. Skipped means there is no evidence either way.

The dash rule is deliberately unchanged. A dash used to connect phrases is a finding. A dash inside a compound word and other normal uses are fine. The script does not try to outguess a writing rule that was set after the public research note was written.

## Run it

```
python audit.py --root <repository>
python audit.py --root . --format json
python audit.py --root . --strict
python audit.py --root . --ignore-path .gitignore
python audit.py --root . --advisory-rule source-identifier
python audit.py --root . --waivers <path>/audit-waivers.json
python audit.py --root . --stop-slop <path>/scan.mjs --deslopper <path>/src
```

Exit code 0 means clean or advisory only. Exit code 1 means at least one error, or a warning with `--strict`. Exit code 2 means an infrastructure failure or bad arguments. Advisory findings never fail a run, even under `--strict`. Infrastructure failure means no trustworthy result was produced, so it is never treated as a pass.

Optional tool paths are machine details, so they are arguments, not constants in the script. `stop-ai-slop` needs Node.js and the path to `skill/scripts/scan.mjs`. `deslopper` needs the path to its `src` directory.

## Severity tiers

| Tier | Meaning |
|---|---|
| error | House rule broken. Fails the run. |
| warning | Needs a human read. Fails only with `--strict`. |
| advisory | Visible but never fails, even with `--strict`. Used for waived findings and for checks downgraded with `--advisory-rule`. |
| skip | External tool not supplied. No evidence either way. |
| infra | A check could not run. Exit code 2. Not waivable. |

The default `phrase-dash` severity is error and stays error. `--advisory-rule` exists for a deliberate, local decision. It does not change the shipped default and does not touch the writing rule.

## Named waivers

Put `.audit-waivers.json` in the repository root, or pass `--waivers <path>`. Each entry needs an `id`, a `rule` and a `reason`. A `path` is a glob over repository relative paths. An omitted path means all paths.

```json
[
  {
    "id": "quoted-source",
    "rule": "cjk-prose",
    "path": "docs/notes.md",
    "reason": "verbatim quotation, kept for provenance"
  }
]
```

A waiver downgrades a matching finding to advisory and records the reason in the report. Infrastructure findings cannot be waived, because they mean the check did not run. Unused waivers are reported as `waiver-unused` so stale entries get removed. A missing or malformed waiver file is an infrastructure failure.

## Why not build a detector

Text classification is a crowded field with maintained, documented projects. Comment linting has a zero-dependency tool with a single rule table and hooks for editors and continuous integration. Replacing those tools would cost more than wiring them in, and would produce weaker detection.

The gap was never detection. It was the set of house rules that no public scanner knows about: language residue, source identifiers, history wording and spelling style. That is what this script adds.

## Limits

The external comment scanner treats a Git ignore file as code comments, so its findings there are noise. Use `--ignore-path .gitignore` when that file is present. The option is repeatable for other generated files.

External scanners also report inherited findings in older files. A finding is a prompt to read the line, not a verdict on the file.

The prose checks read Markdown, reStructuredText and plain text only. They do not lint comments inside source code; use `stop-ai-slop` for that. They do not read Word, PowerPoint or PDF files. Convert those to text first.

The course-code pattern is conservative. It reports possible identifiers for a human to confirm, and it carries an allowlist for common standards such as ISO and RFC. Do not treat a finding as proof.

A clean run does not establish authorship. Detection scores, whether low or high, are not evidence of misconduct. Use this script only on work you are responsible for.

## Tests

```
python -m unittest discover -s tests -v
```
