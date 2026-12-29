LXPANEL_GAUGE_VERSION = 1
LXPANEL_GAUGE_SITE = $(BR2_EXTERNAL_INNERDESK_PATH)/package/lxpanel-gauge/src
LXPANEL_GAUGE_SITE_METHOD = local
LXPANEL_GAUGE_LICENSE = GPL-2.0+
LXPANEL_GAUGE_DEPENDENCIES = host-pkgconf lxpanel libgtk3 libfm

define LXPANEL_GAUGE_BUILD_CMDS
	$(TARGET_CC) $(TARGET_CFLAGS) -Wall -shared -fPIC -o $(@D)/gauge.so $(@D)/gauge.c `$(PKG_CONFIG_HOST_BINARY) --cflags --libs gtk+-3.0 libfm-gtk3` $(TARGET_LDFLAGS)
endef

define LXPANEL_GAUGE_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/gauge.so $(TARGET_DIR)/usr/lib/lxpanel/plugins/gauge.so
endef

$(eval $(generic-package))
