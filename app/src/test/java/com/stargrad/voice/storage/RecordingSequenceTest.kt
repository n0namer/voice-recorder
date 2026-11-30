package com.stargrad.voice.storage

import org.junit.Assert.assertEquals
import org.junit.Test

class RecordingSequenceTest {
    @Test fun parsesLabelledFieldsInCanonicalOrder() {
        val name = "rec_mid4153_dt20261130_tm201030_ms052_seq00000002.m4a"
        assertEquals(2L, RecordingStore.segmentSequence(name))
        assertEquals("4153", RecordingStore.segmentDeviceShortId(name))
        assertEquals("20261130", RecordingStore.segmentDate(name))
        assertEquals("201030", RecordingStore.segmentTime(name))
        assertEquals("052", RecordingStore.segmentMillis(name))
    }

    @Test fun parsesLabelledFieldsRegardlessOfOrder() {
        val name = "rec_seq00000027_ms052_tm201030_midABCD_dt20261130.m4a"
        assertEquals(27L, RecordingStore.segmentSequence(name))
        assertEquals("ABCD", RecordingStore.segmentDeviceShortId(name))
        assertEquals("20261130", RecordingStore.segmentDate(name))
        assertEquals("201030", RecordingStore.segmentTime(name))
        assertEquals("052", RecordingStore.segmentMillis(name))
    }

    @Test fun supportsPreviouslyDeployedCompactFilename() {
        val name = "rec_4153_20261130_200701_586_00000001.m4a"
        assertEquals(1L, RecordingStore.segmentSequence(name))
        assertEquals("4153", RecordingStore.segmentDeviceShortId(name))
    }

    @Test fun legacyFilenameHasNoSequence() {
        assertEquals(0L, RecordingStore.segmentSequence("rec_20261130_195419_054_old.m4a"))
    }
}
