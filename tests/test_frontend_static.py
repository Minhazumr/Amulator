"""Static-frontend invariants: honesty labels, collapsed MCP, packaging.

Stdlib only. These check the shipped files, not a running app:
no emulator/preview/phone is exercised here.
"""

import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = ROOT / "app"


def read(path):
    return path.read_text(encoding="utf-8")


class FrontendFilesTest(unittest.TestCase):
    def test_files_exist_and_under_line_cap(self):
        for name in ("index.html", "styles.css", "main.js", "sample-data.js", "core-state.js",
                     "README.md", "tauri.conf.example.json"):
            path = APP / name
            self.assertTrue(path.is_file(), f"missing app/{name}")
            self.assertLessEqual(len(read(path).splitlines()), 400, name)

    def test_sample_and_limits_visible(self):
        html = read(APP / "index.html")
        self.assertGreaterEqual(html.count("SAMPLE"), 5)  # app bar + views
        self.assertIn("not real Android", html)
        self.assertIn("Nothing is connected", html)
        data = read(APP / "sample-data.js")
        self.assertIn("virtualization", data)
        self.assertIn("no VM snapshots", data)
        shell_html = read(ROOT / "crates" / "shell" / "ui" / "index.html")
        self.assertIn("SAMPLE", shell_html)
        self.assertIn("sample", shell_html.lower().split("<title>")[1].split("</title>")[0])
        self.assertIn("not real Android", shell_html)
        self.assertIn("fixture-backed", shell_html)

    def test_developer_details_collapsed_never_auto_expanded(self):
        html = read(APP / "index.html")
        match = re.search(r'<details[^>]*id="dev-details"[^>]*>', html)
        self.assertIsNotNone(match)
        self.assertNotIn("open", match.group(0))
        self.assertIn("Developer details", html)
        for name in ("main.js", "core-state.js"):
            js = read(APP / name)
            # Code must never open the dev panel programmatically.
            self.assertNotRegex(js, r"dev-details[\"']\)\.open\s*=")
            self.assertNotIn("devDetails.open", js)
            self.assertNotRegex(js, r"\.open\s*=\s*true.*dev", name)

    def test_no_fake_window_controls_or_remote_assets(self):
        html = read(APP / "index.html")
        # No remote src/href assets (the Tauri IPC origin in the CSP is
        # not a fetched asset).
        self.assertNotRegex(html, r'(?:src|href)="https?://')
        for fake in ("caption-btn", "window-controls", "traffic-light"):
            self.assertNotIn(fake, html.lower())
        self.assertIn("Content-Security-Policy", html)

    def test_multiple_sample_tests_grouped(self):
        data = read(APP / "sample-data.js")
        self.assertGreaterEqual(data.count('status: "passed"'), 10)
        self.assertGreaterEqual(data.count('status: "failed"'), 1)
        self.assertGreaterEqual(data.count('status: "not-run"'), 2)
        js = read(APP / "main.js")
        for group in ("failed", "passed", "not-run"):
            self.assertIn(group, js)

    def test_views_present(self):
        html = read(APP / "index.html")
        for view in ("home", "session", "results", "devices", "settings"):
            self.assertIn(f'id="view-{view}"', html)


class CoreWiringTest(unittest.TestCase):
    def test_gui_invokes_core_state_and_keeps_sample_fallback(self):
        main = read(APP / "main.js")
        core = read(APP / "core-state.js")
        self.assertIn('invoke("app_state")', core)
        self.assertIn("applyCoreState", main)
        self.assertIn("fetchAppState", main)
        # Session/settings remain sample; core results replace sample.
        self.assertIn("Running and Settings remain sample", main)
        self.assertIn("normalizeResults(state.results)", main)
        shell = read(ROOT / "crates" / "shell" / "src" / "main.rs")
        self.assertIn("fn app_state", shell)
        self.assertIn("app_state]", shell)
        state = read(ROOT / "crates" / "core" / "src" / "state.rs")
        self.assertIn('"session": null', state)

    def test_shell_config_icons_and_frontend(self):
        config = json.loads(read(APP.parent / "crates" / "shell" / "tauri.conf.json"))
        self.assertEqual(config["build"]["frontendDist"], "../../app")
        self.assertTrue(config["app"]["windows"][0]["decorations"])
        for icon in config["bundle"]["icon"]:
            self.assertTrue((ROOT / "crates" / "shell" / icon).is_file(), icon)
        for target in ("nsis", "msi", "app", "dmg", "deb", "rpm"):
            self.assertIn(target, config["bundle"]["targets"])


class PackagingDraftTest(unittest.TestCase):
    def test_tauri_example_config(self):
        config = json.loads(read(APP / "tauri.conf.example.json"))
        self.assertEqual(config["build"]["frontendDist"], "../app")
        self.assertTrue(config["app"]["windows"][0]["decorations"])
        targets = config["bundle"]["targets"]
        for target in ("nsis", "msi", "dmg", "deb", "rpm"):
            self.assertIn(target, targets)
        mode = config["bundle"]["windows"]["webviewInstallMode"]["type"]
        self.assertEqual(mode, "downloadBootstrapper")

    def test_workflow_matrix_and_honesty_guards(self):
        workflow = read(ROOT / ".github" / "workflows" / "build.yml")
        for runner in ("windows-latest", "macos-latest", "ubuntu-24.04"):
            self.assertIn(runner, workflow)
        for bundles in ("nsis,msi", "app,dmg", "deb,rpm"):
            self.assertIn(bundles, workflow)
        self.assertIn("UNSIGNED DEV BUILD", workflow)
        self.assertIn("workflow_dispatch", workflow)
        self.assertIn("scripts/size_ram_gate.py", workflow)
        self.assertIn("SHA256SUMS.txt", workflow)
        # Secrets by name only; no inline key material.
        self.assertNotIn("BEGIN", workflow)
        # packaging.yml is a thin caller, not a second drifting matrix.
        packaging = read(ROOT / ".github" / "workflows" / "packaging.yml")
        self.assertIn("uses: ./.github/workflows/build.yml", packaging)
        self.assertNotIn("windows-latest", packaging)

    def test_packaging_doc_caveats(self):
        doc = read(ROOT / "docs" / "PACKAGING.md")
        for term in ("SmartScreen", "Gatekeeper", "notarization",
                     "WebView2", "WebKitGTK", "unsigned",
                     "windows-latest", "macos-latest", "ubuntu-24.04",
                     "windows-x64", "macos-arm64", "linux-x64",
                     "amulator-<label>-unsigned-dev", "UNSIGNED-DEV-BUILD.txt"):
            self.assertIn(term, doc)


if __name__ == "__main__":
    unittest.main()
