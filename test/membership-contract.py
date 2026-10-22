#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Run real rpcd/fw4 scripts with isolated enrollment/process/UCI fixtures."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('fw4', Path(__file__).with_name('fw4-contract.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class Membership(unittest.TestCase):
    def setUp(self):
        self.f = fixture.Contract()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        path = self.f.bin/'fluxpeer'
        stub = path.read_text()
        stub = stub.replace("value = json.loads(pathlib.Path(args[args.index('-i')+1]).read_text())\n    print(value['tun_name'])", "value = json.loads(args[args.index('-s')+1]) if '-s' in args else json.loads(pathlib.Path(args[args.index('-i')+1]).read_text())\n    print(value[args[args.index('-e')+1].removeprefix('@.')])")
        stub = stub[:stub.index("elif name == 'fluxpeer':")] + '''elif name == 'fluxpeer':
    assert args[:2] == ['node','member'], args
    action = args[2]
    directory = pathlib.Path(args[args.index('--config-dir')+1])
    if action == 'join':
        n = 0
        while (directory/f'fp{n}.json').exists(): n += 1
        iface = f'fp{n}'
        (directory/f'{iface}.json').write_text(json.dumps({'tun_name':iface,'device_id':iface,'auth_token':'secret'}))
        print(json.dumps({'ok':True, 'iface':iface}))
    elif action == 'status':
        members = [{'interface':{'name':json.loads(p.read_text())['tun_name'],'up':False},'peers':[]} for p in sorted(directory.glob('*.json'))]
        print(json.dumps({'ok':True,'joined':bool(members),'status':members}))
    else:
        iface = args[args.index('--iface')+1]
        path = directory/f'{iface}.json'
        if not path.exists(): sys.exit(9)
        if action == 'leave': path.unlink()
        print(json.dumps({'ok':True,'iface':iface}))
'''
        for name in ['fluxpeer','jsonfilter']:
            (self.f.bin/name).write_text(stub)

    def join(self):
        result = self.f.rpc_call('join', {'token':'fixture-token','name':'router'})
        self.assertTrue(result['ok'], result)
        return result['iface']

    def test_two_joins_down_and_selected_leave_preserve_other_member(self):
        self.assertEqual([self.join(),self.join()], ['fp0','fp1'])
        before = (self.f.config/'fp1.json').read_bytes()
        self.assertTrue(self.f.rpc_call('down', {'iface':'fp0'})['ok'])
        self.assertTrue((self.f.config/'fp0.json').exists())
        self.assertTrue(self.f.rpc_call('up', {'iface':'fp0'})['ok'])
        self.f.run_helper('exit-up', 'fp1')
        self.assertTrue(self.f.rpc_call('leave', {'iface':'fp0'})['ok'])
        self.assertFalse((self.f.config/'fp0.json').exists())
        self.assertEqual((self.f.config/'fp1.json').read_bytes(), before)
        state = self.f.read()
        self.assertNotIn('fluxpeer.member_fp0',state)
        self.assertEqual(state['fluxpeer.member_fp1.iface'],'fp1')
        self.assertEqual(state['firewall.fluxpeer.device'],['fp1'])
        self.assertEqual(state['firewall.fluxpeer_block_667031.enabled'],'0')
        self.assertIn('firewall.fluxpeer_wan',state)
        self.assertFalse(self.f.rpc_call('up', {'iface':'fp0'})['ok'])
        self.assertEqual(self.f.calls('service'), [])
        self.assertTrue(self.f.rpc_call('leave', {'iface':'fp1'})['ok'])
        self.assertNotIn('fluxpeer.member_fp1', self.f.read())
        self.assertNotIn('firewall.fluxpeer', self.f.read())
        self.assertNotIn('firewall.fluxpeer_wan', self.f.read())
        self.assertEqual(self.f.rpc_call('status', {})['status'], [])

    def test_status_is_valid_for_zero_one_two_and_disconnected_members(self):
        for n in range(3):
            result = self.f.rpc_call('status', {})
            self.assertEqual(len(result['status']),n)
            self.assertEqual(result['joined'],n > 0)
            self.assertNotIn('secret',json.dumps(result))
            if n < 2: self.join()
        self.f.rpc_call('down', {'iface':'fp0'})
        self.assertEqual(len(self.f.rpc_call('status', {})['status']),2)

    def test_errors_ambiguity_and_path_traversal_do_not_remove_credentials_or_uci(self):
        self.join(); self.join()
        before = self.f.read()
        for method in ['down','leave','up']:
            for data in [{}, {'iface':'../fp0'}, {'iface':'-fp0'}]:
                self.assertFalse(self.f.rpc_call(method,data)['ok'])
        (self.f.root/'fail-fluxpeer').touch()
        for method in ['join','down','leave','status']:
            self.assertFalse(self.f.rpc_call(method,{'iface':'fp0','token':'fixture'})['ok'])
        self.assertTrue((self.f.config/'fp0.json').exists())
        self.assertEqual(before,self.f.read())


if __name__ == '__main__': unittest.main(verbosity=2)
