# USB remembered pairing — protocol design (issue #10)

Status: implemented in the host (`src/segunda_tela/usb/pairing.py`) and APK 0.5. Design reviewed favorably before coding; its P3 notes are folded in.

## Goal and threat model

Type the 8-digit code only on the first pairing of each device. Later sessions
authenticate with a per-device secret. The stream stays on `127.0.0.1:5901`
through `adb reverse`, so the attackers are: another Android app that connects
to the device-side port, and another process or user on the Linux machine that
connects to the host port. Out of scope: root on either side, and any process
running as the same Linux user that can read `~/.config` (same limit as SSH
keys).

Residual risks, stated plainly:

- Whoever can read the loopback **during an ENROLL** (root or `CAP_NET_RAW`)
  sees the proof computed with the 8-digit code, can brute-force the 10^8
  codes offline, and then recovers the device key. The secrecy of `K` therefore
  rests on the loopback being private during enrolment, not only on the code.
  Reading the screen already needs the same privilege. ECDH would not remove the
  need to trust the first exchange.
- An Android app that occupies `127.0.0.1:5901` on the device before
  `adb reverse` can learn the code the same way, but cannot reach the host,
  because the launcher uses `adb reverse --no-rebind`, which then fails.
- Online guessing: the code is single use, expires after 5 minutes, and is
  replaced after 3 wrong proofs (the launcher dialog shows the new code). A
  local process therefore gets 3 guesses in 10^8 per code. The host also stops
  after 8 refused connections in total, as before.

## Wire format (port 5901, TCP, one handshake per connection, 5 s total deadline)

The client's first 8 bytes decide the flow. This keeps both mixed pairs working:

- 8 ASCII digits → **legacy** flow, unchanged (old APK + new host).
- `"STP1"` + `op` (1 byte) + 3 zero bytes → **v2** flow (new APK).
- Anything else → refuse (counts as an auth failure, same cap of 8 as today).

An old host reads those 8 bytes as a wrong code and closes before sending
anything. The new APK treats "closed before the host nonce" as "old host" and
retries once with the legacy flow. After the handshake the stream is identical
to today (`STH1` HELLO, then AUs); the receiver still sends nothing afterwards.

All fields are fixed length; nonces are 16 random bytes (`secrets` /
`SecureRandom`), fresh per connection on both sides. `K` is the 32-byte device
key. `H(k, label, m)` is HMAC-SHA-256 over `0x01 ‖ label padded with zeros to
16 bytes ‖ m`, so every MAC input carries the protocol version and a
fixed-size purpose/direction label. `‖` is concatenation. Every read has the
5 s deadline and an exact size; on any error the host closes without sending
details (only the `00` below).

### op 0x01 — ENROLL (first use, authenticated by the code)

```
C→H  "STP1" 01 000000 ‖ nc(16) ‖ prev(16)     prev = id this device held, or 16 zero bytes
H→C  nh(16)                                   always sent for a well-formed ENROLL
C→H  pc  = H(code, "STP1-enroll-c", nc ‖ nh ‖ prev)                 (32)
     host: constant-time check; wrong → close, wrong-proof count++ (3 → new code)
H→C  id(16) ‖ wrap ‖ th
       K    = 32 random bytes from the host
       wrap = K ⊕ H(code, "STP1-wrap", nc ‖ nh ‖ id)                (32)
       th   = H(code, "STP1-enroll-h", nc ‖ nh ‖ id ‖ wrap)         (32)
     client: checks th, recovers K, stores K and id
C→H  ack = H(K, "STP1-ack", id ‖ nc ‖ nh)                           (32)
     host: checks ack, then writes the device file (replacing `prev`),
     spends the code, and sends HELLO
```

The code is never sent. A failed or missing `ack` stores nothing and does not
spend the code. The host keeps at most 8 devices; the least recently used one
goes first. `prev` is covered by `pc`, so only someone who knows the code can
make the host delete another device file.

### op 0x02 — AUTH (paired reconnect, no code)

```
C→H  "STP1" 02 000000 ‖ id(16) ‖ nc(16)
H→C  00                                  unknown or forgotten id → close
H→C  01 ‖ nh(16)
C→H  pc = H(K, "STP1-auth-c", id ‖ nc ‖ nh)                         (32)
     host: constant-time check; wrong → close
H→C  ph = H(K, "STP1-auth-h", id ‖ nc ‖ nh)                         (32)
     client: checks ph (the host proves it also holds K), then HELLO follows
```

Replay: `nh` is fresh randomness chosen by the host for each connection, so a
recorded `pc` is useless. Reflection: separate labels per direction. A rogue
listener on the device side cannot produce `ph`.

### Legacy code flow and downgrade

The 8-digit flow keeps working for an old APK against the new host. It uses
the same one-time code (spent after the session starts, 3 wrong codes rotate
it). A new APK with no stored key sends ENROLL. If the host closes the
connection with **no byte at all** (an old host reading `STP1…` as a wrong
code, which costs it one failure), the APK retries once with the legacy flow.
It never falls back after a timeout, after any byte, or in AUTH. A new host
always answers a well-formed ENROLL with `nh`, so a refused code is not
mistaken for an old host. A future option may refuse the legacy flow.

### Audio (port 5902)

The relay is created only after the video handshake succeeds. Today audio reuses the 8-byte code. In v2 flows both sides derive
`session = H(K, "STP1-session", nc ‖ nh)` (ENROLL uses the fresh `K`) and the
audio port uses the 32 bytes as its token (the audio code already compares
`len(token)` bytes). Legacy flow keeps the code. Audio stays opt-in.

## Where keys live

| Side | Where | Notes |
|---|---|---|
| Linux | `~/.config/segunda-tela/devices/<id-hex>.json` (honours `XDG_CONFIG_HOME`) | dir `0700`, file `0600`, atomic write (temp + rename). Fields: version, id, key (base64), created, last_used. Files are opened with `O_NOFOLLOW`; the directory and every file must belong to the user and have no group/other bits, otherwise the entry is ignored. Several devices are supported. No ADB serial anywhere. Logs show only the first 8 hex of the id and the failing channel (code or key), never keys or codes. |
| Android | `K` imported into the Android Keystore as an HMAC-SHA-256 key (`PURPOSE_SIGN`, non-extractable afterwards, hardware-backed where supported); the app only asks the Keystore for MACs. `id` in private `SharedPreferences`. | No new dependency. If the import fails, pairing is skipped and the code is asked each time. `SecretKeySpec` copies the array and has no `destroy()`, so the plaintext `K` stays on the heap until garbage collection; we shorten its life but cannot erase it. Backups: `allowBackup=false` and `dataExtractionRules` (Android 12+) exclude the preferences, so a device transfer leaves no orphan id. |

`K` never appears in argv, environment, logs, the pairing dialog or the saved
launcher preferences.

One pairing slot per device in this version: pairing with a second computer
replaces the slot (the first computer keeps its file, harmlessly, until it is
forgotten). The old id and Keystore alias are deleted only after the new
ENROLL finished and its `ack` was sent, so a fake host cannot erase a valid
pair by answering `00` or a bad MAC.

## Fallback and revocation

- No stored key, `00` reply, or MAC failure → the app shows the code field with
  a short reason (for example "o computador esqueceu este aparelho") and uses
  ENROLL with the typed code (sending the previous id), which replaces the
  stale key.
- The code field is optional when a key exists: empty → AUTH; filled → ENROLL.
- **Linux:** launcher entry "Esquecer aparelhos" (and
  `segunda-tela-usb --forget-devices`) lists every paired device with the
  pairing date and the last use, and forgets one or all after a confirmation.
  The session dialog shows how many devices are paired.
- **Android:** button "Esquecer este computador" deletes the Keystore alias and
  the stored id.
- The installer upgrades the shortcut **it installed itself** (the symlink must
  point into `~/.local/share/segunda-tela-usb/<40-hex revision>/`, and the
  desktop entry must be byte-identical to one this installer wrote: the current
  entry (it carries `X-SegundaTela-Installer=usb`) or the first release's. An
  entry the user edited is kept), so "Esquecer aparelhos" shows up in the user's
  shortcut. The swap is atomic, older revisions stay installed for rollback, and
  any launcher or entry it did not create is refused before a single file is
  copied.

## Shared test vectors

`tests/vectors/usb-pairing-v1.properties` holds one fixed set of inputs (code,
`nc`, `nh`, `prev`, `id`, `K`) and every derived value (`pc`, `wrap`, `th`,
`ack`, AUTH `pc`/`ph`, `session`). `tests/test_usb_pairing.py` recomputes them
in Python; `UsbPairingTest` (JVM) recomputes them in Java from the same file,
so the two implementations cannot drift apart. Changing a label or a field
order changes the file and fails both suites.

## Tests

Python (`tests/test_usb_pairing.py`, `tests/test_usb_launcher.py`): ENROLL then
AUTH; single-use and expiring code; rotation after 3 wrong proofs (also legacy
codes); wrong key; replayed proof; unknown and forgotten ids (`00` only);
malformed headers; deadline; a bad `ack` stores nothing; `prev` replacement and
the device cap; insecure or symlinked files ignored; traversal ids; no key in
logs; vectors; legacy flow against the new host; launcher listing, forgetting
one/all/none, and the dialog following a new code. Java (JVM): protocol class
against the same vectors, wrong key and tampered messages, `00` handling,
old-host fallback decision. Not exercised: real Keystore, EVDI, adb, device.

## Delivery

PR 1 — protocol, host, store, audio token, launcher, docs. PR 2 — APK 0.5 (5).
Both branch from `main` and are independent of each other apart from the shared
vector file, which both carry unchanged.
