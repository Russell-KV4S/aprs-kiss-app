"""Tests for packaging/android/patch_template.py against Flet 1.1.2 template anchors."""

import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATCH_PATH = ROOT / "packaging" / "android" / "patch_template.py"

SPEC = importlib.util.spec_from_file_location("patch_template", PATCH_PATH)
patch_mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(patch_mod)

MANIFEST_STUB = """<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <!-- flet: permission {% for k, v in x %} -->
    <uses-permission android:name="android.permission.INTERNET" />
    <!-- flet: end of permission {% endif %} {% endfor %} -->
    <application>
        <activity android:name=".MainActivity">
            <!-- flet: activity intent filters {% for x in y %} -->
            <!-- flet: end of activity intent filters {% endfor %} -->
        </activity>
        <!-- flet: service {% for name, service in x %} -->
        <!-- flet: end of service {% endfor %} -->
    </application>
</manifest>
"""

GRADLE_STUB = """dependencies {
// flet: dependencies {
// flet: dependencies {% if cookiecutter._options.android_gradle_dependencies %}
// flet: end of dependencies {% endif %}
}
"""

MAIN_ACTIVITY_STUB = """package {{ cookiecutter.org_name_2 }}.{{ cookiecutter.package_name }}

import io.flutter.embedding.android.FlutterFragmentActivity

class MainActivity : FlutterFragmentActivity()
"""


class PatchTemplateTest(unittest.TestCase):
    def test_patch_and_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = pathlib.Path(tmp) / "build"
            app = build / "{{cookiecutter.out_dir}}" / "android" / "app"
            main = app / "src" / "main"
            kt_dir = main / "kotlin" / "{{ cookiecutter.kotlin_dir }}"
            kt_dir.mkdir(parents=True)
            (main / "AndroidManifest.xml").write_text(MANIFEST_STUB, encoding="utf-8")
            (app / "build.gradle.kts").write_text(GRADLE_STUB, encoding="utf-8")
            (kt_dir / "MainActivity.kt").write_text(MAIN_ACTIVITY_STUB, encoding="utf-8")

            patch_mod.patch_template(build)
            manifest_once = (main / "AndroidManifest.xml").read_text(encoding="utf-8")
            gradle_once = (app / "build.gradle.kts").read_text(encoding="utf-8")

            self.assertIn("USB_DEVICE_ATTACHED", manifest_once)
            self.assertIn("androidx.car.app.NAVIGATION_TEMPLATES", manifest_once)
            self.assertIn("com.google.android.gms.car.application", manifest_once)
            self.assertIn(".car.AprsCarAppService", manifest_once)
            self.assertIn(".car.MessageReplyReceiver", manifest_once)
            self.assertIn("androidx.car.app:app:1.4.0", gradle_once)
            self.assertIn("androidx.car.app:app-projected:1.4.0", gradle_once)

            car_kt = kt_dir / "car" / "CarMapScreen.kt"
            self.assertTrue(car_kt.is_file())
            car_src = car_kt.read_text(encoding="utf-8")
            self.assertNotIn("__APP_PACKAGE__", car_src)
            self.assertIn("package {{ cookiecutter.org_name_2 }}.{{ cookiecutter.package_name }}.car", car_src)

            main_act = (kt_dir / "MainActivity.kt").read_text(encoding="utf-8")
            self.assertIn("EXTRA_OPEN_CONVERSATION", main_act)

            bridge_src = (kt_dir / "car" / "CarBridge.kt").read_text(encoding="utf-8")
            self.assertIn("newFixedThreadPool(4)", bridge_src)
            self.assertIn("fun hasListeners()", bridge_src)
            self.assertIn("fun isMessageReason(", bridge_src)

            msg_src = (kt_dir / "car" / "CarMessagesScreen.kt").read_text(encoding="utf-8")
            self.assertIn("CarBridge.isMessageReason(reason)", msg_src)

            renderer_src = (kt_dir / "car" / "AprsMapSurfaceRenderer.kt").read_text(encoding="utf-8")
            self.assertIn("TILE_RETRY_COOLDOWN_MS", renderer_src)
            self.assertIn("scheduleRedraw()", renderer_src)

            # Second run must be idempotent
            patch_mod.patch_template(build)
            self.assertEqual((main / "AndroidManifest.xml").read_text(encoding="utf-8"), manifest_once)
            self.assertEqual((app / "build.gradle.kts").read_text(encoding="utf-8"), gradle_once)


if __name__ == "__main__":
    unittest.main()
