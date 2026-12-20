# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/kernel.mk
PKG_NAME:=ckb01-kernel-btf
PKG_VERSION:=$(LINUX_VERSION)
PKG_RELEASE:=1
PKG_LICENSE:=GPL-2.0-only
include $(INCLUDE_DIR)/package.mk

define Package/ckb01-kernel-btf
  SECTION:=kernel
  CATEGORY:=Kernel modules
  TITLE:=CKB01 built-in kernel BTF provider
  DEPENDS:=@KERNEL_DEBUG_INFO_BTF +kernel
  PROVIDES:=vmlinux-btf
endef

define Build/Compile
endef

define Package/ckb01-kernel-btf/install
	$(INSTALL_DIR) $(1)/usr/share/ckb01-daede
	echo 'BTF is provided by this firmware kernel at /sys/kernel/btf/vmlinux; do not install detached BTF from another kernel.' >$(1)/usr/share/ckb01-daede/kernel-btf.txt
endef
$(eval $(call BuildPackage,ckb01-kernel-btf))
