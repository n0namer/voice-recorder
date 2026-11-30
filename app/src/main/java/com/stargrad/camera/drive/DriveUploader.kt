package com.stargrad.camera.drive

import com.google.api.client.googleapis.json.GoogleJsonResponseException
import com.google.api.client.http.FileContent
import com.google.api.services.drive.Drive
import com.google.api.services.drive.model.File as DriveFile
import java.io.File

/** Uploads recordings into the user's visible My Drive/Stargrad Camera folder. */
object DriveUploader {
    private const val FOLDER_NAME = "Stargrad Camera"
    private const val FOLDER_MIME = "application/vnd.google-apps.folder"

    /**
     * Upload with a Drive ID generated and persisted before the network write.
     * Reusing the same ID makes retries safe if Drive accepted the upload but the response was lost.
     */
    fun upload(drive: Drive, local: File, driveFileId: String): String {
        require(local.isFile) { "Recording does not exist: ${local.name}" }
        require(local.length() > 0L) { "Recording is empty: ${local.name}" }
        require(driveFileId.isNotBlank()) { "A pre-generated Drive file ID is required" }

        val recordingId = local.nameWithoutExtension
        val existing = drive.files().list()
            .setSpaces("drive")
            .setQ("appProperties has { key='recording_id' and value='$recordingId' } and trashed=false")
            .setPageSize(10)
            .setFields("files(id,name)")
            .execute()
            .files
            ?.firstOrNull { !it.id.isNullOrBlank() }
        if (existing?.id != null) return existing.id

        try {
            return drive.files().get(driveFileId).setFields("id").execute().id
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
            )
        }
        val content = FileContent("audio/mp4", local)
        return try {
            drive.files().create(metadata, content)
                .setFields("id,name,parents,size,mimeType")
                .execute()
                .id
        } catch (e: GoogleJsonResponseException) {
            if (e.statusCode != 409) throw e
            drive.files().get(driveFileId).setFields("id").execute().id
        }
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
