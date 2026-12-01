package com.stargrad.voice.core

/** Capture requires microphone access and an enabled notification surface. */
object CaptureSafetyPolicy {
    fun canStartCapture(
        hasMicrophonePermission: Boolean,
        hasNotificationPermission: Boolean,
        notificationsEnabled: Boolean,
        sdkInt: Int,
    ): Boolean = hasMicrophonePermission && notificationsEnabled &&
        (sdkInt < 33 || hasNotificationPermission)
}
