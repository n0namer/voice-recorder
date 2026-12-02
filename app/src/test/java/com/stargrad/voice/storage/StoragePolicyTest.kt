package com.stargrad.voice.storage

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class StoragePolicyTest {
    @Test fun reserveUsesGreaterOfTwoGiBOrTenPercent() {
        assertEquals(5L * 1024 * 1024 * 1024, StoragePolicy.reserveBytes(50L * 1024 * 1024 * 1024))
        assertEquals(2L * 1024 * 1024 * 1024, StoragePolicy.reserveBytes(8L * 1024 * 1024 * 1024))
    }

    @Test fun stopAndResumeThresholdsHaveHysteresis() {
        val total = 50L * 1024 * 1024 * 1024
        val reserve = StoragePolicy.reserveBytes(total)
        assertTrue(StoragePolicy.shouldStopRecording(total, reserve + StoragePolicy.STOP_HEADROOM_BYTES))
        assertFalse(StoragePolicy.canResumeRecording(total, reserve + StoragePolicy.STOP_HEADROOM_BYTES))
        assertTrue(StoragePolicy.canResumeRecording(total, reserve + StoragePolicy.RESUME_HEADROOM_BYTES))
    }
}
