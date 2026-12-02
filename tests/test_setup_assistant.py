import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "stargrad_voice_setup.py"
SPEC = importlib.util.spec_from_file_location("stargrad_voice_setup", SCRIPT)
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class MenuTests(unittest.TestCase):
    def test_menu_has_only_three_user_actions(self):
        output = io.StringIO()
        with patch.object(setup, "ask", return_value="0"):
            with redirect_stdout(output):
                self.assertEqual(setup.interactive(), 0)
        text = output.getvalue()
        self.assertIn("Подготовить новый компьютер", text)
        self.assertIn("Установить и проверить телефон", text)
        self.assertIn("Локальные тесты и сборка", text)
        self.assertNotIn("Диагностика компьютера", text)
        self.assertNotIn("Drive upload", text)

    def test_mobile_flow_does_not_run_unit_tests_or_build(self):
        with patch.object(setup, "ask", return_value="2"), \
             patch.object(setup, "mobile_setup_cycle", return_value=True) as mobile, \
             patch.object(setup, "run_tests") as tests, \
             patch.object(setup, "build_apk") as build:
            self.assertEqual(setup.interactive(), 0)
        mobile.assert_called_once()
        tests.assert_not_called()
        build.assert_not_called()

    def test_install_refuses_to_interrupt_active_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apk = root / setup.APK_REL
            apk.parent.mkdir(parents=True)
            apk.write_bytes(b"debug-apk")
            with patch.object(setup, "ROOT", root), \
                 patch.object(setup, "recording_service_is_active", return_value=True), \
                 patch.object(setup, "apk_signer") as signer:
                self.assertFalse(setup.install_apk("adb", "serial"))
                signer.assert_not_called()

    def test_idle_foreground_service_does_not_block_safe_install(self):
        dump = "RecordActivityMonitor dump time: 17:36:14\n\nAudio event log: recording activity received by AudioService"
        with patch.object(setup, "adb_call", return_value=dump):
            self.assertFalse(setup.recording_service_is_active("adb", "serial"))

    def test_active_microphone_client_blocks_install(self):
        dump = "RecordActivityMonitor dump time: 17:36:14\n  riid: 42 uid: 10181 session: 99 source: MIC\nAudio event log:"
        with patch.object(setup, "adb_call", return_value=dump):
            self.assertTrue(setup.recording_service_is_active("adb", "serial"))

    def test_unknown_microphone_dump_fails_closed(self):
        with patch.object(setup, "adb_call", return_value="unsupported dump"):
            self.assertTrue(setup.recording_service_is_active("adb", "serial"))

    def test_local_validation_marker_is_bound_to_source_and_apk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apk = root / "app.apk"
            marker = root / "validation.json"
            apk.write_bytes(b"apk-v1")
            setup.write_local_validation(marker, "fingerprint-1", apk)
            self.assertTrue(setup.local_validation_is_current(
                marker, "fingerprint-1", apk
            ))
            self.assertFalse(setup.local_validation_is_current(
                marker, "fingerprint-2", apk
            ))
            apk.write_bytes(b"apk-v2")
            self.assertFalse(setup.local_validation_is_current(
                marker, "fingerprint-1", apk
            ))


if __name__ == "__main__":
    unittest.main()
