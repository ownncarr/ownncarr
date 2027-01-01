import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import update_contributions as contributions
import update_stats as statistics

NOW = datetime(2027, 1, 1, 11, 23, tzinfo=timezone.utc)


class ProfileUpdates(unittest.TestCase):
    def test_empty_contributions_still_show_freshness_and_scope(self):
        result = contributions.render([], NOW)
        self.assertIn("Last checked: 2027-01-01 11:23 UTC", result)
        self.assertIn("Scheduled hourly", result)
        self.assertIn("No matching public contributions", result)
        self.assertIn("December 1, 2026", result)

    def test_repeated_issue_and_state_transition_count_once(self):
        item = dict(repo="org/repo", number=1, url="https://github.com/org/repo/issues/1",
                    kind="open_issue", when="2026-12-20T00:00:00Z")
        result = contributions.render([item, item, dict(item, kind="closed_issue")], NOW)
        self.assertIn("**0** open issues", result)
        self.assertIn("**1** closed issues", result)
        self.assertEqual(result.count("[Closed issue #1]"), 1)

    def test_marker_failure_leaves_unrelated_content_untouched(self):
        original = f"Bio\n{contributions.START}\nold\n{contributions.END}\nProjects"
        result = contributions.replace_section(original, "new")
        self.assertEqual(result, f"Bio\n{contributions.START}\nnew\n{contributions.END}\nProjects")
        with self.assertRaises(ValueError):
            contributions.replace_section(original + contributions.START, "new")

    def test_failed_statistics_fetch_preserves_existing_cards(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "assets").mkdir()
            for filename in ("github-stats.svg", "top-languages.svg"):
                (root / "assets" / filename).write_text("previous snapshot")
            with patch.object(statistics, "ROOT", root), patch.object(
                statistics, "collect", side_effect=RuntimeError("API unavailable")
            ):
                with self.assertRaises(RuntimeError):
                    statistics.main()
            for filename in ("github-stats.svg", "top-languages.svg"):
                self.assertEqual((root / "assets" / filename).read_text(), "previous snapshot")

    def test_language_percentages_include_hidden_languages_and_escape_xml(self):
        languages = {f"Language {i}": 10 for i in range(7)}
        languages["A&B<C>"] = 30
        result = statistics.render_languages(languages, NOW)
        ElementTree.fromstring(result)
        self.assertIn("30.0%", result)
        self.assertIn("A&amp;B&lt;C&gt;", result)
        ElementTree.fromstring(statistics.render_languages({}, NOW))

    def test_collect_paginates_and_excludes_forks(self):
        own = dict(full_name="owner/own", fork=False, private=False, stargazers_count=3)
        fork = dict(full_name="owner/fork", fork=True, private=False, stargazers_count=999)
        def fake_api(path, **params):
            if path.endswith("/repos"):
                return [fork] * 100 if params["page"] == 1 else [own]
            if path.endswith("/languages"):
                self.assertEqual(path, "repos/owner/own/languages")
                return {"Python": 40}
            return {"total_count": 7}
        with patch.object(statistics, "api", side_effect=fake_api):
            stats, languages = statistics.collect(NOW)
        self.assertEqual(dict(stats)["Stars earned"], 3)
        self.assertEqual(dict(stats)["Public repositories · excluding forks"], 1)
        self.assertEqual(languages, {"Python": 40})
        ElementTree.fromstring(statistics.render_stats(stats, NOW))


if __name__ == "__main__":
    unittest.main()
