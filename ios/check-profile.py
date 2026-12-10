"""Compare final signed app entitlements against an embedded development profile."""
import argparse
import datetime
import pathlib
import plistlib
import subprocess


def permits(grant, request):
    if isinstance(request, list):
        return isinstance(grant, list) and all(
            any(permits(pattern, item) for pattern in grant) for item in request)
    if isinstance(request, str):
        if not isinstance(grant, str):
            return False
        return grant == request or (grant.endswith("*") and request.startswith(grant[:-1]))
    return type(request) is type(grant) and request == grant


def check(profile, signed, bundle_id, device):
    if profile["ExpirationDate"] <= datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None):
        raise ValueError("Expired provisioning profile")
    if not profile.get("ProvisionedDevices"):
        raise ValueError("Expected a device-specific development profile")
    if device and device.lower() not in {d.lower() for d in profile["ProvisionedDevices"]}:
        raise ValueError("Device missing from profile")
    if signed.get("application-identifier") not in {
        prefix + "." + bundle_id for prefix in profile["ApplicationIdentifierPrefix"]
    }:
        raise ValueError("Signed application identifier does not match bundle ID")
    grants = profile["Entitlements"]
    for key, value in signed.items():
        if key not in grants or not permits(grants[key], value):
            raise ValueError(f"Entitlement missing or incompatible: {key}")
    for key in ("com.apple.security.application-groups",
                "com.apple.developer.kernel.extended-virtual-addressing"):
        if not signed.get(key):
            raise ValueError(f"Chromium capability missing from signature: {key}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=pathlib.Path, help="Personally signed .app bundle")
    parser.add_argument("--device", help="Optional iPhone UDID (never printed)")
    args = parser.parse_args()
    try:
        profile = plistlib.loads(subprocess.check_output([
            "security", "cms", "-D", "-i", str(args.app / "embedded.mobileprovision")]))
        signed = plistlib.loads(subprocess.check_output([
            "codesign", "-d", "--entitlements", "-", str(args.app)]))
        bundle = plistlib.loads((args.app / "Info.plist").read_bytes())
        check(profile, signed, bundle["CFBundleIdentifier"], args.device)
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError,
            plistlib.InvalidFileException) as error:
        parser.exit(1, f"Profile check failed: {error}\n")
    print("Entitlements and profile agree. Expiration (UTC):", profile["ExpirationDate"])
