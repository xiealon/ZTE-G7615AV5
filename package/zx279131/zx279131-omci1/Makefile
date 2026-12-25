# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/kernel.mk

PKG_NAME:=zx279131-omci1
PKG_VERSION:=1.0.0
PKG_RELEASE:=2
PKG_LICENSE:=GPL-2.0-only
PKG_FILE_DEPENDS:=$(CURDIR)/src

PKG_BUILD_DIR:=$(KERNEL_BUILD_DIR)/$(PKG_NAME)

include $(INCLUDE_DIR)/package.mk

define KernelPackage/zx279131-omci1
  SUBMENU:=Network Devices
  TITLE:=ZTE ZX279131 OMCI helper
  DEPENDS:=@TARGET_zx279131 +kmod-zx279131-pon
  FILES:=$(PKG_BUILD_DIR)/omci1.ko
endef

define KernelPackage/zx279131-omci1/description
  Out-of-tree OMCI helper for the standalone ZTE ZX279131 XPON driver.
  It handles MIB upload and T-CONT/GEM configuration after O5 and is
  loaded on demand by /etc/init.d/zx279131-pon with runtime identity
  and OMCI integrity key parameters.
endef

define Build/Prepare
	rm -rf $(PKG_BUILD_DIR)
	mkdir -p $(PKG_BUILD_DIR)
	$(CP) ./src/* $(PKG_BUILD_DIR)/
endef

define Build/Compile
	$(KERNEL_MAKE) M=$(PKG_BUILD_DIR) modules
endef

$(eval $(call KernelPackage,zx279131-omci1))
