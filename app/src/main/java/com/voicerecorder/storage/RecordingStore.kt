package com.voicerecorder.storage

import android.content.Context
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

/** A recording file plus its metadata and Drive-upload state. */
data class Recording(
    val name: String,
    val file: File,
    val sizeBytes: Long,
    val lastModified: Long,
    val uploaded: Boolean,
)

/**
 * Owns the on-disk layout for recordings. Files live in private internal storage.
 * Upload state and the corresponding Drive file ID are persisted locally.
 */
object RecordingStore {

    private const val DIR = "recordings"
    private const val EXT = ".m4a"
    private const val UPLOAD_PREFS = "voice_recorder_uploads"
    private const val KEY_UPLOADED = "uploaded_names"
    private const val KEY_DRIVE_ID_PREFIX = "drive_id_"

    fun dir(context: Context): File =
        File(context.filesDir, DIR).apply { mkdirs() }

    /** Allocate a collision-resistant segment file. */
    fun newSegmentFile(context: Context): File {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss_SSS", Locale.US).format(Date())
        val id = UUID.randomUUID().toString()
        return File(dir(context), "rec_${stamp}_$id$EXT")
    }

    /** All recordings, newest first. */
    fun list(context: Context): List<Recording> {
        val uploaded = uploadedNames(context)
        return dir(context).listFiles { f -> f.isFile && f.name.endsWith(EXT) }
            ?.sortedByDescending { it.lastModified() }
            ?.map {
                Recording(
                    name = it.name,
                    file = it,
                    sizeBytes = it.length(),
                    lastModified = it.lastModified(),
                    uploaded = it.name in uploaded,
                )
            }
            ?: emptyList()
    }

    fun fileByName(context: Context, name: String): File? =
        File(dir(context), name).takeIf { it.exists() && it.name.endsWith(EXT) }

    fun delete(context: Context, name: String): Boolean {
        clearUploaded(context, name)
        return File(dir(context), name).delete()
    }

    fun isUploaded(context: Context, name: String): Boolean =
        name in uploadedNames(context)

    fun markUploaded(context: Context, name: String, driveFileId: String) {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val set = sp.getStringSet(KEY_UPLOADED, emptySet())!!.toMutableSet()
        set.add(name)
        sp.edit()
            .putStringSet(KEY_UPLOADED, set)
            .putString(KEY_DRIVE_ID_PREFIX + name, driveFileId)
            .apply()
    }

    fun driveFileId(context: Context, name: String): String? =
        context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
            .getString(KEY_DRIVE_ID_PREFIX + name, null)

    private fun clearUploaded(context: Context, name: String) {
        val sp = context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
        val set = sp.getStringSet(KEY_UPLOADED, emptySet())!!.toMutableSet()
        set.remove(name)
        sp.edit()
            .putStringSet(KEY_UPLOADED, set)
            .remove(KEY_DRIVE_ID_PREFIX + name)
            .apply()
    }

    private fun uploadedNames(context: Context): Set<String> =
        context.getSharedPreferences(UPLOAD_PREFS, Context.MODE_PRIVATE)
            .getStringSet(KEY_UPLOADED, emptySet()) ?: emptySet()
}
