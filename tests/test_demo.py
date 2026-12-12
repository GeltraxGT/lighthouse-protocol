"""Slice C demo checks: files exist, self-contained, key labels present."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def read(path):
    return path.read_text(encoding="utf-8")


class TestDemoFiles(unittest.TestCase):
    def test_files_exist(self):
        for rel in ("web/index.html", "web/lighthouse.js", "web/style.css", "index.html"):
            self.assertTrue((ROOT / rel).is_file(), f"missing {rel}")

    def test_root_redirects_to_web(self):
        self.assertIn("web/", read(ROOT / "index.html"))

    def test_no_external_resources(self):
        for name in ("index.html", "lighthouse.js", "style.css"):
            text = read(WEB / name)
            self.assertNotIn("http://", text, name)
            self.assertNotIn("https://", text, name)
            self.assertNotRegex(text, r"""(?:src|href)\s*=\s*["']//""", name)
            self.assertNotIn("@import", text, name)
            self.assertNotRegex(text, r"url\(\s*['\"]?https?:", name)

    def test_local_assets_linked(self):
        html = read(WEB / "index.html")
        self.assertIn('href="style.css"', html)
        self.assertIn('src="lighthouse.js"', html)

    def test_key_labels_present(self):
        html = read(WEB / "index.html")
        for label in (
            "Lighthouse Protocol",
            "in-browser simulation",
            "Direct",
            "Lighthouse",
            "False light",
            "Fog density",
            "Arrived:",
            "Wrecked:",
            "At sea:",
            "Loading simulation",
            "Launch ship",
            "Pause",
            "Reset counters",
            "keyboard",
        ):
            self.assertIn(label, html, label)

    def test_accessibility_hooks(self):
        html = read(WEB / "index.html")
        css = read(WEB / "style.css")
        js = read(WEB / "lighthouse.js")
        self.assertIn('aria-live="polite"', html)          # counters/status in words
        self.assertIn('role="status"', html)
        self.assertIn("aria-pressed", html)                # toggles announce state
        self.assertIn('tabindex="0"', html)                # canvas focusable
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("prefers-reduced-motion", js)
        self.assertIn("keydown", js)                       # keyboard controls

    def test_simulation_vocabulary_in_js(self):
        js = read(WEB / "lighthouse.js")
        for token in (
            "Beacon", "Reef", "HARBOUR", "FALSE LIGHT",
            "wrecked on Reef", "arrived at the harbour",
            "rejected a false-light fix", "accepted a false-light fix",
            "got a fix from Beacon", "requestAnimationFrame",
        ):
            self.assertIn(token, js, token)

    def test_no_console_logging_left(self):
        self.assertNotIn("console.log", read(WEB / "lighthouse.js"))


if __name__ == "__main__":
    unittest.main()
