#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Execute the shipped shell scripts against isolated UCI/CLI/fw4 fixtures.
No host firewall changes. Live fw4 packet/reload proof belongs to M-C.
"""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

STUB = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
root = pathlib.Path(os.environ['FIXTURE'])
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with (root / 'calls').open('a') as log: log.write(json.dumps([name] + args) + '\n')
if (root / ('fail-' + name)).exists(): sys.exit(7)
if name == 'uci':
    args = [a for a in args if a != '-q']
    op, key = args[:2]
    state = json.loads((root / 'uci.json').read_text())
    if op == 'show':
        for k, v in state.items():
            if k.startswith(key+'.') and k.count('.') == 1: print(k+'='+v)
    elif op == 'get':
        if key not in state: sys.exit(1)
        value = state[key]
        print(' '.join(value) if isinstance(value, list) else value)
    elif op in ('set', 'add_list'):
        key, value = key.split('=', 1)
        if op == 'set': state[key] = value
        else: state.setdefault(key, []).append(value)
    elif op == 'del_list':
        key, value = key.split('=', 1)
        state[key] = [v for v in state.get(key, []) if v != value]
    elif op == 'delete':
        if key not in state: sys.exit(1)
        state = {k: v for k, v in state.items() if k != key and not k.startswith(key + '.')}
    elif op != 'commit': raise AssertionError(args)
    (root / 'uci.json').write_text(json.dumps(state))
elif name == 'flock':
    import fcntl
    fcntl.flock(int(args[-1]), fcntl.LOCK_EX)
elif name == 'jsonfilter':
    value = json.loads(pathlib.Path(args[args.index('-i')+1]).read_text())
    print(value['tun_name'])
elif name == 'fw4':
    assert args == ['reload']
    (root / 'loaded.json').write_text((root / 'uci.json').read_text())
elif name == 'fluxpeer':
    if args[:3] == ['node', 'member', 'status']:
        print(json.dumps({'ok':True, 'joined':True, 'status':[{'interface': {'name':'fp0', 'self_exit': True, 'exit_active': False}}]}))
    else: print('settings updated')
'''


class Contract(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.config = self.root / 'configs'
        self.config.mkdir()
        self.state = {'firewall.lan': 'zone', 'firewall.lan.name': 'lan',
                      'firewall.wan': 'zone', 'firewall.wan.name': 'wan',
                      'firewall.defaults': 'defaults', 'firewall.defaults.forward': 'REJECT',
                      'fluxpeer.main': 'fluxpeer', 'fluxpeer.main.enabled': '1'}
        self.save(self.state)
        for name in ['uci', 'fw4', 'jsonfilter', 'fluxpeer', 'service', 'flock', 'logger']:
            p = self.bin / name
            p.write_text(STUB)
            p.chmod(0o755)
        self.env = dict(os.environ, FIXTURE=str(self.root), PATH=str(self.bin)+os.pathsep+os.environ['PATH'])
        self.helper = self.root / 'helper'
        self.runtime = self.root / 'runtime'
        self.runtime.mkdir()
        (self.runtime/'fw4.state').touch()
        self.helper.write_text((ROOT / 'files/usr/libexec/fluxpeer-fw4').read_text()
                               .replace('/var/lock /var/run', str(self.root/'locks')+' '+str(self.runtime))
                               .replace('/var/run/fw4.state', str(self.runtime/'fw4.state'))
                               .replace('/var/lock/fluxpeer-fw4.lock', str(self.root / 'lock'))
                               .replace('/var/run/fluxpeer-fw4.ready', str(self.root / 'ready')))
        self.helper.chmod(0o755)
        self.rpc = self.root / 'rpc'
        self.rpc.write_text((ROOT / 'files/usr/libexec/rpcd/fluxpeer').read_text()
                            .replace('/usr/sbin/fluxpeer', str(self.bin / 'fluxpeer'))
                            .replace('/etc/init.d/fluxpeer', str(self.bin / 'service'))
                            .replace('/etc/fluxpeer', str(self.config))
                            .replace('/usr/libexec/fluxpeer-fw4', str(self.helper)))

    def save(self, state):
        (self.root / 'uci.json').write_text(json.dumps(state))

    def read(self):
        return json.loads((self.root / 'uci.json').read_text())

    def calls(self, name):
        return [c[1:] for c in map(json.loads, (self.root / 'calls').read_text().splitlines()) if c[0] == name]

    def run_helper(self, *args, ok=True):
        result = subprocess.run(['sh', str(self.helper), *args], env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result

    def prepare(self):
        for tun in ['fp0', 'fp1']:
            (self.config / (tun + '.json')).write_text(json.dumps({'tun_name': tun}))
        self.run_helper('prepare', str(self.config))

    def test_default_reject_reload_two_members_and_cleanup(self):
        self.prepare()
        state = self.read()
        self.assertEqual(state['firewall.fluxpeer.device'], ['fp0', 'fp1'])
        self.assertEqual(state['firewall.fluxpeer.network'], ['fp0', 'fp1'])
        self.assertEqual(state['firewall.fluxpeer.forward'], 'REJECT')
        self.assertNotIn('firewall.fluxpeer_wan', state)
        self.assertEqual(state['firewall.fluxpeer_lan.dest'], 'lan')
        self.run_helper('exit-up', 'fp0')
        state = self.read()
        self.assertEqual(state['firewall.fluxpeer_wan.family'], 'ipv4')
        self.assertEqual(state['firewall.fluxpeer_block_667030.enabled'], '0')
        self.assertEqual(state['firewall.fluxpeer_block_667031.enabled'], '1')
        self.assertEqual(state['firewall.fluxpeer_block_667031.device'], 'fp1')
        self.assertEqual(state['firewall.fluxpeer_block_667031.direction'], 'in')
        self.assertEqual(state['firewall.fluxpeer_block_667031.target'], 'REJECT')
        subprocess.run(['fw4', 'reload'], env=self.env, check=True)
        self.assertEqual(json.loads((self.root/'loaded.json').read_text()), state)
        self.run_helper('exit-up', 'fp1')
        self.run_helper('exit-down', 'fp0')
        self.assertIn('firewall.fluxpeer_wan', self.read())
        self.assertEqual(self.read()['firewall.fluxpeer_block_667031.enabled'], '0')
        self.run_helper('exit-down', 'fp1')
        self.assertNotIn('firewall.fluxpeer_wan', self.read())
        self.run_helper('cleanup')
        self.assertEqual(self.read(), self.state)
        self.run_helper('exit-down', 'fp0')
        self.run_helper('exit-up', 'fp0', ok=False)
        self.assertEqual(self.read(), self.state)

    def test_missing_wan_and_unregistered_device_fail_closed(self):
        self.prepare()
        self.run_helper('exit-up', 'wan', ok=False)
        state = self.read()
        del state['firewall.wan']
        del state['firewall.wan.name']
        self.save(state)
        self.run_helper('exit-up', 'fp0', ok=False)
        self.assertNotIn('firewall.fluxpeer_wan', self.read())

    def test_reboot_does_not_reuse_persisted_exit_permissions(self):
        self.prepare()
        self.run_helper('exit-up', 'fp0')
        self.run_helper('prepare', str(self.config))
        self.assertEqual(self.read()['firewall.fluxpeer_block_667030.enabled'], '0')
        (self.root/'ready').unlink()
        self.run_helper('prepare', str(self.config))
        self.assertEqual(self.read()['firewall.fluxpeer_block_667030.enabled'], '1')
        self.assertNotIn('firewall.fluxpeer_wan', self.read())

    def test_reload_failure_visible_and_retryable(self):
        self.prepare()
        (self.root/'fail-fw4').touch()
        self.run_helper('exit-up', 'fp0', ok=False)
        (self.root/'fail-fw4').unlink()
        self.run_helper('exit-up', 'fp0')
        self.assertEqual(self.read()['firewall.fluxpeer_block_667030.enabled'], '0')
        self.run_helper('exit-down', 'fp0')
        self.assertNotIn('firewall.fluxpeer_wan', self.read())

    def test_invalid_interfaces_and_uci_failure_are_visible(self):
        self.prepare()
        for tun in ['../fp0', '*', 'wan;echo bad', '-fp0', 'x'*16]:
            self.run_helper('exit-up', tun, ok=False)
        (self.root/'fail-uci').touch()
        self.run_helper('exit-up', 'fp0', ok=False)

    def test_uci_defaults_migrates_and_cleans_disabled_install(self):
        script = self.root / 'defaults'
        script.write_text((ROOT / 'files/etc/uci-defaults/80-fluxpeer').read_text()
                          .replace('/etc/init.d/rpcd', str(self.root/'missing-rpcd'))
                          .replace('/etc/init.d/fluxpeer', str(self.bin/'service'))
                          .replace('/usr/libexec/fluxpeer-fw4', str(self.helper))
                          .replace('/var/run/fw4.state', str(self.runtime/'fw4.state'))
                          .replace('/etc/config/fluxpeer', str(self.root/'uci.json')))
        for legacy, expected in [('0', 'follow'), ('1', 'on')]:
            state = dict(self.state)
            state['fluxpeer.main.enabled'] = '0'
            state['fluxpeer.main.exit_node'] = legacy
            self.save(state)
            result = subprocess.run(['sh', str(script)], env=self.env, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            state = self.read()
            self.assertEqual(state['fluxpeer.main.exit_mode'], expected)
            self.assertEqual(state['fluxpeer.main.use_exit'], 'off')
            self.assertNotIn('fluxpeer.main.exit_node', state)
            self.assertFalse(any(k.startswith('firewall.fluxpeer') for k in state))

    def test_concurrent_member_updates_are_serialized(self):
        self.prepare()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda tun: self.run_helper('exit-up', tun), ['fp0', 'fp1']))
        for suffix in ['667030', '667031']:
            self.assertEqual(self.read()['firewall.fluxpeer_block_' + suffix + '.enabled'], '0')
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda tun: self.run_helper('exit-down', tun), ['fp0', 'fp1']))
        self.assertNotIn('firewall.fluxpeer_wan', self.read())

    def init_script(self):
        script = self.root / 'init'
        script.write_text((ROOT / 'files/etc/init.d/fluxpeer').read_text()
                          .replace('. /lib/functions.sh', ':')
                          .replace('/usr/sbin/fluxpeer', str(self.bin / 'fluxpeer'))
                          .replace('/usr/libexec/fluxpeer-fw4', str(self.helper))
                          .replace('/etc/fluxpeer', str(self.config)))
        return script

    def run_init(self, action):
        # Match rc.common: start_service's result is discarded by rc_procd.
        source = r'''config_load() { :; }
config_get() { v=$(uci -q get "fluxpeer.$2.$3") || v=$4; eval "$1=\"\$v\""; }
config_get_bool() { config_get "$@"; }
procd_open_instance() { :; }
procd_close_instance() { :; }
procd_set_param() { printf '%s\n' "$*" >> "$FIXTURE/procd"; }
. "$1"
case "$2" in
 start) start_service; :; if command -v service_started >/dev/null; then service_started; fi;;
 stop) stop_service; service_stopped;;
esac
'''
        return subprocess.run(['sh', '-c', source, 'fixture', str(self.init_script()), action], env=self.env,
                              capture_output=True, text=True, timeout=15)

    def test_init_migration_defaults_explicit_veto_and_start_failure(self):
        self.prepare()
        for legacy, expected in [('0', 'follow'), ('1', 'on')]:
            state = self.read(); state['fluxpeer.main.exit_node'] = legacy; self.save(state)
            result = self.run_init('start')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertGreaterEqual(len(self.calls('fluxpeer')), 2, 'init must apply both provider and consumer policy')
            self.assertEqual(self.calls('fluxpeer')[-2][2], expected)
            self.assertEqual(self.calls('fluxpeer')[-1][1], 'off')
        state = self.read(); state['fluxpeer.main.exit_mode'] = 'veto'; self.save(state)
        result = self.run_init('start')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls('fluxpeer')[-2][2], 'veto')
        (self.root/'fail-fluxpeer').touch()
        self.assertNotEqual(self.run_init('start').returncode, 0)
        (self.root/'fail-fluxpeer').unlink()
        (self.root/'fail-fw4').touch()
        self.assertNotEqual(self.run_init('start').returncode, 0)
        (self.root/'fail-fw4').unlink()
        self.assertEqual(self.run_init('stop').returncode, 0)
        self.assertEqual(self.calls('fluxpeer')[-2:], [
            ['fw-selftest', 'down', '--phys', '', '--tun', 'fp0'],
            ['fw-selftest', 'down', '--phys', '', '--tun', 'fp1']])
        self.run_helper('exit-up', 'fp0', ok=False)
        self.assertFalse(any(k.startswith('firewall.fluxpeer') for k in self.read()))

    def rpc_call(self, method, data):
        result = subprocess.run(['sh', str(self.rpc), 'call', method], input=json.dumps(data), env=self.env,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_provider_and_consumer_contract_and_status(self):
        for mode in ['on', 'follow', 'veto']:
            self.assertTrue(self.rpc_call('exit', {'mode': mode})['ok'])
            self.assertEqual(self.calls('fluxpeer')[-1], ['node', 'set-exit', mode, '--config-dir', str(self.config)])
            self.assertEqual(self.read()['fluxpeer.main.exit_mode'], mode)
        self.assertTrue(self.rpc_call('exit', {'enabled': False})['ok'])
        self.assertEqual(self.read()['fluxpeer.main.exit_mode'], 'follow')
        for mode in ['auto', 'off', 'ab'*32]:
            self.assertTrue(self.rpc_call('use_exit', {'mode': mode})['ok'])
            self.assertEqual(self.calls('fluxpeer')[-1], ['use-exit', mode, '--config-dir', str(self.config)])
        result = self.rpc_call('status', {})
        self.assertTrue(result['status'][0]['interface']['self_exit'])
        self.assertFalse(result['status'][0]['interface']['exit_active'])

    def test_invalid_modes_and_cli_failure_do_not_write_uci(self):
        for method, mode in [('exit', 'off'), ('use_exit', 'bad'), ('exit', 'on; echo bad')]:
            self.assertFalse(self.rpc_call(method, {'mode': mode})['ok'])
        self.assertEqual(self.read(), self.state)
        (self.root/'fail-fluxpeer').touch()
        self.assertFalse(self.rpc_call('exit', {'mode': 'on'})['ok'])
        self.assertFalse(self.rpc_call('use_exit', {'mode': 'auto'})['ok'])
        self.assertEqual(self.read(), self.state)

    def test_restart_and_cleanup_failure_reported(self):
        (self.root/'fail-service').touch()
        self.assertFalse(self.rpc_call('exit', {'mode': 'on'})['ok'])
        self.assertFalse(self.rpc_call('down', {})['ok'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
