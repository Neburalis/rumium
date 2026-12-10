"""Check the Rumium device package before per-user provisioning."""
import pathlib
import plistlib
import struct
import sys
import zipfile


def verify_binary(stream, name):
    header = stream.read(32)
    if len(header) != 32:
        raise ValueError(f"Truncated Mach-O: {name}")
    magic, cpu, _, _, count, size, _, _ = struct.unpack("<8I", header)
    if magic != 0xfeedfacf or cpu != 0x0100000c:
        raise ValueError(f"Expected a thin ARM64 executable: {name}")
    commands = stream.read(size)
    offset = 0
    platform = None
    for _ in range(count):
        cmd, length = struct.unpack_from("<II", commands, offset)
        if length < 8 or offset + length > len(commands):
            raise ValueError(f"Invalid load command: {name}")
        if cmd == 0x32:  # LC_BUILD_VERSION
            if length < 24:
                raise ValueError(f"Truncated build version: {name}")
            platform, = struct.unpack_from("<I", commands, offset + 8)
        offset += length
    if len(commands) != size or offset != size or platform != 2:
        raise ValueError(f"Expected iPhoneOS load commands: {name}")


def verify(path):
    prefix = "Payload/Rumium.app/"
    with zipfile.ZipFile(path) as ipa:
        entries = ipa.namelist()
        if len(set(entries)) != len(entries):
            raise ValueError("Duplicate ZIP entry")
        info = plistlib.loads(ipa.read(prefix + "Info.plist"))
        if (info.get("CFBundleIdentifier") != "io.github.neburalis.rumium"
                or info.get("CFBundleDisplayName") != "Rumium"
                or info.get("CFBundleSupportedPlatforms") != ["iPhoneOS"]):
            raise ValueError("Unexpected application identity or platform")
        executable = prefix + info["CFBundleExecutable"]
        with ipa.open(executable) as stream:
            verify_binary(stream, executable)
        for name in entries:
            parts = pathlib.PurePosixPath(name).parts
            if name == "Payload/":
                continue
            if parts[:2] != ("Payload", "Rumium.app") or ".." in parts:
                raise ValueError(f"Unexpected package path: {name}")
            if any(part.endswith(".appex") for part in parts):
                raise ValueError(f"Unexpected extension: {name}")
            if name.endswith("/") or name == executable:
                continue
            with ipa.open(name) as stream:
                magic = stream.read(4)
                if magic == bytes.fromhex("cffaedfe"):
                    stream.seek(0)
                    verify_binary(stream, name)
                elif magic in {bytes.fromhex(m) for m in
                               ("cefaedfe", "feedface", "feedfacf", "cafebabe", "cafebabf")}:
                    raise ValueError(f"Unexpected architecture or universal binary: {name}")
        damaged = ipa.testzip()
        if damaged:
            raise ValueError(f"Invalid CRC: {damaged}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa")
    args = parser.parse_args()
    try:
        verify(args.ipa)
    except (ValueError, KeyError, OSError, struct.error, zipfile.BadZipFile,
            plistlib.InvalidFileException) as error:
        parser.exit(1, f"Invalid IPA: {error}\n")
    print("Verified Rumium device IPA layout and ARM64 iPhoneOS binaries")
