package com.stargrad.voice.storage

/** Only Drive-confirmed copies are eligible for local retention deletion. */
object RetentionPolicy {
    fun selectForDeletion(
        recordings: List<Recording>,
        now: Long,
        targetBytes: Long,
        maxAgeMs: Long,
        triggerBytes: Long = targetBytes,
        deleteAllUploaded: Boolean = false,
    ): List<Recording> {
        var totalBytes = recordings.sumOf { it.sizeBytes }
        val sizePressure = totalBytes > triggerBytes
        val selected = mutableListOf<Recording>()
        for (recording in recordings.sortedBy { it.recordingStartedAt ?: Long.MAX_VALUE }) {
            if (!recording.uploaded) continue
            // Unknown capture time must never be replaced with filesystem/upload time.
            val expired = recording.recordingStartedAt?.let { now - it > maxAgeMs } ?: false
            val neededForSpace = sizePressure && totalBytes > targetBytes
            if (!expired && !neededForSpace && !deleteAllUploaded) continue
            selected += recording
            totalBytes -= recording.sizeBytes
        }
        return selected
    }
}
