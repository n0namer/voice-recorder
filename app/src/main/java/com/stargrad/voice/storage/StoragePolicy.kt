package com.stargrad.voice.storage

/** Conservative device-space guard with hysteresis to avoid rapid stop/start cycles. */
object StoragePolicy {
    const val MIN_FREE_RESERVE_BYTES = 2L * 1024L * 1024L * 1024L
    const val FREE_RESERVE_PERCENT = 10L
    const val STOP_HEADROOM_BYTES = 128L * 1024L * 1024L
    const val RESUME_HEADROOM_BYTES = 512L * 1024L * 1024L

    fun reserveBytes(totalBytes: Long): Long =
        maxOf(MIN_FREE_RESERVE_BYTES, totalBytes * FREE_RESERVE_PERCENT / 100L)

    fun shouldStopRecording(totalBytes: Long, availableBytes: Long): Boolean =
        availableBytes <= reserveBytes(totalBytes) + STOP_HEADROOM_BYTES

    fun canResumeRecording(totalBytes: Long, availableBytes: Long): Boolean =
        availableBytes >= reserveBytes(totalBytes) + RESUME_HEADROOM_BYTES
}
