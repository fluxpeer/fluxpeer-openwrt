#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# LuCI app static acceptance — runnable without a booted OpenWrt (real browser
# render is deferred to a Lima/uhttpd pass). Checks: JS views parse (node --check;
# LuCI's `'require x'` lines are valid string-literal statements), the views call the
# fluxpeer rpcd methods, menu/acl JSON are valid, and no legacy brand residue.
# Requires node.
set -u
ROOT="${LUCI_ROOT:-$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)/luci-app-fluxpeer}"
pass=0; fail=0
ok(){ echo "  PASS: $1"; pass=$((pass+1)); }
no(){ echo "  FAIL: $1"; fail=$((fail+1)); }

[ -d "$ROOT" ] || { echo "FAIL: no luci app dir at $ROOT"; exit 1; }

echo "=== JS views parse (node --check) ==="
js_found=0
while IFS= read -r f; do
  js_found=1
  if node --check "$f" 2>/dev/null; then ok "parse $(basename "$f")"; else no "parse FAILED $(basename "$f")"; node --check "$f" 2>&1 | head -3 | sed 's/^/      /'; fi
done < <(find "$ROOT/htdocs" -name '*.js' 2>/dev/null)
[ "$js_found" = 1 ] && ok "found JS views" || no "no JS views under htdocs"

echo "=== views call fluxpeer rpcd methods ==="
ALLJS="$(cat $(find "$ROOT/htdocs" -name '*.js') 2>/dev/null)"
echo "$ALLJS" | grep -q "object: *'fluxpeer'" && ok "rpc targets object 'fluxpeer'" || no "no rpc.declare object:'fluxpeer'"
for m in status join routes; do echo "$ALLJS" | grep -q "method: *'$m'" && ok "view uses method '$m'" || no "view missing method '$m'"; done

echo "=== menu + acl JSON valid ==="
for j in $(find "$ROOT/root" -name '*.json' 2>/dev/null); do
  python3 -c "import json,sys;json.load(open('$j'))" 2>/dev/null && ok "valid JSON $(basename "$j")" || no "invalid JSON $j"
done
find "$ROOT/root/usr/share/luci/menu.d" -name '*.json' 2>/dev/null | grep -q . && ok "menu.d present" || no "no menu.d entry"
find "$ROOT/root/usr/share/rpcd/acl.d" -name '*.json' 2>/dev/null | grep -q . && ok "acl.d present" || no "no acl.d entry"

echo "=== no legacy brand residue ==="
if grep -rinE 'cukeflux|cuke168' "$ROOT" >/dev/null 2>&1; then no "legacy brand residue found"; grep -rinE 'cukeflux|cuke168' "$ROOT" | head -3 | sed 's/^/      /'; else ok "no legacy brand residue"; fi

echo "===== RESULTS: $pass pass / $fail fail ====="
[ "$fail" = 0 ]
