#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# Validate archive installation only, with dependency metadata fixtures (not a router).
set -eu
RELEASE=${1:?usage: opkg-smoke.sh release-directory}
: "${FLUXPEER_OPENWRT_ROOTFS:?Set to an extracted OpenWrt aarch64 rootfs with opkg}"
RELEASE=$(CDPATH= cd -- "$RELEASE" && pwd)
python3 "$(dirname -- "$0")/verify-release.py" "$RELEASE"
podman run --rm --network=none --read-only --cap-drop=all --security-opt=no-new-privileges \
	--tmpfs /tmp:rw,nosuid,mode=1777,size=128m -v "$RELEASE:/feed:ro" \
	--rootfs "$FLUXPEER_OPENWRT_ROOTFS" /bin/sh -ec '
for arch in aarch64_generic mipsel_24kc; do
 root=/tmp/$arch
 mkdir -p "$root/var/lock" "$root/usr/lib/opkg/info"
 for package in kmod-tun firewall4 flock jsonfilter nftables kmod-nft-nat rpcd uci ubus ubusd ca-bundle luci-base; do
  touch "$root/usr/lib/opkg/info/$package.list"
  printf "Package: %s\nVersion: 1\nArchitecture: all\nStatus: install ok installed\n\n" "$package"
 done > "$root/usr/lib/opkg/status"
 opkg --offline-root "$root" --add-arch "$arch:10" --add-arch all:1 install /feed/$arch/*.ipk
 test -x "$root/usr/sbin/fluxpeer"
 test -f "$root/www/luci-static/resources/view/fluxpeer/overview.js"
 permissions=$(ls -l "$root/etc/config/fluxpeer")
 case "$permissions" in -rw-------*) ;; *) echo "wrong config permissions" >&2; exit 1;; esac
 echo "PASS: $arch archive installation with dependency metadata fixtures"
done
'
