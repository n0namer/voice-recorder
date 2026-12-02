package com.stargrad.voice

import android.Manifest
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.core.content.ContextCompat
import com.stargrad.voice.core.CaptureSafetyPolicy
import com.stargrad.voice.service.RecordingService
import com.stargrad.voice.service.RecordingScheduleReceiver

/**
 * Invisible trampoline for one-tap start from the launcher shortcut, the Quick
 * Settings tile, and the post-reboot notification. Because it's a real (if NoDisplay)
 * activity, starting the microphone foreground service from here is always allowed by the
 * OS — unlike a raw background start. Never gated by biometrics: starting a recording is
 * meant to be instant; only *viewing* recordings requires unlocking.
 */
class QuickRecordActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (intent?.action != ACTION_QUICK_RECORD) {
            Toast.makeText(this, "Invalid recording action", Toast.LENGTH_LONG).show()
            finish()
            return
        }

        val hasMic = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        val hasNotifications = android.os.Build.VERSION.SDK_INT < android.os.Build.VERSION_CODES.TIRAMISU ||
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

        val notificationsEnabled = (getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).areNotificationsEnabled()
        if (!CaptureSafetyPolicy.canStartCapture(hasMic, hasNotifications, notificationsEnabled, android.os.Build.VERSION.SDK_INT)) {
            Toast.makeText(this, "Enable microphone and notification permissions before recording", Toast.LENGTH_LONG).show()
            startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            finish()
            return
        }

        (getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
            .cancel(RecordingScheduleReceiver.NOTIFICATION_ID)
        RecordingService.start(this)
        finish()
    }

    companion object {
        const val ACTION_QUICK_RECORD = "com.stargrad.voice.action.QUICK_RECORD"
    }
}
