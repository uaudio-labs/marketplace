"""Tests for audit_latest.py, with check() stood in for (no network).

Run from the repo root: python3 -I -m unittest discover -s tests
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import audit_latest as a   # noqa: E402

SHA = "a" * 64


def registry(entries):
    folder = tempfile.mkdtemp()
    for name, entry in entries.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(entry if isinstance(entry, str) else json.dumps(entry))
    return folder


def entry(repo, tag, files=(("x.lunaaddon", SHA),)):
    return {"github": f"https://github.com/{repo}", "tag": tag, "files": [{"name": n, "sha256": s} for n, s in files]}


def stand_in(releases, latest):
    """check() as audit() calls it: releases is {(repo, tag): (files, problems, findings)} and
    latest {repo: tag}. A tag not in releases is a release that's gone."""
    def check(url, tag=None):
        repo = url.split("github.com/")[1]
        tag = latest[repo] if tag is None else tag
        if (repo, tag) not in releases:
            return {"full_name": repo, "tag": tag, "problems": [f"The release {tag} is gone."], "review": [], "files": []}
        files, problems, findings = releases[(repo, tag)]
        return {"full_name": repo, "tag": tag, "problems": list(problems), "files": [{"name": n, "sha256": s} for n, s in files],
                "findings": findings, "review": a.content_review(findings)}
    return check


class Audit(unittest.TestCase):
    def setUp(self):
        held = {"network": ["x.lunaaddon: the manifest's Add On: api.groq.com (not for consumer use)"]}
        approved = {"words": ["x.lunaaddon/main.js:3 (s***)"]}
        self.folder = registry({
            "a.clean.json": entry("a/clean", "v1"),
            "b.gone.json": entry("b/gone", "v0.5.1"),                     # DrumConform: release deleted
            "c.missing.json": entry("c/missing", "Midi-Digger"),          # MidiDigger: file deleted
            "d.replaced.json": entry("d/replaced", "v1.0.0"),             # ab-monitor, gainstaging: replaced
            "e.newheld.json": entry("e/newheld", "v1"),                   # newer release that wouldn't pass
            "f.newclean.json": entry("f/newclean", "v1"),                 # newer release that passes
            "g.listedheld.json": entry("g/listedheld", "v2"),             # listed, held by a check added since
            "h.approved.json": entry("h/approved", "v3"),                 # listed, held only for what was approved
            "i.broken.json": "{ not json",
        })
        self.check = stand_in({
            ("a/clean", "v1"): ([("x.lunaaddon", SHA)], [], {}),
            ("b/gone", "v0.5.2"): ([("x.lunaaddon", SHA)], [], {}),
            ("c/missing", "Midi-Digger"): ([], [], {}),
            ("c/missing", "1.2.6"): ([("x.lunaaddon", SHA)], [], {}),
            ("d/replaced", "v1.0.0"): ([("x.lunaaddon", "b" * 64)], [], {}),
            ("e/newheld", "v1"): ([("x.lunaaddon", SHA)], [], {}),
            ("e/newheld", "1.2.6"): ([("x.lunaaddon", SHA)], [], {"network": ["x: api.gumroad.com (paid)"]}),
            ("f/newclean", "v1"): ([("x.lunaaddon", SHA)], [], {}),
            ("f/newclean", "v1.1"): ([("x.lunaaddon", SHA)], [], {}),
            ("g/listedheld", "v2"): ([("x.lunaaddon", SHA)], [], held),
            ("h/approved", "v3"): ([("x.lunaaddon", SHA)], [], approved),
        }, {"a/clean": "v1", "b/gone": "v0.5.2", "c/missing": "1.2.6", "d/replaced": "v1.0.0",
            "e/newheld": "1.2.6", "f/newclean": "v1.1", "g/listedheld": "v2", "h/approved": "v3"})
        self.found = {f["repo"]: f for f in a.audit(self.folder, self.check)}

    def test_only_what_needs_a_look_is_reported(self):
        self.assertEqual(sorted(self.found), ["b/gone", "c/missing", "d/replaced", "e/newheld", "f/newclean", "g/listedheld"])

    def test_a_listed_release_that_is_gone_or_whose_files_are_gone_or_replaced(self):
        self.assertEqual(self.found["b/gone"]["listed"]["problems"], ["The release v0.5.1 is gone."])
        self.assertEqual(self.found["c/missing"]["listed"]["problems"], ["x.lunaaddon is gone from the listed release."])
        self.assertIn("no longer matches its listed SHA-256", self.found["d/replaced"]["listed"]["problems"][0])

    def test_approved_findings_are_not_repeated_but_new_checks_are(self):
        self.assertNotIn("h/approved", self.found)
        self.assertIn("api.groq.com", self.found["g/listedheld"]["listed"]["review"][0])

    def test_the_report_puts_broken_listings_first_and_lists_clean_new_releases(self):
        body = a.markdown(list(self.found.values()), "2026-12-04")
        order = [body.index(s) for s in ("## Listed release gone or replaced (3)",
                                         "## Released since they were listed, and wouldn't pass (1)",
                                         "## The listed release, held by checks added since (1)",
                                         "## Released since they were listed, passing but never reviewed (3)")]
        self.assertEqual(order, sorted(order))
        self.assertIn("### e/newheld (`1.2.6`, listed `v1`)", body)
        self.assertIn("- f/newclean: `v1.1`, listed `v1`", body)
        self.assertIn("- b/gone: `v0.5.2`, listed `v0.5.1`", body)
        self.assertNotIn("s***", body)

    def test_nothing_found(self):
        self.assertIn("none has a newer release", a.markdown([], "2026-12-04"))

    def test_names_cannot_mention_anyone(self):
        body = a.markdown([{"repo": "x/y", "listed_tag": "v1", "tag": "v1", "latest": None,
                            "listed": {"problems": ["@someone #12"], "review": []}}], "d")
        self.assertNotIn("@someone", body)
        self.assertNotIn("#12", body)

    def test_a_long_report_is_cut_to_fit_an_issue(self):
        found = [{"repo": f"x/y{i}", "listed_tag": "v1", "tag": "v1", "latest": None,
                  "listed": {"problems": ["p" * 1000], "review": []}} for i in range(100)]
        self.assertLess(len(a.markdown(found, "d")), 65536)


if __name__ == "__main__":
    unittest.main()
