import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
prepare = runpy.run_path(str(ROOT / "ios/prepare.py"))["prepare"]
overlay = prepare.__globals__["overlay"]


class IOSOverlayTest(unittest.TestCase):
    def test_packaged_anchor_matches_lock(self):
        root = (ROOT / "ios/browser/root.der").read_bytes()
        lock = json.loads((ROOT / "upstream.json").read_text())
        self.assertEqual(hashlib.sha256(root).hexdigest(), lock["root"]["der_sha256"])

    def test_apply_to_clean_upstream_then_preserve_local_edits(self):
        upstream = ROOT / "checkout/src"
        if not (upstream / ".git").exists():
            self.skipTest("pinned Chromium checkout required")
        files = re.findall(r"^--- a/(.+)$", (ROOT / "ios/browser.patch").read_text(), re.M)
        with tempfile.TemporaryDirectory() as directory:
            src = Path(directory)
            def git(*args):
                return subprocess.check_output(["git", "-C", src, *args])
            git("init", "-q")
            for name in files:
                path = src / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(subprocess.check_output(
                    ["git", "-C", upstream, "show", f"{overlay.PIN}:{name}"]))
            (src / "net/cert").mkdir(parents=True)
            git("add", ".")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "-c", "commit.gpgSign=false", "commit", "-qm", "upstream files")
            with patch.object(overlay, "PIN", git("rev-parse", "HEAD").decode().strip()):
                prepare(src)
                prepare(src)
                header = src / "ios/web/security/rumium_ios_trust.h"
                self.assertEqual(header.read_bytes(), (ROOT / "ios/browser" / header.name).read_bytes())
                header.write_text("// local edit\n")
                with self.assertRaisesRegex(ValueError, "Conflicting overlay"):
                    prepare(src)
                self.assertEqual(header.read_text(), "// local edit\n")
