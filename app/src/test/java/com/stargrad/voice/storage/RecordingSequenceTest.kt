package com.stargrad.voice.storage

import org.junit.Assert.assertEquals
import org.junit.Test

class RecordingSequenceTest {
    @Test fun parsesMonotonicSequenceFromCompactFilename() {
        assertEquals(1L, RecordingStore.segmentSequence("rec_4153_20261130_200701_586_00000001.m4a"))
        assertEquals(27L, RecordingStore.segmentSequence("rec_ABCD_20261130_200701_586_00000027.m4a"))
    }

    @Test fun legacyFilenameHasNoSequence() {
        assertEquals(0L, RecordingStore.segmentSequence("rec_20261130_195419_054_old.m4a"))
    }
}