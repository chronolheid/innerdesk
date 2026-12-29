# The fork from ../../agent, already built by agent/build.sh: Buildroot itself has no network for bun. MIT, the license lies next to it.
OPENCODE_VERSION = 2.7.0-host
OPENCODE_SITE = $(INNERDESK_AGENT)
OPENCODE_SITE_METHOD = local
OPENCODE_LICENSE = MIT
OPENCODE_LICENSE_FILES = LICENSE

define OPENCODE_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/opencode $(TARGET_DIR)/usr/bin/opencode
	$(INSTALL) -D -m 0644 $(@D)/LICENSE $(TARGET_DIR)/usr/share/licenses/opencode/LICENSE
endef

$(eval $(generic-package))
