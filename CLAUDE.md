# CLAUDE.md — Stargrad Voice

A reusable, secure voice-recording product for Android. Client-specific deployments follow `CLIENT_DEPLOYMENT.md`. Native Kotlin + Jetpack
Compose (Material3), same toolchain as `clear-mic-router/` (AGP 8.7.3, Kotlin
2.0.21, Gradle 8.14.3, compileSdk 35, minSdk 31, targetSdk 35, JDK 17).

## Claude Code skills (`.claude/skills/`, load when launched inside `voice-recorder/`)
- `voice-dev` — build the debug APK and install/launch it on a connected device/emulator.
- `voice-release` — build the signed release APK/AAB, verify the signature, report the
  signing SHA-1, and cover the keystore + Drive OAuth setup.

## What it does
- **Background recording** — a microphone-typed foreground service keeps recording
  while the app is closed, the screen is off, and through Doze. Recording is split
  into 15-minute segments (bounds crash loss; enables incremental upload).
- **Voice-optimized** — mono AAC in MP4 (`.m4a`) at 16 kHz / 64 kbps.
- **One-tap start/stop** — Quick Settings tile + home-screen shortcut, both routed
  through the invisible `QuickRecordActivity` trampoline (so the OS always permits
  the foreground-service start).
- **Biometric gate** — the UI (playback/list/settings/Drive) is behind
  `BiometricPrompt` (strong biometric or device credential). Starting a recording is
  NOT gated (fast capture); only *viewing* recordings is.
- **Google Drive backup** — uploads to the user's visible My Drive / `Stargrad Voice` folder
  using the `drive.file` scope and WorkManager, with Wi-Fi-only / auto-upload / delete-after-upload options.

## Privacy model
For recording **your own** conversations/notes. Protection is about other people who
pick up the phone, not concealment from anyone being recorded: biometric lock,
`FLAG_SECURE` (no screenshots / blank Recents thumbnail), and a user-authorized Drive
folder. The recording notification and green mic indicator are mandated by Android for
any background mic use and cannot be removed or disguised.

## Architecture (`app/src/main/java/com/stargrad/voice/`)
- `MainActivity` — `FragmentActivity` (BiometricPrompt requires one); sets
  `FLAG_SECURE`; hosts the Compose UI; owns playback (`MediaPlayer`), permission
  requests, and Google sign-in.
- `QuickRecordActivity` — NoDisplay trampoline; toggles recording; never gated.
- `service/RecordingService` — `LifecycleService`, `foregroundServiceType=microphone`,
  `START_STICKY`; segment rotation + elapsed timer in a `lifecycleScope` loop;
  ongoing notification with a Stop action.
- `service/BootReceiver` — on `BOOT_COMPLETED`, if `resumeOnBoot` is on, posts a
  tap-to-resume notification. (Android 12+ forbids starting a while-in-use mic FGS
  from the background, so auto-start at boot is impossible; the tap is the workaround.)
- `tile/RecordTileService` — Quick Settings one-tap toggle.
- `audio/Recorder` — `MediaRecorder` wrapper.
- `core/RecordingState` — process-wide `StateFlow` singleton (recording/elapsed/file).
- `core/Prefs` — `SharedPreferences` wrapper (settings incl. `autoStartOnOpen` +
  Drive account). `autoStartOnOpen` (opt-in, default off) makes `MainActivity` begin
  recording on open/unlock via `maybeAutoStart()` — the literal "always record" mode.
- `storage/RecordingStore` — files in `filesDir/recordings/`; upload-state tracking.
- `security/BiometricGate` — `BiometricPrompt` wrapper.
- `drive/DriveAuth` — Google Identity authorization (scope `drive.file`) + Drive client factory.
- `drive/DriveUploader` — Drive v3 create into the visible My Drive / `Stargrad Voice` folder.
- `drive/UploadWorker` — WorkManager `CoroutineWorker` (constraints, retry, dedupe).
- `ui/HomeScreen` + `ui/theme/Theme` — Compose Material3 (dynamic color).

## Build / run (Windows)
```powershell
cd "c:\Users\Ash\Documents\Projects\apps\voice-recorder" ; .\gradlew.bat assembleDebug
adb install -r app\build\outputs\apk\debug\app-debug.apk
```
Native Kotlin, so the RN/CMake 260-char long-path junction trick is NOT needed here.

## Google Drive setup (required before sync works)
Drive sync needs an Android OAuth client keyed to package name (`com.stargrad.voice`,
`google-services.json`/Firebase NOT required) + SHA-1 — no client secret is embedded in the
app. See the `voice-release` skill for the full Console walkthrough (enable Drive API, OAuth
consent screen + `drive.file` scope + test user, OAuth client ID → Android).
Debug SHA-1 for local testing:
`keytool -list -v -keystore "$env:USERPROFILE\.android\debug.keystore" -alias androiddebugkey -storepass android -keypass android`
Recordings land in the visible **My Drive → Stargrad Voice** folder.

## Known platform constraints
- **No true auto-record on boot**: mic foreground services can't be started from the
  background on Android 12+. `BootReceiver` posts a tap-to-resume notification instead.
- **Mic indicator + notification are mandatory** and cannot be removed — by design.
- **Re-lock policy**: the app unlocks once per activity instance; it does not re-lock
  on every return to foreground (avoids a device-credential re-prompt loop). Tighten
  later if desired.

## Next steps / not yet done
- Real app icon + Play assets (via the root `play-store-assets` skill / a
  `scripts/generate-icons.js`).
- Optional: resumable/chunked Drive upload for very large segments; a foreground
  "uploading" indicator; per-recording rename/notes.
