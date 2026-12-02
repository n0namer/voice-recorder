package com.stargrad.voice

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.Context
import androidx.activity.result.IntentSenderRequest
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.net.Uri
import android.os.Build
import android.provider.Settings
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
import com.stargrad.voice.core.CaptureSafetyPolicy
import com.stargrad.voice.core.Prefs
import com.stargrad.voice.core.RecordingState
import com.stargrad.voice.drive.DriveAuth
import com.stargrad.voice.drive.UploadWorker
import com.stargrad.voice.security.BiometricGate
import com.stargrad.voice.service.RecordingService
import com.stargrad.voice.service.RecordingSchedule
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
    private val storageSnapshot = mutableStateOf<RecordingStore.StorageSnapshot?>(null)
    private val driveEmail = mutableStateOf<String?>(null)
    private val exactAlarmAllowed = mutableStateOf(false)
    private val playingName = mutableStateOf<String?>(null)


    private var player: MediaPlayer? = null

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { granted ->
        if (granted[Manifest.permission.RECORD_AUDIO] == true) maybeAutoStart()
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
                        storage = storageSnapshot.value,
                        onRefreshStorage = ::refreshStorage,
                        playingName = playingName.value,
                        driveEmail = driveEmail.value,
                        onPlay = ::togglePlay,
                        onSignIn = ::startSignIn,
                        onSyncNow = ::syncNow,
                        onPauseRecording = ::pauseRecording,
                        exactAlarmAllowed = exactAlarmAllowed.value,
                        onRequestExactAlarm = ::requestExactAlarmAccess,
                        onOpenAppSettings = ::openAppSettings,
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
        exactAlarmAllowed.value = RecordingSchedule.canScheduleExactAlarms(this)
        RecordingSchedule.scheduleNext(this)
        maybeAutoStart()
        if (unlocked.value) {
            driveEmail.value = if (prefs.driveConnected) "Google Drive connected" else null
            refresh()
            refreshStorage()
            // Reconcile legacy files once, then recover any closed segments left pending
            // after a process/network interruption. Active .part files are excluded.
            RecordingStore.reconcileOldUploadsOnce(this)
            val cleanup = RecordingStore.cleanup(this)
            if (cleanup.limitExceeded) Log.e("RecordingStorage", "Local audio limit exceeded; ${cleanup.pendingBytes} pending bytes retained safely")
            refreshStorage()
            UploadWorker.enqueueAll(this)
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

    private fun refreshStorage() {
        storageSnapshot.value = RecordingStore.storageSnapshot(this)
    }

    /** Enforce the fixed daily recording window. */
    private fun maybeAutoStart() {
        if (!prefs.autoStartOnOpen) return
        if (!hasMic()) { permissionLauncher.launch(neededPermissions()); return }
        if (!CaptureSafetyPolicy.canStartCapture(hasMic(), hasNotificationPermission(), areNotificationsEnabled(), Build.VERSION.SDK_INT)) {
            Toast.makeText(this, "Enable notifications to make active recording visible", Toast.LENGTH_LONG).show()
            return
        }
        // Start/retain the foreground service even outside 12:00?03:00. It remains in
        // standby with the mic released, so the existing FGS can resume at noon without
        // trying to create a microphone service from the background.
        if (!RecordingState.recording.value) RecordingService.start(this)
        else if (!RecordingSchedule.isCaptureAllowed(this)) RecordingService.stop(this)
    }

    private fun requestExactAlarmAccess() = RecordingSchedule.requestExactAlarmAccess(this)

    private fun openAppSettings() {
        startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
            data = Uri.fromParts("package", packageName, null)
        })
    }

    private fun pauseRecording() {
        if (RecordingSchedule.isWithinWindow()) {
            RecordingSchedule.pauseForThreeMinutes(this)
            Toast.makeText(this, "Recording paused for 3 minutes; it will resume automatically", Toast.LENGTH_LONG).show()
        }
    }

    private fun hasMic(): Boolean = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

    private fun hasNotificationPermission(): Boolean = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
        ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    private fun areNotificationsEnabled(): Boolean =
        (getSystemService(Context.NOTIFICATION_SERVICE) as android.app.NotificationManager).areNotificationsEnabled()

    private fun neededPermissions(): Array<String> = buildList {
        add(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) add(Manifest.permission.POST_NOTIFICATIONS)
    }.toTypedArray()

    // --- playback ----------------------------------------------------------

    private fun togglePlay(rec: Recording) {
        if (playingName.value == rec.name) {
            stopPlayback()
            return
        }
        stopPlayback()

        val candidate = MediaPlayer()
        player = candidate
        playingName.value = rec.name
        candidate.setOnPreparedListener { prepared ->
            if (player !== candidate) {
                prepared.release()
            } else {
                try {
                    prepared.start()
                } catch (e: Exception) {
                    Log.e("AudioPlayback", "Could not start " + rec.name, e)
                    stopPlayback()
                    Toast.makeText(this, "Playback start failed: " + e.javaClass.simpleName, Toast.LENGTH_LONG).show()
                }
            }
        }
        candidate.setOnCompletionListener {
            if (player === candidate) stopPlayback()
        }
        candidate.setOnErrorListener { _, what, extra ->
            Log.e("AudioPlayback", "MediaPlayer error for " + rec.name + ": what=" + what + " extra=" + extra)
            if (player === candidate) stopPlayback()
            Toast.makeText(this, "Playback failed. Audio format or file may be invalid.", Toast.LENGTH_LONG).show()
            true
        }

        try {
            check(rec.file.isFile && rec.file.length() > 0L) {
                "Recording file is missing or empty: " + rec.file.absolutePath
            }
            candidate.setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build(),
            )
            candidate.setDataSource(rec.file.absolutePath)
            candidate.prepareAsync()
        } catch (e: Exception) {
            Log.e("AudioPlayback", "Could not prepare recording " + rec.name + " (" + rec.file.length() + " bytes)", e)
            if (player === candidate) {
                player = null
                playingName.value = null
            }
            candidate.release()
            Toast.makeText(this, "Could not open this audio file.", Toast.LENGTH_LONG).show()
        }
    }

    private fun stopPlayback() {
        player?.release()
        player = null
        playingName.value = null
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

    private fun syncNow() {
        if (driveEmail.value == null) {
            Toast.makeText(this, "Sign in to Drive first", Toast.LENGTH_SHORT).show()
            return
        }
        UploadWorker.enqueueAll(this)
        Toast.makeText(this, "Sync queued", Toast.LENGTH_SHORT).show()
    }
}
