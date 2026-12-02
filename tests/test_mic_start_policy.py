import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIVER = ROOT / "app/src/main/java/com/stargrad/voice/service/RecordingScheduleReceiver.kt"
SERVICE = ROOT / "app/src/main/java/com/stargrad/voice/service/RecordingService.kt"


class MicrophoneStartPolicySourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receiver = RECEIVER.read_text(encoding="utf-8")
        cls.service = SERVICE.read_text(encoding="utf-8")

    def test_alarm_receiver_never_starts_a_microphone_foreground_service(self):
        executable = "\n".join(line.split("//", 1)[0] for line in self.receiver.splitlines())
        self.assertNotIn("startForegroundService(", executable,
                         "AlarmManager receiver must not create a microphone FGS in background")
        self.assertIn("RecordingService.hasAuthorizedForegroundMicService(context)", self.receiver)
        self.assertIn("RecordingSchedule.requiresUserActionToStartMicrophone(", self.receiver)
        self.assertIn("Scheduled start deferred: no already-authorized foreground microphone service", self.receiver)

    def test_alarm_receiver_only_delivers_to_an_existing_authorized_service(self):
        self.assertRegex(self.receiver, r"context\.startService\s*\(\s*Intent\(context,\s*RecordingService::class\.java\)")
        self.assertIn("postStartRequiredNotification(context", self.receiver)

    def test_service_rejects_sticky_or_background_restart_without_user_authorization(self):
        start = re.search(r"override fun onStartCommand\([^)]*\)\s*:\s*Int\s*\{(?P<body>.*?)\n    \}", self.service, re.S)
        self.assertIsNotNone(start, "onStartCommand() must remain present")
        body = start.group("body")
        guard = body.find("if (!micFgsAuthorized)")
        self.assertGreaterEqual(guard, 0, "unauthorized restart must be rejected before other service work")
        unauthorized_branch = body[guard:body.find("if (intent?.action", guard)]
        executable_branch = "\n".join(line.split("//", 1)[0] for line in unauthorized_branch.splitlines())
        self.assertIn("stopSelf(startId)", executable_branch)
        self.assertIn("return START_NOT_STICKY", executable_branch)
        self.assertNotIn("startForegroundCompat()", executable_branch,
                         "background restart must not create a microphone FGS without user authorization")
        self.assertRegex(self.service, r"@Volatile\s+private var micFgsAuthorized\s*=\s*false")

    def test_every_recording_start_path_rechecks_authorization(self):
        match = re.search(r"private fun startRecording\(\)\s*\{(?P<body>.*?)\n\s*\}", self.service, re.S)
        self.assertIsNotNone(match, "startRecording() must remain present and guarded")
        body = match.group("body")
        self.assertIn("requiresUserActionToStartMicrophone(micFgsAuthorized)", body)
        self.assertIn("Automatic recording resume refused", body)

    def test_only_user_entry_point_grants_foreground_mic_authorization(self):
        start = re.search(r"fun start\(context: Context\)\s*\{(?P<body>[\s\S]*?)\n        }", self.service)
        self.assertIsNotNone(start)
        self.assertIn("micFgsAuthorized = true", start.group("body"))
        self.assertIn("fun hasAuthorizedForegroundMicService(context: Context)", self.service)


if __name__ == "__main__":
    unittest.main()
