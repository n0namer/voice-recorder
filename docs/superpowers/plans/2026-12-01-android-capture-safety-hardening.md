# Android Capture Safety Hardening Implementation Plan

> **For agentic workers:** execute task-by-task with TDD; keep device recording data untouched.

**Goal:** Make Android capture fail safely and show truthful state when capture is unavailable.
**Architecture:** Keep the existing foreground-service design; centralize capture permission policy and close the exported trampoline. Use fail-closed microphone inspection and honest UI copy.
**Tech Stack:** Kotlin, Android SDK, JUnit, Python unittest source guards.
**Spec:** `docs/superpowers/specs/2026-12-01-android-capture-safety-design.md`

## Global Constraints
- Never launch the app automatically or disrupt an active capture on S55.
- Never delete, rename, or overwrite user recordings or `.part` files.
- Do not change Drive deletion/retention semantics.
- Push only the existing feature branch to `fork`; do not merge.

## Review Focus
- Android 12 and lower: notification permission is not runtime-gated, but RECORD_AUDIO remains mandatory.
- Android 13+: notification denial, app-wide notification disablement, or a blocked recording channel must block capture.
- Explicit internal PendingIntents and launcher shortcuts must continue to work after `QuickRecordActivity` becomes non-exported.
- Missing/wrong intent action must not start capture.
- Audio inspection exceptions must never be treated as proof of healthy input.

---

### Task 1: Internal-only quick-record entry and shared permission policy

**Files:** `AndroidManifest.xml`, `QuickRecordActivity.kt`, `MainActivity.kt`, `RecordingService.kt`, new `CaptureSafetyPolicy.kt`, JVM and Python tests.

- [x] Write failing tests for permission policy, non-exported activity, action validation and start-path enforcement.
- [x] Run tests and confirm expected failures.
- [x] Implement the shared policy and apply it at MainActivity, QuickRecordActivity and RecordingService.start.
- [x] Set QuickRecordActivity exported=false and reject any action other than ACTION_QUICK_RECORD.
- [x] Run focused source tests and all Kotlin JUnit tests (30/30 via direct JUnit runner); Gradle test worker launch remains an environment issue.

### Task 2: Truthful UI and fail-closed microphone health

**Files:** `HomeScreen.kt`, `RecordingService.kt`, Python regression tests.

- [x] Add failing regression tests for inactive-state copy and inspection-error handling.
- [x] Change inactive UI from "Scheduled" to an explicit not-recording state.
- [x] Treat microphone inspection failure as unsafe/silenced, log the uncertainty and pause capture.
- [x] Run Python tests (20/20), Kotlin JUnit suite (30/30), and build debug APK. Gradle Test Executor itself fails to launch its worker class on this host.

### Task 3: Plan and evidence update

**Files:** `docs/PROJECT_PLAN.md`, `reports/device-setup/20261201-capture-safety-hardening.md`, this plan.

- [x] Record implemented protections and test evidence.
- [x] Keep acoustic signal health, Drive checksum verification, process death/reboot E2E, storage-full and Drive-auth-expiry UX open until evidence exists; basic permission recovery link is implemented.
- [x] Review diff, commit, push feature branch to `fork`, and verify remote SHA (local and remote both `3d15f020e276ed123bcd834affd6312c75cf7c98`).
