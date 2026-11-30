package com.voicerecorder.drive

import android.content.Context
import com.google.android.gms.auth.api.identity.AuthorizationRequest
import com.google.android.gms.auth.api.identity.Identity
import com.google.android.gms.auth.api.identity.RevokeAccessRequest
import com.google.android.gms.common.api.Scope
import com.google.api.client.http.HttpRequestInitializer
import com.google.api.client.http.javanet.NetHttpTransport
import com.google.api.client.json.gson.GsonFactory
import com.google.api.services.drive.Drive
import com.google.api.services.drive.DriveScopes
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resumeWithException

/** Google Identity authorization and authenticated Drive REST client. */
object DriveAuth {
    private val driveScopes = listOf(Scope(DriveScopes.DRIVE_FILE))

    fun authorizationRequest(): AuthorizationRequest =
        AuthorizationRequest.builder()
            .setRequestedScopes(driveScopes)
            .build()

    /**
     * Obtain a fresh short-lived access token for background work.
     * Returns null when user interaction is required; the foreground UI must request consent.
     */
    suspend fun driveFor(context: Context): Drive? {
        val task = Identity.getAuthorizationClient(context).authorize(authorizationRequest())
        val result = suspendCancellableCoroutine { continuation ->
            task.addOnSuccessListener { continuation.resumeWith(Result.success(it)) }
            task.addOnFailureListener { continuation.resumeWithException(it) }
        }
        if (result.hasResolution()) return null
        val token = result.accessToken?.takeIf { it.isNotBlank() } ?: return null
        val initializer = HttpRequestInitializer { request ->
            request.headers.authorization = "Bearer $token"
        }
        return Drive.Builder(
            NetHttpTransport(),
            GsonFactory.getDefaultInstance(),
            initializer,
        ).setApplicationName("NoNamer Voice Recorder").build()
    }

    fun revokeAccess(context: Context) =
        Identity.getAuthorizationClient(context).revokeAccess(
            RevokeAccessRequest.builder().setScopes(driveScopes).build(),
        )
}
