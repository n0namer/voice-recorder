package com.stargrad.voice.core

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class CaptureSafetyPolicyTest {
    @Test fun requiresMicrophonePermissionOnEveryAndroidVersion() {
        assertFalse(CaptureSafetyPolicy.canStartCapture(false, true, true, 35))
        assertFalse(CaptureSafetyPolicy.canStartCapture(false, true, true, 32))
    }
    @Test fun requiresRuntimeNotificationPermissionOnAndroid13AndNewer() {
        assertFalse(CaptureSafetyPolicy.canStartCapture(true, false, true, 33))
        assertFalse(CaptureSafetyPolicy.canStartCapture(true, false, true, 35))
        assertTrue(CaptureSafetyPolicy.canStartCapture(true, true, true, 33))
    }
    @Test fun requiresNotificationsToBeEnabledOnEveryAndroidVersion() {
        assertFalse(CaptureSafetyPolicy.canStartCapture(true, true, false, 32))
        assertFalse(CaptureSafetyPolicy.canStartCapture(true, true, false, 35))
    }
    @Test fun notificationRuntimePermissionIsNotRequiredBeforeAndroid13() {
        assertTrue(CaptureSafetyPolicy.canStartCapture(true, false, true, 32))
    }
}
