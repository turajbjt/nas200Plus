################################################################################
#
# nas200-tools
#
################################################################################

NAS200_TOOLS_VERSION = 1.0
NAS200_TOOLS_SITE = $(NAS200_TOOLS_PKGDIR)/src
NAS200_TOOLS_SITE_METHOD = local
NAS200_TOOLS_LICENSE = GPL-2.0-only

define NAS200_TOOLS_BUILD_CMDS
	$(TARGET_MAKE_ENV) $(MAKE) -C $(@D) CC="$(TARGET_CC)" CFLAGS="$(TARGET_CFLAGS) -D_FILE_OFFSET_BITS=64 -Wall -Wextra -Werror -Wformat=2 -Wshadow -Wstrict-prototypes" LDFLAGS="$(TARGET_LDFLAGS)"
endef

define NAS200_TOOLS_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/nas200-ctl $(TARGET_DIR)/usr/bin/nas200-ctl
	$(INSTALL) -D -m 0755 $(@D)/nas200-buttond $(TARGET_DIR)/usr/sbin/nas200-buttond
	$(INSTALL) -D -m 0755 $(@D)/nas200-fand $(TARGET_DIR)/usr/sbin/nas200-fand
	$(INSTALL) -D -m 0755 $(@D)/nas200-mdnsd $(TARGET_DIR)/usr/sbin/nas200-mdnsd
	$(INSTALL) -D -m 0755 $(@D)/nas200-stream $(TARGET_DIR)/usr/sbin/nas200-stream
endef

$(eval $(generic-package))
