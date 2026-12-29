LXPANEL_VERSION = 0.11.1
LXPANEL_SOURCE = lxpanel-0.11.1.tar.xz
LXPANEL_SITE = https://github.com/lxde/releases/raw/master/releases
LXPANEL_LICENSE = GPL-2.0+
LXPANEL_LICENSE_FILES = COPYING
LXPANEL_INSTALL_STAGING = YES
LXPANEL_DEPENDENCIES = host-pkgconf host-intltool libgtk3 $(TARGET_NLS_DEPENDENCIES) libfm libwnck3 keybinder3 menu-cache libxml2
LXPANEL_CONF_OPTS = --enable-gtk3 --disable-alsa --with-plugins=cpu,deskno,kbled,xkb,monitors

$(eval $(autotools-package))
