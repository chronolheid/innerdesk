#!/bin/sh
# Права файлов уже расставлены таблицами Buildroot (busybox получает setuid). Здесь снимаем их последними:
# подняться до root в этой системе нечем.
set -e
rm -f "$1"/usr/libexec/dbus-daemon-launch-helper
find "$1" -xdev -perm /6000 -type f -exec chmod ug-s {} +
