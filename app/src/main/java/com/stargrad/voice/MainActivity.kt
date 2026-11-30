package com.stargrad.voice

import android.Manifest
import android.app.Activity
import androidx.activity.result.IntentSenderRequest
import android.content.pm.PackageManager
import android.media.MediaPlayer
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.WindowManager
import android.widget.Toast
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.ActivityResultLauncher
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.google.android.gms.auth.api.identity.AuthorizationResult
import com.google.android.gms.auth.api.identity.Identity
import com.google.android.gms.common.api.Scope
import com.google.api.services.drive.DriveScopes
import com.stargrad.voice.core.Prefs
import com.stargrad.voice.core.RecordingState
import com.stargrad.voice.drive.DriveAuth
import com.stargrad.voice.drive.UploadWorker
import com.stargrad.voice.security.BiometricGate
import com.stargrad.voice.service.RecordingService
import com.stargrad.voice.storage.Recording
import com.stargrad.voice.storage.RecordingStore
import com.stargrad.voice.ui.HomeScreen
import com.stargrad.voice.ui.LockedScreen
import com.stargrad.voice.ui.theme.VoiceRecorderTheme

/**
 * The only window with UI. It's [FragmentActivity] because BiometricPrompt needs one, and
 * it sets FLAG_SECURE so recordings can't be screenshotted or previewed in Recents. All
 * content sits behind the biometric gate; recording itself starts from the tile/shortcut
 * without unlocking.
 */
class MainActivity : FragmentActivity() {

    private val prefs by lazy { Prefs(this) }

    private val unlocked = mutableStateOf(false)
    private val recordings = mutableStateOf<List<Recording>>(emptyList())
    private val driveEmail = mutableStateOf<String?>(null)
    private val playingName = mutableStateOf<String?>(null)

    private val resumeOnBoot = mutableStateOf(false)
    private val autoStartOnOpen = mutableStateOf(false)
    private val autoUpload = mutableStateOf(false)
    private val wifiOnly = mutableStateOf(true)
    private val deleteAfterUpload = mutableStateOf(false)

    private var player: MediaPlayer? = null

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { granted ->
        if (granted[Manifest.permission.RECORD_AUDIO] == true) toggleRecord()
    }

    private lateinit var driveAuthLauncher: ActivityResultLauncher<IntentSenderRequest>

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)

        driveAuthLauncher = registerForActivityResult(
            ActivityResultContracts.StartIntentSenderForResult(),
        ) { result ->
            if (result.resultCode == Activity.RESULT_OK) {
                try {
                    val authResult = Identity.getAuthorizationClient(this)
                        .getAuthorizationResultFromIntent(result.data)
                    completeDriveAuthorization(authResult)
                } catch (e: Exception) {
                    Log.e("DriveAuth", "Drive authorization failed", e)
                    Toast.makeText(this, "Drive authorization failed", Toast.LENGTH_LONG).show()
                }
            }
        }

        driveEmail.value = if (prefs.driveConnected) "Google Drive connected" else null
        resumeOnBoot.value = prefs.resumeOnBoot
        autoStartOnOpen.value = prefs.autoStartOnOpen
        autoUpload.value = prefs.autoUpload
        wifiOnly.value = prefs.wifiOnlyUpload
        deleteAfterUpload.value = prefs.deleteAfterUpload

        if (!BiometricGate.isAvailable(this)) unlocked.value = true // no lock set: can't gate

        enableEdgeToEdge()
        setContent {
            VoiceRecorderTheme {
                val isRecording by RecordingState.recording.collectAsStateWithLifecycle()
                val elapsed by RecordingState.elapsedMs.collectAsStateWithLifecycle()
                if (unlocked.value) {
                    HomeScreen(
                        recording = isRecording,
                        elapsedMs = elapsed,
                        recordings = recordings.value,
                        playingName = playingName.value,
                        driveEmail = driveEmail.value,
                        resumeOnBoot = resumeOnBoot.value,
                        autoStartOnOpen = autoStartOnOpen.value,
                        autoUpload = autoUpload.value,
                        wifiOnly = wifiOnly.value,
                        deleteAfterUpload = deleteAfterUpload.value,
                        onToggleRecord = ::toggleRecord,
                        onPlay = ::togglePlay,
                        onDelete = ::delete,
                        onSignIn = ::startSignIn,
                        onSignOut = ::signOut,
                        onSyncNow = ::syncNow,
                        onSetResumeOnBoot = { prefs.resumeOnBoot = it; resumeOnBoot.value = it },
                        onSetAutoStartOnOpen = { prefs.autoStartOnOpen = it; autoStartOnOpen.value = it },
                        onSetAutoUpload = { prefs.autoUpload = it; autoUpload.value = it },
                        onSetWifiOnly = { prefs.wifiOnlyUpload = it; wifiOnly.value = it },
                        onSetDeleteAfterUpload = { prefs.deleteAfterUpload = it; deleteAfterUpload.value = it },
                    )
                } else {
                    LockedScreen(onUnlock = ::authenticate)
                }
            }
        }

        if (BiometricGate.isAvailable(this)) authenticate()
    }

    override fun onResume() {
        super.onResume()
        maybeAutoStart()
        if (unlocked.value) {
            driveEmail.value = if (prefs.driveConnected) "Google Drive connected" else null
            refresh()
            // Reconcile legacy files once, then recover any closed segments left pending
            // after a process/network interruption. Active .part files are excluded.
            RecordingStore.reconcileOldUploadsOnce(this)
            val cleanup = RecordingStore.cleanup(this)
            if (cleanup.limitExceeded) Log.e("RecordingStorage", "Local audio limit exceeded; ${cleanup.pendingBytes} pending bytes retained safely")
            if (prefs.autoUpload) UploadWorker.enqueueAll(this)
        }
    }

    override fun onDestroy() {
        stopPlayback()
        super.onDestroy()
    }

    private fun authenticate() {
        BiometricGate.authenticate(
            activity = this,
            onSuccess = {
                unlocked.value = true
                refresh()
                maybeAutoStart()
            },
            onError = { /* stays locked; user can retry via the Unlock button */ },
        )
    }

    private fun refresh() {
        recordings.value = RecordingStore.list(this)
    }

    /**
     * Opt-in: begin recording as soon as the app is opened/unlocked. Silently no-ops if
     * already recording or if the mic permission hasn't been granted yet (we don't force
     * a permission prompt on open).
     */
    private fun maybeAutoStart() {
        if (autoStartOnOpen.value && !RecordingState.recording.value && hasMic()) {
            RecordingService.start(this)
        }
    }

    // --- recording ---------------------------------------------------------

    private fun hasMic(): Boolean = ContextCompat.checkSelfPermission(
        this, Manifest.permission.RECORD_AUDIO,
    ) == PackageManager.PERMISSION_GRANTED

    private fun neededPermissions(): Array<String> = buildList {
        add(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            add(Manifest.permission.POST_NOTIFICATIONS)
        }
    }.toTypedArray()

    private fun toggleRecord() {
        if (!hasMic()) {
            permissionLauncher.launch(neededPermissions())
            return
        }
        if (RecordingState.recording.value) {
            RecordingService.stop(this)
        } else {
            RecordingService.start(this)
        }
    }

    // --- playback ----------------------------------------------------------

    private fun togglePlay(rec: Recording) {
        if (playingName.value == rec.name) {
            stopPlayback()
            return
        }
        stopPlayback()
        try {
            player = MediaPlayer().apply {
                setDataSource(rec.file.absolutePath)
                setOnCompletionListener { stopPlayback() }
                prepare()
                start()
            }
            playingName.value = rec.name
        } catch (e: Exception) {
            Toast.makeText(this, "Can't play this file", Toast.LENGTH_SHORT).show()
        }
    }

    private fun stopPlayback() {
        player?.release()
        player = null
        playingName.value = null
    }

    private fun delete(rec: Recording) {
        if (playingName.value == rec.name) stopPlayback()
        RecordingStore.delete(this, rec.name)
        refresh()
    }

    // --- Google Drive ------------------------------------------------------

    private fun startSignIn() {
        Identity.getAuthorizationClient(this)
            .authorize(DriveAuth.authorizationRequest())
            .addOnSuccessListener(::completeDriveAuthorization)
            .addOnFailureListener { error ->
                Log.e("DriveAuth", "Could not start Drive authorization", error)
                Toast.makeText(this, "Could not connect Google Drive", Toast.LENGTH_LONG).show()
            }
    }

    private fun completeDriveAuthorization(result: AuthorizationResult) {
        if (result.hasResolution()) {
            val pendingIntent = result.pendingIntent
            if (pendingIntent == null) {
                Toast.makeText(this, "Google did not return an authorization prompt", Toast.LENGTH_LONG).show()
                return
            }
            driveAuthLauncher.launch(IntentSenderRequest.Builder(pendingIntent.intentSender).build())
            return
        }
        if (result.accessToken.isNullOrBlank()) {
            Toast.makeText(this, "Google Drive access was not granted", Toast.LENGTH_LONG).show()
            return
        }
        prefs.driveConnected = true
        driveEmail.value = "Google Drive connected"
        if (prefs.autoUpload) UploadWorker.enqueueAll(this)
        Toast.makeText(this, "Google Drive connected; pending recordings queued", Toast.LENGTH_LONG).show()
    }

    private fun signOut() {
        DriveAuth.revokeAccess(this).addOnCompleteListener {
            prefs.driveConnected = false
            driveEmail.value = null
        }
    }
    private fun syncNow() {
        if (driveEmail.value == null) {
            Toast.makeText(this, "Sign in to Drive first", Toast.LENGTH_SHORT).show()
            return
        }
        UploadWorker.enqueueAll(this)
        Toast.makeText(this, "Sync queued", Toast.LENGTH_SHORT).show()
    }
}
