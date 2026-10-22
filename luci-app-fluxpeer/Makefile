# SPDX-License-Identifier: BSD-3-Clause
include $(TOPDIR)/rules.mk

LUCI_TITLE:=fluxpeer mesh subnet router
LUCI_DEPENDS:=+luci-base +fluxpeer
LUCI_PKGARCH:=all

PKG_NAME:=luci-app-fluxpeer
PKG_RELEASE:=1
PKG_LICENSE:=BSD-3-Clause
PKG_MAINTAINER:=fluxpeer

define Package/luci-app-fluxpeer/postinst
#!/bin/sh
root="$${IPKG_INSTROOT:-}"
find \
	"$${root}/usr/share/luci" \
	"$${root}/usr/share/rpcd" \
	"$${root}/www/luci-static/resources/view/fluxpeer" \
	-name '._*' -exec rm -rf {} + 2>/dev/null || true

if [ -z "$$root" ] && [ -x /etc/init.d/rpcd ]; then
	/etc/init.d/rpcd reload >/dev/null 2>&1 || /etc/init.d/rpcd restart >/dev/null 2>&1 || true
fi

exit 0
endef

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
