package com.stargrad.voice.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import androidx.core.content.ContextCompat
import com.stargrad.voice.QuickRecordActivity
import com.stargrad.voice.R
import com.stargrad.voice.drive.UploadWorker

class RecordingScheduleReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            RecordingSchedule.ACTION_START, RecordingSchedule.ACTION_RESUME -> {
                if (RecordingSchedule.isCaptureAllowed(context)) {
                    val hasMicPermission = ContextCompat.checkSelfPermission(
                        context,
                        android.Manifest.permission.RECORD_AUDIO,
                    ) == PackageManager.PERMISSION_GRANTED

                    if (!hasMicPermission) {
                        Log.e(TAG, "Scheduled recording needs microphone permission; requesting user action")
                        postStartRequiredNotification(context, "Open Stargrad Voice and grant microphone permission.")
                    } else if (RecordingSchedule.requiresUserActionToStartMicrophone(
                            RecordingService.hasAuthorizedForegroundMicService(context)
                        )
                    ) {
                        // Android while-in-use microphone permission cannot be acquired by
                        // creating a new microphone FGS from this background alarm receiver.
                        // Ask for a user tap; QuickRecordActivity starts the FGS from a visible activity.
                        Log.w(TAG, "Scheduled start deferred: no already-authorized foreground microphone service")
                        postStartRequiredNotification(context, "Tap to start scheduled microphone recording.")
                    } else {
                        try {
                            // Deliver to the existing, user-authorized foreground service.
                            // Do not call startForegroundService() from this background receiver.
                            context.startService(
                                Intent(context, RecordingService::class.java).setAction(intent.action)
                            )
                        } catch (e: Exception) {
                            Log.e(TAG, "Could not resume existing foreground recording service", e)
                            postStartRequiredNotification(context, "Tap to reopen Stargrad Voice and resume recording.")
                        }
                    }
                }
            }

            RecordingSchedule.ACTION_STOP -> {
                if (RecordingService.isRunningInForeground(context)) {
                    RecordingService.stop(context)
                }
            }
        }

        RecordingSchedule.scheduleNext(context)
        UploadWorker.enqueueAll(context)
    }

    private fun postStartRequiredNotification(context: Context, message: String) {
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(
                    CHANNEL_ID,
                    "Scheduled recording needs attention",
                    NotificationManager.IMPORTANCE_HIGH,
                ).apply {
                    description = "Tap to grant foreground microphone access and resume the scheduled recording"
                }
            )
        }

        val tapIntent = Intent(context, QuickRecordActivity::class.java)
            .setAction(QuickRecordActivity.ACTION_QUICK_RECORD)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        val pendingIntent = PendingIntent.getActivity(
            context,
            NOTIFICATION_ID,
            tapIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val notification = Notification.Builder(context, CHANNEL_ID)
            .setContentTitle("Stargrad Voice: recording needs your action")
            .setContentText(message)
            .setSmallIcon(R.drawable.ic_record_tile)
            .setAutoCancel(true)
            .setContentIntent(pendingIntent)
            .build()
        manager.notify(NOTIFICATION_ID, notification)
    }

    companion object {
        const val NOTIFICATION_ID = 9
        private const val CHANNEL_ID = "scheduled_recording_attention"
        private const val TAG = "RecordingSchedule"
    }
}
