#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Exercise the shipped rpcd route paths with an isolated native CLI fixture."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('fw4_contract', Path(__file__).with_name('fw4-contract.py'))
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class Routes(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.Contract()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.config = self.fixture.config
        (self.config/'node.json').write_text(json.dumps({'tun_name':'fp0'}))
        (self.root/'routes.json').write_text(json.dumps([
            {'prefix':'192.168.8.0/24', 'approved':False, 'device_id':'dev-1', 'id':'route-1'}]))
        # Reuse common recording/failure injection; replace only the binary branch.
        path = self.fixture.bin/'fluxpeer'
        stub = path.read_text()
        pos = stub.index("elif name == 'fluxpeer':")
        path.write_text(stub[:pos] + '''elif name == 'fluxpeer':
    assert args[0] == 'node', args
    assert args[1] in ('routes', 'advertise', 'unadvertise'), args
    assert '--iface' in args and '--config-dir' in args
    print(json.dumps({'ok': True, 'iface':args[args.index('--iface')+1], 'device_id':'dev-1',
                      'control':'https://control.example', 'routes':json.loads((root/'routes.json').read_text())}))
''')

    def call(self, method, data):
        return self.fixture.rpc_call(method, data)

    def test_routes_and_subnets_use_control_approval_not_uci(self):
        for method in ['routes', 'subnets']:
            value = self.call(method, {})
            self.assertTrue(value['ok'])
            self.assertFalse(value['routes'][0]['approved'])
            self.assertEqual(self.fixture.calls('fluxpeer')[-1], ['node','routes','--iface','fp0','--config-dir',str(self.config)])
        (self.root/'routes.json').write_text('[{"prefix":"192.168.8.0/24","approved":true}]')
        self.assertTrue(self.call('routes', {'iface':'fp0'})['routes'][0]['approved'])
        self.assertEqual(self.fixture.read(), self.fixture.state)

    def test_mutations_select_membership_ignore_caller_device_and_never_write_uci(self):
        for method in ['advertise', 'unadvertise']:
            result = self.call(method, {'prefix':'192.168.8.0/24', 'iface':'fp0', 'device_id':'attacker-selected'})
            self.assertTrue(result['ok'])
            self.assertEqual(self.fixture.calls('fluxpeer')[-1],
                             ['node',method,'192.168.8.0/24','--iface','fp0','--config-dir',str(self.config)])
        self.assertEqual(self.fixture.read(), self.fixture.state)
        self.assertEqual(self.fixture.calls('uci'), [])

    def test_failures_and_ambiguous_memberships_are_visible(self):
        (self.root/'fail-fluxpeer').touch()
        for method in ['routes','subnets','advertise','unadvertise']:
            result = self.call(method, {'prefix':'10.0.0.0/8','iface':'fp0'})
            self.assertFalse(result['ok'])
        self.assertEqual(self.fixture.read(), self.fixture.state)
        (self.root/'fail-fluxpeer').unlink()
        for iface in ['../fp0', 'fp0; echo bad', 'a'*16]:
            self.assertFalse(self.call('advertise', {'prefix':'10.0.0.0/8','iface':iface})['ok'])
        (self.config/'fp1.json').write_text('{"tun_name":"fp1"}')
        self.assertFalse(self.call('routes', {})['ok'])
        self.assertTrue(self.call('routes', {'iface':'fp1'})['ok'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
