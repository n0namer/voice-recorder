package com.stargrad.voice.storage

import android.content.Context
import android.os.Build
import android.provider.Settings
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

data class Recording(
    val name: String,
    val file: File,
    val sizeBytes: Long,
    val lastModified: Long,
    val uploaded: Boolean,
)

/** Private local recording storage and durable Google Drive upload bookkeeping. */
object RecordingStore {
    private const val DIR = "recordings"
    private const val EXT = ".m4a"
    private const val UPLOAD_PREFS = "voice_recorder_uploads"
    private const val KEY_UPLOADED = "uploaded_names"
    private const val KEY_DRIVE_ID_PREFIX = "drive_id_"
    private const val KEY_UPLOAD_FIX_RECONCILED = "upload_fix_reconciled_v1"
    private const val KEY_SEGMENT_SEQUENCE_PREFIX = "segment_sequence_"
    const val MAX_LOCAL_BYTES = 500L * 1024L * 1024L
    const val MAX_LOCAL_AGE_MS = 24L * 60L * 60L * 1000L

    fun dir(context: Context): File = File(context.filesDir, DIR).apply { mkdirs() }

    fun sourceDeviceId(context: Context): String = Settings.Secure.getString(context.contentResolver, Settings.Secure.ANDROID_ID) ?: "unknown"

    fun sourceDeviceModel(): String = "${Build.MANUFACTURER}_${Build.MODEL}".replace(Regex("[^A-Za-z0-9._-]"), "_").take(32)

    /** Four-character stable device key for compact filenames; full Android ID stays in Drive metadata. */
    fun sourceDeviceShortId(context: Context): String =
        sourceDeviceId(context).takeLast(4).uppercase(Locale.US).ifBlank { "UNKN" }

    /** Monotonic per-device sequence, persisted across app restarts and in-place updates. */
    @Synchronized
    private fun nextSegmentSequence(context: Context): Long {
        val key = KEY_SEGMENT_SEQUENCE_PREFIX + sourceDeviceId(context)
        val prefs = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val next = prefs.getLong(key, 0L) + 1L
        check(prefs.edit().putLong(key, next).commit()) { "Could not persist recording sequence" }
        return next
    }

    /** Read a named field by its marker, independent of underscore-separated field order. */
    private fun filenameField(fileName: String, marker: String, valuePattern: String): String? =
        Regex("(?:^|_)" + Regex.escape(marker) + "(" + valuePattern + ")(?:_|\\.|$)")
            .find(fileName)?.groupValues?.get(1)

    fun segmentSequence(fileName: String): Long =
        (filenameField(fileName, "seq", "\\d{8}")
            ?: Regex("^rec_[A-Za-z0-9]{4}_\\d{8}_\\d{6}_\\d{3}_(\\d{8})\\.m4a$").find(fileName)?.groupValues?.get(1))
            ?.toLongOrNull() ?: 0L

    fun segmentDeviceShortId(fileName: String): String? =
        (filenameField(fileName, "mid", "[A-Za-z0-9]{4}")
            ?: Regex("^rec_([A-Za-z0-9]{4})_").find(fileName)?.groupValues?.get(1))
            ?.uppercase(Locale.US)

    fun segmentDate(fileName: String): String? =
        filenameField(fileName, "tm", "\\d{8}T\\d{6}[+-]\\d{4}")?.take(8)
            ?: filenameField(fileName, "dt", "\\d{8}")
    fun segmentTimeWithTimezone(fileName: String): String? =
        filenameField(fileName, "tm", "\\d{8}T\\d{6}[+-]\\d{4}")?.substring(9)
            ?: filenameField(fileName, "tm", "\\d{6}[+-]\\d{4}")
            ?: filenameField(fileName, "tm", "\\d{6}")
    fun segmentTime(fileName: String): String? = segmentTimeWithTimezone(fileName)?.take(6)
    fun segmentTimezoneOffset(fileName: String): String? =
        segmentTimeWithTimezone(fileName)?.takeIf { it.length == 11 }?.takeLast(5)
    fun segmentMillis(fileName: String): String? = filenameField(fileName, "ms", "\\d{3}")
    fun segmentTimestamp(fileName: String): String? {
        val full = filenameField(fileName, "tm", "\\d{8}T\\d{6}[+-]\\d{4}")
        if (full != null) return full
        val date = segmentDate(fileName) ?: return null
        val time = segmentTimeWithTimezone(fileName) ?: return null
        val millis = segmentMillis(fileName) ?: "000"
        return date + "T" + time.take(6) + "." + millis + (segmentTimezoneOffset(fileName) ?: "")
    }
    fun segmentUtc(fileName: String): Long? = filenameField(fileName, "utc", "\\d{10}")?.toLongOrNull()

    fun newSegmentFile(context: Context): File {
        val startedAtEpochMs = System.currentTimeMillis()
        val startedAt = Date(startedAtEpochMs)
        val utcSeconds = (startedAtEpochMs / 1000L).toString()
        val date = SimpleDateFormat("yyyyMMdd", Locale.US).format(startedAt)
        val timeWithTimezone = SimpleDateFormat("HHmmssZ", Locale.US).format(startedAt)
        val millis = SimpleDateFormat("SSS", Locale.US).format(startedAt)
        val deviceShortId = sourceDeviceShortId(context)
        val sequence = nextSegmentSequence(context)
        // Each value is self-labelled; parsers do not depend on field order.
        // A .part file is invisible to list()/enqueueAll until MediaRecorder has finalized it.
        val name = "rec_mid${deviceShortId}_dt${date}_tm${timeWithTimezone}_ms${millis}_utc${utcSeconds}_seq${sequence.toString().padStart(8, '0')}$EXT.part"
        return File(dir(context), name)
    }
    fun list(context: Context): List<Recording> {
        val uploaded = uploadedNames(context)
        return dir(context).listFiles { f -> f.isFile && f.name.endsWith(EXT) }
            ?.sortedByDescending { it.lastModified() }
            ?.map { Recording(it.name, it, it.length(), it.lastModified(), it.name in uploaded) }
            ?: emptyList()
    }

    fun fileByName(context: Context, name: String): File? =
        File(dir(context), name).takeIf { it.exists() && it.isFile && it.name.endsWith(EXT) }

    fun delete(context: Context, name: String): Boolean {
        clearUploaded(context, name)
        return File(dir(context), name).delete()
    }

    /** Remove only cloud-confirmed local copies; never delete active or pending audio. */
    fun cleanup(context: Context, now: Long = System.currentTimeMillis()): CleanupResult {
        val files = list(context)
        val selected = RetentionPolicy.selectForDeletion(files, now, MAX_LOCAL_BYTES, MAX_LOCAL_AGE_MS)
        var deletedBytes = 0L
        var deletedCount = 0
        for (recording in selected) {
            if (delete(context, recording.name)) {
                deletedBytes += recording.sizeBytes
                deletedCount++
            }
        }
        val totalBytes = list(context).sumOf { it.sizeBytes }
        val pendingBytes = list(context).filterNot { it.uploaded }.sumOf { it.sizeBytes }
        return CleanupResult(totalBytes, pendingBytes, deletedCount, deletedBytes, totalBytes > MAX_LOCAL_BYTES)
    }

    data class CleanupResult(
        val totalBytes: Long,
        val pendingBytes: Long,
        val deletedCount: Int,
        val deletedBytes: Long,
        val limitExceeded: Boolean,
    )
    fun isUploaded(context: Context, name: String): Boolean = name in uploadedNames(context)

    /** One-time migration: re-upload local originals once so any previously uploaded live
     * segment is replaced with its finalized bytes. Existing Drive IDs are retained. */
    fun reconcileOldUploadsOnce(context: Context): Boolean {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        if (sp.getBoolean(KEY_UPLOAD_FIX_RECONCILED, false)) return false
        val committed = sp.edit()
            .remove(KEY_UPLOADED)
            .putBoolean(KEY_UPLOAD_FIX_RECONCILED, true)
            .commit()
        return committed
    }

    /** Clear only the local uploaded flag; keep the Drive ID so retries update the same file. */
    fun markPending(context: Context, name: String) {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val set = sp.getStringSet(KEY_UPLOADED, emptySet())?.toMutableSet() ?: mutableSetOf()
        set.remove(name)
        sp.edit().putStringSet(KEY_UPLOADED, set).apply()
    }

    /** Persist the generated Drive ID synchronously before the network write starts. */
    fun setPendingDriveFileId(context: Context, name: String, driveFileId: String): Boolean {
        return context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_DRIVE_ID_PREFIX + name, driveFileId)
            .commit()
    }

    /** Persist upload confirmation before a local recording can be deleted. */
    fun markUploaded(context: Context, name: String, driveFileId: String): Boolean {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val set = sp.getStringSet(KEY_UPLOADED, emptySet())?.toMutableSet() ?: mutableSetOf()
        set.add(name)
        return sp.edit()
            .putStringSet(KEY_UPLOADED, set)
            .putString(KEY_DRIVE_ID_PREFIX + name, driveFileId)
            .commit()
    }

    fun driveFileId(context: Context, name: String): String? =
        context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
            .getString(KEY_DRIVE_ID_PREFIX + name, null)

    private fun clearUploaded(context: Context, name: String) {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val set = sp.getStringSet(KEY_UPLOADED, emptySet())?.toMutableSet() ?: mutableSetOf()
        set.remove(name)
        sp.edit()
            .putStringSet(KEY_UPLOADED, set)
            .remove(KEY_DRIVE_ID_PREFIX + name)
            .apply()
    }

    private fun uploadedNames(context: Context): Set<String> =
        context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
            .getStringSet(KEY_UPLOADED, emptySet())?.toSet() ?: emptySet()
}
