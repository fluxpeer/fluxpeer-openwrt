#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# hotplug + sysupgrade-persistence acceptance (POSIX/ash). No real netifd needed —
# stubs /etc/init.d via PATH-free direct call.
ROOT="${OWRT_ROOT:-$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)}"
HP="$ROOT/files/etc/hotplug.d/iface/90-fluxpeer"
KEEP="$ROOT/files/lib/upgrade/keep.d/fluxpeer"
MK="$ROOT/package/fluxpeer/Makefile"
pass=0; fail=0
ok(){ echo "  PASS: $1"; pass=$((pass+1)); }
no(){ echo "  FAIL: $1"; fail=$((fail+1)); }

[ -f "$HP" ] && ok "hotplug script present" || no "no hotplug script $HP"
[ -f "$HP" ] && { sh -n "$HP" 2>/dev/null && ok "hotplug sh -n ok" || no "hotplug sh -n FAIL"; }
[ -f "$KEEP" ] && grep -q "/etc/fluxpeer" "$KEEP" && ok "keep.d lists /etc/fluxpeer (sysupgrade persists node config)" || no "keep.d missing /etc/fluxpeer"
grep -q "conffiles" "$MK" 2>/dev/null && grep -q "/etc/config/fluxpeer" "$MK" 2>/dev/null && ok "Makefile declares /etc/config/fluxpeer conffile" || no "Makefile missing conffiles/etc/config/fluxpeer"

# Behavior: simulate hotplug. Stub init.d to a temp that records calls; make the hotplug
# script call it. Since the script hardcodes /etc/init.d/fluxpeer, we run in a fake root.
if [ -f "$HP" ]; then
  TMP="$(mktemp -d)"; mkdir -p "$TMP/etc/init.d" "$TMP/sbin"
  printf '#!/bin/sh\necho "INITD $1" >> "%s/calls"\n' "$TMP" > "$TMP/etc/init.d/fluxpeer"; chmod +x "$TMP/etc/init.d/fluxpeer"
  # uci stub: report enabled=1
  printf '#!/bin/sh\n[ "$3" = "fluxpeer.main.enabled" ] && echo 1 || echo ""\n' > "$TMP/sbin/uci"; chmod +x "$TMP/sbin/uci"
  : > "$TMP/calls"
  # Run the hotplug script with a doctored PATH + a chroot-like prefix is hard; instead
  # we copy the script and rewrite the absolute init.d path to the temp one for the test.
  sed "s#/etc/init.d/fluxpeer#$TMP/etc/init.d/fluxpeer#g; s#\buci\b#$TMP/sbin/uci#g" "$HP" > "$TMP/hp.sh"
  ACTION=ifup INTERFACE=wan sh "$TMP/hp.sh" 2>/dev/null
  if grep -qE "INITD (reload|restart)" "$TMP/calls" 2>/dev/null; then ok "ifup(enabled) triggers reload/restart"; else no "ifup did not trigger reload (calls: $(cat "$TMP/calls" 2>/dev/null))"; fi
  rm -rf "$TMP"
fi

echo "===== RESULTS: $pass pass / $fail fail ====="
[ "$fail" = 0 ]
