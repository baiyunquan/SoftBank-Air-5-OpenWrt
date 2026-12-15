# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
PKG_NAME:=ckb01-modem
PKG_RELEASE:=13
PKG_LICENSE:=GPL-2.0-only
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)
PKG_BUILD_DEPENDS:=libqmi libqrtr-glib libjson-c
include $(INCLUDE_DIR)/package.mk

define Package/ckb01-modem
  SECTION:=net
  CATEGORY:=Network
  TITLE:=Air 5 SDX55 native control, SMS and cellular data
  DEPENDS:=+libubus +libubox +libblobmsg-json +libsqlite3 +libqmi +libqrtr-glib +libjson-c +qmi-utils +kmod-rmnet +ip-full +jsonfilter +uhttpd +coreutils-timeout
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)/src $(PKG_BUILD_DIR)/console
	$(CP) ./src/* $(PKG_BUILD_DIR)/src/
	$(CP) ./console/* $(PKG_BUILD_DIR)/console/
endef

define Build/Compile
	$(TARGET_CC) $(TARGET_CFLAGS) -std=c11 -D_GNU_SOURCE -Wall -Wextra \
		$(TARGET_CPPFLAGS) `$(STAGING_DIR_HOST)/bin/pkg-config --cflags qmi-glib qrtr-glib json-c` \
		$(PKG_BUILD_DIR)/src/*.c -o $(PKG_BUILD_DIR)/ckb01-modem $(TARGET_LDFLAGS) \
		`$(STAGING_DIR_HOST)/bin/pkg-config --libs qmi-glib qrtr-glib json-c`
	$(TARGET_CC) $(TARGET_CFLAGS) -std=c11 -D_GNU_SOURCE -Wall -Wextra \
		-I$(PKG_BUILD_DIR)/src -I$(PKG_BUILD_DIR)/console $(TARGET_CPPFLAGS) \
		`$(STAGING_DIR_HOST)/bin/pkg-config --cflags qmi-glib qrtr-glib gio-unix-2.0 json-c sqlite3` \
		$(addprefix $(PKG_BUILD_DIR)/console/,daemon.c qmi.c sms.c store.c wire.c metrics.c vendor/pdu.c vendor/ucs2_to_utf8.c) \
		$(addprefix $(PKG_BUILD_DIR)/src/,codec.c discovery.c transport.c) \
		-o $(PKG_BUILD_DIR)/ckb01-modemd $(TARGET_LDFLAGS) \
		`$(STAGING_DIR_HOST)/bin/pkg-config --libs qmi-glib qrtr-glib gio-unix-2.0 json-c sqlite3` \
		-lubus -lubox -lblobmsg_json
endef

define Package/ckb01-modem/conffiles
/etc/ckb01-modem/
/etc/config/ckb01-console
endef

define Package/ckb01-modem/install
	$(INSTALL_DIR) $(1)/usr/sbin $(1)/lib/netifd/proto $(1)/etc/init.d $(1)/etc/rc.d $(1)/usr/share/ckb01-modem/heartbeat
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/ckb01-modem $(PKG_BUILD_DIR)/ckb01-modemd $(1)/usr/sbin/
	$(INSTALL_DIR) $(1)/etc/ckb01-modem $(1)/etc/config $(1)/lib/upgrade/keep.d
	chmod 0700 $(1)/etc/ckb01-modem
	$(INSTALL_CONF) ./files/ckb01-console.config $(1)/etc/config/ckb01-console
	$(INSTALL_BIN) ./files/ckb01-console-init $(1)/etc/init.d/ckb01-console
	$(INSTALL_DATA) ./files/ckb01-console.keep $(1)/lib/upgrade/keep.d/ckb01-console
	$(INSTALL_BIN) ./files/ckb01-sms-backup $(1)/usr/sbin/
	$(LN) ../init.d/ckb01-console $(1)/etc/rc.d/S99ckb01-console
	$(INSTALL_BIN) ./files/ckb01_qmi.sh $(1)/lib/netifd/proto/
	$(INSTALL_BIN) ./files/ckb01-update $(1)/lib/netifd/
	$(INSTALL_BIN) ./files/ckb01-session $(1)/usr/sbin/
	$(INSTALL_BIN) ./files/ckb01-radio-init $(1)/etc/init.d/ckb01-radio
	$(LN) ../init.d/ckb01-radio $(1)/etc/rc.d/S98ckb01-radio
	$(INSTALL_BIN) ./files/ckb01-n78-test $(1)/usr/sbin/
	$(INSTALL_BIN) ./files/ckb01-modem-init $(1)/etc/init.d/ckb01-modem
	$(INSTALL_BIN) ./files/ckb01-heartbeat-init $(1)/etc/init.d/ckb01-heartbeat
	$(INSTALL_DATA) ./files/heartbeat-index.html $(1)/usr/share/ckb01-modem/heartbeat/index.html
	$(LN) ../init.d/ckb01-heartbeat $(1)/etc/rc.d/S14ckb01-heartbeat
	$(INSTALL_BIN) ./files/ckb01-modem-wait $(1)/usr/sbin/
	$(INSTALL_BIN) ./files/ckb01-mhi-debug $(1)/usr/sbin/
	$(LN) ../init.d/ckb01-modem $(1)/etc/rc.d/S96ckb01-modem
	$(CP) ./files/endpoint-evidence.json $(1)/usr/share/ckb01-modem/
	$(CP) ./files/mbn-sha256.json $(1)/usr/share/ckb01-modem/
endef
$(eval $(call BuildPackage,ckb01-modem))
