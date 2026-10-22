// SPDX-License-Identifier: BSD-3-Clause
// Execute the actual view with small RPC/DOM fixtures; no browser required.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../luci-app-fluxpeer/htdocs/luci-static/resources/view/fluxpeer/subnets.js'), 'utf8');
let calls = [], notifications = [], reloads = 0, failure = false;
const routes = [{ prefix: '192.168.8.0/24', approved: false }, { prefix: '10.0.0.0/8', approved: true }];
const status = { joined: true, status: { interface: { name: 'fp7', device_id: 'dev-7', self_exit: true, exit_active: true } } };
function E(tag, attrs, children) {
    return { tag, attrs, children, handlers: {}, addEventListener(name, fn) { this.handlers[name] = fn; } };
}
const view = new Function('view', 'rpc', 'ui', 'uci', 'E', '_', 'window', source)(
    { extend: x => x },
    { declare: spec => async (...args) => {
        calls.push([spec.method, ...args]);
        if (spec.method === 'status') return status;
        if (failure) return { ok: false, message: 'control rejected request' };
        return { ok: true, iface: spec.method === 'routes' ? args[0] : 'fp7', routes };
    } },
    { addNotification: (_, text, level) => notifications.push([text, level]) },
    { load: async () => {}, sections: () => [] }, E, x => x,
    { location: { reload: () => reloads++ } }
);
function nodes(tree) {
    if (Array.isArray(tree)) return tree.flatMap(nodes);
    if (!tree || typeof tree !== 'object') return [];
    return [tree, ...nodes(tree.children)];
}
(async () => {
    const data = await view.load();
    assert.deepEqual(calls, [['status'], ['routes', 'fp7']]);
    const tree = view.render(data);
    const rendered = JSON.stringify(tree);
    assert(rendered.includes('Pending approval'));
    assert(rendered.includes('Approved'));
    assert(rendered.includes('Administrator removal required'));
    const withdraw = nodes(tree).filter(n => n.tag === 'button' && n.children === 'Unadvertise');
    assert.equal(withdraw.length, 1);
    withdraw[0].handlers.click();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls.at(-1), ['unadvertise', '192.168.8.0/24', 'fp7']);
    assert.equal(reloads, 1);
    failure = true;
    withdraw[0].handlers.click();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(reloads, 1, 'failed mutation must not reload away the error');
    assert.equal(notifications.at(-1)[1], 'danger');
    const failed = view.render(await view.load());
    assert(JSON.stringify(failed).includes('control rejected request'));
    assert(!nodes(failed).some(n => n.children === 'Advertise' || n.children === 'Unadvertise'));
    assert(nodes(failed).some(n => n.children === 'Veto provider'), 'local provider controls remain available');
    failure = false;
    status.status = [status.status, { interface: { name: 'fp8', device_id: 'dev-8', up: false } }];
    calls = [];
    const multi = view.render(await view.load());
    assert.deepEqual(calls, [['status'], ['routes', 'fp7'], ['routes', 'fp8']]);
    const secondWithdraw = nodes(multi).filter(n => n.tag === 'button' && n.children === 'Unadvertise')[1];
    secondWithdraw.handlers.click();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls.at(-1), ['unadvertise', '192.168.8.0/24', 'fp8']);
    console.log('PASS: route approval states, iface routing, visible failure and no false success reload');
})().catch(error => { console.error(error); process.exitCode = 1; });
