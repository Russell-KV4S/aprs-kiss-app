#!/usr/bin/env python3
"""Is this .aab what Google Play may get? Reads its real manifest and libraries (the release workflow runs it).

    python3 packaging/play/check_aab.py aprs-kiss-X.Y.Z-google-play.aab      (needs aapt2 from the Android SDK)

A library can bring in a permission nobody here asked for (flet-camera: the microphone), and Google Play shows and
questions each one. So the list is exact: a new permission has to be added here, to the privacy policy
(packaging/flatpak/site/privacy.html) and to the Data safety answers (README.cs.md) on purpose.
"""

from __future__ import annotations

import os
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PACKAGE = "io.github.michalsiman.aprs_kiss_app"
TARGET_SDK = 36
PAGE = 16384  # 64-bit libraries have to load on devices with 16 KB memory pages
PERMISSIONS = {f"android.permission.{name}" for name in (
    "INTERNET", "ACCESS_NETWORK_STATE", "CHANGE_WIFI_MULTICAST_STATE", "CAMERA", "ACCESS_FINE_LOCATION",
    "ACCESS_COARSE_LOCATION", "FOREGROUND_SERVICE", "FOREGROUND_SERVICE_LOCATION", "WAKE_LOCK", "POST_NOTIFICATIONS",
    "BLUETOOTH", "BLUETOOTH_ADMIN", "BLUETOOTH_CONNECT", "BLUETOOTH_SCAN",
    "WRITE_EXTERNAL_STORAGE",  # the camera library, up to Android 9 only
)} | {f"{PACKAGE}.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION"}


def aapt2() -> str:
    roots = [os.environ.get(k) for k in ("ANDROID_HOME", "ANDROID_SDK_ROOT")] + [str(Path.home() / "Android/Sdk")]
    found = [p for root in roots if root for p in Path(root).glob("build-tools/*/aapt2")]
    if not found:
        sys.exit("aapt2 not found: set ANDROID_HOME")
    return str(max(found, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.name)]))


def manifest(aab: zipfile.ZipFile) -> tuple[str, str]:
    """What aapt2 says about the app, and its manifest as it is. aapt2 reads an .apk, so the bundle's base module is put together as one."""
    with tempfile.TemporaryDirectory() as tmp:
        proto, binary = Path(tmp, "proto.apk"), Path(tmp, "binary.apk")
        with zipfile.ZipFile(proto, "w") as out:
            for name in aab.namelist():
                if name == "base/manifest/AndroidManifest.xml":
                    out.writestr("AndroidManifest.xml", aab.read(name))
                elif name == "base/resources.pb" or name.startswith("base/res/"):
                    out.writestr(name.removeprefix("base/"), aab.read(name))
        tool = aapt2()
        subprocess.run([tool, "convert", "--output-format", "binary", "-o", binary, proto], check=True)
        return tuple(subprocess.run([tool, "dump", *what, binary], check=True, capture_output=True, text=True).stdout
                     for what in (["badging"], ["xmltree", "--file", "AndroidManifest.xml"]))


def permissions(tree: str) -> set[str]:
    """The permissions the manifest itself asks for: badging adds READ_EXTERNAL_STORAGE to every WRITE_EXTERNAL_STORAGE
    by itself, also to one for old Androids only."""
    return set(re.findall(r"E: uses-permission(?:-sdk-23)? [^\n]*\n\s*A: [^\n]*:name\([^\n]*?\)=\"([^\"]+)\"", tree))


def alignment(data: bytes) -> int:
    """The smallest alignment of a 64-bit library's loaded segments."""
    offset, = struct.unpack_from("<Q", data, 32)
    size, count = struct.unpack_from("<HH", data, 54)
    heads = [offset + i * size for i in range(count)]
    return min(struct.unpack_from("<Q", data, h + 48)[0] for h in heads if struct.unpack_from("<I", data, h)[0] == 1)


def problems(path: str) -> list[str]:
    out = []
    with zipfile.ZipFile(path) as aab:
        info, tree = manifest(aab)
        for name in aab.namelist():
            if name.endswith(".so") and re.match(r"base/lib/(arm64-v8a|x86_64)/", name) and alignment(aab.read(name)) < PAGE:
                out.append(f"not for 16 KB pages: {name}")
        if not any(n.startswith("META-INF/") and n.endswith((".RSA", ".EC", ".DSA")) for n in aab.namelist()):
            out.append("not signed")
    if f"package: name='{PACKAGE}'" not in info:
        out.append("another package name")
    target = re.search(r"targetSdkVersion:'(\d+)'", info)
    if not target or int(target[1]) < TARGET_SDK:
        out.append(f"target SDK {target and target[1]}, Google Play wants {TARGET_SDK}")
    if "application-debuggable" in info:
        out.append("a debug build")
    if "leanback-launchable-activity" in info:
        out.append("offered as an Android TV app")
    asked = permissions(tree)
    if not asked:
        out.append("no permissions found in the manifest: this check does not understand it")
    out += [f"asks for {p}" for p in sorted(asked - PERMISSIONS)]
    needed = re.findall(r"^\s*uses-feature: name='([^']+)'", info, re.M)
    out += [f"only for devices with {f}" for f in needed if f != "android.hardware.faketouch"]
    return out


if __name__ == "__main__":
    bad = problems(sys.argv[1])
    for line in bad:
        print(f"::error::{line}")
    with zipfile.ZipFile(sys.argv[1]) as bundle:
        print("Permissions:", ", ".join(sorted(permissions(manifest(bundle)[1]))))
    print("Not for Google Play" if bad else "Ready for Google Play")
    sys.exit(bool(bad))
