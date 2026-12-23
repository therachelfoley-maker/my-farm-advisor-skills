#!/usr/bin/env python3
"""Tests for the hosted web-app publisher (scripts/publish_web_app.py)."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import publish_web_app as pub  # noqa: E402


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class PublishWebAppTests(unittest.TestCase):
    def make_outdir(self, root: Path, html_body: str = "<h1>Dashboard</h1><p>ok</p>") -> Path:
        out = root / "out"
        (out / "data").mkdir(parents=True)
        (out / "dashboard.html").write_text(
            "<!doctype html><html><head><title>Test dashboard</title></head><body>"
            + html_body
            + "</body></html>",
            encoding="utf-8",
        )
        (out / "data" / "dashboard.json").write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "generated_utc": "2026-12-23T00:53:06Z",
                    "title": "ia-grower / iowa-farm grower historical dashboard",
                    "grower": "ia-grower",
                    "farm": "iowa-farm",
                }
            ),
            encoding="utf-8",
        )
        return out

    def test_publish_writes_shell_manifest_version_and_release(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = self.make_outdir(Path(td))
            original_dashboard = (out / "dashboard.html").read_bytes()
            result = pub.publish(out, None, None)
            self.assertEqual(result["release_id"], "2026.12.23-1")
            self.assertEqual(result["release_url"], "releases/2026.12.23-1/dashboard.html")
            self.assertEqual(result["dashboard_bytes"], len(original_dashboard))
            self.assertEqual(result["dashboard_sha256"], sha256_bytes(original_dashboard))
            # standalone file untouched
            self.assertEqual((out / "dashboard.html").read_bytes(), original_dashboard)
            for rel in result["files"]:
                self.assertTrue((out / rel).is_file(), f"missing {rel}")
            # release copy byte-identical
            rel_copy = (out / result["release_url"]).read_bytes()
            self.assertEqual(rel_copy, original_dashboard)
            # version descriptor matches
            v = json.loads((out / "version.json").read_text())
            self.assertEqual(v["release_id"], result["release_id"])
            self.assertEqual(v["dashboard_sha256"], result["dashboard_sha256"])
            self.assertEqual(v["dashboard_bytes"], len(original_dashboard))
            self.assertEqual(v["data_snapshot_utc"], "2026-12-23T00:53:06Z")
            self.assertEqual(v["grower"], "ia-grower")
            self.assertEqual(v["release_url"], result["release_url"])
            # manifest
            m = json.loads((out / "manifest.webmanifest").read_text())
            self.assertEqual(m["start_url"], "./index.html")
            self.assertEqual(m["scope"], "./")
            self.assertEqual(m["display"], "standalone")
            self.assertEqual(len(m["icons"]), 3)
            for icon in m["icons"]:
                self.assertTrue((out / icon["src"]).is_file(), icon["src"])
            # Cloudflare-style cache headers
            hdr = (out / "_headers").read_text()
            self.assertIn("/version.json", hdr)
            self.assertIn("no-store", hdr)
            self.assertIn("/releases/*", hdr)
            self.assertIn("immutable", hdr)
            # icons are PNGs
            for name in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
                data = (out / "icons" / name).read_bytes()
                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"), name)

    def test_shell_and_worker_are_offline_safe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = self.make_outdir(Path(td))
            pub.publish(out, None, None)
            shell = (out / "index.html").read_text(encoding="utf-8")
            sw = (out / "sw.js").read_text(encoding="utf-8")
            for name, text in (("index.html", shell), ("sw.js", sw)):
                self.assertNotIn("http://", text, name)
                self.assertNotIn("https://", text, name)
            for needle in ("version.json", "sw.js", "manifest.webmanifest", "Check now", "Restart to update", "Use previous version"):
                self.assertIn(needle, shell)
            for needle in ("SHELL_CACHE", "RELEASES_CACHE", "version.json", "releases/", "X-MFA-Candidate"):
                self.assertIn(needle, sw)
            # shell JS parses under node if available
            node = shutil.which("node")
            if node:
                start = shell.index("<script>") + len("<script>")
                end = shell.index("</script>", start)
                with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
                    fh.write(shell[start:end])
                    js_path = fh.name
                try:
                    r = subprocess.run([node, "--check", js_path], capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stderr)
                finally:
                    Path(js_path).unlink(missing_ok=True)
                r2 = subprocess.run([node, "--check", str(out / "sw.js")], capture_output=True, text=True)
                self.assertEqual(r2.returncode, 0, r2.stderr)

    def test_republish_same_snapshot_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = self.make_outdir(Path(td))
            first = pub.publish(out, None, None)
            second = pub.publish(out, None, None)
            self.assertEqual(first["release_id"], second["release_id"])
            releases = sorted(p.name for p in (out / "releases").iterdir() if p.is_dir())
            self.assertEqual(releases, ["2026.12.23-1"])

    def test_changed_dashboard_creates_next_release_sequence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = self.make_outdir(Path(td))
            first = pub.publish(out, None, None)
            (out / "dashboard.html").write_text(
                "<!doctype html><html><head><title>Test dashboard v2</title></head><body><h1>Dashboard v2</h1></body></html>",
                encoding="utf-8",
            )
            second = pub.publish(out, None, None)
            self.assertEqual(second["release_id"], "2026.12.23-2")
            self.assertNotEqual(first["dashboard_sha256"], second["dashboard_sha256"])
            dirs = sorted(p.name for p in (out / "releases").iterdir() if p.is_dir())
            self.assertEqual(dirs, ["2026.12.23-1", "2026.12.23-2"])
            # first release still points at old content
            old = (out / "releases" / "2026.12.23-1" / "dashboard.html").read_text()
            self.assertIn("Test dashboard</title>", old)
            new = (out / "releases" / "2026.12.23-2" / "dashboard.html").read_text()
            self.assertIn("Dashboard v2", new)

    def test_custom_app_name(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = self.make_outdir(Path(td))
            pub.publish(out, "My Custom Grower App", "Custom")
            m = json.loads((out / "manifest.webmanifest").read_text())
            self.assertEqual(m["name"], "My Custom Grower App")
            self.assertEqual(m["short_name"], "Custom")
            self.assertIn("My Custom Grower App", (out / "index.html").read_text())

    def test_node_smoke_when_available(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        smoke = SKILL_ROOT / "tests" / "web_app_smoke.mjs"
        with tempfile.TemporaryDirectory() as td:
            out = self.make_outdir(Path(td))
            pub.publish(out, None, None)
            r = subprocess.run([node, str(smoke), str(out / "index.html")], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + "\n" + r.stderr)
            self.assertIn("ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
