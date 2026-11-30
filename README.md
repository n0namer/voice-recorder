# Stargrad Voice

**A reusable voice-recording product for Android.** Record hands-free in the background,
start in one tap, keep recordings behind a biometric lock, and back them up to a
visible Google Drive folder. Client-specific deployments are isolated; see
[CLIENT_DEPLOYMENT.md](CLIENT_DEPLOYMENT.md).

<p align="center">
  <img src="play-store-assets/icon-512.png" width="120" alt="Recorder icon" />
</p>

---

## What it does

- 🎙️ **Background recording** — a microphone foreground service keeps recording while
  the app is closed, the screen is off, and through Doze. Audio is split into
  5-minute segments so a crash costs you at most one 5-minute segment. Recording starts automatically when the app opens (enabled by default).
- 🗣️ **Voice-optimized** — mono AAC (`.m4a`) at 16 kHz / 64 kbps: clear speech, small files.
- ⚡ **One-tap start/stop** — a Quick Settings tile and a home-screen shortcut start
  recording without opening the app.
- 🔒 **Biometric lock** — the app (playback, list, settings, Drive) is gated by
  `BiometricPrompt` (fingerprint/face, or device PIN as fallback). The window is
  `FLAG_SECURE`, so recordings can't be screenshotted or previewed in Recents.
- ☁️ **Google Drive backup** — uploads to the visible **My Drive / Stargrad Voice**
  folder, with Wi-Fi-only, auto-upload, and delete-after-upload options.
- 🎨 Jetpack Compose UI with Material 3 dynamic color.

## Transparency

This is a recorder for **your own** conversations and notes. While recording, Android
always shows a persistent notification and a green microphone indicator — these are
enforced by the operating system for any app that uses the mic in the background and
cannot be removed. Recording people without their consent may be illegal where you
live.

## Build

Native Kotlin + Gradle. Requires the Android SDK and JDK 17.

```powershell
git clone https://github.com/n0namer/voice-recorder.git
cd voice-recorder
# Android applicationId: com.stargrad.voice
# set your SDK path (create local.properties):  sdk.dir=C:\\path\\to\\Android\\Sdk
.\gradlew.bat assembleDebug
adb install -r app\build\outputs\apk\debug\app-debug.apk
```

Versions: AGP 8.7.3 · Kotlin 2.0.21 · Gradle 8.14.3 · compileSdk 35 · minSdk 31 · targetSdk 35.

## Google Drive setup

Drive backup needs a one-time Google Cloud OAuth client (package name + signing
SHA-1). Full walkthrough: **[DRIVE_SETUP.md](DRIVE_SETUP.md)**.

## Runtime policy

See [recording and retention policy](docs/architecture/RECORDING_RUNTIME_POLICY.md) for automatic start, five-minute upload segments, local retention limits, and the VAD implementation boundary. See the [retrospective audio analysis plan](docs/architecture/RETROSPECTIVE_AUDIO_ANALYSIS_PLAN.md) for the data-first transcription, timeline, speaker, iiko correlation and audit direction.

## Architecture

| Piece | File |
|---|---|
| Recording foreground service (segments, notification) | `service/RecordingService.kt` |
| `MediaRecorder` wrapper (voice AAC) | `audio/Recorder.kt` |
| One-tap trampoline (tile / shortcut / boot) | `QuickRecordActivity.kt` |
| Quick Settings tile | `tile/RecordTileService.kt` |
| Post-reboot tap-to-resume | `service/BootReceiver.kt` |
| Biometric gate | `security/BiometricGate.kt` |
| Biometric-gated Compose UI host | `MainActivity.kt`, `ui/HomeScreen.kt` |
| File store + upload state | `storage/RecordingStore.kt` |
| Drive auth / upload / WorkManager | `drive/DriveAuth.kt`, `drive/DriveUploader.kt`, `drive/UploadWorker.kt` |

## Known limitations

- **No true auto-record on boot.** Android 12+ forbids starting a microphone
  foreground service from the background, so after a reboot the app posts a
  *tap-to-resume* notification instead of silently resuming.
- **Segment boundaries** drop a few milliseconds of audio at each 5-minute rotation.
- The biometric gate unlocks once per app session (it does not re-lock on every
  return to the foreground).

## License

MIT — see [LICENSE](LICENSE).
