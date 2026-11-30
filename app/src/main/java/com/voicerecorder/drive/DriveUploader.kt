package com.voicerecorder.drive

import com.google.api.client.http.FileContent
import com.google.api.services.drive.Drive
import java.io.File
import com.google.api.services.drive.model.File as DriveFile

/** Uploads recordings into this app's private Google Drive appDataFolder. */
object DriveUploader {

    /**
     * Idempotently upload [local]. The recording ID is embedded in Drive appProperties,
     * so a retry after a network timeout finds the already-created object instead of
     * creating a second copy.
     */
    fun upload(drive: Drive, local: File): String {
        val recordingId = local.nameWithoutExtension
        val existing = drive.files().list()
            .setSpaces("appDataFolder")
            .setQ("appProperties has { key='recording_id' and value='$recordingId' } and trashed=false")
            .setPageSize(10)
            .setFields("files(id,name)")
            .execute()
            .files
            ?.firstOrNull()
        if (existing?.id != null) return existing.id

        val metadata = DriveFile().apply {
            name = local.name
            parents = listOf("appDataFolder")
            appProperties = mapOf(
                "recording_id" to recordingId,
                "source_file_name" to local.name,
            )
        }
        val content = FileContent("audio/mp4", local)
        return drive.files().create(metadata, content)
            .setFields("id")
            .execute()
            .id
    }
}
