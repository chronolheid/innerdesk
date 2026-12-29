LIBWNCK3_VERSION = 43.2
LIBWNCK3_SOURCE = libwnck-43.2.tar.xz
LIBWNCK3_SITE = https://download.gnome.org/sources/libwnck/43
LIBWNCK3_LICENSE = LGPL-2.0+
LIBWNCK3_LICENSE_FILES = COPYING
LIBWNCK3_INSTALL_STAGING = YES
LIBWNCK3_DEPENDENCIES = host-pkgconf libgtk3 xlib_libXres $(TARGET_NLS_DEPENDENCIES)
LIBWNCK3_CONF_OPTS = -Dintrospection=disabled -Dinstall_tools=false -Dstartup_notification=disabled -Dgtk_doc=false

$(eval $(meson-package))
