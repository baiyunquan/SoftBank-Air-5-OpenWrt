# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=luci-app-ckb01-modem
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only

include $(INCLUDE_DIR)/package.mk

define Package/luci-app-ckb01-modem
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=3. Applications
  TITLE:=LuCI control panel for the CKB01 SDX55 modem
  DEPENDS:=+luci-base +rpcd-mod-file +ckb01-modem
endef

define Package/luci-app-ckb01-modem/description
  LuCI status and controlled operations for the OPPO CKB01 SDX55
  QMI/QRTR modem. Actions are allow-listed and use the existing
  ckb01-modem transport and recovery safeguards.
endef

define Package/luci-app-ckb01-modem/install
	$(INSTALL_DIR) $(1)/usr/libexec
	$(INSTALL_BIN) ./files/ckb01-modem-luci $(1)/usr/libexec/
	$(INSTALL_DIR) $(1)/www/luci-static/resources/view/ckb01
	$(INSTALL_DATA) ./htdocs/luci-static/resources/view/ckb01/modem.js $(1)/www/luci-static/resources/view/ckb01/
	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) ./root/usr/share/luci/menu.d/luci-app-ckb01-modem.json $(1)/usr/share/luci/menu.d/
	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) ./root/usr/share/rpcd/acl.d/luci-app-ckb01-modem.json $(1)/usr/share/rpcd/acl.d/
endef

$(eval $(call BuildPackage,luci-app-ckb01-modem))
