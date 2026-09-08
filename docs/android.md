# Android companion

The companion is a functional test bridge, not an inbox reader or official provider
integration. It requests INTERNET and network-state permission only. QR scanning
uses Google's code scanner (Google Play services); manual JSON pairing works
without it. Review the server origin before confirming. Release requires HTTPS;
debug permits HTTP only for localhost and the emulator host address 10.0.2.2.

Screens cover welcome, manual/QR pairing and confirmation, home/test observation,
recent transactions, upload queue, provider status, diagnostics, privacy and settings.
P-256 signing keys and AES-GCM queue keys remain in Android Keystore. Backup is
disabled. Reinstall/reset requires dashboard revocation and a new pairing and loses
unsent observations; the UI says so. Pair response binds provider/receiver/environment
from the authenticated server, not QR metadata.

Room stores only encrypted structured observations. No raw fixture text is persisted
or uploaded. Event identity/body stay fixed across retries; each upload gets a new
nonce/timestamp/signature. Sent bodies are erased, sent history pruned after seven
days. Permanent input/permission errors remain in REVIEW; network errors retry.
WorkManager schedules bounded batches of 25 with network constraints and backoff.
Periodic sync has a 15-minute minimum; Android may delay it further. Foreground-only
30-second scheduling supports checkout testing; a background device may correctly
appear offline under the server's 120-second routing window. This build never claims
reliable unattended live collection.

## Parser boundary

Each provider has an isolated versioned registry parser, currently `fixture-1`.
Only explicit `TRINOL_TEST PROVIDER received BDT ...` fixtures are accepted, with
exact integer paisa parsing, normalized phone and optional reference. All other
messages are ignored, including OTP/PIN/password content. Real provider collection
is disabled until authorized sanitized format samples, policy review and physical
device checks exist. No invented real provider format is presented as supported.
Test events carry source=SIMULATOR and must be rejected for live receivers by the
phase 8 ingestion service. Until that endpoint ships, queued uploads retry safely.

## Build and checks

Use JDK 17 and SDK 35. `cd apps/android && ./gradlew :app:testDebugUnitTest
:app:lintDebug :app:assembleDebug` (one command). Run `./gradlew
:app:connectedDebugAndroidTest` with an emulator/device for Keystore and Room checks.
The debug APK is published as a CI artifact. Never use a debug signing key in release.

Pinned toolchain follows the [AGP 8.9 compatibility table](https://developer.android.com/build/releases/agp-8-9-0-release-notes).
Persistence uses [Room](https://developer.android.com/training/data-storage/room)
and [WorkManager](https://developer.android.com/develop/background-work/background-tasks/persistent/getting-started).
