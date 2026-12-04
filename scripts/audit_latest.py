#!/usr/bin/env python3
"""Checks every listed repo again: its listed release, then its latest release.

The registry records each entry's checked tag and the SHA-256 of each of its .lunaaddon files,
so a release that was deleted, or a file replaced after it was checked, can be noticed; and
LUNA lists each repository's latest release, so a release published after an Add On was
checked reaches users without being checked. For each listed repo this:

1. checks the listed release: it must still exist, with every listed file, each matching its
   recorded SHA-256, and pass today's third-party terms, hardware and network checks (rules
   added since it was listed). Its other findings (profanity, media, notices, other companies'
   names) are not repeated: a maintainer approved those when it was listed.
2. checks the latest release, when it isn't the listed one: every finding, since nobody has
   reviewed it. One that passes is listed too, as released but never reviewed.

Nothing is changed and nothing in a release is run.

Usage:
    audit_latest.py --registry add_ons [--markdown report.md] [--json report.json]

The exit status is 0 whether or not anything was found, and 1 only when the audit could
not run. GITHUB_TOKEN, when set, is sent to api.github.com only (as by check_add_on.py).
"""

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_add_on import check, content_review, repo_from_string   # noqa: E402

MAX_BODY = 60000   # under GitHub's 65,536-character limit for an issue body
# The findings a listed release is reported for: those of checks added after the content checks
# a maintainer reviewed it against, which nobody can have approved.
NEW_SINCE_LISTED = ("terms", "hardware", "network", "brands", "readings")


def listed_problems(entry, result):
    """What is wrong with the listed release itself: gone, or a file missing or replaced."""
    problems = [p for p in result["problems"] if p.startswith("The release ")]
    if problems:
        return problems
    got = {f["name"]: f.get("sha256") for f in result.get("files", [])}
    for file in entry.get("files") or []:
        name, sha256 = file.get("name"), file.get("sha256")
        if name not in got:
            problems.append(f"{name} is gone from the listed release.")
        elif got[name] != sha256:
            problems.append(f"{name} no longer matches its listed SHA-256: it was replaced after it was listed.")
    return problems + [p for p in result["problems"] if "could not be downloaded" in p]


def audit(registry, check_repo=check):
    """[{repo, listed_tag, tag, listed, latest}] for each listed repo with anything to report,
    in the registry's order. listed and latest are {problems, review} (latest is None when the
    latest release is the listed one); a newer latest release with nothing found is reported
    with empty lists."""
    found = []
    for name in sorted(os.listdir(registry)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(registry, name), encoding="utf-8") as f:
                entry = json.load(f)
            url, listed_tag = entry["github"], entry["tag"]
        except (OSError, ValueError, KeyError, TypeError):
            continue   # build_manifest.py reports a bad entry
        if not repo_from_string(url):
            continue
        listed = check_repo(url, tag=listed_tag)
        findings = listed.get("findings") or {}
        report = {"repo": listed.get("full_name") or url, "listed_tag": listed_tag, "tag": listed_tag,
                  "listed": {"problems": listed_problems(entry, listed),
                             "review": content_review({k: findings[k] for k in NEW_SINCE_LISTED if k in findings})},
                  "latest": None}
        latest = check_repo(url)
        if latest.get("tag") and latest["tag"] != listed_tag:
            report["tag"] = latest["tag"]
            report["latest"] = {"problems": latest["problems"], "review": latest["review"]}
        if report["listed"]["problems"] or report["listed"]["review"] or report["latest"] is not None:
            found.append(report)
    return found


def markdown(found, today):
    """The report as an issue body."""
    def safe(text):
        # Repo content goes in code spans already (content_review()); keep stray @mentions and
        # #references from pinging anyone.
        return re.sub(r"([@#])(?=\w)", "\\1\u200b", text)

    def items(part):
        return [f"- ❌ {safe(p)}" for p in part["problems"]] + [f"- ⚠️ {safe(r)}" for r in part["review"]]

    lines = [f"Every listed repository, checked again on {today}: its listed release (still there, unchanged, "
             "and passing checks added since it was listed), then its latest release, which LUNA lists whether "
             "or not anyone reviewed it. Nothing was changed: a maintainer decides what to do about each one, "
             "for example asking the builder to resubmit or taking the Add On down.", ""]
    broken = [f for f in found if f["listed"]["problems"]]
    newer = [f for f in found if f["latest"] and (f["latest"]["problems"] or f["latest"]["review"])]
    clean = [f for f in found if f["latest"] and not (f["latest"]["problems"] or f["latest"]["review"])]
    held = [f for f in found if f["listed"]["review"] and not f["listed"]["problems"]]
    if not found:
        lines.append("✅ Every listed release is unchanged and passes, and none has a newer release.")
        return "\n".join(lines)
    sections = (
        ("Listed release gone or replaced", "What LUNA offers no longer matches what was checked: follow up first.",
         broken, "listed"),
        ("Released since they were listed, and wouldn't pass", "Never reviewed, and the checks would hold or refuse it.",
         newer, "latest"),
        ("The listed release, held by checks added since", "Third-party terms, hardware and network checks a "
         "maintainer couldn't have approved when it was listed.", held, "listed"),
    )
    for title, note, group, part in sections:
        if not group:
            continue
        lines += ["", f"## {title} ({len(group)})", "", note]
        for f in group:
            tags = f"`{f['tag']}`, listed `{f['listed_tag']}`" if part == "latest" else f"`{f['listed_tag']}`"
            lines += ["", f"### {safe(f['repo'])} ({tags})", ""] + items(f[part])
    if clean:
        lines += ["", f"## Released since they were listed, passing but never reviewed ({len(clean)})", ""]
        lines += [f"- {safe(f['repo'])}: `{f['tag']}`, listed `{f['listed_tag']}`" for f in clean]
    body = "\n".join(lines)
    return body if len(body) <= MAX_BODY else body[:MAX_BODY] + "\n\n… (cut short; the workflow run's summary has the rest)"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--registry", required=True, help="the add_ons folder")
    parser.add_argument("--markdown", help="write the report here, as an issue body")
    parser.add_argument("--json", help="write the findings here")
    args = parser.parse_args()
    found = audit(args.registry)
    report = markdown(found, datetime.date.today().isoformat())
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(found, f, indent=2)
    if args.markdown:
        with open(args.markdown, "w", encoding="utf-8") as f:
            f.write(report)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
