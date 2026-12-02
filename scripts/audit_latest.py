#!/usr/bin/env python3
"""Runs the submission checks again on the latest release of every listed repo.

LUNA lists each repository's latest release, so a release published after an Add On was
checked reaches users without being checked; and a listed release was checked by the rules
of its day, not today's. This runs check_add_on.py's check() on each listed repo's latest
release (whether or not it is the listed tag) and reports the ones that would not pass as
they are: those with problems, and those the content checks would hold for a maintainer.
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
from check_add_on import check, repo_from_string   # noqa: E402

MAX_BODY = 60000   # under GitHub's 65,536-character limit for an issue body


def audit(registry, check_repo=check):
    """[{repo, listed_tag, tag, problems, review}] for each listed repo whose latest release
    would not pass as it is, in the registry's order."""
    found = []
    for name in sorted(os.listdir(registry)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(registry, name), encoding="utf-8") as f:
                entry = json.load(f)
            url = entry["github"]
        except (OSError, ValueError, KeyError, TypeError):
            continue   # build_manifest.py reports a bad entry
        if not repo_from_string(url):
            continue
        result = check_repo(url)
        if result["problems"] or result["review"]:
            found.append({"repo": result.get("full_name") or url, "listed_tag": entry.get("tag", ""),
                          "tag": result.get("tag", ""), "problems": result["problems"], "review": result["review"]})
    return found


def markdown(found, today):
    """The report as an issue body."""
    def safe(text):
        # Repo content goes in code spans already (content_review()); keep stray @mentions and
        # #references from pinging anyone.
        return re.sub(r"([@#])(?=\w)", r"\1​", text)

    lines = [f"The submission checks, run on {today} against the **latest release** of every listed "
             "repository (LUNA lists the latest release, checked or not). Nothing was changed: a maintainer "
             "decides what to do about each one, for example asking the builder to resubmit or taking it down.", ""]
    if not found:
        lines.append("✅ Every listed repository's latest release passes as it is.")
        return "\n".join(lines)
    lines.append(f"**{len(found)}** would not pass as they are.")
    newer = [f for f in found if f["tag"] and f["tag"] != f["listed_tag"]]
    listed = [f for f in found if f not in newer]
    sections = (("Released since they were listed", "Never checked: follow up on these first.", newer),
                ("The listed release", "A maintainer already listed these, so a finding the checks held them for "
                 "then was approved; one from a rule added since was not.", listed))
    for title, note, group in sections:
        if not group:
            continue
        lines += ["", f"## {title} ({len(group)})", "", note]
        for f in group:
            tags = f"`{f['tag']}`, listed `{f['listed_tag']}`" if f in newer else f"`{f['listed_tag']}`"
            lines += ["", f"### {safe(f['repo'])} ({tags})", ""]
            lines += [f"- ❌ {safe(p)}" for p in f["problems"]]
            lines += [f"- ⚠️ {safe(r)}" for r in f["review"]]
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
