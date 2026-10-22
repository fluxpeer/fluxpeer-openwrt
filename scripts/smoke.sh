#!/bin/sh
# SPDX-License-Identifier: BSD-3-Clause
# Execute only offline CLI checks; never create a TUN or contact control.
set -eu
RELEASE=${1:?usage: smoke.sh release-directory [image]}
IMAGE=${2:-localhost/fluxpeer-openwrt-smoke:t0049}
RELEASE=$(CDPATH= cd -- "$RELEASE" && pwd)
python3 "$(dirname -- "$0")/verify-release.py" "$RELEASE"
if [ -n "${FLUXPEER_SMOKE_ROOTFS:-}" ]; then
	set -- --rootfs "$FLUXPEER_SMOKE_ROOTFS"
else
	set -- "$IMAGE"
fi
podman run --rm -i --network=none --read-only --cap-drop=all --security-opt=no-new-privileges \
	--tmpfs /tmp:rw,nosuid,size=128m -v "$RELEASE:/release:ro" "$@" /usr/bin/python3.11 - <<'PY'
import io, pathlib, subprocess, tarfile
for arch, runner in [('aarch64_generic',['qemu-aarch64','-cpu','cortex-a53']),('mipsel_24kc',['qemu-mipsel','-cpu','24Kc'])]:
    packages = list((pathlib.Path('/release')/arch).glob('fluxpeer_*.ipk'))
    assert len(packages) == 1, packages
    with tarfile.open(packages[0]) as outer:
        packed = outer.extractfile('./data.tar.gz').read()
    with tarfile.open(fileobj=io.BytesIO(packed)) as inner:
        binary = pathlib.Path('/tmp')/arch
        binary.write_bytes(inner.extractfile('./usr/sbin/fluxpeer').read())
    binary.chmod(0o755)
    def run(*args):
        return subprocess.run(runner+[str(binary)]+list(args),capture_output=True,text=True,timeout=30)
    result = run('--version')
    assert result.returncode == 0 and result.stdout.startswith('fluxpeer '), (arch,result)
    print(arch, result.stdout.strip(), flush=True)
    blocked = pathlib.Path('/tmp')/(arch+'-blocked'); blocked.touch()
    result = run('node','member','join','--token','invalid','--config-dir',str(blocked))
    assert result.returncode == 1 and any(message in result.stderr.lower() for message in ['not a directory', 'file exists']), result
    config = pathlib.Path('/tmp')/(arch+'-config'); config.mkdir()
    result = run('node','member','join','--token','invalid','--config-dir',str(config))
    assert result.returncode != 0 and 'join token' in result.stderr, result
    assert list(config.iterdir()) == [], 'failed enrollment left a reservation or credentials'
    print(arch, 'PASS: join preflight and reservation cleanup', flush=True)
PY
