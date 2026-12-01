# Android capture safety hardening ? 2026-12-01

## Implemented
- `QuickRecordActivity` is `exported=false`; it rejects missing or unexpected actions. Existing app-owned shortcut, tile and notification intents all set `com.stargrad.voice.action.QUICK_RECORD`.
- Shared `CaptureSafetyPolicy` requires `RECORD_AUDIO`, runtime `POST_NOTIFICATIONS` on API 33+, app-wide notifications enabled, and the recording notification channel not blocked. MainActivity, QuickRecordActivity and RecordingService.start enforce the rule.
- Home screen reports `NOT RECORDING` while capture is inactive and offers a direct Android app-settings link for permission recovery.
- Microphone inspection exceptions fail closed and trigger the existing silence pause path.

## Verification evidence
- Python source + setup assistant tests: 20/20 PASS (`py -3 -m unittest discover -s tests -p test_*.py -v`).
- Kotlin JUnit tests: 30/30 PASS using JUnitCore directly against the compiled debug/debugUnitTest class directories. Classes: Mp4MetadataWriterTest, RecordingScheduleTest, RecordingSequenceTest, RetentionPolicyTest, StoragePolicyTest, CaptureSafetyPolicyTest (4 cases).
- Debug APK: `:app:assembleDebug --no-daemon --max-workers=1 --no-watch-fs --console=plain --rerun-tasks` ? BUILD SUCCESSFUL, 35 actionable tasks.
- `git diff --check`: PASS (only Git CRLF normalization warnings).
- Gradle `:app:testDebugUnitTest` itself is not clean on this host: Gradle Test Executor exits with `ClassNotFoundException: worker.org.gradle.process.internal.worker.GradleWorkerMain` / closed stdin. The compiled tests were therefore run directly with JUnitCore; this is not reported as a successful Gradle test task.

## Not done / acceptance still open
- No APK installed and no app launched on S55. Existing recording data and active `.part` files were not touched.
- Device E2E for notification-denied state, shortcut/tile launch, process death and reboot is pending.
- Acoustic near-silence detection, Drive per-object checksum readback, storage-full UX and Drive-auth-expiry UX remain open.

## APK
The debug APK was built locally at `app/build/outputs/apk/debug/app-debug.apk`; SHA-256: 43E1F1D6B77873999859BADDC294F114D9AB8EEECD13638E02733C7BCB043A3D. The APK has not been installed on the test phone.

## GitHub
- Commit: `3d15f020e276ed123bcd834affd6312c75cf7c98`
- Branch: `fix/upload-active-segment-guard`
- Remote: `fork` (`n0namer/voice-recorder`)
- `git ls-remote` readback matched local HEAD.
