L3AFPAD_VERSION = 0.8.18.1.11
L3AFPAD_SOURCE = v$(L3AFPAD_VERSION).tar.gz
L3AFPAD_SITE = https://github.com/stevenhoneyman/l3afpad/archive/refs/tags
L3AFPAD_LICENSE = GPL-2.0+
L3AFPAD_LICENSE_FILES = COPYING
L3AFPAD_DEPENDENCIES = host-pkgconf host-intltool libgtk3 $(TARGET_NLS_DEPENDENCIES)
L3AFPAD_AUTORECONF = YES

$(eval $(autotools-package))
