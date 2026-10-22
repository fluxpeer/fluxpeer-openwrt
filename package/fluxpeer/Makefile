# SPDX-License-Identifier: BSD-3-Clause
include $(TOPDIR)/rules.mk

PKG_NAME:=fluxpeer
PKG_RELEASE:=1
PKG_LICENSE:=BSD-3-Clause
PKG_MAINTAINER:=fluxpeer
PKG_BUILD_DIR:=$(BUILD_DIR)/$(PKG_NAME)-$(PKG_RELEASE)

FLUXPEER_OPENWRT_DIR:=$(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
FLUXPEER_FILES_DIR:=$(FLUXPEER_OPENWRT_DIR)/files
FLUXPEER_PREBUILT?=$(FLUXPEER_BINARY)
ifeq ($(strip $(FLUXPEER_PREBUILT)),)
  FLUXPEER_PREBUILT:=$(FLUXPEER_OPENWRT_DIR)/dist/fluxpeer
endif

include $(INCLUDE_DIR)/package.mk

define Package/fluxpeer
  SECTION:=net
  CATEGORY:=Network
  TITLE:=fluxpeer mesh VPN router package
  DEPENDS:=+kmod-tun +firewall4 +flock +jsonfilter +nftables +kmod-nft-nat +rpcd +uci +ubus +ubusd +ca-bundle
endef

define Package/fluxpeer/description
OpenWrt package for the prebuilt fluxpeer CLI, procd service, UCI defaults,
and rpcd backend used by the router UI.
endef

define Package/fluxpeer/conffiles
/etc/config/fluxpeer
endef

define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)
endef

define Build/Compile
	[ -n "$(FLUXPEER_PREBUILT)" ] || { echo "set FLUXPEER_PREBUILT=/path/to/fluxpeer"; exit 1; }
	[ -f "$(FLUXPEER_PREBUILT)" ] || { echo "missing prebuilt fluxpeer binary: $(FLUXPEER_PREBUILT)"; exit 1; }
endef

define Package/fluxpeer/postinst
#!/bin/sh
root="$${IPKG_INSTROOT:-}"

chmod 0600 "$$root/etc/config/fluxpeer" 2>/dev/null || true

if [ -z "$$root" ]; then
	if [ -x /etc/uci-defaults/80-fluxpeer ]; then
		/bin/sh /etc/uci-defaults/80-fluxpeer || exit 1
	fi
	if [ -x /etc/init.d/rpcd ]; then
		/etc/init.d/rpcd reload >/dev/null 2>&1 || /etc/init.d/rpcd restart >/dev/null 2>&1 || true
	fi
fi

exit 0
endef

define Package/fluxpeer/prerm
#!/bin/sh
root="$${IPKG_INSTROOT:-}"

if [ -z "$$root" ] && [ -x /etc/init.d/fluxpeer ]; then
	/etc/init.d/fluxpeer stop || exit 1
	/usr/libexec/fluxpeer-fw4 cleanup || exit 1
	/etc/init.d/fluxpeer disable >/dev/null 2>&1 || true
fi

exit 0
endef

define Package/fluxpeer/install
	$(INSTALL_DIR) $(1)/usr/sbin
	$(INSTALL_BIN) $(FLUXPEER_PREBUILT) $(1)/usr/sbin/fluxpeer
	$(INSTALL_DIR) $(1)/etc/init.d
	$(INSTALL_BIN) $(FLUXPEER_FILES_DIR)/etc/init.d/fluxpeer $(1)/etc/init.d/fluxpeer
	$(INSTALL_DIR) $(1)/etc/config
	$(INSTALL_CONF) $(FLUXPEER_FILES_DIR)/etc/config/fluxpeer $(1)/etc/config/fluxpeer
	$(INSTALL_DIR) $(1)/etc/uci-defaults
	$(INSTALL_BIN) $(FLUXPEER_FILES_DIR)/etc/uci-defaults/80-fluxpeer $(1)/etc/uci-defaults/80-fluxpeer
	$(INSTALL_DIR) $(1)/etc/hotplug.d/iface
	$(INSTALL_BIN) $(FLUXPEER_FILES_DIR)/etc/hotplug.d/iface/90-fluxpeer $(1)/etc/hotplug.d/iface/90-fluxpeer
	$(INSTALL_DIR) $(1)/lib/upgrade/keep.d
	$(INSTALL_DATA) $(FLUXPEER_FILES_DIR)/lib/upgrade/keep.d/fluxpeer $(1)/lib/upgrade/keep.d/fluxpeer
	$(INSTALL_DIR) $(1)/usr/libexec
	$(INSTALL_BIN) $(FLUXPEER_FILES_DIR)/usr/libexec/fluxpeer-fw4 $(1)/usr/libexec/fluxpeer-fw4
	$(INSTALL_DIR) $(1)/usr/libexec/rpcd
	$(INSTALL_BIN) $(FLUXPEER_FILES_DIR)/usr/libexec/rpcd/fluxpeer $(1)/usr/libexec/rpcd/fluxpeer
	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) $(FLUXPEER_FILES_DIR)/usr/share/rpcd/acl.d/fluxpeer.json $(1)/usr/share/rpcd/acl.d/fluxpeer.json
endef

$(eval $(call BuildPackage,fluxpeer))
