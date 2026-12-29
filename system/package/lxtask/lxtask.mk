LXTASK_VERSION = 0.1.12
LXTASK_SOURCE = lxtask-0.1.12.tar.xz
LXTASK_SITE = https://github.com/lxde/releases/raw/master/releases
LXTASK_LICENSE = GPL-2.0+
LXTASK_LICENSE_FILES = COPYING
LXTASK_DEPENDENCIES = host-pkgconf host-intltool libgtk3 $(TARGET_NLS_DEPENDENCIES)
LXTASK_CONF_OPTS = --enable-gtk3

$(eval $(autotools-package))
