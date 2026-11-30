# Stargrad Camera — Google Drive setup

The app uploads original `.m4a` recordings into a visible **Stargrad Camera** folder in the user's My Drive. The folder is created automatically on the first upload.

## Android application identity

- Application ID / Android OAuth package: `com.stargrad.camera`
- Kotlin namespace: `com.stargrad.camera`
- OAuth scope: `https://www.googleapis.com/auth/drive.file`
- Debug SHA-1 on VP49: `DA:45:67:72:C6:A3:2C:7B:38:F5:BC:0F:9A:1E:79:EC:14:13:AE:4D`
- Release SHA-1 (release keystore): `EB:10:13:13:02:4E:AB:AE:09:3F:21:D1:CF:7D:DB:25:77:0B:ED:B1`

Register an Android OAuth client using the exact package above and the SHA-1 for the certificate that signs the installed APK. The debug and release builds use different signing certificates.

## One-time Google configuration

1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Select the project used for this app.
3. Enable **Google Drive API**.
4. Configure the OAuth consent screen. If the app is in Testing mode, add the Google account used on the phone as a test user.
5. Add the OAuth scope `https://www.googleapis.com/auth/drive.file`.
6. Under Credentials, create an **Android OAuth client** with package `com.stargrad.camera` and the SHA-1 matching the installed build.
7. Confirm the Android OAuth client and Drive API are in the same Cloud project.

No client secret or Google service-account key belongs in this Android repository.

The app uses Google Identity Services AuthorizationClient and obtains a fresh short-lived access token for each background upload. Tokens are not stored in the repository.

## Upload behaviour

- Auto-upload is enabled by default for new installs.
- Uploads use any connected network by default; Wi-Fi-only can be enabled in settings.
- Finished recordings are queued through WorkManager and survive app/process restarts.
- Local originals are retained after upload unless the user explicitly enables deletion.
- Each recording has a collision-resistant local name.
- A Drive file ID is generated and persisted locally before upload. Retries reuse that ID to prevent duplicates after lost responses.
- A successful upload is marked locally only after Drive confirms the file ID.
- Signing in queues existing local recordings when auto-upload is enabled.

## Troubleshooting

| Symptom | Likely cause / action |
|---|---|
| `ApiException: 10` / `DEVELOPER_ERROR` | Android OAuth client package name or signing SHA-1 does not match the installed APK, or the wrong Cloud project is selected. |
| Sign-in succeeds but upload returns 403 | Confirm Drive API is enabled and `drive.file` is present in the OAuth consent configuration and was granted by the account. |
| Upload remains queued | Check internet connectivity and the Wi-Fi-only setting. WorkManager retries failed uploads with exponential backoff. |
| File is not visible in Drive | Open **My Drive → Stargrad Camera**. |

Older files in the former app's `appDataFolder` are not automatically migrated. New uploads use the visible Stargrad Camera folder.
