#!/usr/bin/env python3
"""Add the USB device filter to the main activity of Flet's build template, and keep that activity single.

Android shows "Open APRS & Packet to handle <device>?" when a radio is plugged in only if the activity
has the USB_DEVICE_ATTACHED intent filter (pyproject: tool.flet.android.activity) AND a <meta-data>
pointing to the list of devices (src/android_res/xml/device_filter.xml). Flet 1.1.2's template has no
place for activity meta-data, so the release workflow downloads the template, adds the line here and
builds the Android app from it:  python3 packaging/android/patch_template.py <template>/build

One activity, one task: Flet's template has launchMode="singleTop" with an empty taskAffinity, so "Open" after an
update (or a launch from another app) started a second copy of the app next to the old one. singleTask with the
package's own affinity brings the running one to the front instead.

--play: the build for Google Play is not offered as an Android TV app (Flet's template says it is one, and Google
Play then wants a TV banner and a screen worked with a remote control).
"""

import re
import sys
from pathlib import Path

ANCHOR = "<!-- flet: end of activity intent filters {% endfor %} -->"
LINE = ('\n            <meta-data android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED"'
        ' android:resource="@xml/device_filter" />')

manifest = Path(sys.argv[1]) / "{{cookiecutter.out_dir}}" / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
text = manifest.read_text(encoding="utf-8")
if "USB_DEVICE_ATTACHED" not in text:
    if ANCHOR not in text:
        sys.exit(f"The template changed: no '{ANCHOR}' in {manifest}")
    manifest.write_text(text.replace(ANCHOR, ANCHOR + LINE, 1), encoding="utf-8")
text = manifest.read_text(encoding="utf-8")
SINGLE_TOP = 'android:launchMode="singleTop"'
if 'android:launchMode="singleTask"' not in text:
    if SINGLE_TOP not in text:
        sys.exit(f"The template changed: no '{SINGLE_TOP}' in {manifest}")
    text = text.replace(SINGLE_TOP, 'android:launchMode="singleTask"', 1)
    text = text.replace('\n            android:taskAffinity=""', "", 1)  # the package's own affinity: one task
    manifest.write_text(text, encoding="utf-8")
# A library's "needs a camera" wins over our "false" unless ours says it replaces it
FEATURE = 'android:required="{% if v == True %}true{% else %}false{% endif %}" />'
if 'tools:replace="android:required"' not in text:
    if FEATURE not in text:
        sys.exit(f"The template changed: no uses-feature line in {manifest}")
    text = text.replace(FEATURE, FEATURE.replace(" />", ' tools:replace="android:required" />'), 1)
    manifest.write_text(text, encoding="utf-8")
if "--play" in sys.argv[2:]:
    text, found = re.subn(r'\n *<category android:name="android.intent.category.LEANBACK_LAUNCHER" />[^\n]*', "", text)
    if not found and "LEANBACK_LAUNCHER" in text:
        sys.exit(f"The template changed: LEANBACK_LAUNCHER not removed from {manifest}")
    manifest.write_text(text, encoding="utf-8")
print("USB device filter added, the main activity single (singleTask), in", manifest)
