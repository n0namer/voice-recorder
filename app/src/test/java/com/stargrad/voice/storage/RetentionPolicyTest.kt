package com.stargrad.voice.storage

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Test

class RetentionPolicyTest {
    private val now = 10L * 24L * 60L * 60L * 1000L

    private fun rec(name: String, size: Long, ageMs: Long, uploaded: Boolean) =
        Recording(name, File(name), size, now - ageMs, uploaded, recordingStartedAt = now - ageMs)

    @Test fun deletesExpiredUploadedFiles() {
        val old = rec("old.m4a", 100, 25L * 60L * 60L * 1000L, true)
        val recent = rec("recent.m4a", 100, 1L * 60L * 60L * 1000L, true)
        assertEquals(listOf(old), RetentionPolicy.selectForDeletion(listOf(recent, old), now, 1_000, 24L * 60L * 60L * 1000L))
    }

    @Test fun unknownCaptureTimeIsNeverTreatedAsExpired() {
        val unknown = Recording("legacy.m4a", File("legacy.m4a"), 100, now - 30L * 24L * 60L * 60L * 1000L, true, recordingStartedAt = null)
        assertEquals(emptyList<Recording>(), RetentionPolicy.selectForDeletion(listOf(unknown), now, 1_000, 24L * 60L * 60L * 1000L))
    }

    @Test fun neverDeletesUnuploadedFilesEvenWhenExpired() {
        val pending = rec("pending.m4a", 700, 48L * 60L * 60L * 1000L, false)
        assertEquals(emptyList<Recording>(), RetentionPolicy.selectForDeletion(listOf(pending), now, 500, 24L * 60L * 60L * 1000L))
    }

    @Test fun removesOldestUploadedFilesUntilUnderSizeCap() {
        val oldest = rec("oldest.m4a", 300, 3_000, true)
        val middle = rec("middle.m4a", 300, 2_000, true)
        val newest = rec("newest.m4a", 300, 1_000, true)
        assertEquals(listOf(oldest), RetentionPolicy.selectForDeletion(listOf(newest, middle, oldest), now, 600, 24L * 60L * 60L * 1000L))
    }

    @Test fun pendingOnlyOverflowIsPreservedForWarning() {
        val first = rec("first.m4a", 400, 2_000, false)
        val second = rec("second.m4a", 400, 1_000, false)
        assertEquals(emptyList<Recording>(), RetentionPolicy.selectForDeletion(listOf(first, second), now, 500, 24L * 60L * 60L * 1000L))
    }

    @Test fun neverDeletesPendingFilesWhenUploadedFilesAreAvailable() {
        val pending = rec("pending.m4a", 900, 50_000, false)
        val uploaded = rec("uploaded.m4a", 200, 1_000, true)
        assertEquals(
            listOf(uploaded),
            RetentionPolicy.selectForDeletion(listOf(pending, uploaded), now, 100, 24L * 60L * 60L * 1000L),
        )
    }

    @Test fun emergencyDiskPressurePurgesOnlyUploadedFiles() {
        val pending = rec("pending.m4a", 900, 50_000, false)
        val uploaded = rec("uploaded.m4a", 200, 1_000, true)
        assertEquals(
            listOf(uploaded),
            RetentionPolicy.selectForDeletion(
                listOf(pending, uploaded), now, 100, 24L * 60L * 60L * 1000L,
                triggerBytes = Long.MAX_VALUE, deleteAllUploaded = true,
            ),
        )
    }
}
