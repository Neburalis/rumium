"""Apply the iOS-only Rumium overlay to the pinned Chromium checkout."""
import argparse
import hashlib
import json
import ssl
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import overlay


def prepare(src):
    def git(*args, **kwargs):
        return subprocess.run(["git", "-C", src, *args], **kwargs)
    if git("rev-parse", "HEAD", capture_output=True, text=True, check=True).stdout.strip() != overlay.PIN:
        raise ValueError("Expected locked Chromium revision")
    der = (ROOT / "ios/browser/root.der").read_bytes()
    generated = overlay.generated(overlay.root_der(ssl.DER_cert_to_PEM_cert(der).encode()))
    security = "ios/web/security/"
    ui = "ios/chrome/browser/webui/ui_bundled/"
    files = {
        security + "rumium_root.h": generated["net/cert/rumium_root.h"],
        security + "rumium_preset.h": generated["chrome/browser/net/rumium_preset.h"],
        ui + "rumium_resources.h": generated["chrome/browser/ui/webui/rumium_resources.h"],
    }
    for name in ("rumium_host.h", "rumium_settings.h"):
        files["net/cert/" + name] = (ROOT / "overlay/net/cert" / name).read_bytes()
    for header in (ROOT / "ios/browser").glob("*.h"):
        files[(ui if header.name == "rumium_ios_ui.h" else security) + header.name] = header.read_bytes()
    patch = str(ROOT / "ios/browser.patch")
    applied = git("apply", "--reverse", "--check", patch, capture_output=True).returncode == 0
    if not applied:
        git("apply", "--check", patch, check=True)
    git_dir = Path(git("rev-parse", "--absolute-git-dir", capture_output=True,
                       check=True, text=True).stdout.strip())
    manifest = git_dir / "rumium-ios-overlay.json"
    previous = json.loads(manifest.read_bytes()) if manifest.exists() else {}
    for name, data in files.items():
        path = src / name
        if path.is_symlink() or path.resolve() != path or (
                path.exists() and path.read_bytes() != data and
                hashlib.sha256(path.read_bytes()).hexdigest() != previous.get(name)):
            raise ValueError(f"Conflicting overlay file: {name}")
    if not applied:
        git("apply", patch, check=True)
    for name, data in files.items():
        (src / name).write_bytes(data)
    manifest.write_text(json.dumps({name: hashlib.sha256(data).hexdigest()
                                    for name, data in files.items()}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    args = parser.parse_args()
    prepare(args.src.resolve())
