# Готовая программа из выпуска авторов, без правок. Лежит под MIT, лицензия рядом.
OPENCODE_VERSION = 2.7.0
OPENCODE_SOURCE = opencode-linux-x64.tar.gz
OPENCODE_SITE = https://github.com/anomalyco/opencode/releases/download/v$(OPENCODE_VERSION)
OPENCODE_STRIP_COMPONENTS = 0
OPENCODE_LICENSE = MIT

define OPENCODE_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/opencode $(TARGET_DIR)/usr/bin/opencode
	$(INSTALL) -D -m 0644 $(OPENCODE_PKGDIR)/LICENSE $(TARGET_DIR)/usr/share/licenses/opencode/LICENSE
endef

$(eval $(generic-package))
