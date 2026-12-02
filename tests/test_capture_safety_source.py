import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "app/src/main/AndroidManifest.xml"
QUICK = ROOT / "app/src/main/java/com/stargrad/voice/QuickRecordActivity.kt"
MAIN = ROOT / "app/src/main/java/com/stargrad/voice/MainActivity.kt"
SERVICE = ROOT / "app/src/main/java/com/stargrad/voice/service/RecordingService.kt"
HOME = ROOT / "app/src/main/java/com/stargrad/voice/ui/HomeScreen.kt"
SHORTCUTS = ROOT / "app/src/main/res/xml/shortcuts.xml"

class CaptureSafetySourceTests(unittest.TestCase):
    def test_quick_record_activity_is_not_exported(self):
        manifest = MANIFEST.read_text(encoding="utf-8")
        activity = re.search(r'<activity\s+android:name="\.QuickRecordActivity"(?P<attrs>[^>]*)>', manifest)
        self.assertIsNotNone(activity)
        self.assertRegex(activity.group("attrs"), r'android:exported="false"')

    def test_quick_record_activity_requires_its_explicit_action(self):
        source = QUICK.read_text(encoding="utf-8")
        self.assertRegex(source, r'intent\?\.action\s*!=\s*ACTION_QUICK_RECORD')

    def test_static_launcher_shortcut_uses_the_allowed_action(self):
        source = SHORTCUTS.read_text(encoding="utf-8")
        self.assertIn('android:action="com.stargrad.voice.action.QUICK_RECORD"', source)

    def test_quick_record_entry_requires_notifications_to_be_enabled(self):
        source = QUICK.read_text(encoding="utf-8")
        self.assertIn("areNotificationsEnabled()", source)

    def test_service_start_has_shared_capture_permission_gate(self):
        source = SERVICE.read_text(encoding="utf-8")
        start = re.search(r'fun start\(context: Context\)\s*\{(?P<body>.*?)\n\s*\}', source, re.S)
        self.assertIsNotNone(start)
        self.assertIn("CaptureSafetyPolicy.canStartCapture", start.group("body"))
        self.assertIn("areNotificationsEnabled()", start.group("body"))
        self.assertIn("IMPORTANCE_NONE", start.group("body"))

    def test_main_activity_does_not_autostart_without_visible_notifications(self):
        source = MAIN.read_text(encoding="utf-8")
        auto = re.search(r'private fun maybeAutoStart\(\)\s*\{(?P<body>.*?)\n\s*\}', source, re.S)
        self.assertIsNotNone(auto)
        self.assertIn("CaptureSafetyPolicy.canStartCapture", auto.group("body"))
        self.assertIn("areNotificationsEnabled()", source)

    def test_inactive_ui_never_claims_scheduled_recording_is_active(self):
        source = HOME.read_text(encoding="utf-8")
        self.assertNotIn('else "Scheduled"', source)
        self.assertIn('"NOT RECORDING"', source)
        self.assertIn('"Check app permissions"', source)

    def test_microphone_inspection_failure_fails_closed(self):
        source = SERVICE.read_text(encoding="utf-8")
        method = re.search(r'private fun isCurrentMicClientSilenced\(\): Boolean = try(?P<body>.*?)(?=\n    private fun handleMicrophoneSilenced)', source, re.S)
        self.assertIsNotNone(method)
        catch = re.search(r'catch\s*\(e: Exception\)\s*\{(?P<body>.*?)\n    \}', method.group("body"), re.S)
        self.assertIsNotNone(catch)
        self.assertRegex(catch.group("body"), r'\n\s*true\s*$')

if __name__ == "__main__":
    unittest.main()
