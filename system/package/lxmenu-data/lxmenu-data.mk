LXMENU_DATA_VERSION = 0.1.7
LXMENU_DATA_SOURCE = lxmenu-data-0.1.7.tar.xz
LXMENU_DATA_SITE = https://github.com/lxde/releases/raw/master/releases
LXMENU_DATA_LICENSE = LGPL-2.1+
LXMENU_DATA_LICENSE_FILES = COPYING
LXMENU_DATA_DEPENDENCIES = host-intltool

$(eval $(autotools-package))
