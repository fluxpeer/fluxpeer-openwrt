#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# rpcd-plugin smoke — run INSIDE an OpenWrt container that has
# /usr/sbin/fluxpeer + /usr/libexec/rpcd/fluxpeer mounted. Asserts the rpcd plugin
# advertises its methods (`list`) and returns JSON for read methods (gracefully when
# the router is not enrolled). ash/POSIX-compatible (OpenWrt has no bash by default).
# No mesh/control needed for these read paths.
P=/usr/libexec/rpcd/fluxpeer
pass=0; fail=0
ok(){ echo "  PASS: $1"; pass=$((pass+1)); }
no(){ echo "  FAIL: $1"; fail=$((fail+1)); }

[ -x "$P" ] || { echo "FAIL: no executable rpcd plugin at $P"; exit 1; }

echo "=== rpcd 'list' ==="
L=$("$P" list 2>&1)
printf '%s' "$L" | head -c1 | grep -q '{' && ok "list is a JSON object" || no "list not JSON: $L"
for m in status join leave up down subnets advertise routes log; do
  printf '%s' "$L" | grep -q "\"$m\"" && ok "list advertises '$m'" || no "list missing '$m'"
done

echo "=== rpcd 'call status' (read; graceful when unenrolled) ==="
S=$(printf '%s' '{}' | "$P" call status 2>&1)
printf '%s' "$S" | head -c1 | grep -q '{' && ok "call status returns JSON" || no "call status not JSON: $S"

echo "=== rpcd 'call routes' / 'call subnets' (read) ==="
for m in routes subnets log; do
  R=$(printf '%s' '{}' | "$P" call "$m" 2>&1)
  printf '%s' "$R" | head -c1 | grep -q '{' && ok "call $m returns JSON" || no "call $m not JSON: $R"
done

echo "===== RESULTS: $pass pass / $fail fail ====="
[ "$fail" = 0 ]
