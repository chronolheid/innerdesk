#!/bin/bash
# Собирает ядро и корневую систему. Нужен Linux (настоящий, в виртуальной машине или WSL), 40 ГБ и около часа.
# system/build.sh [папка сборки] -> $OUT/{bzImage,rootfs.squashfs}, без OUT это папка out рядом с system
set -euo pipefail
export FORCE_UNSAFE_CONFIGURE=1
VERSION=2026.11
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${1:-$HOME/innerdesk}"
OUT="${OUT:-$HERE/../out}"
SHA="$(cat "$HERE/buildroot.sha256")"
mkdir -p "$WORK" "$OUT"
cd "$WORK"
if [ ! -d "buildroot-$VERSION" ]; then
    wget -q "https://buildroot.org/downloads/buildroot-$VERSION.tar.xz"
    echo "$SHA  buildroot-$VERSION.tar.xz" | sha256sum -c
    tar xf "buildroot-$VERSION.tar.xz"
    for p in "$HERE"/tree/*.patch; do patch -d "buildroot-$VERSION" -p1 < "$p"; done
fi
cd "buildroot-$VERSION"
# Право запуска теряется, если проект лежал на диске Windows.
chmod +x "$HERE"/board/*.sh
export BR2_DL_DIR="$WORK/dl" BR2_CCACHE_DIR="$WORK/ccache"
# Свои пакеты в образ: MORE=папка, обычное внешнее дерево Buildroot (external.desc, external.mk, Config.in) и image.config с настройками.
make BR2_EXTERNAL="$HERE${MORE:+:$MORE}" O="$WORK/out" innerdesk_defconfig
if [ -n "${MORE:-}" ]; then
    cat "$MORE/image.config" >> "$WORK/out/.config"
    make O="$WORK/out" olddefconfig
fi
make O="$WORK/out" -j"$(nproc)"
cp "$WORK/out/images/bzImage" "$WORK/out/images/rootfs.squashfs" "$OUT/"
# Исходники и лицензии: их обязаны получить все, кто получит образ.
# legal: тексты и список программ, едут вместе с образом. sources.tar: исходники, их раздают рядом.
if [ "${LEGAL:-0}" != 0 ]; then
    make O="$WORK/out" source
    make O="$WORK/out" legal-info
    mkdir -p "$OUT/legal"
    cp -r "$WORK/out/legal-info/"{licenses,manifest.csv} "$OUT/legal/"
    tar cf "$OUT/sources.tar" -C "$WORK/out" --exclude=host-sources legal-info
fi
