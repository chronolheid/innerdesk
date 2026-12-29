LXAPPEARANCE_VERSION = 0.6.4
LXAPPEARANCE_SOURCE = lxappearance-0.6.4.tar.xz
LXAPPEARANCE_SITE = https://github.com/lxde/releases/raw/master/releases
LXAPPEARANCE_LICENSE = GPL-2.0+
LXAPPEARANCE_LICENSE_FILES = COPYING
LXAPPEARANCE_DEPENDENCIES = host-pkgconf host-intltool libgtk3 $(TARGET_NLS_DEPENDENCIES)
LXAPPEARANCE_CONF_OPTS = --enable-gtk3 --disable-dbus

$(eval $(autotools-package))
