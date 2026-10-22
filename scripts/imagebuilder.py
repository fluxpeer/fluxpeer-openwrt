#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Build pinned OpenWrt 23.05.5 images; never flash or deploy them."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
from release import verify_release

TARGETS = {
    'cudy-tr3000': ('mediatek/filogic', 'cudy_tr3000-v1', 'aarch64_generic',
                   '002774d0279248597f5ba3a4fedfd59a2a82df2d2b29599a0d1f43dac0af0be1'),
    'newifi-d2': ('ramips/mt7621', 'd-team_newifi-d2', 'mipsel_24kc',
                  'caddee3dce3a56847f14891f007cf4f9317281737e334dcd34afcb631a0cf1f2'),
}
VERSION = '23.05.5'


def prepare(device, release, cache):
    verify_release(release)
    target, profile, arch, expected = TARGETS[device]
    name = f'openwrt-imagebuilder-{VERSION}-{target.replace("/", "-")}.Linux-x86_64'
    archive = cache/(name+'.tar.xz')
    cache.mkdir(parents=True,exist_ok=True)
    if not archive.exists():
        partial = archive.with_suffix('.download')
        urllib.request.urlretrieve(f'https://downloads.openwrt.org/releases/{VERSION}/targets/{target}/{archive.name}', partial)
        partial.rename(archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
        raise ValueError('ImageBuilder archive checksum mismatch')
    root = cache/name
    marker = root/'.fluxpeer-archive-sha256'
    if root.exists() and (not marker.is_file() or marker.read_text().strip() != expected):
        raise ValueError('unverified or incomplete ImageBuilder cache; use a fresh cache directory')
    if not root.exists():
        with tempfile.TemporaryDirectory(dir=cache) as temporary:
            with tarfile.open(archive) as tar:
                # Verified upstream SDKs contain absolute host-tool symlinks.
                # The tar filter still rejects path traversal/outside writes.
                tar.extractall(temporary,filter='tar')
            extracted = Path(temporary)/name
            (extracted/'.fluxpeer-archive-sha256').write_text(expected+'\n')
            extracted.rename(root)
    feed = release/arch
    packages = sorted(feed.glob('*.ipk'))
    if len(packages) != 2:
        raise ValueError('expected exactly fluxpeer and luci-app-fluxpeer IPKs')
    # The official Cudy profile uses cortex-a53. Generic ARMv8 binaries are
    # compatible, but opkg needs the compatible architecture explicitly listed.
    repositories = root/'repositories.conf'
    config = repositories.read_text()
    if arch == 'aarch64_generic' and 'arch aarch64_generic 5' not in config:
        repositories.write_text(config+'\narch aarch64_generic 5\n')
    dest = root/'packages'
    dest.mkdir(exist_ok=True)
    for old in dest.glob('*fluxpeer*.ipk'):
        old.unlink()
    for package in packages:
        shutil.copyfile(package,dest/package.name)
    return root, profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('device',choices=TARGETS)
    parser.add_argument('--release',type=Path,required=True)
    parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--epoch',type=int,required=True)
    parser.add_argument('--prepare-only',action='store_true')
    args = parser.parse_args()
    root, profile = prepare(args.device,args.release.resolve(),args.cache.resolve())
    command = ['make','image',f'PROFILE={profile}',
               'PACKAGES=luci fluxpeer luci-app-fluxpeer kmod-tun firewall4 flock jsonfilter nftables kmod-nft-nat rpcd uci ubus ubusd ca-bundle']
    print(json.dumps({'directory':str(root),'source_date_epoch':args.epoch,'command':command}),flush=True)
    if not args.prepare_only:
        import platform
        if platform.system() != 'Linux' or platform.machine() != 'x86_64':
            raise SystemExit('The pinned ImageBuilder requires Linux x86_64; preparation completed, but firmware was not built')
        import os
        env = dict(os.environ, SOURCE_DATE_EPOCH=str(args.epoch))
        subprocess.run(command,cwd=root,env=env,check=True)
        # Freeze all package inputs as well as firmware outputs for replay.
        hashes = {str(path.relative_to(root)):hashlib.sha256(path.read_bytes()).hexdigest()
                  for folder in ['packages','dl','bin'] for path in sorted((root/folder).rglob('*')) if path.is_file()}
        (root/'fluxpeer-image-inputs.json').write_text(json.dumps(hashes,indent=2,sort_keys=True)+'\n')


if __name__ == '__main__':
    main()
