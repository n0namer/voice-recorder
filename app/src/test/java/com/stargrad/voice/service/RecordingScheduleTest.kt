package com.stargrad.voice.service

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar

class RecordingScheduleTest {
    @Test
    fun bootResumePromptRequiresOptInAndScheduledWindow() {
        assertFalse(RecordingSchedule.shouldOfferBootResume(resumeOnBoot = false, withinWindow = true))
        assertFalse(RecordingSchedule.shouldOfferBootResume(resumeOnBoot = true, withinWindow = false))
        assertTrue(RecordingSchedule.shouldOfferBootResume(resumeOnBoot = true, withinWindow = true))
    }

    @Test
    fun backgroundAlarmMayOnlyResumeAUserAuthorizedForegroundMicrophoneService() {
        assertFalse(RecordingSchedule.requiresUserActionToStartMicrophone(hasAuthorizedForegroundMicService = true))
        assertTrue(RecordingSchedule.requiresUserActionToStartMicrophone(hasAuthorizedForegroundMicService = false))
    }

    @Test
    fun backgroundAlarmAfterProcessDeathRequiresVisibleUserAction() {
        // A permission grant alone is not a while-in-use authorization.
        // Process death/sticky restart clears the in-memory authorization flag.
        assertTrue(RecordingSchedule.requiresUserActionToStartMicrophone(hasAuthorizedForegroundMicService = false))
    }

    @Test
    fun backgroundAlarmCanResumeOnlyAnAlreadyAuthorizedForegroundMicService() {
        assertFalse(RecordingSchedule.requiresUserActionToStartMicrophone(hasAuthorizedForegroundMicService = true))
        assertTrue(RecordingSchedule.requiresUserActionToStartMicrophone(hasAuthorizedForegroundMicService = false))
    }
    @Test
    fun recordingWindowBoundariesAreLocalNoonThroughThreeAm() {
        assertFalse(RecordingSchedule.isWithinWindow(at(11, 59)))
        assertTrue(RecordingSchedule.isWithinWindow(at(12, 0)))
        assertTrue(RecordingSchedule.isWithinWindow(at(2, 59)))
        assertFalse(RecordingSchedule.isWithinWindow(at(3, 0)))
    }

    private fun at(hour: Int, minute: Int): Calendar = Calendar.getInstance().apply {
        set(Calendar.HOUR_OF_DAY, hour)
        set(Calendar.MINUTE, minute)
        set(Calendar.SECOND, 0)
        set(Calendar.MILLISECOND, 0)
    }
}
