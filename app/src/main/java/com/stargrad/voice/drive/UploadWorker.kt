package com.stargrad.voice.drive

import android.content.Context
import android.util.Log
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import com.stargrad.voice.core.Prefs
import com.stargrad.voice.storage.RecordingStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Persistent, retryable upload of one finished recording to Google Drive. */
class UploadWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val name = inputData.getString(KEY_FILE_NAME) ?: return@withContext Result.failure()
        val ctx = applicationContext
        if (RecordingStore.isUploaded(ctx, name)) return@withContext Result.success()
        val file = RecordingStore.fileByName(ctx, name)
            ?: return@withContext Result.success()

        val prefs = Prefs(ctx)
        try {
            val drive = DriveAuth.driveFor(ctx)
            if (drive == null) {
                prefs.driveConnected = false
                return@withContext Result.retry() // user must authorize from the foreground UI
            }

            // Persist a server-generated ID before upload; retries always reuse the same ID.
            val driveFileId = RecordingStore.driveFileId(ctx, name)
                ?: drive.files().generateIds()
                    .setCount(1)
                    .setSpace("drive")
                    .execute()
                    .ids
                    ?.firstOrNull()
                    ?.also {
                        if (!RecordingStore.setPendingDriveFileId(ctx, name, it)) {
                            throw IOException("Could not persist generated Drive file ID")
                        }
                    }
                ?: throw IOException("Google Drive did not return a file ID")

            val confirmedId = DriveUploader.upload(drive, file, driveFileId)
            if (!RecordingStore.markUploaded(ctx, name, confirmedId)) {
                throw IOException("Could not persist Drive upload confirmation")
            }
            if (prefs.deleteAfterUpload && !file.delete() && file.exists()) {
                Log.w(TAG, "Uploaded ${file.name}, but local deletion failed")
            }
            val cleanup = RecordingStore.cleanup(ctx)
            if (cleanup.limitExceeded) Log.e(TAG, "Local storage cap exceeded; pending audio retained (${cleanup.pendingBytes} bytes)")
            Log.i(TAG, "Uploaded ${file.name} to Drive file $confirmedId")
            Result.success()
        } catch (e: Exception) {
            Log.e(TAG, "Drive upload failed for $name (attempt ${runAttemptCount + 1}); will retry", e)
            Result.retry()
        }
    }

    companion object {
        const val KEY_FILE_NAME = "file_name"
        private const val TAG = "voice_upload"

        fun enqueue(context: Context, name: String) {
            val prefs = Prefs(context)
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(
                    if (prefs.wifiOnlyUpload) NetworkType.UNMETERED else NetworkType.CONNECTED,
                )
                .build()
            val request = OneTimeWorkRequestBuilder<UploadWorker>()
                .setConstraints(constraints)
                .setInputData(workDataOf(KEY_FILE_NAME to name))
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
                .addTag(TAG)
                .build()
            WorkManager.getInstance(context)
                .enqueueUniqueWork("upload_$name", ExistingWorkPolicy.KEEP, request)
        }

        fun enqueueAll(context: Context) {
            // RecordingStore.list() only exposes finalized .m4a files; live .m4a.part
            // segments are never eligible for upload.
            RecordingStore.list(context)
                .filterNot { it.uploaded }
                .forEach { enqueue(context, it.name) }
        }
    }
}
