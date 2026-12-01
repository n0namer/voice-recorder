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

    @Test fun parsesCanonicalFilenameWithSeparateDateTimeAndMillis() {
        val name = "rec_mid4153_dt20261201_tm002302+0300_ms763_utc1796073782_seq00000053.m4a"
        assertEquals("4153", RecordingStore.segmentDeviceShortId(name))
        assertEquals("20261201", RecordingStore.segmentDate(name))
        assertEquals("002302", RecordingStore.segmentTime(name))
        assertEquals("+0300", RecordingStore.segmentTimezoneOffset(name))
        assertEquals("763", RecordingStore.segmentMillis(name))
        assertEquals("20261201T002302.763+0300", RecordingStore.segmentTimestamp(name))
        assertEquals(1796073782L, RecordingStore.segmentUtc(name))
        assertEquals(53L, RecordingStore.segmentSequence(name))
    }

    @Test fun parsesSixCharacterDeviceAndPreservesCaptureMilliseconds() {
        val name = "rec_midA1B2C3_dt20261201_tm002302+0300_ms763_utc1796073782_seq00000053.m4a"
        assertEquals("A1B2C3", RecordingStore.segmentDeviceShortId(name))
        assertEquals("20261201", RecordingStore.segmentDate(name))
        assertEquals("763", RecordingStore.segmentMillis(name))
        assertEquals(1796073782763L, RecordingStore.captureStartEpochMs(name))
    }

    @Test fun rejectsCaptureTimeWhenUtcCrossCheckDisagrees() {
        val name = "rec_midA1B2C3_dt20261201_tm002302+0300_ms763_utc1796073783_seq00000053.m4a"
        assertEquals(null, RecordingStore.captureStartEpochMs(name))
    }

    @Test fun parsesCanonicalFieldsRegardlessOfOrder() {
        val name = "rec_seq00000054_ms007_utc1796073783_tm002303+0300_mid4153_dt20261201.m4a"
        assertEquals("4153", RecordingStore.segmentDeviceShortId(name))
        assertEquals("20261201", RecordingStore.segmentDate(name))
        assertEquals("002303", RecordingStore.segmentTime(name))
        assertEquals("007", RecordingStore.segmentMillis(name))
        assertEquals(1796073783L, RecordingStore.segmentUtc(name))
        assertEquals(54L, RecordingStore.segmentSequence(name))
    }

    @Test fun parsesNewCanonicalFilenameWithoutMillisOrSeparateDate() {
        val name = "rec_mid4153_tm20261201T002302+0300_utc1796073782_seq00000053.m4a"
        assertEquals("4153", RecordingStore.segmentDeviceShortId(name))
        assertEquals("20261201", RecordingStore.segmentDate(name))
        assertEquals("002302", RecordingStore.segmentTime(name))
        assertEquals("+0300", RecordingStore.segmentTimezoneOffset(name))
        assertEquals("20261201T002302+0300", RecordingStore.segmentTimestamp(name))
        assertEquals(1796073782L, RecordingStore.segmentUtc(name))
        assertEquals(53L, RecordingStore.segmentSequence(name))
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
