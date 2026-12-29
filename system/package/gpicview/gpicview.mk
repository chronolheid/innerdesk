GPICVIEW_VERSION = 0.3.1
GPICVIEW_SOURCE = gpicview-0.3.1.tar.xz
GPICVIEW_SITE = https://github.com/lxde/releases/raw/master/releases
GPICVIEW_LICENSE = GPL-2.0+
GPICVIEW_LICENSE_FILES = COPYING
GPICVIEW_DEPENDENCIES = host-pkgconf host-intltool libgtk3 $(TARGET_NLS_DEPENDENCIES) jpeg
GPICVIEW_CONF_OPTS = --enable-gtk3

$(eval $(autotools-package))
