package com.stargrad.voice.drive

import java.io.File
import java.security.MessageDigest

/** Fails closed unless Drive confirms the exact bytes that were uploaded. */
object DriveUploadIntegrity {
    fun md5(file: File): String {
        require(file.isFile) { "Recording does not exist: ${file.name}" }
        val digest = MessageDigest.getInstance("MD5")
        file.inputStream().buffered().use { input ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val count = input.read(buffer)
                if (count < 0) break
                if (count > 0) digest.update(buffer, 0, count)
            }
        }
        return digest.digest().joinToString("") { byte -> "%02x".format(byte.toInt() and 0xff) }
    }

    fun requireMatch(local: File, remoteSize: Number?, remoteMd5: String?) {
        val expectedSize = local.length()
        check(remoteSize != null && remoteSize.toLong() == expectedSize) {
            "Drive size readback mismatch for ${local.name}: local=$expectedSize remote=$remoteSize"
        }
        val confirmedMd5 = remoteMd5?.takeIf { it.isNotBlank() }
            ?: error("Drive did not return md5Checksum for ${local.name}")
        val expectedMd5 = md5(local)
        check(expectedMd5.equals(confirmedMd5, ignoreCase = true)) {
            "Drive MD5 readback mismatch for ${local.name}: local=$expectedMd5 remote=$confirmedMd5"
        }
    }
}
