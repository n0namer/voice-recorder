package com.stargrad.camera.core

import android.content.Context

/** Small SharedPreferences wrapper for recording and upload settings. */
class Prefs(context: Context) {
    private val sp = context.applicationContext
        .getSharedPreferences("voice_recorder", Context.MODE_PRIVATE)

    var resumeOnBoot: Boolean
        get() = sp.getBoolean(KEY_RESUME_ON_BOOT, false)
        set(value) = sp.edit().putBoolean(KEY_RESUME_ON_BOOT, value).apply()

    var autoStartOnOpen: Boolean
        get() = sp.getBoolean(KEY_AUTO_START_ON_OPEN, false)
        set(value) = sp.edit().putBoolean(KEY_AUTO_START_ON_OPEN, value).apply()

    /** Upload each finished segment automatically unless the user turns this off. */
    var autoUpload: Boolean
        get() = sp.getBoolean(KEY_AUTO_UPLOAD, true)
        set(value) = sp.edit().putBoolean(KEY_AUTO_UPLOAD, value).apply()

    /** Upload over any connected network by default; Wi-Fi-only is an explicit opt-in. */
    var wifiOnlyUpload: Boolean
        get() = sp.getBoolean(KEY_WIFI_ONLY, false)
        set(value) = sp.edit().putBoolean(KEY_WIFI_ONLY, value).apply()

    var deleteAfterUpload: Boolean
        get() = sp.getBoolean(KEY_DELETE_AFTER_UPLOAD, false)
        set(value) = sp.edit().putBoolean(KEY_DELETE_AFTER_UPLOAD, value).apply()

    /** True after the current Google Identity authorization flow completed successfully. */
    var driveConnected: Boolean
        get() = sp.getBoolean(KEY_DRIVE_CONNECTED, sp.getString(KEY_LEGACY_DRIVE_ACCOUNT, null) != null)
        set(value) = sp.edit()
            .putBoolean(KEY_DRIVE_CONNECTED, value)
            .remove(KEY_LEGACY_DRIVE_ACCOUNT)
            .apply()

    companion object {
        private const val KEY_RESUME_ON_BOOT = "resume_on_boot"
        private const val KEY_AUTO_START_ON_OPEN = "auto_start_on_open"
        private const val KEY_AUTO_UPLOAD = "auto_upload"
        private const val KEY_WIFI_ONLY = "wifi_only"
        private const val KEY_DELETE_AFTER_UPLOAD = "delete_after_upload"
        private const val KEY_DRIVE_CONNECTED = "drive_connected"
        private const val KEY_LEGACY_DRIVE_ACCOUNT = "drive_account"
    }
}
