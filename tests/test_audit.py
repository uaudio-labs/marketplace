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


def registry(entries):
    folder = tempfile.mkdtemp()
    for name, entry in entries.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(entry if isinstance(entry, str) else json.dumps(entry))
    return folder


def stand_in(results):
    """check() as audit() calls it, answering from {url: (tag, problems, review)}."""
    def check(url):
        tag, problems, review = results[url]
        return {"full_name": url.split("github.com/")[1], "tag": tag, "problems": problems, "review": review}
    return check


class Audit(unittest.TestCase):
    def test_reports_only_what_would_not_pass_and_whether_it_is_newer(self):
        folder = registry({
            "a.clean.json": {"github": "https://github.com/a/clean", "tag": "v1"},
            "b.newer.json": {"github": "https://github.com/b/newer", "tag": "Midi-Digger"},
            "c.same.json": {"github": "https://github.com/c/same", "tag": "v2"},
            "d.broken.json": "{ not json",
        })
        found = a.audit(folder, stand_in({
            "https://github.com/a/clean": ("v1", [], []),
            "https://github.com/b/newer": ("1.2.5", [], ["Servers it connects to ...: `api.gumroad.com (not on the reviewed list)`."]),
            "https://github.com/c/same": ("v2", ["The repository is archived."], []),
        }))
        self.assertEqual([f["repo"] for f in found], ["b/newer", "c/same"])
        body = a.markdown(found, "2026-12-02")
        self.assertIn("**2** would not pass", body)
        self.assertLess(body.index("## Released since they were listed (1)"), body.index("### b/newer (`1.2.5`, listed `Midi-Digger`)"))
        self.assertLess(body.index("## The listed release (1)"), body.index("### c/same (`v2`)"))
        self.assertIn("❌ The repository is archived.", body)

    def test_nothing_found(self):
        self.assertIn("passes as it is", a.markdown([], "2026-12-02"))

    def test_names_cannot_mention_anyone(self):
        body = a.markdown([{"repo": "x/y", "listed_tag": "v1", "tag": "v1", "problems": ["@someone #12"], "review": []}], "d")
        self.assertNotIn("@someone", body)
        self.assertNotIn("#12", body)

    def test_a_long_report_is_cut_to_fit_an_issue(self):
        found = [{"repo": f"x/y{i}", "listed_tag": "v1", "tag": "v1", "problems": ["p" * 1000], "review": []} for i in range(100)]
        self.assertLess(len(a.markdown(found, "d")), 65536)


if __name__ == "__main__":
    unittest.main()
