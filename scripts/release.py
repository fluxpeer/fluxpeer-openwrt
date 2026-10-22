#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Deterministic OpenWrt IPKs and opkg feeds from explicit package install rules."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import tarfile

ROOT = Path(__file__).resolve().parents[1]
ARCHES = {'aarch64_generic': (2, 183), 'mipsel_24kc': (1, 8)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def elf_check(data, arch):
    cls, machine = ARCHES[arch]
    if len(data) < 64 or data[:6] != b'\x7fELF' + bytes([cls, 1]):
        raise ValueError(f'{arch}: expected little-endian ELF{32 * cls}')
    if struct.unpack_from('<H', data, 18)[0] != machine:
        raise ValueError(f'{arch}: wrong ELF machine')
    # Static binaries only: no interpreter or dynamic dependencies on a host libc.
    if cls == 2:
        offset = struct.unpack_from('<Q', data, 32)[0]
        size, count = struct.unpack_from('<HH', data, 54)
    else:
        offset = struct.unpack_from('<I', data, 28)[0]
        size, count = struct.unpack_from('<HH', data, 42)
    if not count or size < (56 if cls == 2 else 32) or offset + size * count > len(data):
        raise ValueError('invalid ELF program headers')
    for n in range(count):
        header = offset + n * size
        kind = struct.unpack_from('<I',data,header)[0]
        if kind == 3:
            raise ValueError('dynamic interpreter is not allowed')
        if kind == 2:
            start = struct.unpack_from('<Q' if cls == 2 else '<I',data,header+(8 if cls == 2 else 4))[0]
            length = struct.unpack_from('<Q' if cls == 2 else '<I',data,header+(32 if cls == 2 else 16))[0]
            width = 16 if cls == 2 else 8
            if start+length > len(data) or length % width:
                raise ValueError('invalid dynamic section')
            for position in range(start,start+length,width):
                tag = struct.unpack_from('<Q' if cls == 2 else '<I',data,position)[0]
                if tag == 0: break
                if tag == 1: raise ValueError('shared-library dependency is not allowed')


def gz(data):
    output = io.BytesIO()
    with gzip.GzipFile(filename='',mode='wb',fileobj=output,mtime=0) as stream:
        stream.write(data)
    return output.getvalue()


def tar_gz(files, epoch):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.GNU_FORMAT) as tar:
        directories = {'.'}
        for name in files:
            if name.startswith('/') or '..' in Path(name).parts:
                raise ValueError('unsafe archive path')
            directories.update(str(parent) for parent in Path(name).parents)
        for directory in sorted(directories):
            info = tarfile.TarInfo('./' if directory == '.' else './'+directory+'/')
            info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, epoch
            info.uid = info.gid = 0
            tar.addfile(info)
        for name, (data, mode) in sorted(files.items()):
            if name.startswith('/') or '..' in Path(name).parts:
                raise ValueError('unsafe archive path')
            info = tarfile.TarInfo('./' + name)
            info.size, info.mode, info.mtime = len(data), mode, epoch
            info.uid = info.gid = 0
            tar.addfile(info, io.BytesIO(data))
    return gz(raw.getvalue())


def checked_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'expected regular source file: {path}')
    return path.read_bytes()


def core_files(binary, root=ROOT):
    makefile = (root/'package/fluxpeer/Makefile').read_text()
    files = {}
    for kind, source, destination in re.findall(r'\$\(INSTALL_(BIN|CONF|DATA)\) (\S+) \$\(1\)/(\S+)', makefile):
        if source == '$(FLUXPEER_PREBUILT)':
            data = checked_file(binary)
        elif source.startswith('$(FLUXPEER_FILES_DIR)/'):
            relative = source.removeprefix('$(FLUXPEER_FILES_DIR)/')
            path = root/'files'/relative
            if not path.resolve().is_relative_to((root/'files').resolve()):
                raise ValueError('source escapes package files')
            data = checked_file(path)
        else:
            raise ValueError(f'unsupported install source: {source}')
        files[destination] = (data, {'BIN':0o755, 'CONF':0o600, 'DATA':0o644}[kind])
    if 'usr/sbin/fluxpeer' not in files:
        raise ValueError('missing binary install rule')
    files['usr/share/licenses/fluxpeer/LICENSE'] = (checked_file(root/'LICENSE'), 0o644)
    return files


def luci_files(root=ROOT):
    files = {}
    for source, destination in [('htdocs', 'www'), ('root', '')]:
        base = root/'luci-app-fluxpeer'/source
        for path in sorted(base.rglob('*')):
            if path.is_dir():
                continue
            if path.name.endswith('.license'):
                continue
            relative = path.relative_to(base).as_posix()
            files[(destination+'/' if destination else '')+relative] = (checked_file(path), 0o644)
    files['usr/share/licenses/luci-app-fluxpeer/LICENSE'] = (checked_file(root/'LICENSE'), 0o644)
    return files


def audit_payload(files):
    # Explicit install roots exclude workspaces, ops, dotfiles and enrollment state.
    for name, (data, _) in files.items():
        parts = Path(name).parts
        if any(p.startswith('.') or p in ('ops', 'node.json', 'daemon.token') for p in parts):
            raise ValueError(f'forbidden payload path: {name}')
        if not name.startswith(('etc/', 'usr/', 'lib/', 'www/')):
            raise ValueError(f'unsupported install root: {name}')
        if name == 'usr/sbin/fluxpeer':
            continue
        # Templates may mention key names; actual populated credential fields may not ship.
        if re.search(rb'["\'](?:auth_token|private_key|password)["\']\s*:\s*["\'][^"\']+', data):
            raise ValueError(f'populated credential field: {name}')
        if b'BEGIN PRIVATE KEY' in data or b'fp://join/ey' in data:
            raise ValueError(f'embedded credential: {name}')


def maintainer_scripts(package, root=ROOT):
    path = root/('package/fluxpeer/Makefile' if package == 'fluxpeer' else 'luci-app-fluxpeer/Makefile')
    source = path.read_text()
    scripts = {}
    for name in ['postinst', 'prerm']:
        match = re.search(r'define Package/'+re.escape(package)+'/'+name+r'\n(.*?)\nendef', source, re.S)
        if match:
            script = match[1].replace('$$', '$') + '\n'
            script = script.replace('#!/bin/sh\n', '#!/bin/sh\n# SPDX-License-Identifier: BSD-3-Clause\n', 1)
            scripts[name] = (script.encode(), 0o755)
    return scripts


def ipk(package, arch, version, files, epoch, root=ROOT):
    audit_payload(files)
    data = tar_gz(files, epoch)
    depends = 'luci-base, fluxpeer' if package.startswith('luci-') else re.search(
        r'^  DEPENDS:=(.*)$', (root/'package/fluxpeer/Makefile').read_text(), re.M)[1].replace('+','').strip().replace(' ', ', ')
    control = (f'Package: {package}\nVersion: {version}\nArchitecture: {arch}\n'
               f'Depends: {depends}\nInstalled-Size: {sum(len(content) for content, _ in files.values())}\nSection: net\n'
               'License: BSD-3-Clause\nMaintainer: fluxpeer\n'
               f'Description: {"LuCI interface" if package.startswith("luci-") else "Mesh subnet router"} for fluxpeer\n')
    scripts = maintainer_scripts(package, root)
    scripts['control'] = (control.encode(), 0o644)
    if package == 'fluxpeer':
        scripts['conffiles'] = (b'/etc/config/fluxpeer\n', 0o644)
    payload = tar_gz({'debian-binary':(b'2.0\n',0o644), 'control.tar.gz':(tar_gz(scripts,epoch),0o644), 'data.tar.gz':(data,0o644)}, epoch)
    return payload, control


def package_release(binaries, output, version, epoch, root=ROOT):
    if not re.fullmatch(r'[0-9][A-Za-z0-9.+~-]*', version) or epoch < 0:
        raise ValueError('invalid version or source epoch')
    if output.exists() and any(output.iterdir()):
        raise ValueError('release output must be empty; never mix releases')
    prepared = {}
    # Validate both before emitting any release files.
    for arch in ARCHES:
        binary = binaries/arch/'fluxpeer'
        elf_check(checked_file(binary), arch)
        prepared[arch] = core_files(binary, root)
        audit_payload(prepared[arch])
    ui = luci_files(root)
    audit_payload(ui)
    output.mkdir(parents=True, exist_ok=True)
    manifest = {'toolchain':(binaries/'toolchain.txt').read_text() if (binaries/'toolchain.txt').is_file() else 'external binaries', 'version':version, 'source_date_epoch':epoch, 'binaries':{}, 'payloads':{}}
    for arch in ARCHES:
        dest = output/arch
        dest.mkdir()
        index = ''
        for package, package_arch, files in [('fluxpeer',arch,prepared[arch]),('luci-app-fluxpeer','all',ui)]:
            data, control = ipk(package, package_arch, version, files, epoch, root)
            name = f'{package}_{version}_{package_arch}.ipk'
            (dest/name).write_bytes(data)
            index += control + f'Filename: {name}\nSize: {len(data)}\nSHA256sum: {digest(data)}\n\n'
            manifest['payloads'][f'{arch}/{package}'] = {name:digest(data) for name,(data,_) in sorted(files.items())}
        (dest/'Packages').write_text(index)
        (dest/'Packages.gz').write_bytes(gz(index.encode()))
        manifest['binaries'][arch] = digest(checked_file(binaries/arch/'fluxpeer'))
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
    sums = ''.join(f'{digest(path.read_bytes())}  {path.relative_to(output).as_posix()}\n'
                   for path in sorted(output.rglob('*')) if path.is_file())
    (output/'SHA256SUMS').write_text(sums)


def verify_release(root):
    declared = set()
    for line in (root/'SHA256SUMS').read_text().splitlines():
        sha, name = line.split('  ',1)
        if not re.fullmatch(r'[a-f0-9]{64}',sha) or name.startswith('/') or '..' in Path(name).parts or name in declared:
            raise ValueError('invalid checksum manifest')
        path = root/name
        if not path.resolve().is_relative_to(root.resolve()) or digest(checked_file(path)) != sha:
            raise ValueError(f'checksum mismatch: {name}')
        declared.add(name)
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p.name != 'SHA256SUMS'}
    if declared != actual:
        raise ValueError('unindexed or missing release files')
    for arch in ARCHES:
        feed = root/arch
        index = (feed/'Packages').read_text()
        if gzip.decompress((feed/'Packages.gz').read_bytes()) != index.encode():
            raise ValueError('compressed feed mismatch')
        found = set()
        for stanza in index.strip().split('\n\n'):
            fields = dict(line.split(': ',1) for line in stanza.splitlines())
            package = fields['Package']; found.add(package)
            expected_arch = arch if package == 'fluxpeer' else 'all'
            name = fields['Filename']
            if '/' in name or fields['Architecture'] != expected_arch:
                raise ValueError('invalid feed architecture or filename')
            data = checked_file(feed/name)
            if digest(data) != fields['SHA256sum'] or len(data) != int(fields['Size']):
                raise ValueError('feed package checksum mismatch')
        if found != {'fluxpeer','luci-app-fluxpeer'}:
            raise ValueError('missing required package')
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binaries',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--version',required=True)
    parser.add_argument('--epoch',type=int,required=True)
    args = parser.parse_args()
    package_release(args.binaries.resolve(),args.output.resolve(),args.version,args.epoch)
    print(f'Created two architecture feeds and SHA256SUMS: {args.output}')


if __name__ == '__main__':
    main()
