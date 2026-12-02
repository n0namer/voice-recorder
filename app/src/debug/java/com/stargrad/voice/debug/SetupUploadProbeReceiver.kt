package com.stargrad.voice.debug

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.util.Log
import androidx.work.WorkInfo
import androidx.work.WorkManager
import com.google.api.client.googleapis.json.GoogleJsonResponseException
import com.stargrad.voice.drive.DriveAuth
import com.stargrad.voice.drive.UploadWorker
import com.stargrad.voice.storage.RecordingStore
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * Debug-only, adb-shell-only upload E2E probe.
 * Creates one synthetic recording in the normal RecordingStore queue, runs the
 * real WorkManager UploadWorker, verifies the exact Drive object, then removes
 * only the synthetic local and remote objects. Never touches user recordings.
 */
class SetupUploadProbeReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val nonce = intent.getStringExtra(EXTRA_NONCE)
            ?.takeIf { it.matches(Regex("[A-Za-z0-9_-]{6,32}")) }
        if (nonce == null) {
            Log.e(TAG, "RESULT=FAILED reason=missing_or_invalid_nonce")
            return
        }

        val pending = goAsync()
        val appContext = context.applicationContext
        CoroutineScope(SupervisorJob() + Dispatchers.IO).launch {
            var synthetic: File? = null
            var uniqueWorkName: String? = null
            var uploadedDriveId: String? = null
            var drive: com.google.api.services.drive.Drive? = null
            try {
                val driveClient = DriveAuth.driveFor(appContext)
                if (driveClient == null) {
                    Log.i(TAG, "nonce=$nonce RESULT=AUTH_REQUIRED")
                    return@launch
                }
                drive = driveClient

                val now = System.currentTimeMillis()
                val localTime = SimpleDateFormat("yyyyMMdd'T'HHmmssZ", Locale.US).format(Date(now))
                val utcSeconds = now / 1000L
                val devicePostfix = RecordingStore.sourceDevicePostfix(appContext)
                val fileName = "test_rec_${nonce}_mid${devicePostfix}_tm${localTime}_utc${utcSeconds}_seq00000000.m4a"
                synthetic = File(RecordingStore.dir(appContext), fileName)
                synthetic!!.writeBytes(
                    ("STARGRAD_VOICE_SYNTHETIC_QUEUE_TEST\nnonce=$nonce\ncreated_at=$now\n")
                        .toByteArray(Charsets.UTF_8),
                )

                uniqueWorkName = "upload_$fileName"
                UploadWorker.enqueue(appContext, fileName)

                val deadline = SystemClock.elapsedRealtime() + 180_000L
                var succeeded = false
                while (SystemClock.elapsedRealtime() < deadline) {
                    val infos = WorkManager.getInstance(appContext)
                        .getWorkInfosForUniqueWork(uniqueWorkName!!)
                        .get(5, TimeUnit.SECONDS)
                    val state = infos.firstOrNull()?.state
                    if (state == WorkInfo.State.SUCCEEDED) {
                        succeeded = true
                        break
                    }
                    if (state == WorkInfo.State.FAILED || state == WorkInfo.State.CANCELLED) {
                        throw IOException("UploadWorker finished with state=$state")
                    }
                    Thread.sleep(1500L)
                }
                if (!succeeded) throw IOException("UploadWorker timed out waiting for Drive upload")

                if (!RecordingStore.isUploaded(appContext, fileName)) {
                    throw IOException("UploadWorker succeeded but RecordingStore did not confirm uploaded state")
                }
                val driveId = RecordingStore.driveFileId(appContext, fileName)
                    ?: throw IOException("UploadWorker did not persist the Drive file ID")
                uploadedDriveId = driveId

                val remote = driveClient.files().get(driveId)
                    .setFields("id,name,size,trashed")
                    .execute()
                val localFile = synthetic!!
                val localContent = localFile.readBytes()
                val downloaded = ByteArrayOutputStream()
                driveClient.files().get(driveId).executeMediaAndDownloadTo(downloaded)
                val remoteContent = downloaded.toByteArray()
                val remoteSize = remote.size ?: -1L
                val contentMatches = remoteContent.contentEquals(localContent)
                val verified = remote.id == driveId &&
                    remote.name == fileName &&
                    remote.trashed != true &&
                    contentMatches
                if (!verified) {
                    Log.e(TAG, "nonce=$nonce readback mismatch id=${remote.id == driveId} name=${remote.name} metadataSize=$remoteSize downloadedBytes=${remoteContent.size} localBytes=${localContent.size} contentMatches=$contentMatches trashed=${remote.trashed}")
                    throw IOException("Drive readback did not match synthetic queue item")
                }
                if (remoteSize != localContent.size.toLong()) {
                    Log.w(TAG, "nonce=$nonce Drive metadata size=$remoteSize but downloaded content matches ${localContent.size} bytes")
                }

                var cleanup = "OK"
                try {
                    driveClient.files().delete(driveId).execute()
                    try {
                        driveClient.files().get(driveId).setFields("id").execute()
                        cleanup = "PENDING"
                    } catch (e: GoogleJsonResponseException) {
                        if (e.statusCode != 404) throw e
                    }
                } catch (e: Exception) {
                    cleanup = "PENDING"
                    Log.w(TAG, "nonce=$nonce synthetic Drive cleanup pending for $driveId", e)
                }

                if (cleanup == "OK") {
                    if (!RecordingStore.deleteUploadedDebugProbe(appContext, fileName)) {
                        cleanup = "LOCAL_PENDING"
                    }
                }
                val result = if (cleanup == "OK") "PASS" else "PASS_CLEANUP_PENDING"
                Log.i(TAG, "nonce=$nonce RESULT=$result id=$uploadedDriveId bytes=${localContent.size} worker=true readback=true cleanup=$cleanup")
            } catch (e: Exception) {
                Log.e(TAG, "nonce=$nonce RESULT=FAILED", e)
                // Cancel only this uniquely named synthetic job and remove only its file.
                try {
                    uniqueWorkName?.let {
                        WorkManager.getInstance(appContext).cancelUniqueWork(it).result.get(10, TimeUnit.SECONDS)
                    }
                } catch (cancelError: Exception) {
                    Log.w(TAG, "nonce=$nonce synthetic worker cancellation not confirmed", cancelError)
                }
                val local = synthetic
                if (local != null && local.name.startsWith("test_rec_${nonce}_") && local.isFile) {
                    if (RecordingStore.isUploaded(appContext, local.name)) {
                        RecordingStore.deleteUploadedDebugProbe(appContext, local.name)
                    } else {
                        local.delete()
                    }
                }
                val id = uploadedDriveId ?: local?.let { RecordingStore.driveFileId(appContext, it.name) }
                val client = drive
                if (id != null && client != null) {
                    try {
                        val remote = client.files().get(id).setFields("id,name").execute()
                        if (remote.id == id && remote.name?.startsWith("test_rec_${nonce}_") == true) {
                            client.files().delete(id).execute()
                        }
                    } catch (cleanupError: GoogleJsonResponseException) {
                        if (cleanupError.statusCode != 404) {
                            Log.w(TAG, "nonce=$nonce synthetic Drive cleanup could not be confirmed", cleanupError)
                        }
                    } catch (cleanupError: Exception) {
                        Log.w(TAG, "nonce=$nonce synthetic Drive cleanup could not be confirmed", cleanupError)
                    }
                }
            } finally {
                pending.finish()
            }
        }
    }

    companion object {
        const val ACTION = "com.stargrad.voice.DEBUG_UPLOAD_PROBE"
        const val EXTRA_NONCE = "nonce"
        private const val TAG = "SetupUploadProbe"
    }
}
