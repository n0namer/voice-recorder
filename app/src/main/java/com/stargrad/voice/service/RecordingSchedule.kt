package com.stargrad.voice.service

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.os.Build
import java.util.Calendar

/** Daily recording window in local device time: 12:00 through 02:59:59. */
object RecordingSchedule {
    const val ACTION_START = "com.stargrad.voice.schedule.START"
    const val ACTION_STOP = "com.stargrad.voice.schedule.STOP"
    const val ACTION_RESUME = "com.stargrad.voice.schedule.RESUME"
    private const val REQUEST_START = 12031
    private const val REQUEST_STOP = 12032
    private const val REQUEST_RESUME = 12033
    private const val PAUSE_PREFS = "voice_recorder_schedule"
    private const val PAUSE_UNTIL = "pause_until_ms"
    private const val PAUSE_MS = 3 * 60 * 1000L

    fun isWithinWindow(now: Calendar = Calendar.getInstance()): Boolean {
        val hour = now.get(Calendar.HOUR_OF_DAY)
        return hour >= 12 || hour < 3
    }

    fun shouldOfferBootResume(resumeOnBoot: Boolean, withinWindow: Boolean = isWithinWindow()): Boolean =
        resumeOnBoot && withinWindow

    /** A scheduled broadcast may resume an already-authorized mic FGS, but must never create one in background. */
    fun requiresUserActionToStartMicrophone(hasAuthorizedForegroundMicService: Boolean): Boolean = !hasAuthorizedForegroundMicService

    fun canScheduleExactAlarms(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return true
        val alarm = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        return alarm.canScheduleExactAlarms()
    }

    fun requestExactAlarmAccess(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !canScheduleExactAlarms(context)) {
            val intent = Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM)
                .setData(Uri.parse("package:${context.packageName}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(intent)
        }
    }

    fun pauseRemainingMs(context: Context): Long = (context.getSharedPreferences(PAUSE_PREFS, Context.MODE_PRIVATE).getLong(PAUSE_UNTIL, 0L) - System.currentTimeMillis()).coerceAtLeast(0L)

    fun isPaused(context: Context): Boolean = pauseRemainingMs(context) > 0L

    fun isCaptureAllowed(context: Context): Boolean = isWithinWindow() && !isPaused(context)

    fun pauseForThreeMinutes(context: Context) {
        val until = System.currentTimeMillis() + PAUSE_MS
        context.getSharedPreferences(PAUSE_PREFS, Context.MODE_PRIVATE).edit().putLong(PAUSE_UNTIL, until).apply()
        schedule(context, ACTION_RESUME, REQUEST_RESUME, until)
        RecordingService.stop(context)
    }

    fun scheduleNext(context: Context, startImmediatelyIfInWindow: Boolean = false) {
        val now = Calendar.getInstance()
        if (isWithinWindow(now)) {
            if (startImmediatelyIfInWindow) schedule(context, ACTION_START, REQUEST_START, System.currentTimeMillis() + 60_000L)
            val stopAt = Calendar.getInstance().apply {
                set(Calendar.HOUR_OF_DAY, 3); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
                if (timeInMillis <= now.timeInMillis) add(Calendar.DAY_OF_YEAR, 1)
            }
            schedule(context, ACTION_STOP, REQUEST_STOP, stopAt.timeInMillis)
        } else {
            val startAt = Calendar.getInstance().apply {
                set(Calendar.HOUR_OF_DAY, 12); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
                if (timeInMillis <= now.timeInMillis) add(Calendar.DAY_OF_YEAR, 1)
            }
            schedule(context, ACTION_START, REQUEST_START, startAt.timeInMillis)
        }
    }

    private fun schedule(context: Context, action: String, requestCode: Int, atMillis: Long) {
        val alarm = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val intent = Intent(context, RecordingScheduleReceiver::class.java).setAction(action)
        val pi = PendingIntent.getBroadcast(context, requestCode, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        alarm.cancel(pi)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && alarm.canScheduleExactAlarms())
            alarm.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMillis, pi)
        else
            alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, atMillis, pi)
    }
}
