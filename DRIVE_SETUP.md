# Google Drive upload setup

The app uploads original `.m4a` recordings into a **visible `Voice Recorder` folder in the user's My Drive**. The folder is created automatically on the first upload. Files can be opened, downloaded, or moved using the normal Google Drive interface.

## Android application identity

- Application ID (package name): `dev.shivarya.voicerecorder`
- OAuth scope: `https://www.googleapis.com/auth/drive.file`
- Debug SHA-1 on the VP49 build machine: `DA:45:67:72:C6:A3:2C:7B:38:F5:BC:0F:9A:1E:79:EC:14:13:AE:4D`

The Kotlin namespace (`com.voicerecorder`) is not the package name used by Android OAuth. Register the exact Application ID above with the SHA-1 of the certificate that signs the installed APK. A release keystore or a different build machine can have a different SHA-1.

## One-time Google configuration

1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Select the project used for this app (or create one).
3. Enable **Google Drive API**.
4. Configure the OAuth consent screen. If the app is in Testing mode, add the Google account that will be used on the phone as a test user.
5. Add the OAuth scope `https://www.googleapis.com/auth/drive.file` to the consent configuration.
6. Under Credentials, create an **Android OAuth client** with package `dev.shivarya.voicerecorder` and SHA-1 `DA:45:67:72:C6:A3:2C:7B:38:F5:BC:0F:9A:1E:79:EC:14:13:AE:4D`.
7. Confirm the Android OAuth client and Drive API are in the same Cloud project.

No client secret or Google service account key belongs in this Android repository.

The app uses Google Identity Services AuthorizationClient to request Drive authorization. It obtains a fresh short-lived access token for each background upload; access tokens and client secrets are not stored in the repository.

## Upload behaviour

- Auto-upload is enabled by default for new installs.
- Uploads use any connected network by default; Wi-Fi-only can be enabled in settings.
- Finished recordings are queued through WorkManager and survive app/process restarts.
- Local originals are retained after upload unless the user explicitly enables deletion.
- Each recording has a collision-resistant local name.
- A Drive file ID is generated and persisted locally **before** upload. Retries reuse that exact ID, preventing duplicate files when a response is lost.
- A successful upload is marked locally only after Drive confirms the file ID.
- Signing in queues existing local recordings when auto-upload is enabled.

## Troubleshooting

| Symptom | Likely cause / action |
|---|---|
| `ApiException: 10` / `DEVELOPER_ERROR` | Android OAuth client package name or signing SHA-1 does not match the installed APK, or the wrong Cloud project is selected. |
| Sign-in succeeds but upload returns 403 | Confirm Drive API is enabled and `drive.file` is present in the OAuth consent configuration and was granted by the account. |
| Upload remains queued | Check internet connectivity and the Wi-Fi-only setting. WorkManager retries failed uploads with exponential backoff. |
| File is not visible in Drive | Open **My Drive → Voice Recorder**. New uploads no longer use the hidden `appDataFolder`. |

## Existing hidden-folder uploads

Files uploaded by older builds into `appDataFolder` remain in that app-private storage area. Google Drive does not show that area in the normal Drive UI. This build writes new recordings to the visible `Voice Recorder` folder instead.