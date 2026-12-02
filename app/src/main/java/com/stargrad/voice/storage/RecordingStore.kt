package com.stargrad.voice.storage

import android.content.Context
import android.os.Build
import android.os.StatFs
import android.provider.Settings
import android.util.Log
import com.stargrad.voice.audio.Mp4MetadataWriter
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
    val recordingStartedAt: Long? = RecordingStore.captureStartEpochMs(name),
)

object RecordingStore {
    private const val DIR = "recordings"
    private const val EXT = ".m4a"
    private const val UPLOAD_PREFS = "voice_recorder_uploads"
    private const val KEY_UPLOADED = "uploaded_names"
    private const val KEY_DRIVE_ID_PREFIX = "drive_id_"
    private const val KEY_UPLOAD_FIX_RECONCILED = "upload_fix_reconciled_v1"
    private const val KEY_SEGMENT_SEQUENCE_PREFIX = "segment_sequence_"
    const val MAX_LOCAL_BYTES = 1536L * 1024L * 1024L

    fun dir(context: Context): File = File(context.filesDir, DIR).apply { mkdirs() }
    fun sourceDeviceId(context: Context): String = Settings.Secure.getString(context.contentResolver, Settings.Secure.ANDROID_ID) ?: "unknown"
    fun sourceDeviceModel(): String = "${Build.MANUFACTURER}_${Build.MODEL}".replace(Regex("[^A-Za-z0-9._-]"), "_").take(32)
    fun sourceDevicePostfix(context: Context): String = sourceDeviceId(context).takeLast(6).uppercase(Locale.US).ifBlank { "UNKNWN" }

    @Synchronized private fun nextSegmentSequence(context: Context): Long {
        val key = KEY_SEGMENT_SEQUENCE_PREFIX + sourceDeviceId(context)
        val prefs = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val next = prefs.getLong(key, 0L) + 1L
        check(prefs.edit().putLong(key, next).commit()) { "Could not persist recording sequence" }
        return next
    }

    private fun filenameField(fileName: String, marker: String, valuePattern: String): String? =
        Regex("(?:^|_)" + Regex.escape(marker) + "(" + valuePattern + ")(?:_|\\.|$)").find(fileName)?.groupValues?.get(1)

    fun segmentSequence(fileName: String): Long =
        (filenameField(fileName, "seq", "\\d{8}") ?: Regex("^rec_[A-Za-z0-9]{4}_\\d{8}_\\d{6}_\\d{3}_(\\d{8})\\.m4a$").find(fileName)?.groupValues?.get(1))?.toLongOrNull() ?: 0L
    fun segmentDeviceShortId(fileName: String): String? =
        (filenameField(fileName, "mid", "[A-Za-z0-9]{6}") ?: filenameField(fileName, "mid", "[A-Za-z0-9]{4}") ?: Regex("^rec_([A-Za-z0-9]{4})_").find(fileName)?.groupValues?.get(1))?.uppercase(Locale.US)
    fun segmentDate(fileName: String): String? = filenameField(fileName, "tm", "\\d{8}T\\d{6}[+-]\\d{4}")?.take(8) ?: filenameField(fileName, "dt", "\\d{8}")
    fun segmentTimeWithTimezone(fileName: String): String? = filenameField(fileName, "tm", "\\d{8}T\\d{6}[+-]\\d{4}")?.substring(9) ?: filenameField(fileName, "tm", "\\d{6}[+-]\\d{4}") ?: filenameField(fileName, "tm", "\\d{6}")
    fun segmentTime(fileName: String): String? = segmentTimeWithTimezone(fileName)?.take(6)
    fun segmentTimezoneOffset(fileName: String): String? = segmentTimeWithTimezone(fileName)?.takeIf { it.length == 11 }?.takeLast(5)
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

    /** Capture start only; never substitute filesystem modified/upload time. */
    fun captureStartEpochMs(fileName: String): Long? {
        val epochSeconds = segmentUtc(fileName)
        val date = segmentDate(fileName) ?: return epochSeconds?.times(1000L)
        val time = segmentTimeWithTimezone(fileName) ?: return epochSeconds?.times(1000L)
        val offset = segmentTimezoneOffset(fileName) ?: return epochSeconds?.times(1000L)
        val millis = segmentMillis(fileName) ?: "000"
        val parser = SimpleDateFormat("yyyyMMdd'T'HHmmss.SSSZ", Locale.US).apply { isLenient = false }
        val parsed = runCatching { parser.parse("${date}T${time.take(6)}.${millis}${offset}")?.time }.getOrNull() ?: return null
        if (epochSeconds != null && parsed / 1000L != epochSeconds) return null
        return parsed
    }

    fun newSegmentFile(context: Context): File {
        val startedAtMs = System.currentTimeMillis()
        val startedAt = Date(startedAtMs)
        val date = SimpleDateFormat("yyyyMMdd", Locale.US).format(startedAt)
        val timeWithTimezone = SimpleDateFormat("HHmmssZ", Locale.US).format(startedAt)
        val millis = SimpleDateFormat("SSS", Locale.US).format(startedAt)
        val seq = nextSegmentSequence(context).toString().padStart(8, '0')
        val name = "rec_mid${sourceDevicePostfix(context)}_dt${date}_tm${timeWithTimezone}_ms${millis}_utc${startedAtMs / 1000L}_seq${seq}$EXT.part"
        return File(dir(context), name)
    }

    fun recoverFinalizedParts(context: Context): List<String> {
        val directory = dir(context)
        val pending = directory.listFiles { f -> f.isFile && f.name.endsWith("$EXT.part") } ?: return emptyList()
        val recovered = mutableListOf<String>()
        for (part in pending) {
            val finalName = part.name.removeSuffix(".part")
            val finalFile = File(directory, finalName)
            if (!finalFile.exists() && Mp4MetadataWriter.write(part, finalName) && part.renameTo(finalFile)) recovered += finalName
        }
        if (recovered.isNotEmpty()) Log.i("RecordingStore", "Recovered ${recovered.size} finalized M4A part files")
        return recovered
    }

    fun list(context: Context): List<Recording> {
        val uploaded = uploadedNames(context)
        return dir(context).listFiles { f -> f.isFile && f.name.endsWith(EXT) }
            ?.sortedByDescending { it.lastModified() }
            ?.map { Recording(it.name, it, it.length(), it.lastModified(), it.name in uploaded) } ?: emptyList()
    }
    fun fileByName(context: Context, name: String): File? = File(dir(context), name).takeIf { it.exists() && it.isFile && it.name.endsWith(EXT) }

    /** Debug-build cleanup only: remove a synthetic probe after remote cleanup is confirmed. */
    internal fun deleteUploadedDebugProbe(context: Context, name: String): Boolean {
        if (!name.startsWith("test_rec_")) return false
        if (!isUploaded(context, name)) return false
        val file = File(dir(context), name)
        if (!file.isFile || !file.delete()) return false
        clearUploaded(context, name)
        return true
    }

    /**
     * Until the data owner approves a retention/deletion policy, cleanup is observation-only.
     * Never delete local or cloud audio implicitly; low storage is surfaced to the recording guard.
     */
    fun cleanup(context: Context): CleanupResult {
        val remaining = list(context)
        val totalBytes = remaining.sumOf { it.sizeBytes }
        val pendingBytes = remaining.filterNot { it.uploaded }.sumOf { it.sizeBytes }
        val storage = storageSnapshot(context)
        return CleanupResult(totalBytes, pendingBytes, 0, 0L, totalBytes > MAX_LOCAL_BYTES, storage.shouldStopRecording)
    }

    data class CleanupResult(val totalBytes: Long, val pendingBytes: Long, val deletedCount: Int, val deletedBytes: Long, val limitExceeded: Boolean, val storageLow: Boolean)

    data class StorageSnapshot(
        val totalDeviceBytes: Long,
        val availableDeviceBytes: Long,
        val recordingsBytes: Long,
        val uploadedBytes: Long,
        val pendingBytes: Long,
        val reserveBytes: Long,
        val deviceIdPostfix: String,
        val recordingsCount: Int,
        val uploadedCount: Int,
        val pendingCount: Int,
    ) {
        val localLimitExceeded: Boolean get() = recordingsBytes >= MAX_LOCAL_BYTES
        val shouldStopRecording: Boolean get() = StoragePolicy.shouldStopRecording(totalDeviceBytes, availableDeviceBytes) || localLimitExceeded
        val canResumeRecording: Boolean get() = StoragePolicy.canResumeRecording(totalDeviceBytes, availableDeviceBytes) && recordingsBytes < MAX_LOCAL_BYTES - StoragePolicy.RESUME_HEADROOM_BYTES
    }

    fun storageSnapshot(context: Context): StorageSnapshot {
        val stat = StatFs(context.filesDir.absolutePath)
        val total = stat.totalBytes
        val available = stat.availableBytes
        val uploaded = uploadedNames(context)
        val audioFiles = dir(context).listFiles()?.filter { it.isFile && (it.name.endsWith(EXT) || it.name.endsWith("$EXT.part")) }.orEmpty()
        val uploadedBytes = audioFiles.filter { it.name in uploaded }.sumOf { it.length() }
        val totalAudioBytes = audioFiles.sumOf { it.length() }
        return StorageSnapshot(total, available, totalAudioBytes, uploadedBytes, totalAudioBytes - uploadedBytes, StoragePolicy.reserveBytes(total), sourceDevicePostfix(context), audioFiles.size, audioFiles.count { it.name in uploaded }, audioFiles.count { it.name !in uploaded })
    }

    fun isUploaded(context: Context, name: String): Boolean = name in uploadedNames(context)
    fun reconcileOldUploadsOnce(context: Context): Boolean {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        if (sp.getBoolean(KEY_UPLOAD_FIX_RECONCILED, false)) return false
        return sp.edit().remove(KEY_UPLOADED).putBoolean(KEY_UPLOAD_FIX_RECONCILED, true).commit()
    }
    fun markPending(context: Context, name: String) {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val set = sp.getStringSet(KEY_UPLOADED, emptySet())?.toMutableSet() ?: mutableSetOf()
        set.remove(name)
        sp.edit().putStringSet(KEY_UPLOADED, set).apply()
    }
    fun setPendingDriveFileId(context: Context, name: String, driveFileId: String): Boolean =
        context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE).edit().putString(KEY_DRIVE_ID_PREFIX + name, driveFileId).commit()
    fun markUploaded(context: Context, name: String, driveFileId: String): Boolean {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val set = sp.getStringSet(KEY_UPLOADED, emptySet())?.toMutableSet() ?: mutableSetOf()
        set.add(name)
        return sp.edit().putStringSet(KEY_UPLOADED, set).putString(KEY_DRIVE_ID_PREFIX + name, driveFileId).commit()
    }
    fun driveFileId(context: Context, name: String): String? = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE).getString(KEY_DRIVE_ID_PREFIX + name, null)
    private fun clearUploaded(context: Context, name: String) {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val set = sp.getStringSet(KEY_UPLOADED, emptySet())?.toMutableSet() ?: mutableSetOf()
        set.remove(name)
        sp.edit().putStringSet(KEY_UPLOADED, set).remove(KEY_DRIVE_ID_PREFIX + name).apply()
    }
    private fun uploadedNames(context: Context): Set<String> = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE).getStringSet(KEY_UPLOADED, emptySet())?.toSet() ?: emptySet()
}
