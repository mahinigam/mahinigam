import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import xml.etree.ElementTree as ET


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "update_readme.py"
SPEC = importlib.util.spec_from_file_location("update_readme", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class ReplaceSectionTests(unittest.TestCase):
    def test_replaces_only_the_requested_marked_section(self):
        original = (
            "# Profile\n"
            "<!--START:stats-->\nold stats\n<!--END:stats-->\n"
            "Keep this paragraph.\n"
        )

        updated = MODULE.replace(original, "stats", "**42** repositories")

        self.assertIn("<!--START:stats-->\n**42** repositories\n<!--END:stats-->", updated)
        self.assertIn("Keep this paragraph.", updated)
        self.assertNotIn("old stats", updated)

    def test_missing_markers_raise_a_clear_error(self):
        with self.assertRaisesRegex(RuntimeError, "markers for 'languages' not found"):
            MODULE.replace("# Profile\n", "languages", "generated")


class GeneratedSectionTests(unittest.TestCase):
    def test_build_stats_reports_repository_stars_and_followers(self):
        with patch.object(
            MODULE,
            "api",
            return_value={"public_repos": 12, "followers": 3},
        ):
            stats = MODULE.build_stats(
                [{"stargazers_count": 2}, {"stargazers_count": 5}]
            )

        self.assertEqual(
            stats,
            "**12** public repositories · **7** stars earned · **3** followers",
        )

    def test_build_languages_skips_forks_archived_repos_and_markup(self):
        repos = [
            {"languages_url": "https://api.github.com/repos/example/code/languages"},
            {"languages_url": "ignored", "fork": True},
            {"languages_url": "ignored", "archived": True},
        ]
        with tempfile.TemporaryDirectory() as directory:
            svg_path = Path(directory) / "assets" / "languages.svg"
            with (
                patch.object(MODULE, "LANG_SVG", svg_path),
                patch.object(
                    MODULE,
                    "api",
                    return_value={"Python": 3, "Rust": 1, "HTML": 20},
                ) as api,
            ):
                languages = MODULE.build_languages(repos)
            svg_text = svg_path.read_text(encoding="utf-8")

        api.assert_called_once_with(repos[0]["languages_url"])
        self.assertIn("./assets/languages.svg", languages)
        self.assertIn("Python 75.0%", languages)
        self.assertIn("Rust 25.0%", languages)
        self.assertNotIn("HTML", languages)
        self.assertIn("Python", svg_text)
        self.assertIn("Rust", svg_text)
        self.assertNotIn("HTML", svg_text)
        self.assertIn("75.0%", svg_text)
        self.assertIn("25.0%", svg_text)
        ET.fromstring(svg_text)

    def test_build_languages_aggregates_remaining_languages_into_other(self):
        repos = [{"languages_url": "https://api.github.com/repos/example/poly/languages"}]
        counts = {
            "TypeScript": 578,
            "Python": 253,
            "JavaScript": 92,
            "Rust": 42,
            "Swift": 13,
            "Go": 12,
            "Shell": 10,
        }
        with tempfile.TemporaryDirectory() as directory:
            svg_path = Path(directory) / "languages.svg"
            with (
                patch.object(MODULE, "LANG_SVG", svg_path),
                patch.object(MODULE, "api", return_value=counts),
            ):
                markup = MODULE.build_languages(repos)
            svg_text = svg_path.read_text(encoding="utf-8")

        self.assertIn(
            'alt="Source code distribution: TypeScript 57.8%, Python 25.3%, '
            'JavaScript 9.2%, Rust 4.2%, Swift 1.3%, Other 2.2%"',
            markup,
        )
        self.assertIn("Other", svg_text)
        self.assertIn("2.2%", svg_text)
        self.assertIn("#94A3B8", svg_text)
        ET.fromstring(svg_text)

    def test_render_languages_svg_escapes_special_chars_and_uses_palette(self):
        entries = [
            ("TypeScript", 57.8, 578),
            ("C & C++", 25.3, 253),
            ("JavaScript", 9.2, 92),
            ("Rust", 4.2, 42),
            ("Swift <6>", 1.3, 13),
            ("Other", 2.2, 22),
        ]
        svg_text = MODULE.render_languages_svg(entries, total_bytes=1000)

        root = ET.fromstring(svg_text)
        self.assertEqual(root.attrib["viewBox"], "0 0 880 360")
        self.assertIn("C &amp; C++", svg_text)
        self.assertIn("Swift &lt;6&gt;", svg_text)
        self.assertIn("#00E5FF", svg_text)
        self.assertIn("#FF1E3C", svg_text)
        self.assertIn("#94A3B8", svg_text)
        self.assertIn("SOURCE CODE DISTRIBUTION", svg_text)
        self.assertIn("SCALED RADAR", svg_text)

    def test_build_languages_rate_limit_preserves_existing_svg(self):
        repos = [{"languages_url": "https://api.github.com/repos/example/a/languages"}]
        existing_svg = '<svg xmlns="http://www.w3.org/2000/svg"><text>cached</text></svg>'
        http_429 = urllib.error.HTTPError(
            url=repos[0]["languages_url"],
            code=429,
            msg="Too Many Requests",
            hdrs=None,
            fp=None,
        )
        with tempfile.TemporaryDirectory() as directory:
            svg_path = Path(directory) / "languages.svg"
            svg_path.write_text(existing_svg, encoding="utf-8")
            with (
                patch.object(MODULE, "LANG_SVG", svg_path),
                patch.object(MODULE, "api", side_effect=http_429),
            ):
                with self.assertRaisesRegex(RuntimeError, "rate limit"):
                    MODULE.build_languages(repos)

            self.assertEqual(svg_path.read_text(encoding="utf-8"), existing_svg)

    def test_build_activity_falls_back_to_repository_push_metadata(self):
        repos = [
            {
                "name": "sample-project",
                "pushed_at": "2025-01-02T03:04:05Z",
            }
        ]
        with patch.object(MODULE, "api", side_effect=OSError("offline")):
            activity = MODULE.build_activity(repos)

        self.assertEqual(
            activity,
            "- `2025-01-02` Pushed to "
            "[mahinigam/sample-project](https://github.com/mahinigam/sample-project)",
        )


class UpdaterIntegrationTests(unittest.TestCase):
    def test_failed_section_keeps_cached_content_while_other_sections_update(self):
        original = (
            "<!--START:stats-->\nold stats\n<!--END:stats-->\n"
            "<!--START:languages-->\nold languages\n<!--END:languages-->\n"
            "<!--START:activity-->\nold activity\n<!--END:activity-->\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            readme = Path(directory) / "README.md"
            readme.write_text(original, encoding="utf-8")
            with (
                patch.object(MODULE, "README", readme),
                patch.object(MODULE, "own_repos", return_value=[]),
                patch.object(MODULE, "build_stats", return_value="new stats"),
                patch.object(
                    MODULE,
                    "build_languages",
                    side_effect=RuntimeError("language data unavailable"),
                ),
                patch.object(MODULE, "build_activity", return_value="new activity"),
            ):
                with self.assertRaises(SystemExit) as result:
                    MODULE.main()

            updated = readme.read_text(encoding="utf-8")

        self.assertEqual(result.exception.code, 0)
        self.assertIn("<!--START:stats-->\nnew stats\n<!--END:stats-->", updated)
        self.assertIn(
            "<!--START:languages-->\nold languages\n<!--END:languages-->",
            updated,
        )
        self.assertIn(
            "<!--START:activity-->\nnew activity\n<!--END:activity-->", updated
        )


class ProfileReadmeMarkerTests(unittest.TestCase):
    def test_readme_has_each_generated_section_marker_once(self):
        readme = MODULE.README.read_text(encoding="utf-8")
        for section in ("stats", "languages", "activity"):
            with self.subTest(section=section):
                self.assertEqual(readme.count(f"<!--START:{section}-->"), 1)
                self.assertEqual(readme.count(f"<!--END:{section}-->"), 1)


if __name__ == "__main__":
    unittest.main()
