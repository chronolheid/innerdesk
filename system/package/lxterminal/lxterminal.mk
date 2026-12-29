LXTERMINAL_VERSION = 0.4.1
LXTERMINAL_SOURCE = lxterminal-0.4.1.tar.xz
LXTERMINAL_SITE = https://github.com/lxde/releases/raw/master/releases
LXTERMINAL_LICENSE = GPL-2.0+
LXTERMINAL_LICENSE_FILES = COPYING
LXTERMINAL_DEPENDENCIES = host-pkgconf host-intltool libgtk3 $(TARGET_NLS_DEPENDENCIES) vte
LXTERMINAL_CONF_OPTS = --enable-gtk3

$(eval $(autotools-package))
