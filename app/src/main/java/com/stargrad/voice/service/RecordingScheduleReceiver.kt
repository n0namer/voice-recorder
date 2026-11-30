package com.stargrad.voice.service

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import com.stargrad.voice.drive.UploadWorker

class RecordingScheduleReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            RecordingSchedule.ACTION_START, RecordingSchedule.ACTION_RESUME -> if (RecordingSchedule.isCaptureAllowed(context)) {
                if (androidx.core.content.ContextCompat.checkSelfPermission(context, android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED) {
                    try { RecordingService.start(context) } catch (e: Exception) { Log.e("RecordingSchedule", "Scheduled start failed", e) }
                } else Log.e("RecordingSchedule", "Microphone permission missing; scheduled recording cannot start")
            }
            RecordingSchedule.ACTION_STOP -> RecordingService.stop(context)
        }
        RecordingSchedule.scheduleNext(context)
        UploadWorker.enqueueAll(context)
    }
}
