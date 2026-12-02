# Android Capture Safety Hardening — Design

Date: 2026-12-01

## Intent
Make Stargrad Voice fail safely and report honestly when capture cannot run. Prevent external applications from invoking the invisible capture trampoline, require microphone permission, the Android 13+ notification permission, and enabled recording notifications before starting capture, stop treating a stopped recorder as scheduled/recording, and fail closed when Android cannot report microphone-silencing state.

## Goals
- `QuickRecordActivity` is internal-only and accepts only the app's explicit quick-record action.
- Capture starts only when RECORD_AUDIO is granted, POST_NOTIFICATIONS is granted on Android 13+, app notifications are enabled, and the recording channel is not blocked.
- Every public start path shares the same permission gate.
- UI never labels an inactive capture as scheduled or active.
- Failure to inspect `AudioRecord.isClientSilenced` is treated as unknown/unsafe and pauses capture rather than assuming a healthy microphone.
- Regression tests pin each rule; project plan records remaining E2E and audio-signal work.

## Non-goals
- No automatic deletion or mutation of user recordings.
- No changes to Google Drive retention or upload semantics in this slice.
- No automatic app launch, APK installation, process kill, or device restart during an active recording.
- No claim that acoustic silence detection or crash/reboot E2E is complete.

## Approach
Keep the current Android architecture. Make the trampoline non-exported, centralize the Android-version-aware permission predicate in a pure Kotlin policy, enforce it at service start and both UI entry points, change the inactive UI copy, and fail closed on microphone-state inspection errors. Add JVM tests and source-level manifest/entrypoint regression tests.

## Acceptance
- New JVM policy tests pass.
- Source regression tests prove non-exported trampoline, explicit action validation, and all start paths gated.
- Full Android unit test suite and Python source tests pass.
- Debug APK builds; device install/E2E is a separate acceptance requiring a safely idle device.
- Commit and push only to the current feature branch's `fork` remote; do not merge to main.

## Remaining follow-up
Acoustic signal/RMS health, per-object Drive checksum readback, lifecycle crash/restart/reboot E2E, storage-full UX, and permission-revocation UX remain separately tracked until verified.
