# Android side of remembered pairing (APK 0.5, versionCode 5)

Protocol and threat model: `docs/USB-PAIRING.md` (host PR). This note covers
only the app.

- **First use.** The field takes the 8-digit code shown on Linux. The app runs
  ENROLL: the code is never sent, only MACs derived from it. The host's key is
  imported into the Android Keystore as a non-extractable HMAC-SHA-256 key
  (alias `segunda-tela-pair-v1`) **after** the host's HELLO arrived, so an
  enrolment that did not finish cannot erase a valid pair. The id (not secret)
  goes to the private preferences file `pairing`.
- **Next uses.** With a pair stored, leave the field empty and tap Conectar:
  mutual HMAC challenge-response, no code. A typed code pairs again and sends
  the previous id so the host replaces that device entry instead of keeping an
  orphan.
- **Fallback.** If the host answers `00` (it forgot this device) the app says
  so and waits for a code. If an old host closes the connection before sending
  any byte (a clean close or a TCP reset: it reads 8 bytes and leaves the rest unread), an ENROLL retries once with the old code flow; a timeout, a partial
  reply or an AUTH failure never does.
- **Forget.** **Esquecer este computador** deletes the Keystore alias and the id.
- **Audio.** The AAC port authenticates with the session secret derived in the
  handshake (32 bytes) or, against an old host, with the code.
- **Limits.** One pairing slot per device. `SecretKeySpec` copies the key and
  cannot be destroyed, so the plaintext key lives in memory until garbage
  collection during the import. If the Keystore import fails the app stays
  unpaired and asks for the code each time. `allowBackup` is off and
  `data_extraction.xml` excludes `pairing.xml` from cloud backup and device
  transfer.
- **Tests.** `scripts/test-usb-android.sh` runs `UsbPairingTest` against
  `tests/vectors/usb-pairing-v1.properties`, the same file the Python tests
  check. The real Keystore and a live session are not exercised off-device.
