package com.stargrad.voice.audio

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class Mp4MetadataWriterTest {
    @Test
    fun parsesCanonicalCaptureIdentityAsRecordingStart() {
        val metadata = Mp4MetadataWriter.metadataFromFileName(
            "rec_mid748250_tm20261201T011956+0300_utc1796077196_seq00000066.m4a"
        )
        requireNotNull(metadata)
        assertEquals("748250", metadata.deviceIdPostfix)
        assertEquals("20261201T011956+0300", metadata.recordingStartedAt)
        assertEquals("1796077196", metadata.recordingStartedAtUnix)
        assertEquals("00000066", metadata.recordingSequence)
        assertEquals(
            """{"schema":"stargrad.voice.segment.v3","device_id_postfix":"748250","recording_started_at":"20261201T011956+0300","recording_started_at_unix":"1796077196","recording_sequence":"00000066"}""",
            metadata.json()
        )
    }

    @Test
    fun parsesCanonicalIdentityFromRecorderPartFile() {
        val metadata = Mp4MetadataWriter.metadataFromFileName(
            "rec_mid748250_tm20261201T011956+0300_utc1796077196_seq00000066.m4a.part"
        )
        requireNotNull(metadata)
        assertEquals("00000066", metadata.recordingSequence)
    }

    @Test
    fun rejectsFourCharacterLegacyIdentityForNewSchema() {
        assertNull(
            Mp4MetadataWriter.metadataFromFileName(
                "rec_mid4153_tm20261201T011956+0300_utc1796077196_seq00000066.m4a"
            )
        )
    }
}
