#!/bin/sh
# Последняя обрезка корневой системы: то, что пакеты кладут, а гостю не нужно.
set -e
T="$1"
rm -rf "$T"/usr/share/man "$T"/usr/share/doc "$T"/usr/share/gtk-doc "$T"/usr/lib/python3*/test "$T"/usr/lib/python3*/ensurepip "$T"/usr/lib/python3*/idlelib
rm -f "$T"/usr/bin/pip* "$T"/usr/bin/xterm "$T"/etc/init.d/S*network* "$T"/etc/init.d/S*syslogd "$T"/etc/init.d/S*klogd "$T"/usr/share/applications/libfm-pref-apps.desktop "$T"/usr/share/applications/lxde-logout.desktop "$T"/usr/share/applications/lxde-screenlock.desktop "$T"/usr/share/applications/openbox.desktop "$T"/usr/share/applications/lxshortcut.desktop "$T"/usr/share/applications/pcmanfm-desktop-pref.desktop
find "$T" -name '*.pyc' -path '*/test/*' -delete
chmod 755 "$T"/etc/init.d/S* "$T"/usr/sbin/innerdesk-start 2>/dev/null || true
mkdir -p "$T"/data "$T"/home "$T"/opt/innerdesk
rm -f "$T"/etc/init.d/S30dbus* "$T"/etc/init.d/S40xorg "$T"/etc/init.d/S50crond "$T"/etc/init.d/S11modules "$T"/etc/init.d/S*seedrng
# От Adwaita нужны только указатели мыши: значки стола дают nuoveXT2 и хозяин.
[ ! -d "$T"/usr/share/icons/Adwaita ] || find "$T"/usr/share/icons/Adwaita -mindepth 1 -maxdepth 1 ! -name cursors -exec rm -rf {} +
# У краёв окна привычные двусторонние стрелки.
P="$T"/usr/share/icons/Adwaita/cursors
if [ -f "$P"/sb_h_double_arrow ]; then
    for n in left_side right_side; do ln -sf sb_h_double_arrow "$P/$n"; done
    for n in top_side bottom_side; do ln -sf sb_v_double_arrow "$P/$n"; done
    for n in top_left_corner bottom_right_corner; do ln -sf bd_double_arrow "$P/$n"; done
    for n in top_right_corner bottom_left_corner; do ln -sf fd_double_arrow "$P/$n"; done
fi
# За край окна можно взяться мышью: у Onyx он в две точки шириной.
O="$T"/usr/share/themes/Onyx/openbox-3/themerc
sed -i -e 's/^window.handle.width:.*/window.handle.width: 5/' -e 's/^window.client.padding.width:.*/window.client.padding.width: 4/' -e 's/^window.client.padding.height:.*/window.client.padding.height: 0/' "$O"
grep -q '^window.active.grip.bg' "$O" || for s in active:#181818 inactive:#CACAB6; do for w in handle grip; do
    printf 'window.%s.%s.bg: flat solid\nwindow.%s.%s.bg.color: %s\n' "${s%%:*}" "$w" "${s%%:*}" "$w" "${s#*:}" >> "$O"
done; done
# Какая программа какой файл открывает: то же, что делает update-desktop-database.
( echo "[MIME Cache]"; for f in "$T"/usr/share/applications/*.desktop; do sed -n 's/^MimeType=//p' "$f" | tr ';' '\n' | sed -n "s|..*|&=$(basename "$f");|p"; done | sort -u ) > "$T"/usr/share/applications/mimeinfo.cache
# Список загрузчиков картинок составляет сборочная система, и своих она знает меньше, чем гость.
C="$T"/usr/lib/gdk-pixbuf-2.0/2.10.0
loader() { if [ -f "$C/loaders/libpixbufloader-$1.so" ] && ! grep -q "loader-$1.so" "$C"/loaders.cache; then { echo; echo "\"/usr/lib/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader-$1.so\""; cat; echo; } >> "$C"/loaders.cache; fi; }
loader svg <<'X'
"svg" 6 "gdk-pixbuf" "Scalable Vector Graphics" "LGPL"
"image/svg+xml" "image/svg" "image/svg-xml" "image/vnd.adobe.svg+xml" "text/xml-svg" "image/svg+xml-compressed" ""
"svg" "svgz" "svg.gz" ""
" <svg" "*    " 100
" <!DOCTYPE svg" "*             " 100
X
loader xpm <<'X'
"xpm" 4 "gdk-pixbuf" "XPM" "LGPL"
"image/x-xpixmap" ""
"xpm" ""
"/* XPM */" "" 100
X
