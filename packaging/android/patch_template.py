#!/usr/bin/env python3
"""Patch Flet's Android build template for USB radios, Android Auto, and Messaging notifications.

1. Adds the USB_DEVICE_ATTACHED <meta-data> to the main activity.
2. Adds AndroidX Car App Library + core-ktx dependencies to android/app/build.gradle.kts.
3. Adds Car App permissions, automotive_app_desc meta-data, AprsCarAppService, and
   MessageReplyReceiver to AndroidManifest.xml.
4. Copies packaging/android/car/*.kt into the app's Kotlin source tree with package
   substitution, and patches MainActivity.kt to forward notification conversation taps.

Usage: python3 packaging/android/patch_template.py <template>/build
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

CAR_SRC_DIR = Path(__file__).resolve().parent / "car"
PKG_PLACEHOLDER = "__APP_PACKAGE__"
TARGET_PKG = "{{ cookiecutter.org_name_2 }}.{{ cookiecutter.package_name }}"

USB_ANCHOR = "<!-- flet: end of activity intent filters {% endfor %} -->"
USB_LINE = ('\n            <meta-data android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED"'
            ' android:resource="@xml/device_filter" />')

PERM_ANCHOR = "<!-- flet: end of permission {% endif %} {% endfor %} -->"
CAR_PERMS = """
    <uses-permission android:name="androidx.car.app.MAP_TEMPLATES" />
    <uses-permission android:name="androidx.car.app.NAVIGATION_TEMPLATES" />
    <uses-permission android:name="androidx.car.app.ACCESS_SURFACE" />"""

SERVICE_ANCHOR = "<!-- flet: end of service {% endfor %} -->"
CAR_COMPONENTS = """
        <meta-data
            android:name="com.google.android.gms.car.application"
            android:resource="@xml/automotive_app_desc" />
        <meta-data
            android:name="androidx.car.app.minCarApiLevel"
            android:value="1" />
        <service
            android:name=".car.AprsCarAppService"
            android:exported="true">
            <intent-filter>
                <action android:name="androidx.car.app.CarAppService" />
                <category android:name="androidx.car.app.category.NAVIGATION" />
            </intent-filter>
        </service>
        <receiver
            android:name=".car.MessageReplyReceiver"
            android:exported="false" />"""

GRADLE_ANCHOR = "// flet: dependencies {"
CAR_GRADLE_DEPS = """    implementation("androidx.car.app:app:1.4.0")
    implementation("androidx.car.app:app-projected:1.4.0")
    implementation("androidx.core:core-ktx:1.13.1")"""

MAIN_ACTIVITY_CONTENT = """package {{ cookiecutter.org_name_2 }}.{{ cookiecutter.package_name }}

import android.content.Intent
import android.os.Bundle
import {{ cookiecutter.org_name_2 }}.{{ cookiecutter.package_name }}.car.CarBridge
import {{ cookiecutter.org_name_2 }}.{{ cookiecutter.package_name }}.car.MessageNotificationHelper
import io.flutter.embedding.android.FlutterFragmentActivity

class MainActivity : FlutterFragmentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handleCarIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleCarIntent(intent)
    }

    private fun handleCarIntent(intent: Intent?) {
        val call = intent?.getStringExtra(MessageNotificationHelper.EXTRA_OPEN_CONVERSATION)
        if (!call.isNullOrBlank()) {
            CarBridge.setPendingOpenCall(call)
        }
    }
}
"""


def _insert_after(text: str, anchor: str, addition: str, marker: str, label: str) -> str:
    if marker in text:
        return text
    if anchor not in text:
        sys.exit(f"The template changed: no '{anchor}' for {label}")
    return text.replace(anchor, anchor + addition, 1)


def patch_template(build_root: Path) -> None:
    app_dir = build_root / "{{cookiecutter.out_dir}}" / "android" / "app"
    manifest = app_dir / "src" / "main" / "AndroidManifest.xml"
    gradle = app_dir / "build.gradle.kts"
    kotlin_root = app_dir / "src" / "main" / "kotlin" / "{{ cookiecutter.kotlin_dir }}"
    main_activity = kotlin_root / "MainActivity.kt"

    m_text = manifest.read_text(encoding="utf-8")
    m_text = _insert_after(m_text, USB_ANCHOR, USB_LINE, "USB_DEVICE_ATTACHED", str(manifest))
    m_text = _insert_after(m_text, PERM_ANCHOR, CAR_PERMS, "androidx.car.app.NAVIGATION_TEMPLATES", str(manifest))
    m_text = _insert_after(m_text, SERVICE_ANCHOR, CAR_COMPONENTS, ".car.AprsCarAppService", str(manifest))
    manifest.write_text(m_text, encoding="utf-8")

    g_text = gradle.read_text(encoding="utf-8")
    g_text = _insert_after(g_text, GRADLE_ANCHOR, "\n" + CAR_GRADLE_DEPS, "androidx.car.app:app:", str(gradle))
    gradle.write_text(g_text, encoding="utf-8")

    car_dest = kotlin_root / "car"
    car_dest.mkdir(parents=True, exist_ok=True)
    for kt_file in sorted(CAR_SRC_DIR.glob("*.kt")):
        content = kt_file.read_text(encoding="utf-8").replace(PKG_PLACEHOLDER, TARGET_PKG)
        (car_dest / kt_file.name).write_text(content, encoding="utf-8")

    if main_activity.exists():
        main_activity.write_text(MAIN_ACTIVITY_CONTENT, encoding="utf-8")


if __name__ == "__main__":
    root = Path(sys.argv[1])
    patch_template(root)
    print("Android template patched (USB + Android Auto) in", root)
