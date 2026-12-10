#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
src=${1:-"$root/checkout/src"}
pin=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["chromium"]["revision"])' "$root/upstream.json")
cd "$src"
[[ $(git rev-parse HEAD) == "$pin" ]] || { echo "Expected Chromium $pin" >&2; exit 1; }
[[ $(uname -s) == Darwin ]] || { echo "Device build requires macOS and Xcode" >&2; exit 1; }
xcrun --sdk iphoneos --show-sdk-path >/dev/null
python3 "$root/ios/prepare.py" "$PWD"
export PATH="$root/depot_tools:$PATH"
out=out/Rumium-iphoneos
gn gen "$out" --fail-on-unused-args --args="$(cat "$root/ios/device.gn")"
autoninja -C "$out" ios/chrome/app:chrome
mkdir -p "$root/out/ios"
stage=$(mktemp -d "$root/out/ios/.package.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
app="$stage/Payload/Rumium.app"
mkdir -p "$stage/Payload"
ditto "$out/Chromium.app" "$app"
/usr/libexec/PlistBuddy -c 'Set :CFBundleDisplayName Rumium' "$app/Info.plist"
/usr/libexec/PlistBuddy -c 'Set :CFBundleName Rumium' "$app/Info.plist"
# Preserve the main application's capability requests for the personal signer.
# AutoFill is supplied by the disabled credential provider extension.
python3 - "$stage/request.plist" <<'PY'
import pathlib, plistlib, sys
template = pathlib.Path("ios/chrome/app/resources/Chrome.entitlements").read_bytes()
caps = plistlib.loads(template.replace(b"${IOS_BUNDLE_ID_PREFIX}", b"io.github.neburalis"))
del caps["application-identifier"]  # assigned by the final device signer
del caps["com.apple.developer.authentication-services.autofill-credential-provider"]
pathlib.Path(sys.argv[1]).write_bytes(plistlib.dumps(caps))
PY
while IFS= read -r -d '' nested; do
  codesign --force --sign - "$nested"
done < <(find "$app" -depth \( -name '*.framework' -o -name '*.dylib' \) -print0)
codesign --force --sign - --entitlements "$stage/request.plist" "$app"
codesign --verify --deep --strict "$app"
(cd "$stage" && ditto -c -k --norsrc --keepParent Payload Rumium.ipa)
python3 "$root/ios/verify-ipa.py" "$stage/Rumium.ipa"
mv "$stage/Rumium.ipa" "$root/out/ios/Rumium.ipa"
echo "$root/out/ios/Rumium.ipa"
