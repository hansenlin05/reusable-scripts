"""Check that the shared knowledge repositories, the skill copy, and the mirror cache agree.

Run this at three points: when a session starts, after every push, and once a week.
It reports one line per check and exits non-zero if anything is out of step.

Usage:
    python check_sync.py --root "path holding the repository clones"
    python check_sync.py --root . --cache ima_mirror_cache --skill-dir "path to the deployed skill"
    python check_sync.py --root . --cache ima_mirror_cache --path-index "workspace PATH_INDEX.md"

The script finds clones by repository name from their git remote, so no machine
path is stored in the repository. Anything it cannot see is reported as skipped,
never as passing.
"""

import argparse
import datetime
import glob
import hashlib
import os
import re
import subprocess
import sys

# Repository name to the file that holds the authoritative copy of the ritual.
RITUAL_SOURCE = ("agent-shared-knowledge", "KB_RITUAL_SKILL.md")

# Standing-surface budget for the authoritative ritual file. An instruction
# file that only ever grows degrades adherence to every rule it carries, so
# growth must be a conscious trade against retiring or merging old rules.
RITUAL_BUDGET_BYTES = 25600

# Two semantic mirrors have sources outside the public knowledge repositories:
# the private relay index and the compact user-level memory. The user directory
# id is not machine specific; resolve the profile from HOME rather than storing
# an absolute path in the repository.
LOCAL_MEMORY_MIRROR = "AGENTKB_WORKBUDDY_LOCAL_MEMORY_CURRENT.md"
RELAY_INDEX_MIRROR = "AGENTKB_TASK_RELAY_ACTIVE.md"
RELAY_PATH_INDEX_MIRROR = "AGENTKB_PATH_INDEX.md"


def local_memory_path():
    pattern = os.path.join(
        os.path.expanduser("~"), ".workbuddy", "user-*-personal", "MEMORY.md"
    )
    matches = sorted(glob.glob(pattern))
    return matches[0] if matches else ""

# Mirror file name to the repository and path it is built from. This mapping is a
# contract between the repositories, not a machine detail, so it lives in code.
MIRRORS = {
    "AGENTKB_00_preferences.md": ("agent-shared-knowledge", "PREFERENCES.md"),
    "AGENTKB_03_pitfalls.md": ("agent-shared-knowledge", "PITFALLS.md"),
    "AGENTKB_03a_data_statistics.md": ("agent-shared-knowledge", "pitfalls/data-and-statistics.md"),
    "AGENTKB_03b_documents_deliverables.md": ("agent-shared-knowledge", "pitfalls/documents-and-deliverables.md"),
    "AGENTKB_03c_tooling_environment.md": ("agent-shared-knowledge", "pitfalls/tooling-and-environment.md"),
    "AGENTKB_03d_files_cloud_sync.md": ("agent-shared-knowledge", "pitfalls/files-cloud-and-sync.md"),
    "AGENTKB_03e_collab_credentials.md": ("agent-shared-knowledge", "pitfalls/collaboration-and-credentials.md"),
    "AGENTKB_03f_mirrors_automations.md": ("agent-shared-knowledge", "pitfalls/mirrors-and-automations.md"),
    "AGENTKB_04_github_collaboration.md": ("agent-shared-knowledge", "GITHUB_AND_COLLABORATION.md"),
    "AGENTKB_05_agent_precision.md": ("agent-shared-knowledge", "AGENT_PRECISION.md"),
    "AGENTKB_KB_RITUAL.md": ("agent-shared-knowledge", "KB_RITUAL_SKILL.md"),
    "AGENTKB_ROUTING_AND_SYNC.md": ("agent-shared-knowledge", "ROUTING_AND_SYNC.md"),
    "AGENTKB_SKILL_INVENTORY.md": ("agent-shared-knowledge", "SKILL_INVENTORY.md"),
    "GENKB_00_readme.md": ("general-reusable-knowledge", "README.md"),
    "GENKB_LAYERING.md": ("general-reusable-knowledge", "LAYERING.md"),
    "GENKB_01_quick_reference.md": ("general-reusable-knowledge", "quick-reference.md"),
}

# Entries that are distilled by hand rather than copied, so they are checked for
# presence but never rebuilt from a source file.
DISTILLED = {
    "AGENT_SHARED_KNOWLEDGE_MAP.md": ("agent-shared-knowledge", "README.md"),
}

# Entries that follow a naming pattern rather than a fixed table.
PATTERN_MIRRORS = (
    ("GENKB_topics_", ("general-reusable-knowledge", "topics/{name}.md")),
    ("WEBRES_", ("web-research", "{name}.md")),
)

# A mirror carries a header before the body. The body starts after the first blank
# line following the four header lines.
HEADER_LINES = 4

CREDENTIAL_PATTERN = re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")

results = []


def record(status, name, detail=""):
    results.append((status, name, detail))
    print("{:<6} {:<52} {}".format(status, name, detail))


def run(args, cwd=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


def date_stamp():
    return datetime.date.today().isoformat()


def discover(root):
    """Map repository name to its clone directory by reading git remotes."""
    found = {}
    if not os.path.isdir(root):
        return found
    for entry in sorted(os.listdir(root)):
        path = os.path.join(root, entry)
        if not os.path.isdir(os.path.join(path, ".git")):
            continue
        remote = run(["git", "-C", path, "config", "--get", "remote.origin.url"])
        if remote.returncode != 0:
            continue
        name = os.path.basename(remote.stdout.strip().rstrip("/"))
        if name.endswith(".git"):
            name = name[:-4]
        found[name] = path
    return found


def body_of(path):
    """Return the mirror body with line endings normalised."""
    with open(path, "rb") as handle:
        data = handle.read()
    parts = data.split(b"\n", HEADER_LINES)
    body = parts[HEADER_LINES] if len(parts) > HEADER_LINES else b""
    return body.decode("utf-8", errors="replace").replace("\r\n", "\n")


def check_repositories(repos):
    """Compare each clone against the freshly fetched remote.

    Private clones have no stored credentials after the clean-URL rule, so a
    failed fetch is retried once with the push-time embedded-credential URL.
    The token stays in a subprocess argument only; it is never printed or
    written to disk.
    """
    if not repos:
        record("SKIP", "repositories", "no clone found under the root")
        return
    token = ""
    token_path = os.path.expanduser(
        "~/.workbuddy/credentials/github_hansenlin05_pat.txt"
    )
    if os.path.isfile(token_path):
        with open(token_path, "r", encoding="utf-8") as handle:
            token = handle.read().strip()
    for name in sorted(repos):
        path = repos[name]
        fetch = run(["git", "-C", path, "fetch", "origin", "main", "-q"])
        if fetch.returncode != 0 and token:
            clean = run(["git", "-C", path, "config", "--get", "remote.origin.url"])
            if clean.returncode == 0:
                url = clean.stdout.strip()
                authed = url.replace(
                    "https://github.com/", "https://hansenlin05:{}@github.com/".format(token)
                )
                fetch = run(
                    ["git", "-C", path, "fetch", authed, "main", "-q"],
                )
        if fetch.returncode != 0:
            detail = (fetch.stderr or "").strip()[:60]
            record("FAIL", "fetch " + name, detail)
            continue
        head = run(["git", "-C", path, "rev-parse", "HEAD"]).stdout.strip()
        # FETCH_HEAD is the tip just fetched; the origin/main tracking ref is not
        # advanced when the credential fallback fetches by URL.
        remote = run(["git", "-C", path, "rev-parse", "FETCH_HEAD"]).stdout.strip()
        dirty = run(["git", "-C", path, "status", "--porcelain"]).stdout.strip()
        if head != remote:
            record("FAIL", "sync " + name, "local {} remote {}".format(head[:7], remote[:7]))
        elif dirty:
            record("FAIL", "tree " + name, "uncommitted changes")
        else:
            record("PASS", "sync " + name, head[:7])


def check_skill(repos, skill_dir):
    """Compare the deployed skill against the committed blob, ignoring CRLF."""
    if RITUAL_SOURCE[0] not in repos:
        record("SKIP", "skill copy", "agent repository not found")
        return
    if not skill_dir or not os.path.isdir(skill_dir):
        record("SKIP", "skill copy", "deployed skill directory not given or missing")
        return
    blob = run(
        ["git", "-C", repos[RITUAL_SOURCE[0]], "show", "origin/main:" + RITUAL_SOURCE[1]]
    )
    if blob.returncode != 0:
        record("FAIL", "skill copy", "cannot read the committed blob")
        return
    committed = hashlib.sha256(blob.stdout.encode()).hexdigest()
    local_path = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(local_path):
        record("FAIL", "skill copy", "SKILL.md missing in the deployed directory")
        return
    with open(local_path, "rb") as handle:
        deployed = handle.read().decode("utf-8", errors="replace").replace("\r\n", "\n")
    if hashlib.sha256(deployed.encode()).hexdigest() == committed:
        record("PASS", "skill copy", committed[:12])
    else:
        record("FAIL", "skill copy", "deployed copy differs from the committed blob")


def check_path_index(repos, deployed_path):
    """Compare the deployed workspace PATH_INDEX.md against the committed blob.

    The authoritative index lives in the private task-relay repository; the copy
    at the important-files workspace root is the deployed copy that sessions
    read. They must carry the same text, ignoring line-ending differences.
    """
    if "task-relay" not in repos:
        record("SKIP", "path index", "task-relay repository not found")
        return
    if not deployed_path or not os.path.isfile(deployed_path):
        record("SKIP", "path index", "deployed PATH_INDEX.md not given or missing")
        return
    blob = run(["git", "-C", repos["task-relay"], "show", "FETCH_HEAD:PATH_INDEX.md"])
    if blob.returncode != 0:
        record("FAIL", "path index", "cannot read the committed blob")
        return
    committed = hashlib.sha256(blob.stdout.encode()).hexdigest()
    with open(deployed_path, "rb") as handle:
        deployed = handle.read().decode("utf-8", errors="replace").replace("\r\n", "\n")
    if hashlib.sha256(deployed.encode()).hexdigest() == committed:
        record("PASS", "path index", committed[:12])
    else:
        record("FAIL", "path index", "deployed copy differs from the committed blob")


def mirror_plan(repos, local_memory=""):
    """Return mirror name to (repository, source path relative to it, absolute path).

    The plan is derived from what the clones actually contain, so a source file
    added to either repository produces a mirror requirement automatically. A
    hand-written list would silently under-report, which is how eleven mirrors
    went missing while the check still reported success.
    """
    plan = {}
    for mirror, (repo, rel) in MIRRORS.items():
        if repo in repos:
            plan[mirror] = (repo, rel, os.path.join(repos[repo], rel))
    for prefix, (repo, template) in PATTERN_MIRRORS:
        if repo not in repos:
            continue
        base = os.path.split(template.format(name="x"))[0]
        directory = os.path.join(repos[repo], base) if base else repos[repo]
        if not os.path.isdir(directory):
            continue
        for entry in sorted(os.listdir(directory)):
            if not entry.endswith(".md") or entry == "README.md":
                continue
            stem = entry[:-3]
            mirror_stem = stem.replace("-", "_") if prefix.startswith("GENKB_topics_") else stem
            mirror = prefix + mirror_stem + ".md"
            rel = template.format(name=stem)
            plan[mirror] = (repo, rel, os.path.join(repos[repo], rel))
    if "task-relay" in repos:
        relay = os.path.join(repos["task-relay"], "ACTIVE.md")
        plan[RELAY_INDEX_MIRROR] = ("task-relay", "ACTIVE.md", relay)
        path_index = os.path.join(repos["task-relay"], "PATH_INDEX.md")
        if os.path.isfile(path_index):
            plan[RELAY_PATH_INDEX_MIRROR] = ("task-relay", "PATH_INDEX.md", path_index)
    memory = local_memory or local_memory_path()
    if memory and os.path.isfile(memory):
        plan[LOCAL_MEMORY_MIRROR] = ("local-user-memory", "MEMORY.md", memory)
    return plan


def check_mirrors(repos, cache, local_memory=""):
    """Compare every expected mirror against its source file.

    The loop walks the expected plan, not the cache, so a mirror that was never
    built is a failure rather than an absence nobody notices.
    """
    if not cache or not os.path.isdir(cache):
        record("SKIP", "mirrors", "no mirror cache directory given or found")
        return
    plan = mirror_plan(repos, local_memory)
    if not plan:
        record("SKIP", "mirrors", "no repository visible, cannot derive the expected set")
        return
    checked = 0
    stale = 0
    for name in sorted(plan):
        repo, rel, source = plan[name]
        cached = os.path.join(cache, name)
        if not os.path.isfile(source):
            record("FAIL", "mirror " + name, "source file missing: " + rel)
            stale += 1
            continue
        if not os.path.isfile(cached):
            record("FAIL", "mirror " + name, "no cached copy, never built")
            stale += 1
            continue
        checked += 1
        body = body_of(cached)
        with open(source, "rb") as handle:
            origin = handle.read().decode("utf-8", errors="replace").replace("\r\n", "\n")
        if body == origin:
            continue
        stale += 1
        record("FAIL", "mirror " + name, "delta {:d} chars".format(len(origin) - len(body)))
    for name in sorted(DISTILLED):
        if not os.path.isfile(os.path.join(cache, name)):
            record("FAIL", "distilled " + name, "no cached copy, never built")
            stale += 1
    if stale == 0:
        record("PASS", "mirrors", "{} files match their source".format(checked))


def check_credentials(repos):
    """Scan every clone for a plaintext token.

    Two surfaces: tracked/untracked files (grep excluding .git) and the clone's
    own git metadata. A token embedded in a remote URL lives in .git/config as
    plaintext forever, so the config files are read directly.
    """
    if not repos:
        record("SKIP", "credentials", "no clone found")
        return
    hits = 0
    for name in sorted(repos):
        grep = run(
            ["grep", "-rniE", CREDENTIAL_PATTERN.pattern, "--exclude-dir=.git", "."],
            cwd=repos[name],
        )
        if grep.stdout.strip():
            hits += 1
            record("FAIL", "credentials in " + name, grep.stdout.strip().splitlines()[0][:60])
        config = os.path.join(repos[name], ".git", "config")
        if os.path.isfile(config):
            with open(config, "r", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    if CREDENTIAL_PATTERN.search(line) or "://hansenlin05:" in line:
                        hits += 1
                        record("FAIL", "credentials in " + name, "token embedded in .git/config remote")
                        break
    if hits == 0:
        record("PASS", "credentials", "no plaintext token in any clone or remote URL")


def check_budget(repos):
    """Enforce the standing-surface budget on the authoritative ritual file.

    The check reads the working-tree copy, the version about to be deployed,
    so a breach is caught before push rather than after.
    """
    if RITUAL_SOURCE[0] not in repos:
        record("SKIP", "budget", "agent repository not found")
        return
    path = os.path.join(repos[RITUAL_SOURCE[0]], RITUAL_SOURCE[1])
    if not os.path.isfile(path):
        record("FAIL", "budget", "authoritative ritual file missing")
        return
    size = os.path.getsize(path)
    if size > RITUAL_BUDGET_BYTES:
        record(
            "FAIL",
            "budget",
            "{} bytes exceeds the {:d}-byte cap; retire or merge before adding".format(
                size, RITUAL_BUDGET_BYTES
            ),
        )
    else:
        record("PASS", "budget", "{} of {:d} bytes".format(size, RITUAL_BUDGET_BYTES))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="directory holding the repository clones")
    parser.add_argument("--cache", default="", help="directory holding the local mirror copies")
    parser.add_argument("--skill-dir", default="", help="directory holding the deployed SKILL.md")
    parser.add_argument(
        "--local-memory", default="", help="path to user-level MEMORY.md; resolved from HOME if omitted"
    )
    parser.add_argument(
        "--path-index", default="", help="path to the deployed workspace PATH_INDEX.md; skipped if omitted"
    )
    args = parser.parse_args()

    repos = discover(args.root)
    check_repositories(repos)
    check_skill(repos, args.skill_dir)
    check_path_index(repos, args.path_index)
    check_budget(repos)
    check_mirrors(repos, args.cache, args.local_memory)
    check_credentials(repos)

    failed = sum(1 for status, _, _ in results if status == "FAIL")
    skipped = sum(1 for status, _, _ in results if status == "SKIP")
    print()
    print("{} checks, {} failed, {} skipped".format(len(results), failed, skipped))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
