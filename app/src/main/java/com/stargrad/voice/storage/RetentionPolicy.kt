package com.stargrad.voice.storage

/** Pure retention planner: only cloud-confirmed local files are eligible for deletion. */
object RetentionPolicy {
    fun selectForDeletion(
        recordings: List<Recording>,
        now: Long,
        maxBytes: Long,
        maxAgeMs: Long,
    ): List<Recording> {
        var totalBytes = recordings.sumOf { it.sizeBytes }
        val selected = mutableListOf<Recording>()
        for (recording in recordings.sortedBy { it.lastModified }) {
            val expired = now - recording.lastModified > maxAgeMs
            val overLimit = totalBytes > maxBytes
            if (!recording.uploaded || (!expired && !overLimit)) continue
            selected += recording
            totalBytes -= recording.sizeBytes
        }
        return selected
    }
}
