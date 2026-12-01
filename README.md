# Segunda Tela USB for Linux

[Português do Brasil](README.pt-BR.md)

Use an Android tablet as an **extended Linux monitor over a USB cable**.
The current daily-use path captures an EVDI virtual monitor, encodes H.264
with GStreamer VA, and displays it in the project's Android app.
Choose a resolution before connecting; the default is **1920×1200 at a
configured 60 Hz**, landscape 16:10, video only. Input stays on the Linux computer.

Paulo reported prolonged, successful use on a **Galaxy Tab S10 FE+**, including
an image filling the tablet without black bars. This is user validation of
that setup, **not a measurement or guarantee of sustained 60 presented fps**.
The project remains an early, hardware-dependent implementation.

This branch prepares resolution selection. Published `v0.4.0-usb-preview.1`
uses fixed 1200p. The new host also changes VA memory handling in **all modes,
including 1200p**: it still needs an authorized real-device test before
replacing a daily-use installation. Only the local AMD VA driver has been
exercised; other VA drivers and the Fold 6 remain unproven.

## Compatibility and prerequisites

- Linux **x86_64** with a **COSMIC Wayland** session and `cosmic-randr`.
  The host uses COSMIC's output management and verifies that EVDI is extended.
  Other desktops, X11, ARM Linux and other Android models are not validated.
- Python **3.10+** at `/usr/bin/python3`, system PyGObject (`gi`), GStreamer
  1.x with `appsrc`, `appsink`, `vapostproc`, `vah264enc`, and `h264parse`.
  A working VA driver/GPU must encode **H.264 High at the selected mode/level** (default 5.0, 1920×1200p60).
  There is no software encoder fallback in this USB path.
- EVDI kernel module compatible with the running kernel, matching **libevdi**,
  an available EVDI DRM device, and user access to that device. Secure Boot
  may require enrolling the DKMS signing key before the module can load.
- `adb`, `zenity`, a USB data cable, Android USB debugging enabled, and the
  computer authorized on the tablet. Use one authorized device, or set
  `ANDROID_SERIAL` to the intended device's serial before launching.
- Android **11 / API 30+**, hardware MediaCodec support for the above AVC
  format, and the included `br.segundatela.usb` app installed.

The Linux archive contains Python source and launch/install scripts, not a
self-contained ELF executable, AppImage or `.deb`. It does **not** bundle or
install drivers, Python, GStreamer, VA libraries, ADB or Zenity. Its source
is architecture-independent; this candidate targets the validated x86_64
setup only. The older `scripts/build-deb.sh` targets the legacy Python CLI;
it does not package the daily-use USB launcher.

On Pop!_OS/Ubuntu, prerequisite package names commonly include `python3-gi`,
`gir1.2-gstreamer-1.0`, `gstreamer1.0-tools`, `gstreamer1.0-plugins-base`,
`gstreamer1.0-plugins-bad` (VA and H.264 parser), `gstreamer1.0-plugins-good`,
`adb`, `zenity`, `evdi-dkms` and `libevdi1`. Availability and VA driver packages
vary by distribution. `cosmic-randr` comes from COSMIC. Review
[scripts/setup-evdi.sh](scripts/setup-evdi.sh) and [COSMIC notes](docs/COSMIC.md)
before using the optional EVDI setup script: it uses root, changes kernel
configuration and can build/download upstream EVDI if distro packages fail.
**Do not run setup or change drivers during an active session.**

## Install the Linux app

Download the Linux `.tar.gz`, Android APK and `SHA256SUMS` from the
[releases page](https://github.com/paulorochagodoi/segunda-tela-linux/releases)
when published. Until publication, build a candidate as described below.

In the directory containing the downloaded assets:

```sh
sha256sum -c SHA256SUMS
mkdir segunda-tela-extracted
tar -xzf segunda-tela-usb-linux-*.tar.gz -C segunda-tela-extracted
cd segunda-tela-extracted/segunda-tela-usb-linux-*
/usr/bin/python3 packaging/usb/install.py
```

Run the installer as your ordinary desktop user, **without sudo**. It copies
the bundle to `$XDG_DATA_HOME/segunda-tela-usb/<commit>` (default
`~/.local/share`), creates `~/.local/bin/segunda-tela-usb`, and registers
**Segunda Tela USB** in the application menu. It does not start the app,
install dependencies, modify the display or connect a tablet. `SOURCE_COMMIT`
identifies the full source revision. After installation, the extracted download
can be moved or removed. The installed directory must remain in place.

For a desktop icon, copy the generated `segunda-tela-usb.desktop` from
`$XDG_DATA_HOME/applications` (default `~/.local/share/applications`) to your
desktop folder; mark it trusted/executable if your desktop requires that.
The application-menu shortcut does not need this extra copy.

The installer refuses to overwrite an existing shortcut or revision. To
update, first end your session deliberately, back up/move the old
`~/.local/bin/segunda-tela-usb` and application-menu `.desktop` out of the way,
then run the new installer. Keep the old revision for rollback. This also
protects custom launchers already used by early adopters. No automatic updater
or uninstall script is included.

## Install the Android app

Install the downloaded APK through Android's package installer (allow the
chosen source if Android asks), or, after USB debugging authorization:

```sh
adb install -r segunda-tela-usb-android-debug.apk
```

The candidate is a **debug-signed APK**, versionName `0.4`, versionCode `4`,
package `br.segundatela.usb`, with no native ABI-specific libraries. There is
no production signing/update channel yet. If Android rejects an update with
a different signing certificate, keep the current installation until you
have deliberately planned its removal; uninstalling deletes app data.
Do not install/update while using the tablet as a monitor.

## Connect and end a session

1. Connect the USB data cable, unlock the tablet, and accept USB debugging
   authorization. Ensure the APK and Linux prerequisites are installed.
2. Open **Segunda Tela USB** from the Linux application menu, or run
   `~/.local/bin/segunda-tela-usb` from a terminal in your COSMIC session.
3. Choose a mode in the resolution list. The last saved mode is preselected.
   **Usar este modo** saves that selection and asks again next launch.
   **Sempre <saved mode> (salvo), sem perguntar** repeats the saved mode named
   on the button (not a newly highlighted row) and skips the list on later
   launches.
   Cancel starts no host or ADB operation. The launcher then creates an ADB reverse tunnel for **5901**, opens the Android
   app and displays a fresh **8-digit pairing code on Linux**. Enter it in
   the tablet app, leave **audio unchecked**, and tap **Conectar**.
4. The host creates the EVDI output after authentication and asks COSMIC for
   the selected mode, extended to the right of the built-in eDP panel. Move windows
   onto it with the Linux mouse/keyboard. Keep the tablet in landscape.
5. Receiving video enters fullscreen. Tap the image or use Android Back to
   show controls; **Tela cheia** hides them again. Edge gestures reveal system
   bars temporarily. The app fits the image without cropping.
6. Close the Linux code window / press **Encerrar sessão**, or choose
   **Encerrar** in the tablet app. The launcher stops only its own host and
   removes only the tunnel it created. EVDI disconnects with the host. Start
   again for a new session and code.

A second launch refuses to take over an existing launcher or occupied host
port. It does not reconnect or stop another live host. If a stale ADB tunnel
blocks a new start, close the old session first; only when no session uses it,
remove it with `adb reverse --remove tcp:5901` and relaunch. In a terminal,
launcher errors and host diagnostics go to stderr; pairing codes are not
persisted in launcher logs or passed as Zenity command-line arguments; the
code window reads a private stdin pipe. Do not share codes or capture them in reports.

## Resolution and preference

| Mode | AVC High | Aspect | Default scale | Validation/status |
|---|---|---| --- |---|
| 1920×1200@60 | 5.0 | 16:10 | 100% | Default; earlier daily-use path validated, new VA host real test pending |
| 1920×1080@60 | 4.2 | 16:9 | 100% | Local tests only; device test pending |
| 2560×1600@60 | 5.1 | 16:10 | 150% | Experimental; lower fluidity on Tab S10 FE+ |
| 2880×1800@60 | 5.2 | 16:10 | 150% | Tab S10 FE+ native; experimental, device test pending |
| 1280×800@60 | 4.1 | 16:10 | 100% | Light mode; device test pending |
| 2160×1856@60 | 5.1 | 135:116 | 200% | Fold 6 internal screen; experimental, device test pending |
| 1080×928@60 | 4.1 | 135:116 | 100% | Fold 6 light mode; experimental, device test pending |

The optimized local synthetic route reached approximately 60 validated AUs/s
at the two largest modes over 1800 frames. These are encoded frames through a
local socket, not proof of EVDI/USB/Android presentation at 60 fps. The older
33–34/s result came from serialized synthetic generation; it is not a fixed
product ceiling. GPU figures were shared/global, not per-encoder utilization.
Bitrate target remains 14 Mbit/s in every mode. No real-route performance is
promised for these experimental modes.

Preferences are plain data at `$XDG_CONFIG_HOME/segunda-tela/usb.conf`
(default `~/.config/segunda-tela/usb.conf`):

```ini
mode=1920x1200@60
skip_prompt=false
scale.1920x1200@60=1
scale.2160x1856@60=2
```

Only the seven modes, `true`/`false`, and the four closed scale values are accepted; the file is never executed.
Legacy files without scale entries use per-mode defaults. Invalid preferences fall back to the default and show the list.
Confirmed choices are saved atomically, with file permissions 0600, before
connecting; they persist even if the tablet is unavailable. Automatic reuse
writes nothing. To choose again, use **Escolher resolução** in the application's
shortcut actions (where supported), or:

```sh
~/.local/bin/segunda-tela-usb --choose-mode
```

Confirm the mode and **Usar esta escala** to re-enable the lists next time. The reuse button retains both saved mode and scale. Cancel in either dialog leaves the
saved preference unchanged. An existing active session/occupied port is refused
before selection, so configuration is not changed during live use. End the old
session deliberately before changing modes. Install the matching multi-mode APK
when coordinating an upgrade: the older APK (version `0.1`) rejects non-1200p
HELLOs; the native 2880×1800 mode requires APK `0.3` (3). APK `0.2` (2) accepts the previous six modes and rejects the native mode.

Fold resizing/rotation refits the image; if Android destroys the video Surface,
the app closes cleanly and asks to reconnect. Folding/unfolding and decoder
support still need testing on the actual Fold. COSMIC HiDPI scaling is selected after the resolution (100/125/150/200%) and remembered separately for each mode.

### Remembered pairing

Type the 8-digit code only the first time each device connects. The host then
stores a 256-bit key per device in `~/.config/segunda-tela/devices/` (mode
0600) and the app keeps its copy in the Android Keystore. Later sessions prove
knowledge of the key by challenge-response; the key itself never crosses the
cable and never appears in logs or arguments. Leave the code field empty to use
the stored key; type a code to pair again. The code is single use, expires after
5 minutes and is replaced after 3 wrong attempts (the dialog follows).

Forget devices from the shortcut action **Esquecer aparelhos** or with
`~/.local/bin/segunda-tela-usb --forget-devices` (list with pairing date and
last use; one or all), and **Esquecer este computador** in the app. An old APK
or host falls back to the code flow. Limits: one pairing slot per device;
anyone who can read the loopback while a device is being paired, or who runs as
your Linux user, is outside the threat model. Details and wire format:
[docs/USB-PAIRING.md](docs/USB-PAIRING.md). Needs APK `0.5` (5).

## Limits and troubleshooting

- **60 Hz is a configured mode**, not proof of delivered/displayed fps.
  Capture, GPU, decoder and compositor can reduce cadence. No sustained-fps,
  optical-latency or audio-sync acceptance is claimed by this release.
- Mode changes apply on the next session only. A different tablet aspect ratio
  can show bars; the app fits without cropping. Modes and validation are listed below.
- The current host may reposition the internal eDP display to `(0,0)` while
  extending EVDI to its right. Other multi-monitor arrangements are unvalidated.
  Changing output layout during capture invalidates the session and requires
  reconnection; this prevents capture from continuing under an unknown layout.
- This release's daily-use workflow is **video only**. Audio code/port 5902
  exists experimentally; the launcher neither enables it nor creates its
  tunnel. Tablet touch/keyboard do not control Linux in this mode.
- VA plugin presence alone does not prove the GPU can encode the required
  profile. After dependencies are installed, `gst-inspect-1.0 vah264enc`,
  `gst-inspect-1.0 vapostproc` and `gst-inspect-1.0 h264parse` help diagnose
  missing elements. EVDI also requires matching module/library and DRM access.
- USB authorization, screen lock, unplugging, app backgrounding, display changes
  or a host failure can end a session. Reopen the shortcut and reconnect only
  after the previous session has ended. There is no unattended reconnect.

## Build and verify without installing

Linux bundle (Git, Bash, GNU tar and Python are needed):

```sh
./scripts/build-usb-bundle.sh /absolute/path/to/output
```

Run from a clean committed checkout. The script archives exactly `HEAD`,
records its full SHA in `SOURCE_COMMIT`, and emits a deterministic archive.
No system installation, live host or tablet access is performed.

Android needs **JDK 17**, **Android SDK 34** and **Gradle 8.11.1** (AGP 8.7.3).
There is no Gradle wrapper in this repository. Use the same clean checkout
as the Linux archive, an installed SDK and a prepopulated dependency cache:

```sh
gradle --offline --no-daemon -p prototypes/usb-h264-android :app:assembleDebug :app:lintDebug
cp prototypes/usb-h264-android/app/build/outputs/apk/debug/app-debug.apk /absolute/path/to/output/segunda-tela-usb-android-debug.apk
cd /absolute/path/to/output
sha256sum segunda-tela-usb-linux-*.tar.gz segunda-tela-usb-android-debug.apk > SHA256SUMS
```

The APK alone does not embed a Git SHA. Publish the full commit, APK SHA256,
signing certificate fingerprint and build evidence alongside both artifacts.
`--offline` fails if build dependencies were not provisioned beforehand.
[Release preparation notes](docs/RELEASE-USB.md) describe the candidate and
checks. Hardware testing must be separately coordinated. For the prepared candidate,
maintainers retain the registered APK from A while the Android source tree
remains identical; its original build commit and hash are recorded separately
from the Linux bundle commit in the release notes.

## Other experimental paths

- [USB VNC](docs/CABO-VNC.md): legacy framebuffer/JPEG path using a VNC viewer;
  distinct from this H.264 app and port. Not the 1200p daily-use workflow.
- Wi-Fi Display / Miracast: legacy CLI/UI, NetworkManager Wi-Fi P2P and WFD;
  experimental interoperability. See [docs](docs/) and `segunda-tela --help`
  after a source install via `scripts/install.sh` (which installs dependencies).
- [H.264 engineering/test protocol](docs/USB-H264-PROTOTIPO.md): synthetic
  patterns and performance measurement procedure, not required for normal use.

MIT project; see [LICENSE](LICENSE) and [NOTICE](NOTICE) for runtime dependency
licenses. Independent project, not affiliated with Samsung or DisplayLink.

The host applies the selected scale only to its owned EVDI output and validates it before capture. The internal panel position and scale are preserved. CLI `--scale 1|1.25|1.5|2` overrides the per-mode default.

Fold 6 rehearsal at 2160×1856/100% was reported slow and disconnected after folding/unfolding. The default is now 200% for readability. A later user report confirmed the app returned to its initial screen without a reconnect message; folding recovery remains unvalidated. Scaling changes logical content size, not the encoded pixel count or guaranteed frame rate.

APK 0.4 (4) handles density changes alongside orientation/size changes. If Android nevertheless recreates the Activity, it restores an interruption notice asking to reconnect. Only a boolean is saved; pairing codes and automatic reconnection are not retained. This is a recovery fallback, not a claim that a live stream survives folding. Real Fold verification of this fix is still pending. See [Android configuration changes](https://developer.android.com/guide/topics/resources/runtime-changes).
