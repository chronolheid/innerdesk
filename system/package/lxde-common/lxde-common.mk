LXDE_COMMON_VERSION = 0.99.4
LXDE_COMMON_SOURCE = lxde-common-0.99.4.tar.xz
LXDE_COMMON_SITE = https://github.com/lxde/releases/raw/master/releases
LXDE_COMMON_LICENSE = GPL-2.0+
LXDE_COMMON_LICENSE_FILES = COPYING
LXDE_COMMON_DEPENDENCIES = host-pkgconf host-intltool $(TARGET_NLS_DEPENDENCIES)
LXDE_COMMON_CONF_OPTS = --with-xsession-path=/usr/share/xsessions

$(eval $(autotools-package))
