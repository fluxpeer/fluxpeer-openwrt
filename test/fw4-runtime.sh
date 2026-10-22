#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# Run only in a dedicated privileged openwrt/rootfs:aarch64_generic-23.05.5
# QA container. Requires installed fluxpeer package, ubusd, ip-full and ping.
# No control, enrollment or real mesh node is started; veths stand in for TUNs.
set -eu
[ "${FLUXPEER_FW4_DISPOSABLE:-}" = 1 ] || { echo 'disposable QA container required' >&2; exit 2; }
HELPER=/usr/libexec/fluxpeer-fw4
PROG=/usr/sbin/fluxpeer
TMP=$(mktemp -d)
cp /etc/config/firewall "$TMP/firewall"
cleanup() {
	result=$?
	trap - EXIT
	"$PROG" fw-selftest down --phys fp46wan --tun fp46 || result=1
	"$HELPER" cleanup || result=1
	ip netns delete fp46client || result=1
	ip netns delete fp46internet || result=1
	cp "$TMP/firewall" /etc/config/firewall || result=1
	fw4 reload || result=1
	rm -rf "$TMP"
	exit "$result"
}
trap cleanup EXIT
cat > /etc/config/firewall <<'UCI'
config defaults
 option input REJECT
 option output ACCEPT
 option forward REJECT
config zone 'lan'
 option name lan
 option input ACCEPT
 option output ACCEPT
 option forward REJECT
config zone 'wan'
 option name wan
 list device fp46wan
 option input REJECT
 option output ACCEPT
 option forward REJECT
 option masq 0
UCI
# The WAN peer has no route to 198.18.0.0/24: successful ping proves NAT too.
ip netns add fp46client
ip netns add fp46internet
ip link add fp46 type veth peer name client
ip link set client netns fp46client
ip addr add 198.18.0.1/24 dev fp46
ip link set fp46 up
ip netns exec fp46client ip link set lo up
ip netns exec fp46client ip addr add 198.18.0.2/24 dev client
ip netns exec fp46client ip link set client up
ip netns exec fp46client ip route add default via 198.18.0.1
ip link add fp46wan type veth peer name internet
ip link set internet netns fp46internet
ip addr add 192.0.2.1/24 dev fp46wan
ip link set fp46wan up
ip netns exec fp46internet ip link set lo up
ip netns exec fp46internet ip addr add 192.0.2.2/24 dev internet
ip netns exec fp46internet ip link set internet up
mkdir "$TMP/config"
printf '%s\n' '{"tun_name":"fp46"}' > "$TMP/config/fp46.json"
"$HELPER" prepare "$TMP/config"
if ip netns exec fp46client ping -c 1 -W 2 192.0.2.2; then
 echo 'FAIL: default split provider forwarded to WAN' >&2; exit 1
fi
"$PROG" fw-selftest detect
"$PROG" fw-selftest up --phys fp46wan --tun fp46 --overlay-cidr 198.18.0.0/24
ip netns exec fp46client ping -c 2 -W 2 192.0.2.2
fw4 reload
ip netns exec fp46client ping -c 2 -W 2 192.0.2.2
nft list ruleset
"$PROG" fw-selftest down --phys fp46wan --tun fp46
"$HELPER" cleanup
if uci -q show firewall | grep -q '^firewall.fluxpeer'; then
 echo 'FAIL: UCI residue' >&2; exit 1
fi
if nft list tables | grep -q 'fluxpeer_66703436'; then
 echo 'FAIL: per-interface NAT residue' >&2; exit 1
fi
[ ! -e /run/fluxpeer-firewall/fluxpeer_66703436.lease ]
echo 'PASS: fw4 default rejection, scoped NAT, reload survival and cleanup'
