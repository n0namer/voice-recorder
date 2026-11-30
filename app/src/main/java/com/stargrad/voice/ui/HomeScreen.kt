package com.stargrad.voice.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.CloudDone
import androidx.compose.material.icons.filled.CloudUpload
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import com.stargrad.voice.storage.Recording
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable fun LockedScreen(onUnlock: () -> Unit) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(Modifier.fillMaxSize().padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
            Icon(Icons.Filled.Lock, null, Modifier.size(56.dp), tint = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.size(16.dp)); Text("Locked", style = MaterialTheme.typography.headlineSmall)
            Spacer(Modifier.size(8.dp)); Text("Recordings are protected. Verify to continue.", style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.size(24.dp)); Button(onClick = onUnlock) { Text("Unlock") }
        }
    }
}

@Composable fun HomeScreen(recording: Boolean, elapsedMs: Long, recordings: List<Recording>, playingName: String?, driveEmail: String?, onPlay: (Recording) -> Unit, onDelete: (Recording) -> Unit, onSignIn: () -> Unit, onSyncNow: () -> Unit, onPauseRecording: () -> Unit, exactAlarmAllowed: Boolean, onRequestExactAlarm: () -> Unit) {
    var selectedTab by rememberSaveable { mutableStateOf(0) }
    Scaffold(bottomBar = { NavigationBar {
        NavigationBarItem(selectedTab == 0, { selectedTab = 0 }, icon = { Icon(Icons.Filled.Mic, null) }, label = { Text("Record") })
        NavigationBarItem(selectedTab == 1, { selectedTab = 1 }, icon = { Icon(Icons.AutoMirrored.Filled.List, null) }, label = { Text("Recordings") })
    } }) { padding ->
        Surface(Modifier.fillMaxSize().padding(padding), color = MaterialTheme.colorScheme.background) {
            if (selectedTab == 0) RecordTab(recording, elapsedMs, driveEmail, onSignIn, onSyncNow, onPauseRecording, exactAlarmAllowed, onRequestExactAlarm) else RecordingsTab(recordings, playingName, onPlay, onDelete)
        }
    }
}

@Composable private fun RecordTab(recording: Boolean, elapsedMs: Long, driveEmail: String?, onSignIn: () -> Unit, onSyncNow: () -> Unit, onPauseRecording: () -> Unit, exactAlarmAllowed: Boolean, onRequestExactAlarm: () -> Unit) {
    LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { Text("Stargrad Voice", style = MaterialTheme.typography.headlineMedium) }
        item { Card(Modifier.fillMaxWidth()) { Column(Modifier.fillMaxWidth().padding(20.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(if (recording) formatElapsed(elapsedMs) else "Scheduled", style = MaterialTheme.typography.displaySmall, fontFamily = FontFamily.Monospace)
            Text(if (recording) "Recording is ON" else "Recording is scheduled", style = MaterialTheme.typography.titleMedium)
            Text("Daily schedule: 12:00?03:00", style = MaterialTheme.typography.bodyLarge)
            Text("Automatic 5-minute files ? automatic Google Drive upload", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (recording) OutlinedButton(onClick = onPauseRecording) { Text("Pause for 3 minutes") }
        } } }
        if (!exactAlarmAllowed) item { Card(Modifier.fillMaxWidth()) { Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Precise recording schedule", style = MaterialTheme.typography.titleMedium)
            Text("Android may delay 12:00 / 03:00 alarms until exact-alarm access is allowed.", style = MaterialTheme.typography.bodySmall)
            Button(onClick = onRequestExactAlarm) { Text("Allow precise schedule") }
        } } }
        item { Card(Modifier.fillMaxWidth()) { Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("Google Drive backup", style = MaterialTheme.typography.titleMedium)
            Text(driveEmail ?: "Not signed in", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (driveEmail == null) Button(onClick = onSignIn) { Text("Connect Google Drive") } else Button(onClick = onSyncNow) { Icon(Icons.Filled.CloudUpload, null); Spacer(Modifier.width(8.dp)); Text("Sync pending files") }
        } } }
        item { Text("Recording runs automatically during scheduled hours. Keep microphone permission enabled and do not force-stop the app.", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        item { Text("Record conversations only where lawful and with required notice or consent.", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
    }
}

@Composable private fun RecordingsTab(recordings: List<Recording>, playingName: String?, onPlay: (Recording) -> Unit, onDelete: (Recording) -> Unit) {
    LazyColumn(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { Text("Recordings", style = MaterialTheme.typography.titleMedium) }
        if (recordings.isEmpty()) item { Text("No recordings yet.", style = MaterialTheme.typography.bodyMedium) }
        items(recordings, key = { it.name }) { rec -> RecordingRow(rec, rec.name == playingName, { onPlay(rec) }, { onDelete(rec) }) }
    }
}

@Composable private fun RecordingRow(rec: Recording, playing: Boolean, onPlay: () -> Unit, onDelete: () -> Unit) {
    Card(Modifier.fillMaxWidth()) { Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = onPlay) { Icon(if (playing) Icons.Filled.Stop else Icons.Filled.PlayArrow, "Play") }
        Column(Modifier.weight(1f)) { Text(rec.name, style = MaterialTheme.typography.bodyMedium, maxLines = 1); Text("${formatDate(rec.lastModified)} ? ${formatSize(rec.sizeBytes)}", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        UploadBadge(rec.uploaded)
        IconButton(onClick = onDelete) { Icon(Icons.Filled.Delete, "Delete") }
    } }
}

@Composable private fun UploadBadge(uploaded: Boolean) {
    val icon: ImageVector = if (uploaded) Icons.Filled.CloudDone else Icons.Filled.CloudUpload
    Box(Modifier.padding(horizontal = 4.dp)) { Icon(icon, if (uploaded) "Uploaded" else "Not uploaded", tint = if (uploaded) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline) }
}

private fun formatElapsed(ms: Long): String { val s=ms/1000; val h=s/3600; val m=(s%3600)/60; val sec=s%60; return if(h>0) "%d:%02d:%02d".format(h,m,sec) else "%02d:%02d".format(m,sec) }
private fun formatSize(bytes: Long): String = when { bytes >= 1_000_000 -> "%.1f MB".format(bytes/1_000_000.0); bytes >= 1_000 -> "%.0f KB".format(bytes/1_000.0); else -> "$bytes B" }
private fun formatDate(epochMs: Long): String = SimpleDateFormat("MMM d, h:mm a", Locale.getDefault()).format(Date(epochMs))
