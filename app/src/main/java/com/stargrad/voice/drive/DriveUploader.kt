package com.stargrad.voice.drive

import com.google.api.client.googleapis.json.GoogleJsonResponseException
import com.google.api.client.http.FileContent
import com.google.api.services.drive.Drive
import com.google.api.services.drive.model.File as DriveFile
import java.io.File
import com.stargrad.voice.storage.RecordingFileName
import java.util.Locale

/** Uploads recordings into the user's visible My Drive/Stargrad Voice folder. */
object DriveUploader {
    private const val FOLDER_NAME = "Stargrad Voice"
    private const val FOLDER_MIME = "application/vnd.google-apps.folder"

    /**
     * Upload with a Drive ID generated and persisted before the network write.
     * Reusing the same ID makes retries safe if Drive accepted the upload but the response was lost.
     */
    fun upload(drive: Drive, local: File, driveFileId: String, sourceDeviceId: String, sourceDeviceModel: String): String {
        require(local.isFile) { "Recording does not exist: ${local.name}" }
        require(local.length() > 0L) { "Recording is empty: ${local.name}" }
        require(driveFileId.isNotBlank()) { "A pre-generated Drive file ID is required" }

        val recordingId = local.nameWithoutExtension
        // Parse labelled fields, not underscore positions: Drive may return files in any order.
        fun field(marker: String, pattern: String): String? =
            RecordingFileName.field(local.name, marker, pattern)
        val deviceShortId = (field("mid", "[A-Za-z0-9]{6}") ?: field("mid", "[A-Za-z0-9]{4}")
            ?: Regex("^rec_([A-Za-z0-9]{6})_").find(local.name)?.groupValues?.get(1) ?: Regex("^rec_([A-Za-z0-9]{4})_").find(local.name)?.groupValues?.get(1))
            ?.uppercase(Locale.US) ?: "UNKN"
        val sequence = (field("seq", "\\d{8}")
            ?: Regex("^rec_[A-Za-z0-9]{4}_\\d{8}_\\d{6}_\\d{3}_(\\d{8})\\.m4a$").find(local.name)?.groupValues?.get(1))
            ?.toLongOrNull() ?: 0L
        val localTimestamp = field("tm", "\\d{8}T\\d{6}[+-]\\d{4}")
        val timeWithTimezone = localTimestamp?.substring(9)
            ?: field("tm", "\\d{6}[+-]\\d{4}") ?: field("tm", "\\d{6}") ?: ""
        val date = localTimestamp?.take(8) ?: field("dt", "\\d{8}") ?: ""
        val time = timeWithTimezone.take(6)
        val timezoneOffset = timeWithTimezone.takeIf { it.length == 11 }?.takeLast(5) ?: "unknown"
        val millis = field("ms", "\\d{3}") ?: "000"
        val utcSeconds = field("utc", "\\d{10}")?.toLongOrNull()
        val captureStartEpochMs = utcSeconds?.times(1000L)?.plus(millis.toLong())
        val offsetSuffix = timezoneOffset.takeIf { it != "unknown" }.orEmpty()
        val segmentTimestamp = if (date.isNotBlank() && time.isNotBlank()) "${date}T${time}.${millis}${offsetSuffix}" else localTimestamp.orEmpty()
        val orderKey = "${deviceShortId}_${sequence.toString().padStart(8, '0')}"
        val existing = drive.files().list()
            .setSpaces("drive")
            .setQ("appProperties has { key='recording_id' and value='$recordingId' } and trashed=false")
            .setPageSize(10)
            .setFields("files(id,name)")
            .execute()
            .files
            ?.firstOrNull { !it.id.isNullOrBlank() }
        if (existing?.id != null) return updateExisting(drive, existing.id, local, recordingId, sourceDeviceId, sourceDeviceModel, deviceShortId, sequence, orderKey, date, time, timezoneOffset, utcSeconds, localTimestamp)

        try {
            drive.files().get(driveFileId).setFields("id").execute()
            // The previous request may have reached Drive even if its response was lost.
            // Update the same ID with the finalized local bytes instead of assuming it is complete.
            return updateExisting(drive, driveFileId, local, recordingId, sourceDeviceId, sourceDeviceModel, deviceShortId, sequence, orderKey, date, time, timezoneOffset, utcSeconds, localTimestamp)
        } catch (e: GoogleJsonResponseException) {
            if (e.statusCode != 404) throw e
        }

        val folderId = getOrCreateFolder(drive)
        val metadata = DriveFile().apply {
            id = driveFileId
            name = local.name
            parents = listOf(folderId)
            mimeType = "audio/mp4"
            appProperties = mapOf(
                "recording_id" to recordingId,
                "source_file_name" to local.name,
                "source_device_id" to sourceDeviceId,
                "source_device_model" to sourceDeviceModel,
                "source_device_short_id" to deviceShortId,
                "mid" to deviceShortId,
                "device_id_postfix" to deviceShortId,
                "dt" to date,
                "tm" to timeWithTimezone,
                "ms" to millis,
                "utc" to (utcSeconds?.toString() ?: "unknown"),
                "capture_start_epoch_ms" to (captureStartEpochMs?.toString() ?: "unknown"),
                "seq" to sequence.toString().padStart(8, '0'),
                "segment_sequence" to sequence.toString(),
                "segment_date" to date,
                "segment_time" to time,
                "segment_millis" to millis,
                "segment_utc" to (utcSeconds?.toString() ?: "unknown"),
                "start_epoch_seconds" to (utcSeconds?.toString() ?: "unknown"),
                "timezone_offset" to timezoneOffset,
                "segment_tm" to segmentTimestamp,
                "segment_mid" to deviceShortId,
                "segment_seq" to sequence.toString().padStart(8, '0'),
                "segment_order_key" to orderKey,
            )
            description = "device_id_postfix=" + deviceShortId + "; mid=" + deviceShortId + "; dt=" + date + "; tm=" + timeWithTimezone + "; ms=" + millis + "; utc=" + (utcSeconds?.toString() ?: "unknown") + "; seq=" + sequence.toString().padStart(8, '0') + "; order=" + orderKey + "; model=" + sourceDeviceModel + "; Android ID=" + sourceDeviceId
        }
        val content = FileContent("audio/mp4", local)
        return try {
            drive.files().create(metadata, content)
                .setFields("id,name,parents,size,mimeType,md5Checksum")
                .execute()
            .also { DriveUploadIntegrity.requireMatch(local, it.size, it.md5Checksum) }
            .id
        } catch (e: GoogleJsonResponseException) {
            if (e.statusCode != 409) throw e
            updateExisting(drive, driveFileId, local, recordingId, sourceDeviceId, sourceDeviceModel, deviceShortId, sequence, orderKey, date, time, timezoneOffset, utcSeconds, localTimestamp)
        }
    }

    private fun updateExisting(drive: Drive, id: String, local: File, recordingId: String, sourceDeviceId: String, sourceDeviceModel: String, deviceShortId: String, sequence: Long, orderKey: String, date: String, time: String, timezoneOffset: String, utcSeconds: Long?, localTimestamp: String?): String {
        val millis = RecordingFileName.field(local.name, "ms", "\\d{3}") ?: "000"
        val offsetSuffix = timezoneOffset.takeIf { it != "unknown" }.orEmpty()
        val timeWithTimezone = time + offsetSuffix
        val captureStartEpochMs = utcSeconds?.times(1000L)?.plus(millis.toLong())
        val segmentTimestamp = if (date.isNotBlank() && time.isNotBlank()) "${date}T${time}.${millis}${offsetSuffix}" else localTimestamp.orEmpty()
        val metadata = DriveFile().apply {
            name = local.name
            mimeType = "audio/mp4"
            appProperties = mapOf(
                "recording_id" to recordingId,
                "source_file_name" to local.name,
                "source_device_id" to sourceDeviceId,
                "source_device_model" to sourceDeviceModel,
                "source_device_short_id" to deviceShortId,
                "mid" to deviceShortId,
                "device_id_postfix" to deviceShortId,
                "dt" to date,
                "tm" to timeWithTimezone,
                "ms" to millis,
                "utc" to (utcSeconds?.toString() ?: "unknown"),
                "capture_start_epoch_ms" to (captureStartEpochMs?.toString() ?: "unknown"),
                "seq" to sequence.toString().padStart(8, '0'),
                "segment_sequence" to sequence.toString(),
                "segment_date" to date,
                "segment_time" to time,
                "segment_millis" to millis,
                "segment_utc" to (utcSeconds?.toString() ?: "unknown"),
                "start_epoch_seconds" to (utcSeconds?.toString() ?: "unknown"),
                "timezone_offset" to timezoneOffset,
                "segment_tm" to segmentTimestamp,
                "segment_mid" to deviceShortId,
                "segment_seq" to sequence.toString().padStart(8, '0'),
                "segment_order_key" to orderKey,
            )
            description = "device_id_postfix=" + deviceShortId + "; mid=" + deviceShortId + "; dt=" + date + "; tm=" + timeWithTimezone + "; ms=" + millis + "; utc=" + (utcSeconds?.toString() ?: "unknown") + "; seq=" + sequence.toString().padStart(8, '0') + "; order=" + orderKey + "; model=" + sourceDeviceModel + "; Android ID=" + sourceDeviceId
        }
        return drive.files().update(id, metadata, FileContent("audio/mp4", local))
            .setFields("id,name,parents,size,mimeType,md5Checksum")
            .execute()
            .also { DriveUploadIntegrity.requireMatch(local, it.size, it.md5Checksum) }
            .id
    }

    @Synchronized
    private fun getOrCreateFolder(drive: Drive): String {
        val existing = drive.files().list()
            .setSpaces("drive")
            .setQ("name='$FOLDER_NAME' and mimeType='$FOLDER_MIME' and trashed=false")
            .setPageSize(20)
            .setFields("files(id,name,mimeType)")
            .execute()
            .files
            ?.firstOrNull { !it.id.isNullOrBlank() }
        if (existing?.id != null) return existing.id

        return drive.files().create(
            DriveFile().apply {
                name = FOLDER_NAME
                mimeType = FOLDER_MIME
            },
        ).setFields("id").execute().id
    }
}
