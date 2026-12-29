#!/bin/bash
# Builds the opencode fork: the release sources, host.patch and the new files from packages/. Needs Linux, curl, unzip and the network.
# agent/build.sh [folder] -> folder/dist/opencode
set -euo pipefail
VERSION=2.7.0
BUN=1.4.4
SOURCE_SHA=80e40681572056ebcd9e2edd1b28723935b49781c58af0b6734e77730503e344
BUN_SHA=bf8ccbfb2b0b80159e0f9a6d15c55317add8077534dbc6130a3edb52fccb395c
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${1:-$HOME/innerdesk/agent}"
mkdir -p "$WORK/dist"
WORK="$(cd "$WORK" && pwd)"
# Nothing changed since the last build: nothing to do.
STAMP="$(cd "$HERE" && find build.sh host.patch LICENSE packages -type f | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -d' ' -f1)"
[ "$(cat "$WORK/dist/stamp" 2>/dev/null)" = "$STAMP" ] && [ -x "$WORK/dist/opencode" ] && exit 0
cd "$WORK"
get() { [ -f "$2" ] || { curl -fsSL -o "$2.part" "$1"; echo "$3  $2.part" | sha256sum -c --quiet; mv "$2.part" "$2"; }; }
get "https://github.com/oven-sh/bun/releases/download/bun-v$BUN/bun-linux-x64.zip" "bun-$BUN.zip" "$BUN_SHA"
get "https://github.com/anomalyco/opencode/archive/refs/tags/v$VERSION.tar.gz" "opencode-$VERSION.tar.gz" "$SOURCE_SHA"
mkdir -p bin src
unzip -qoj "bun-$BUN.zip" '*/bun' -d bin
export PATH="$WORK/bin:$PATH" HOME="$WORK" BUN_INSTALL_CACHE_DIR="$WORK/cache" OPENCODE_CHANNEL=latest OPENCODE_VERSION="$VERSION"
# The sources are laid out afresh, node_modules of the last build stay.
tar xzf "opencode-$VERSION.tar.gz" -C src --strip-components=1
cd src
patch -p1 --no-backup-if-mismatch < "$HERE/host.patch"
cp -r "$HERE/packages" .
bun install --frozen-lockfile --ignore-scripts --filter '@opencode/cli' --filter '@opencode/app'
cd packages/cli
bun run script/build.ts --single --skip-install --skip-web-ui
cp dist/cli-linux-x64/bin/opencode "$HERE/LICENSE" "$WORK/dist/"
echo "$STAMP" > "$WORK/dist/stamp"
