# USB remembered pairing — protocol design (issue #10)

Status: **design for security review** — no code yet.

## Goal and threat model

Type the 8-digit code only on the first pairing of each device. Later sessions
authenticate with a per-device secret. The stream stays on `127.0.0.1:5901`
through `adb reverse`, so the attackers are: another Android app that connects
to the device-side port, and another process or user on the Linux machine that
connects to the host port. Out of scope: root on either side, and any process
running as the same Linux user that can read `~/.config` (same limit as SSH
keys).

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
key. `H(k, m)` is HMAC-SHA-256. `‖` is concatenation. Every MAC input starts
with its own ASCII label, so a proof for one purpose or direction cannot be
reused for another.

### op 0x01 — ENROLL (first use, authenticated by the code)

```
C→H  "STP1" 01 000000 ‖ nc(16)
H→C  nh(16)
C→H  pc  = H(code, "STP1-enroll-c" ‖ nc ‖ nh)                       (32)
     host: constant-time check; wrong → close, failure++
H→C  id(16) ‖ wrap ‖ th
       K    = 32 random bytes from the host
       wrap = K ⊕ H(code, "STP1-wrap" ‖ nc ‖ nh ‖ id)               (32)
       th   = H(code, "STP1-enroll-h" ‖ nc ‖ nh ‖ id ‖ wrap)        (32)
     client: checks th, recovers K, stores K and id
C→H  ack = H(K, "STP1-ack" ‖ id ‖ nc ‖ nh)                          (32)
     host: checks ack, only now writes the device file, then sends HELLO
```

The code is never sent. `K` crosses the loopback only masked by a code-derived
pad, so a passive reader of the loopback could brute-force the 10^8 codes
offline. That needs root or `CAP_NET_RAW` on the machine. We accept it and say
so in the docs; the alternative (ECDH) needs a non-stdlib crypto dependency on
Python and API 33+ for X25519 on Android (minSdk is 30).

### op 0x02 — AUTH (paired reconnect, no code)

```
C→H  "STP1" 02 000000 ‖ id(16) ‖ nc(16)
H→C  00                                  unknown or forgotten id → close
H→C  01 ‖ nh(16)
C→H  pc = H(K, "STP1-auth-c" ‖ id ‖ nc ‖ nh)                        (32)
     host: constant-time check; wrong → close, failure++
H→C  ph = H(K, "STP1-auth-h" ‖ id ‖ nc ‖ nh)                        (32)
     client: checks ph (the host proves it also holds K), then HELLO follows
```

Replay: `nh` is fresh randomness chosen by the host for each connection, so a
recorded `pc` is useless. Reflection: separate labels per direction. A rogue
listener on the device side cannot produce `ph`. A wrong key, a revoked id and
an unknown id all close without telling a probing client more than `00`.

### Audio (port 5902)

Today audio reuses the 8-byte code. In v2 flows both sides derive
`session = H(K, "STP1-session" ‖ nc ‖ nh)` (ENROLL uses the fresh `K`) and the
audio port uses the 32 bytes as its token (the audio code already compares
`len(token)` bytes). Legacy flow keeps the code. Audio stays opt-in.

## Where keys live

| Side | Where | Notes |
|---|---|---|
| Linux | `~/.config/segunda-tela/devices/<id-hex>.json` | dir `0700`, file `0600`, atomic write (temp + rename). Fields: version, id, key (base64), created. Reading refuses files not owned by the user or with group/other bits. No ADB serial anywhere. Logs show only the first 8 hex of the id. |
| Android | `K` imported into the Android Keystore as an HMAC-SHA256 key (`PURPOSE_SIGN`, non-extractable afterwards, hardware-backed where the device supports it); the app only asks the Keystore to compute MACs. `id` in private `SharedPreferences`. | Needs no new dependency. If the import fails, pairing is skipped and the code is asked every time. `allowBackup` stays off. |

`K` never appears in argv, environment, logs, the pairing dialog or the saved
launcher preferences. The plaintext copy in Android memory is zeroed right
after the import.

One pairing slot per device in this version: pairing with a second computer
replaces the slot (the first computer keeps its file, harmlessly).

## Fallback and revocation

- No stored key, `00` reply, or MAC failure → the app shows the code field with
  a short reason (for example "o computador esqueceu este aparelho") and uses
  ENROLL with the typed code, which replaces the stale key.
- The code field is optional when a key exists: empty → AUTH; filled → ENROLL.
- **Linux:** launcher entry "Esquecer aparelhos" (and
  `segunda-tela-usb --forget-devices`) deletes every file in `devices/` after
  a confirmation dialog. The dialog of a session shows how many devices are
  paired and says that paired devices connect without a code.
- **Android:** button "Esquecer este computador" deletes the Keystore alias and
  the stored id.

## Tests planned

Python: ENROLL then AUTH happy path; wrong code; wrong key; replayed `pc` on a
new connection; revoked/unknown id; truncated and oversized messages; deadline;
failure cap shared by all flows; file permissions and ownership; legacy APK
against the new host. Shared test vectors (fixed nonces and key) checked by
both Python and Java so the two implementations agree. Java (JVM): protocol
class against the same vectors, wrong key, reply `00`, old-host fallback
decision. Real Keystore, EVDI and adb are not exercised without Paulo's
release.

## Delivery

PR 1 — protocol + host + store + audio token + tests. PR 2 — APK 0.5 (5).
PR 3 — launcher entry, EN/PT-BR docs. All three branch from `main`
(`8bfaea5`); PR 2 and PR 3 are independent of PR 1 apart from the shared test
vectors, which are duplicated so no PR depends on another being merged.
