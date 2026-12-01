#!/usr/bin/env bash
# Source-based Linux bundle; no downloads, pip, sudo or live display operations.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:?Usage: build-usb-bundle.sh ABSOLUTE_OUTPUT_DIRECTORY}"
[[ "$OUT" = /* ]] || { echo "Output must be absolute" >&2; exit 1; }
cd "$ROOT"
[[ -z "$(git status --porcelain --untracked-files=normal)" ]] || { echo "Commit all changes first" >&2; exit 1; }
REV="$(git rev-parse HEAD)"
mkdir -p "$OUT"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
NAME="segunda-tela-usb-linux-${REV:0:12}"
mkdir "$STAGE/$NAME"
git archive HEAD src packaging scripts docs LICENSE NOTICE README.md README.pt-BR.md pyproject.toml | tar -x -C "$STAGE/$NAME"
printf '%s\n' "$REV" > "$STAGE/$NAME/SOURCE_COMMIT"
tar --sort=name --mtime="@$(git show -s --format=%ct HEAD)" --owner=0 --group=0 --numeric-owner \
  -czf "$OUT/$NAME.tar.gz" -C "$STAGE" "$NAME"
sha256sum "$OUT/$NAME.tar.gz"
