#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Read-only OpenWrt 23.05.5 shell compatibility; no nodes or real firewall.
Set FLUXPEER_BUSYBOX_ROOTFS to an extracted image if Podman overlay is unavailable.
Service/fw4/CLI and util-linux flock are fixtures; UCI/jsonfilter and applets are real.
Set FLUXPEER_BUSYBOX_FLOCK to a verified aarch64 util-linux-flock for real lock tests.
"""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
IMAGE = 'docker.io/openwrt/rootfs@sha256:f039e07870639d6f6eaf685df286f1130942acfd38cba333be5eaba65a173d74'


class BusyBox(unittest.TestCase):
    def test_router_scripts_on_default_applets(self):
        with tempfile.TemporaryDirectory(prefix='fluxpeer-busybox-') as temporary:
            fixture = Path(temporary)
            replacements = {
                '/var/lock': '/tmp/router/lock', '/var/run': '/tmp/router/run',
                '/etc/config/fluxpeer': '/tmp/router/config/fluxpeer',
                '/etc/fluxpeer': '/tmp/router/members',
                '/etc/init.d/rpcd': '/fixture/service',
                '/etc/init.d/fluxpeer': '/fixture/service',
                '/usr/libexec/fluxpeer-fw4': '/fixture/helper',
                '/usr/sbin/fluxpeer': '/fixture/fluxpeer',
                '/etc/uci-defaults/80-fluxpeer': '/fixture/defaults',
                '/lib/functions.sh': '/fixture/functions',
                '/usr/share/luci': '/tmp/router/luci',
                '/usr/share/rpcd': '/tmp/router/rpcd',
                '/www/luci-static/resources/view/fluxpeer': '/tmp/router/views',
            }
            def write(name, content):
                for old, new in replacements.items(): content = content.replace(old, new)
                (fixture/name).write_text(content)
                (fixture/name).chmod(0o755)
            for name, source in [('helper','files/usr/libexec/fluxpeer-fw4'),
                                 ('defaults','files/etc/uci-defaults/80-fluxpeer'),
                                 ('init','files/etc/init.d/fluxpeer'),
                                 ('hotplug','files/etc/hotplug.d/iface/90-fluxpeer'),
                                 ('rpc','files/usr/libexec/rpcd/fluxpeer')]:
                write(name,(ROOT/source).read_text())
            makefiles = [('core','package/fluxpeer/Makefile','fluxpeer'),
                         ('luci','luci-app-fluxpeer/Makefile','luci-app-fluxpeer')]
            for label, file, package in makefiles:
                source = (ROOT/file).read_text()
                for action in ['postinst','prerm']:
                    match = re.search('define Package/'+package+'/'+action+r'\n(.*?)\nendef',source,re.S)
                    if match: write(label+'-'+action,match[1].replace('$$','$'))
            write('service', '#!/bin/sh\necho "$*" >> /tmp/router/service-calls\n')
            write('fluxpeer', '''#!/bin/sh
printf '%s\n' "$*" >> /tmp/router/cli-calls
case "$*" in
 'node member status'*) echo '{"ok":true,"status":[]}' ;;
 'node routes'*) echo '{"ok":true,"routes":[]}' ;;
 *) echo '{"ok":true}' ;;
esac
''')
            write('fw4', '''#!/bin/sh
printf '%s\n' "$*" >> /tmp/router/fw4-calls
[ ! -f /tmp/router/fail-fw4 ] && [ -f /tmp/router/run/fw4.state ]
''')
            # Only the explicitly declared util-linux dependency is substituted.
            # BusyBox flock lacks -w; verify the requested flags, then use real locking.
            write('flock', '''#!/bin/sh
[ "$1" = -w ] && [ "$2" = 10 ] && [ "$3" = 9 ] || exit 99
exec /usr/bin/flock 9
''')
            if os.environ.get('FLUXPEER_BUSYBOX_FLOCK'):
                (fixture/'flock').write_bytes(Path(os.environ['FLUXPEER_BUSYBOX_FLOCK']).read_bytes())
            write('uci', '#!/bin/sh\nexec /sbin/uci -c /tmp/router/config -P /tmp/router/uci "$@"\n')
            write('functions', '''config_load() { :; }
config_get() { value=$(uci -q get "fluxpeer.$2.$3") || value=$4; eval "$1=\\"\\$value\\""; }
config_get_bool() { config_get "$@"; }
procd_open_instance() { :; }
procd_close_instance() { :; }
procd_set_param() { echo "$*" >> /tmp/router/procd-calls; }
procd_add_reload_trigger() { :; }
''')
            # Independently computed byte hex, matching core instance()'s hex::encode.
            names = ['fp0','fp1','fp-0','fp_0','A_Z-09','a'*15,'0123456789abcde']
            names += list('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_')
            helper = (ROOT/'files/usr/libexec/fluxpeer-fw4').read_text()
            functions = helper[helper.index('valid_iface()'):helper.index('require_zone()')]
            vectors = '\n'.join('test "$(id_for '+name+')" = '+name.encode('ascii').hex() for name in names)
            write('hex', '#!/bin/sh\nset -eu\nPATH=/nonexistent\n'+functions+vectors+'\n')
            write('run', RUN)
            command = ['podman','run','--rm','--pull=never','--network=none','--read-only',
                       '--cap-drop=all','--security-opt=no-new-privileges',
                       '--tmpfs','/tmp:rw,nosuid,mode=1777,size=32m',
                       '-v',str(fixture)+':/fixture:ro']
            rootfs = os.environ.get('FLUXPEER_BUSYBOX_ROOTFS')
            command += ['--rootfs',rootfs] if rootfs else [IMAGE]
            result = subprocess.run(command+['/bin/sh','/fixture/run'],capture_output=True,text=True,timeout=60)
            print(result.stdout, end='')
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertNotIn('not found',result.stderr)


RUN = r'''#!/bin/sh
set -eu
# No host tool can leak into this PATH. /fixture holds declared dependency shims.
PATH=/fixture:/usr/sbin:/usr/bin:/sbin:/bin
export PATH
! command -v od
for command in awk cat chmod find head logger mkdir rm rmdir sed tail touch; do
 path=$(command -v "$command")
 [ "$(readlink "$path")" = ../../bin/busybox ] || [ "$(readlink "$path")" = busybox ]
done
/bin/sh /fixture/hex
echo 'PASS: 70 ASCII interface IDs match byte hex with an empty external PATH'
mkdir -p /tmp/router/config /tmp/router/members /tmp/router/uci
cat > /tmp/router/config/firewall <<'EOF'
config zone 'lan'
 option name 'lan'
config zone 'wan'
 option name 'wan'
EOF
cat > /tmp/router/config/fluxpeer <<'EOF'
config fluxpeer 'main'
 option enabled '0'
EOF
# Fresh postinst: no runtime dirs or running firewall, no implicit fw4 start.
/bin/sh /fixture/core-postinst
test -d /tmp/router/lock && test -d /tmp/router/run
test ! -e /tmp/router/fw4-calls
test ! -e /tmp/router/run/fluxpeer-fw4.ready
# Existing enabled configuration must also defer until firewall startup.
uci set fluxpeer.main.enabled=1
: > /tmp/router/service-calls
/bin/sh /fixture/defaults
! grep -q restart /tmp/router/service-calls
# Service start fails visibly while firewall is unavailable; no ready gate.
if /bin/sh -c '. /fixture/init; start_service; :; service_started'; then exit 1; fi
test ! -e /tmp/router/run/fluxpeer-fw4.ready
echo 'PASS: fresh installation creates runtime dirs and defers unloaded fw4'
printf '{"tun_name":"fp-0"}\n' > /tmp/router/members/fp-0.json
printf '{"tun_name":"fp_0"}\n' > /tmp/router/members/fp_0.json
touch /tmp/router/run/fw4.state
/bin/sh -c '. /fixture/init; start_service; service_started; service_triggers'
test -f /tmp/router/run/fluxpeer-fw4.ready
test "$(uci get firewall.fluxpeer_block_66702d30.enabled)" = 1
test "$(uci get firewall.fluxpeer_block_66705f30.enabled)" = 1
/fixture/helper exit-up fp-0
test "$(uci get firewall.fluxpeer_block_66702d30.enabled)" = 0
test "$(uci get firewall.fluxpeer_block_66705f30.enabled)" = 1
/fixture/helper exit-down fp-0
/fixture/helper forget fp_0
! uci -q get firewall.fluxpeer_block_66705f30
# Loaded firewall failures must never be turned into successful cleanup/install.
touch /tmp/router/fail-fw4
if /fixture/helper cleanup; then exit 1; fi
uci set fluxpeer.main.enabled=0
if /bin/sh /fixture/core-postinst; then exit 1; fi
rm /tmp/router/fail-fw4
/fixture/helper cleanup
echo 'PASS: actual UCI/jsonfilter and BusyBox helper lifecycle; reload errors visible'
printf 'fixture log\n' > /tmp/router/members/fp-0.log
/bin/sh /fixture/rpc list | jsonfilter -e '@.status' >/dev/null
for method in status routes log selftest; do
 printf '{"iface":"fp-0"}\n' | /bin/sh /fixture/rpc call "$method" | jsonfilter -e '@.ok' | grep -qx true
done
printf '{"enabled":false}\n' | /bin/sh /fixture/rpc call exit | jsonfilter -e '@.ok' | grep -qx true
# Exercise logging on a missing native executable via a disposable script copy.
sed 's|PROG=/fixture/fluxpeer|PROG=/nonexistent|' /fixture/init > /tmp/router/missing-init
uci set fluxpeer.main.enabled=1
if /bin/sh -c '. /tmp/router/missing-init; start_service; :; service_started'; then exit 1; fi
ACTION=ifup INTERFACE=wan /bin/sh /fixture/hotplug
grep -qx reload /tmp/router/service-calls
/bin/sh -c '. /fixture/init; stop_service; service_stopped'
/bin/sh /fixture/core-prerm
mkdir -p /tmp/router/luci /tmp/router/rpcd /tmp/router/views
touch /tmp/router/luci/._test /tmp/router/rpcd/._test /tmp/router/views/._test
/bin/sh /fixture/luci-postinst
test ! -e /tmp/router/luci/._test && test ! -e /tmp/router/views/._test
echo 'PASS: init/defaults/hotplug/rpcd/postinst/prerm dry-run paths'
'''


if __name__ == '__main__':
    unittest.main(verbosity=2)
