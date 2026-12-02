package com.stargrad.voice.drive

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class DriveUploadIntegrityTest {
    @Test fun acceptsExactDriveSizeAndMd5Readback() {
        val file = File.createTempFile("voice-integrity", ".m4a")
        try {
            file.writeBytes("known audio payload".toByteArray())
            val md5 = DriveUploadIntegrity.md5(file)
            DriveUploadIntegrity.requireMatch(file, file.length(), md5)
            assertEquals(32, md5.length)
        } finally { file.delete() }
    }

    @Test fun rejectsSizeMismatch() {
        val file = File.createTempFile("voice-integrity", ".m4a")
        try {
            file.writeBytes("payload".toByteArray())
            assertThrows(IllegalStateException::class.java) {
                DriveUploadIntegrity.requireMatch(file, file.length() + 1, DriveUploadIntegrity.md5(file))
            }
        } finally { file.delete() }
    }

    @Test fun rejectsMissingOrMismatchedDriveMd5() {
        val file = File.createTempFile("voice-integrity", ".m4a")
        try {
            file.writeBytes("payload".toByteArray())
            assertThrows(IllegalStateException::class.java) {
                DriveUploadIntegrity.requireMatch(file, file.length(), null)
            }
            assertThrows(IllegalStateException::class.java) {
                DriveUploadIntegrity.requireMatch(file, file.length(), "00000000000000000000000000000000")
            }
        } finally { file.delete() }
    }
}
