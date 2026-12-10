import datetime
import pathlib
import plistlib
import runpy
import struct
import tempfile
import unittest
import zipfile

IOS = pathlib.Path(__file__).resolve().parents[1] / "ios"
verify = runpy.run_path(str(IOS / "verify-ipa.py"))["verify"]
check = runpy.run_path(str(IOS / "check-profile.py"))["check"]


def binary(platform):
    return (struct.pack("<8I", 0xfeedfacf, 0x0100000c, 0, 2, 1, 24, 0, 0)
            + struct.pack("<6I", 0x32, 24, platform, 0, 0, 0))


class DevicePackageTest(unittest.TestCase):
    def test_nested_binary_platform(self):
        for platform in (2, 7):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as tmp:
                path = pathlib.Path(tmp) / "test.ipa"
                with zipfile.ZipFile(path, "w") as archive:
                    root = "Payload/Rumium.app/"
                    archive.writestr(root + "Info.plist", plistlib.dumps({
                        "CFBundleIdentifier": "io.github.neburalis.rumium",
                        "CFBundleDisplayName": "Rumium", "CFBundleExecutable": "Chromium",
                        "CFBundleSupportedPlatforms": ["iPhoneOS"]}))
                    archive.writestr(root + "Chromium", binary(2))
                    archive.writestr(root + "Frameworks/Test.framework/Test", binary(platform))
                if platform == 2:
                    verify(path)
                else:
                    with self.assertRaisesRegex(ValueError, "iPhoneOS"):
                        verify(path)

    def test_caps_and_expiry(self):
        entitlements = {"application-identifier": "TEST.browser",
                        "com.apple.security.application-groups": ["group.test.chrome"],
                        "com.apple.developer.kernel.extended-virtual-addressing": True}
        profile = {"Entitlements": dict(entitlements), "ProvisionedDevices": ["123"],
                   "ApplicationIdentifierPrefix": ["TEST"],
                   "ExpirationDate": datetime.datetime(2099, 1, 1)}
        check(profile, entitlements, "browser", "123")
        with self.assertRaisesRegex(ValueError, "Device"):
            check(profile, entitlements, "browser", "456")
        with self.assertRaisesRegex(ValueError, "incompatible"):
            check(profile, dict(entitlements, **{"com.apple.security.application-groups":
                                                  ["group.other"]}), "browser", None)
        profile["ExpirationDate"] = datetime.datetime(2000, 1, 1)
        with self.assertRaisesRegex(ValueError, "Expired"):
            check(profile, entitlements, "browser", None)
