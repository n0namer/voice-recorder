package com.stargrad.voice.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.app.ActivityManager
import android.media.AudioManager
import android.media.AudioRecordingConfiguration
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.IBinder
import android.os.SystemClock
import android.util.Log
import androidx.lifecycle.LifecycleService
import androidx.lifecycle.lifecycleScope
import com.stargrad.voice.MainActivity
import com.stargrad.voice.R
import com.stargrad.voice.audio.Recorder
import com.stargrad.voice.core.CaptureSafetyPolicy
import com.stargrad.voice.core.Prefs
import com.stargrad.voice.core.RecordingState
import com.stargrad.voice.drive.UploadWorker
import com.stargrad.voice.storage.RecordingStore
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Foreground, microphone-typed service that owns the actual recording. It keeps running
 * while the app is closed, the screen is off, and through Doze, during the scheduled window.
 * Recording is split into fixed-length segments so a crash loses at most one segment and
 * uploads can happen incrementally. A user pause lasts three minutes and then auto-resumes.
 * The persistent notification is mandatory for a microphone foreground service.
 */
class RecordingService : LifecycleService() {

    private lateinit var prefs: Prefs
    private var recorder: Recorder? = null
    private var currentFile: File? = null
    private var loopJob: Job? = null
    private var pauseJob: Job? = null
    private var storageMonitorJob: Job? = null
    private var sessionStart = 0L
    private var segmentStart = 0L
    private var storageLimitExceeded = false
    private var micSilenced = false
    private var micAuthorizationRequired = false
    private val audioManager by lazy { getSystemService(Context.AUDIO_SERVICE) as AudioManager }
    private val audioRecordingCallback = object : AudioManager.AudioRecordingCallback() {
        override fun onRecordingConfigChanged(configs: MutableList<AudioRecordingConfiguration>) {
            handleMicrophoneSilenced(isCurrentMicClientSilenced())

        }
    }

    override fun onCreate() {
        super.onCreate()
        prefs = Prefs(this)
        lastMicSilenced = false
        createChannel()
        try {
            audioManager.registerAudioRecordingCallback(audioRecordingCallback, Handler(Looper.getMainLooper()))
        } catch (e: Exception) {
            Log.e(TAG, "Could not register microphone health callback", e)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        ensureStorageMonitor()
        if (!micFgsAuthorized) {
            // A sticky/background restart has no while-in-use microphone authorization.
            // Do not call startForegroundCompat(): that would attempt to create a microphone
            // FGS from the background and can be rejected by Android. Exit cleanly and let
            // the next alarm/boot notification request an explicit user tap.
            micAuthorizationRequired = true
            RecordingState.setRecording(false)
            Log.w(TAG, "Microphone start deferred: no user-authorized foreground microphone service; waiting for a user tap")
            stopSelf(startId)
            return START_NOT_STICKY
        }
        if (intent?.action == ACTION_STOP || !RecordingSchedule.isCaptureAllowed(this)) {
            // Only an already-authorized, live foreground mic service may remain in standby.
            startForegroundCompat()
            stopCaptureKeepService()
            return START_STICKY
        }
        micAuthorizationRequired = false
        if (recorder == null) {
            recoverAndEnqueueFinalizedParts()
            startRecording()
        }
        return START_STICKY
    }

    /** Enforce the storage reserve and resume only after the backlog is safe. */
    private fun ensureStorageMonitor() {
        if (storageMonitorJob?.isActive == true) return
        storageMonitorJob = lifecycleScope.launch {
            while (isActive) {
                delay(STORAGE_CHECK_INTERVAL_MS)
                RecordingStore.cleanup(this@RecordingService)
                val storage = RecordingStore.storageSnapshot(this@RecordingService)
                if (recorder != null && storage.shouldStopRecording) {
                    storageLimitExceeded = true
                    Log.e(TAG, "Storage reserve reached; finalizing current segment and pausing. Pending=${storage.pendingBytes} bytes")
                    stopCaptureKeepService()
                } else if (recorder == null && storageLimitExceeded && RecordingSchedule.isCaptureAllowed(this@RecordingService) &&
                    !RecordingSchedule.isPaused(this@RecordingService) && storage.canResumeRecording
                ) {
                    Log.i(TAG, "Storage recovered; resuming recording")
                    storageLimitExceeded = false
                    startRecording()
                } else {
                    storageLimitExceeded = storageLimitExceeded || storage.shouldStopRecording
                    updateNotification()
                }
            }
        }
    }

    private fun startRecording() {
        if (RecordingSchedule.requiresUserActionToStartMicrophone(micFgsAuthorized)) {
            micAuthorizationRequired = true
            RecordingState.setRecording(false)
            updateNotification()
            Log.w(TAG, "Automatic recording resume refused: microphone foreground authorization is absent")
            return
        }
        startForegroundCompat()
        RecordingStore.cleanup(this)
        val storage = RecordingStore.storageSnapshot(this)
        val blockedByStorage = if (storageLimitExceeded) !storage.canResumeRecording else storage.shouldStopRecording
        if (blockedByStorage) {
            storageLimitExceeded = true
            RecordingState.setRecording(false)
            updateNotification()
            Log.e(TAG, "Recording paused by storage guard; pending audio preserved (${storage.pendingBytes} bytes)")
            return
        }
        storageLimitExceeded = false
        pauseJob?.cancel()
        pauseJob = null
        sessionStart = SystemClock.elapsedRealtime()
        if (!beginSegment()) return
        RecordingState.setRecording(true)
        loopJob = lifecycleScope.launch {
            while (isActive) {
                delay(1_000)
                val now = SystemClock.elapsedRealtime()
                RecordingState.setElapsed(now - sessionStart)
                if (!RecordingSchedule.isCaptureAllowed(this@RecordingService)) { stopCaptureKeepService(); return@launch }
                if (now - segmentStart >= SEGMENT_MS) rotateSegment()
                updateNotification()
            }
        }
    }

    /** Start a segment only when both the free-space reserve and local backlog allow it. */
    private fun beginSegment(): Boolean {
        val storage = RecordingStore.storageSnapshot(this)
        if (storage.shouldStopRecording) {
            storageLimitExceeded = true
            RecordingState.setRecording(false)
            updateNotification()
            return false
        }
        val file = RecordingStore.newSegmentFile(this)
        return try {
            recorder = Recorder(this).also { it.start(file) }
            currentFile = file
            segmentStart = SystemClock.elapsedRealtime()
            RecordingState.setCurrentFile(file.name)
            if (isCurrentMicClientSilenced()) {
                handleMicrophoneSilenced(true)
                false
            } else {
                if (micSilenced) handleMicrophoneSilenced(false)
                true
            }
        } catch (e: Exception) {
            Log.e(TAG, "Could not start recording", e)
            stopCaptureKeepService()
            false
        }
    }

    private fun isCurrentMicClientSilenced(): Boolean = try {
        recorder?.isClientSilenced == true
    } catch (e: Exception) {
        Log.e(TAG, "Could not inspect active microphone configuration; treating microphone state as unsafe", e)
        true
    }

    private fun handleMicrophoneSilenced(silenced: Boolean) {
        if (micSilenced == silenced) {
            if (silenced && recorder != null) pauseForMicrophoneSilence()
            return
        }
        micSilenced = silenced
        lastMicSilenced = silenced
        if (silenced) {
            micFgsAuthorized = false
            micAuthorizationRequired = true
            Log.e(TAG, "Android silenced microphone input; stopping capture instead of creating more silent segments")
            pauseForMicrophoneSilence()
        } else {
            Log.i(TAG, "Android microphone input is no longer silenced; a user action can resume recording")
            updateNotification()
        }
    }

    private fun pauseForMicrophoneSilence() {
        loopJob?.cancel()
        loopJob = null
        val done = recorder?.stop()
        recorder = null
        currentFile = null
        if (done != null) {
            RecordingStore.markPending(this, done.name)
            UploadWorker.enqueue(this, done.name)
        }
        RecordingState.setRecording(false)
        RecordingState.setElapsed(0L)
        updateNotification()
    }

    private fun rotateSegment() {
        if (RecordingStore.storageSnapshot(this).shouldStopRecording) storageLimitExceeded = true
        finishSegment()
        val storage = RecordingStore.storageSnapshot(this)
        if (storage.shouldStopRecording || (storageLimitExceeded && !storage.canResumeRecording)) {
            storageLimitExceeded = true
            loopJob?.cancel()
            loopJob = null
            RecordingState.setRecording(false)
            RecordingState.setElapsed(0L)
            updateNotification()
            Log.e(TAG, "Recording paused at segment boundary; pending audio preserved")
            return
        }
        storageLimitExceeded = false
        beginSegment()
    }

    /** Finalize valid leftovers from earlier interrupted metadata writes and enqueue them. */
    private fun recoverAndEnqueueFinalizedParts() {
        for (name in RecordingStore.recoverFinalizedParts(this)) {
            RecordingStore.markPending(this, name)
            UploadWorker.enqueue(this, name)
        }
    }

    /** Finalize the current segment; no local pending file is ever deleted here. */
    private fun finishSegment() {
        val done = recorder?.stop()
        recorder = null
        currentFile = null
        if (done != null) {
            RecordingStore.markPending(this, done.name)
            UploadWorker.enqueue(this, done.name)
        }
        recoverAndEnqueueFinalizedParts()
        val cleanup = RecordingStore.cleanup(this)
        val storage = RecordingStore.storageSnapshot(this)
        storageLimitExceeded = storageLimitExceeded || storage.shouldStopRecording
        if (storageLimitExceeded) {
            Log.e(TAG, "Storage guard active; preserving ${storage.pendingBytes} bytes not yet confirmed in Drive (removed ${cleanup.deletedBytes} uploaded bytes)")
        }
    }

    private fun stopCaptureKeepService() {
        loopJob?.cancel()
        loopJob = null
        finishSegment()
        RecordingState.setRecording(false)
        RecordingState.setElapsed(0L)
        updateNotification()
        RecordingSchedule.scheduleNext(this)
        pauseJob?.cancel()
        pauseJob = if (RecordingSchedule.isPaused(this)) lifecycleScope.launch {
            delay(RecordingSchedule.pauseRemainingMs(this@RecordingService))
            if (RecordingSchedule.isCaptureAllowed(this@RecordingService) && recorder == null) startRecording()
        } else null
    }

    override fun onDestroy() {
        loopJob?.cancel()
        loopJob = null
        pauseJob?.cancel()
        pauseJob = null
        storageMonitorJob?.cancel()
        storageMonitorJob = null
        try {
            audioManager.unregisterAudioRecordingCallback(audioRecordingCallback)
        } catch (e: Exception) {
            Log.w(TAG, "Could not unregister microphone health callback", e)
        }
        finishSegment()
        RecordingState.setRecording(false)
        RecordingSchedule.scheduleNext(this)
        super.onDestroy()
    }
    override fun onBind(intent: Intent): IBinder? {
        super.onBind(intent)
        return null
    }

    private fun startForegroundCompat() {
        val notification = buildNotification()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(NOTIF_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } else {
            startForeground(NOTIF_ID, notification)
        }
    }

    private fun updateNotification() {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.notify(NOTIF_ID, buildNotification())
    }

    private fun buildNotification(): Notification {
        val elapsed = RecordingState.elapsedMs.value
        val openTarget = if (micSilenced || micAuthorizationRequired) {
            Intent(this, com.stargrad.voice.QuickRecordActivity::class.java)
                .setAction(com.stargrad.voice.QuickRecordActivity.ACTION_QUICK_RECORD)
        } else {
            Intent(this, MainActivity::class.java)
        }
        val openIntent = PendingIntent.getActivity(
            this, 0, openTarget,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setContentTitle("Clear Audio")
            .setContentText(when {
                micSilenced -> "Android blocked microphone input. Tap to restart recording."
                micAuthorizationRequired -> "Tap to start scheduled microphone recording."
                storageLimitExceeded && recorder == null -> "Recording paused: storage limit; waiting for Drive upload/free space"
                storageLimitExceeded -> "Storage reserve low; finishing current audio segment"
                RecordingSchedule.isPaused(this) -> "Paused temporarily; automatic resume in 3 minutes"
                !RecordingSchedule.isWithinWindow() -> "Scheduled standby; recording window 12:00-03:00"
                recorder != null -> "Recording; ${formatElapsed(elapsed)}"
                else -> "Scheduled recorder ready"
            })
            .setSmallIcon(R.drawable.ic_record_tile)
            .setOngoing(true)
            .setUsesChronometer(false)
            .setContentIntent(openIntent)
            .build()
    }

    private fun createChannel() {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            CHANNEL_ID, "Clear Audio", NotificationManager.IMPORTANCE_LOW,
        ).apply { description = "Shows while a recording is in progress" }
        nm.createNotificationChannel(channel)
    }

    companion object {
        const val ACTION_STOP = "com.stargrad.voice.STOP"
        private const val TAG = "RecordingService"
        private const val CHANNEL_ID = "recording"
        private const val NOTIF_ID = 7
        private val SEGMENT_MS = TimeUnit.MINUTES.toMillis(5)
        private val STORAGE_CHECK_INTERVAL_MS = TimeUnit.SECONDS.toMillis(30)

        @Volatile private var lastMicSilenced = false
        // True only after RecordingService.start() is invoked from a visible activity/user tap.
        // A sticky/background restart must never inherit microphone authorization.
        @Volatile private var micFgsAuthorized = false

        fun hasAuthorizedForegroundMicService(context: Context): Boolean =
            micFgsAuthorized && isRunningInForeground(context)

        @Suppress("DEPRECATION")
        fun isRunningInForeground(context: Context): Boolean {
            val manager = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
            return manager.getRunningServices(Int.MAX_VALUE).any {
                it.service.className == RecordingService::class.java.name && it.foreground
            }
        }

        fun start(context: Context) {
            val hasMic = androidx.core.content.ContextCompat.checkSelfPermission(context, android.Manifest.permission.RECORD_AUDIO) ==
                android.content.pm.PackageManager.PERMISSION_GRANTED
            val hasNotifications = Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                androidx.core.content.ContextCompat.checkSelfPermission(context, android.Manifest.permission.POST_NOTIFICATIONS) ==
                android.content.pm.PackageManager.PERMISSION_GRANTED
            val notificationManager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val recordingChannel = notificationManager.getNotificationChannel(CHANNEL_ID)
            val notificationsEnabled = notificationManager.areNotificationsEnabled() &&
                (recordingChannel == null || recordingChannel.importance != NotificationManager.IMPORTANCE_NONE)
            if (!CaptureSafetyPolicy.canStartCapture(hasMic, hasNotifications, notificationsEnabled, Build.VERSION.SDK_INT)) {
                Log.w(TAG, "Capture start blocked: microphone or visible-notification permission is missing")
                return
            }
            (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
                .cancel(RecordingScheduleReceiver.NOTIFICATION_ID)
            if (lastMicSilenced || !hasAuthorizedForegroundMicService(context)) {
                // Recreate from this visible activity/user tap; a background-started FGS is not mic-authorized.
                context.stopService(Intent(context, RecordingService::class.java))
            }
            micFgsAuthorized = true
            context.startForegroundService(Intent(context, RecordingService::class.java))
        }

        fun stop(context: Context) {
            context.startService(
                Intent(context, RecordingService::class.java).setAction(ACTION_STOP),
            )
        }

        private fun formatElapsed(ms: Long): String {
            val totalSec = ms / 1000
            val h = totalSec / 3600
            val m = (totalSec % 3600) / 60
            val s = totalSec % 60
            return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%d:%02d".format(m, s)
        }
    }
}
