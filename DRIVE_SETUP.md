# Google Drive setup

Clear Audio uploads audio recordings to the signed-in user's **private Google Drive appDataFolder**. This folder is hidden from the normal Drive file list; the app can list and download its own files through the Drive API. The user account remains the owner of the Drive storage.

## Android application identity

- Application ID (package name): `dev.shivarya.voicerecorder`
- OAuth scope: `https://www.googleapis.com/auth/drive.appdata`
- Debug SHA-1 on the VP49 build machine: `DA:45:67:72:C6:A3:2C:7B:38:F5:BC:0F:9A:1E:79:EC:14:13:AE:4D`

The Kotlin namespace (`com.voicerecorder`) is not the Android package name used for OAuth registration. Register the exact **Application ID** above, together with the SHA-1 of the certificate that signs the installed build. A different machine or release keystore can have a different SHA-1.

## One-time Google configuration

1. Select or create a Google Cloud project owned by the app operator.
2. Enable **Google Drive API**.
3. Configure the OAuth consent screen and add the Google account used for testing if the app is in Testing mode.
4. Create an **Android OAuth client** with package `dev.shivarya.voicerecorder` and the signing certificate SHA-1 shown above.
5. Confirm that the OAuth client and Drive API belong to the same Google Cloud project.

OAuth clients cannot be safely created or repaired without access to the project owner's Google Cloud Console. Never put a client secret or user refresh token in this repository.

## Upload behaviour

- Finished recording segments are queued through WorkManager.
- Wi-Fi-only upload is enabled by default; the setting can be changed in the app.
- A local recording is retained after upload unless the user explicitly enables deletion.
- Each recording has a collision-resistant filename and a stable recording ID.
- The Drive object stores that ID in `appProperties`. If the app loses the response after Drive accepted a file, a retry searches for the existing object before creating another one.
- The returned Drive file ID is stored locally with the upload state.

## Current implementation note

The current sign-in implementation uses the legacy Google Sign-In API because the installed app was built against `play-services-auth:21.2.0`. Google has deprecated this API and removed its classes from `play-services-auth:22.0.0`. Migration to Credential Manager plus the Google Identity authorization API is tracked separately; do not upgrade that dependency alone before the migration is complete.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `ApiException: 10` / `DEVELOPER_ERROR` | Android OAuth client does not match the installed package name and signing SHA-1, or the wrong Cloud project is selected. |
| Sign-in succeeds but upload fails | Drive API disabled, Drive scope not granted, account authorization expired, or network constraint not met. |
| Upload remains queued | Device has no network allowed by the Wi-Fi-only setting, or the account needs to sign in again. |
| Duplicate upload after a retry | Check the Drive `appProperties.recording_id`; current fork implementation uses it to find the prior upload before retrying. |
