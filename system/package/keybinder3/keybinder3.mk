KEYBINDER3_VERSION = 0.3.2
KEYBINDER3_SOURCE = keybinder-3.0-0.3.2.tar.gz
KEYBINDER3_SITE = https://github.com/kupferlauncher/keybinder/releases/download/keybinder-3.0-v0.3.2
KEYBINDER3_LICENSE = MIT
KEYBINDER3_LICENSE_FILES = COPYING
KEYBINDER3_INSTALL_STAGING = YES
KEYBINDER3_DEPENDENCIES = host-pkgconf libgtk3 xlib_libXext xlib_libXrender
KEYBINDER3_CONF_OPTS = --disable-introspection --disable-gtk-doc

$(eval $(autotools-package))
