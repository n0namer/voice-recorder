package com.stargrad.camera.storage

import android.content.Context
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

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

    fun dir(context: Context): File = File(context.filesDir, DIR).apply { mkdirs() }

    fun newSegmentFile(context: Context): File {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss_SSS", Locale.US).format(Date())
        return File(dir(context), "rec_${stamp}_${UUID.randomUUID()}$EXT")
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

    fun isUploaded(context: Context, name: String): Boolean = name in uploadedNames(context)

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