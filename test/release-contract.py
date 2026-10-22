#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Release framing, payload boundaries and reproducibility without router access."""
import gzip
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('release',Path(__file__).resolve().parents[1]/'scripts/release.py')
r = importlib.util.module_from_spec(spec); spec.loader.exec_module(r)


def elf(arch):
    cls,machine = r.ARCHES[arch]
    data = bytearray(128)
    data[:6] = b'\x7fELF'+bytes([cls,1])
    struct.pack_into('<H',data,18,machine)
    if cls == 2:
        struct.pack_into('<Q',data,32,64); struct.pack_into('<HH',data,54,56,1)
    else:
        struct.pack_into('<I',data,28,64); struct.pack_into('<HH',data,42,32,1)
    struct.pack_into('<I',data,64,1)
    return data


def unpack(data):
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {m.name:(archive.extractfile(m).read(),m.mode,m.uid,m.gid,m.mtime) for m in archive if m.isfile()}


class Release(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bins = self.root/'binaries'
        for arch in r.ARCHES:
            (self.bins/arch).mkdir(parents=True)
            (self.bins/arch/'fluxpeer').write_bytes(elf(arch))

    def test_two_feeds_reproducible_with_private_defaults_and_exact_indices(self):
        a,b = self.root/'a',self.root/'b'
        for dest in [a,b]: r.package_release(self.bins,dest,'0.1.0-1',1700000000)
        self.assertEqual({str(p.relative_to(a)):p.read_bytes() for p in a.rglob('*') if p.is_file()},
                         {str(p.relative_to(b)):p.read_bytes() for p in b.rglob('*') if p.is_file()})
        self.assertTrue(r.verify_release(a))
        for arch in r.ARCHES:
            index = (a/arch/'Packages').read_bytes()
            self.assertEqual(gzip.decompress((a/arch/'Packages.gz').read_bytes()),index)
            for package in (a/arch).glob('*.ipk'):
                self.assertIn(r.digest(package.read_bytes()).encode(),index)
                outer = unpack(package.read_bytes())
                self.assertEqual(set(outer),{'./debian-binary','./control.tar.gz','./data.tar.gz'})
                self.assertEqual(outer['./debian-binary'][0],b'2.0\n')
                with tarfile.open(fileobj=io.BytesIO(outer['./data.tar.gz'][0])) as tar:
                    directories = {m.name.rstrip('/') for m in tar if m.isdir()}
                files = unpack(outer['./data.tar.gz'][0])
                for name in files:
                    self.assertIn(name.rsplit('/',1)[0],directories,'opkg requires explicit parent directory entries')
                for data,mode,uid,gid,mtime in files.values():
                    self.assertEqual((uid,gid,mtime),(0,0,1700000000))
                if package.name.startswith('fluxpeer_'):
                    self.assertEqual(files['./etc/config/fluxpeer'][1],0o600)
                    self.assertEqual(files['./usr/sbin/fluxpeer'][1],0o755)
                    self.assertIn(b"option enabled '0'",files['./etc/config/fluxpeer'][0])
                    control = unpack(outer['./control.tar.gz'][0])
                    self.assertIn('postinst', ''.join(control))
                    self.assertNotIn(b'$$',control['./postinst'][0])
        for line in (a/'SHA256SUMS').read_text().splitlines():
            sha,name = line.split('  ',1); self.assertEqual(sha,r.digest((a/name).read_bytes()))

    def test_feed_corruption_and_unindexed_files_are_rejected(self):
        out = self.root/'release'
        r.package_release(self.bins,out,'1.0',1)
        self.assertTrue(r.verify_release(out))
        (out/'unexpected').write_text('fixture')
        with self.assertRaises(ValueError): r.verify_release(out)
        (out/'unexpected').unlink()
        path = out/'mipsel_24kc/Packages.gz'
        path.write_bytes(path.read_bytes()+b'corrupt')
        with self.assertRaises(ValueError): r.verify_release(out)

    def test_wrong_arch_dynamic_or_invalid_elf_fails_before_output(self):
        for blob in [b'not ELF',elf('aarch64_generic')]:
            with self.assertRaises(ValueError): r.elf_check(blob,'mipsel_24kc')
        blob = elf('mipsel_24kc'); struct.pack_into('<I',blob,64,3)
        with self.assertRaises(ValueError): r.elf_check(blob,'mipsel_24kc')
        for arch in r.ARCHES:
            dynamic = elf(arch)
            wide = arch == 'aarch64_generic'
            dynamic.extend(bytes(32))
            struct.pack_into('<I',dynamic,64,2)
            struct.pack_into('<Q' if wide else '<I',dynamic,64+(8 if wide else 4),128)
            struct.pack_into('<Q' if wide else '<I',dynamic,64+(32 if wide else 16),32)
            struct.pack_into('<Q' if wide else '<I',dynamic,128,1)
            with self.assertRaises(ValueError): r.elf_check(dynamic,arch)
        (self.bins/'mipsel_24kc/fluxpeer').write_bytes(blob)
        out = self.root/'failed'
        with self.assertRaises(ValueError): r.package_release(self.bins,out,'1.0',1)
        self.assertFalse(out.exists())

    def test_secrets_traversal_symlinks_and_mixed_releases_are_rejected(self):
        for name,data in [('ops/internal-ops.md',b'fixture'),('etc/fluxpeer/node.json',b'{}'),
                          ('etc/config/extra',b'{"auth_token":"fixture-secret"}')]:
            with self.assertRaises(ValueError): r.audit_payload({name:(data,0o644)})
        with self.assertRaises(ValueError): r.tar_gz({'../escape':(b'x',0o644)},1)
        p = self.bins/'aarch64_generic/fluxpeer'; p.unlink(); p.symlink_to(self.bins/'mipsel_24kc/fluxpeer')
        with self.assertRaises(ValueError): r.checked_file(p)
        out = self.root/'occupied';out.mkdir();(out/'old').touch()
        with self.assertRaises(ValueError): r.package_release(self.bins,out,'1.0',1)


class ImageBuilder(unittest.TestCase):
    setUp = Release.setUp
    def test_pinned_archive_prepare_and_arch_compatibility_are_repeatable(self):
        sys.modules['release'] = r
        spec = importlib.util.spec_from_file_location('imagebuilder',r.ROOT/'scripts/imagebuilder.py')
        builder = importlib.util.module_from_spec(spec); spec.loader.exec_module(builder)
        release = self.root/'release'; r.package_release(self.bins,release,'1.0',1)
        cache = self.root/'cache'; cache.mkdir()
        name = 'openwrt-imagebuilder-23.05.5-mediatek-filogic.Linux-x86_64'
        archive = cache/(name+'.tar.xz')
        with tarfile.open(archive,'w:xz') as tar:
            info = tarfile.TarInfo(name+'/repositories.conf'); data = b'src imagebuilder file:packages\n'
            info.size = len(data); tar.addfile(info,io.BytesIO(data))
            info = tarfile.TarInfo(name+'/git'); info.type = tarfile.SYMTYPE; info.linkname = '/usr/bin/git'; tar.addfile(info)
        target = ('mediatek/filogic','cudy_tr3000-v1','aarch64_generic',r.digest(archive.read_bytes()))
        with patch.dict(builder.TARGETS, {'cudy-tr3000':target}):
            for _ in range(2):
                root,profile = builder.prepare('cudy-tr3000',release,cache)
                self.assertEqual(profile,'cudy_tr3000-v1')
                self.assertEqual((root/'repositories.conf').read_text().count('arch aarch64_generic 5'),1)
                self.assertEqual(len(list((root/'packages').glob('*.ipk'))),2)
            archive.write_bytes(b'corrupt')
            with self.assertRaises(ValueError): builder.prepare('cudy-tr3000',release,cache)


if __name__ == '__main__': unittest.main(verbosity=2)
