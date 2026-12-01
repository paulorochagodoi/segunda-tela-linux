#!/usr/bin/env bash
# Pure JVM negotiation/layout tests; uses an existing JDK, installs nothing.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JAVAC="${JAVA_HOME:+$JAVA_HOME/bin/}javac"
JAVA="${JAVA_HOME:+$JAVA_HOME/bin/}java"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
"$JAVAC" -encoding UTF-8 -d "$TMP" \
  "$ROOT/prototypes/usb-h264-android/app/src/main/java/br/segundatela/usb/UsbVideoMode.java" \
  "$ROOT/prototypes/usb-h264-android/tests/UsbVideoModeTest.java"
"$JAVA" -cp "$TMP" br.segundatela.usb.UsbVideoModeTest
"$JAVAC" -encoding UTF-8 -d "$TMP" \
  "$ROOT/prototypes/usb-h264-android/app/src/main/java/br/segundatela/usb/UsbPairing.java" \
  "$ROOT/prototypes/usb-h264-android/tests/UsbPairingTest.java"
"$JAVA" -cp "$TMP" br.segundatela.usb.UsbPairingTest "$ROOT/tests/vectors/usb-pairing-v1.properties"
