LXDE_ICON_THEME_VERSION = 0.5.2
LXDE_ICON_THEME_SOURCE = lxde-icon-theme-0.5.2.tar.xz
LXDE_ICON_THEME_SITE = https://github.com/lxde/releases/raw/master/releases
LXDE_ICON_THEME_LICENSE = LGPL-3.0
LXDE_ICON_THEME_LICENSE_FILES = COPYING
LXDE_ICON_THEME_DEPENDENCIES = 

$(eval $(autotools-package))
