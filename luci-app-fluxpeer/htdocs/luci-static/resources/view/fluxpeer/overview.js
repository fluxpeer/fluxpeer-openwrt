'use strict';
'require view';
'require rpc';
'require ui';

var callStatus = rpc.declare({
	object: 'fluxpeer',
	method: 'status',
	expect: { '': {} }
});

var callJoin = rpc.declare({
	object: 'fluxpeer',
	method: 'join',
	params: [ 'token', 'name' ],
	expect: { '': {} }
});

var callLeave = rpc.declare({
	object: 'fluxpeer',
	method: 'leave',
	expect: { '': {} }
});

var callUp = rpc.declare({
	object: 'fluxpeer',
	method: 'up',
	expect: { '': {} }
});

var callDown = rpc.declare({
	object: 'fluxpeer',
	method: 'down',
	expect: { '': {} }
});

var callLog = rpc.declare({
	object: 'fluxpeer',
	method: 'log',
	expect: { '': {} }
});

var callSelftest = rpc.declare({
	object: 'fluxpeer',
	method: 'selftest',
	expect: { '': {} }
});

function asArray(value) {
	if (!value)
		return [];
	if (Array.isArray(value))
		return value;
	return [ value ];
}

function pick(obj, keys, fallback) {
	var i, v;

	if (!obj)
		return fallback;
	for (i = 0; i < keys.length; i++) {
		v = obj[keys[i]];
		if (v !== null && v !== undefined && v !== '')
			return v;
	}
	return fallback;
}

function bytes(v) {
	var n = Number(v || 0);
	var units = [ 'B', 'KiB', 'MiB', 'GiB', 'TiB' ];
	var i = 0;

	while (n >= 1024 && i < units.length - 1) {
		n = n / 1024;
		i++;
	}

	return (i === 0 ? n.toFixed(0) : n.toFixed(1)) + ' ' + units[i];
}

function findStatusPayload(data) {
	if (!data)
		return {};
	if (data.status)
		return data.status;
	if (data.result)
		return data.result;
	return data;
}

function peerRows(status) {
	var payload = findStatusPayload(status);
	var peers = payload.peers || payload.peer || payload.devices || payload.result || [];

	if (payload.interfaces && payload.interfaces.length)
		peers = payload.interfaces[0].peers || peers;
	if (payload.interface && payload.interface.peers)
		peers = payload.interface.peers;

	return asArray(peers).map(function(peer) {
		return [
			pick(peer, [ 'pubkey', 'public_key', 'key', 'id' ], '-'),
			pick(peer, [ 'overlay', 'overlay_ip', 'allowed_ip', 'allowed_ips', 'address' ], '-'),
			pick(peer, [ 'endpoint', 'remote', 'addr' ], '-'),
			pick(peer, [ 'transport', 'path', 'relay' ], '-'),
			pick(peer, [ 'latest_handshake', 'last_handshake', 'handshake' ], '-'),
			bytes(pick(peer, [ 'rx_bytes', 'rx', 'receive_bytes' ], 0)) + ' / ' +
				bytes(pick(peer, [ 'tx_bytes', 'tx', 'transmit_bytes' ], 0))
		];
	});
}

function identityRows(status) {
	var payload = findStatusPayload(status);
	var iface = payload.interface || payload;
	var enabled = status && status.enabled === true;
	var joined = status && status.joined === true;

	return [
		[ _('State'), joined ? (enabled ? _('Up') : _('Joined, down')) : _('Not joined') ],
		[ _('Network'), pick(payload, [ 'network', 'network_id', 'network_name' ], '-') ],
		[ _('Overlay'), pick(payload, [ 'overlay', 'overlay_ip', 'address', 'iface_ipv4' ], '-') ],
		[ _('Device'), pick(iface, [ 'device_id', 'device', 'node_id' ], '-') ],
		[ _('Control'), pick(iface, [ 'control', 'control_server' ], '-') ]
	];
}

function table(headers, rows, emptyText) {
	var body = [];

	if (!rows.length) {
		body.push(E('tr', {}, [
			E('td', { 'colspan': headers.length, 'class': 'muted' }, emptyText)
		]));
	} else {
		rows.forEach(function(row) {
			body.push(E('tr', {}, row.map(function(cell) {
				return E('td', {}, String(cell));
			})));
		});
	}

	return E('table', { 'class': 'table cbi-section-table' }, [
		E('tr', {}, headers.map(function(header) {
			return E('th', {}, header);
		}))
	].concat(body));
}

function card(title, children) {
	return E('div', { 'class': 'cbi-section' }, [
		E('h3', {}, title),
		children
	]);
}

function notifyResult(promise, success) {
	return promise.then(function(res) {
		if (res && res.ok === false)
			throw new Error(res.message || _('Request failed'));
		ui.addNotification(null, E('p', {}, success), 'info');
		return callStatus();
	}).catch(function(err) {
		ui.addNotification(null, E('p', {}, err.message || String(err)), 'danger');
	});
}

function renderJoin() {
	var token = E('textarea', {
		'class': 'cbi-input-text',
		'rows': 3,
		'placeholder': 'fp://join/...'
	});
	var name = E('input', {
		'class': 'cbi-input-text',
		'type': 'text',
		'placeholder': _('Router name')
	});
	var button = E('button', { 'class': 'btn cbi-button cbi-button-apply' }, _('Join'));

	button.addEventListener('click', function() {
		var t = token.value.trim();
		if (!t) {
			ui.addNotification(null, E('p', {}, _('Invite token is required.')), 'warning');
			return;
		}
		notifyResult(callJoin(t, name.value.trim()), _('Join request submitted.')).then(function() {
			window.location.reload();
		});
	});

	return card(_('Join'), E('div', { 'class': 'cbi-value' }, [
		E('label', { 'class': 'cbi-value-title' }, _('Invite token')),
		E('div', { 'class': 'cbi-value-field' }, [ token ]),
		E('label', { 'class': 'cbi-value-title' }, _('Device name')),
		E('div', { 'class': 'cbi-value-field' }, [ name, ' ', button ])
	]));
}

function renderStatus(status) {
	var upButton = E('button', { 'class': 'btn cbi-button cbi-button-apply' }, _('Up'));
	var downButton = E('button', { 'class': 'btn cbi-button cbi-button-reset' }, _('Down'));
	var leaveButton = E('button', { 'class': 'btn cbi-button cbi-button-remove' }, _('Leave'));

	upButton.addEventListener('click', function() {
		notifyResult(callUp(), _('Service start requested.')).then(function() {
			window.location.reload();
		});
	});
	downButton.addEventListener('click', function() {
		notifyResult(callDown(), _('Service stop requested.')).then(function() {
			window.location.reload();
		});
	});
	leaveButton.addEventListener('click', function() {
		if (!window.confirm(_('Leave this mesh on this router?')))
			return;
		notifyResult(callLeave(), _('Leave request submitted.')).then(function() {
			window.location.reload();
		});
	});

	return card(_('Status'), E('div', {}, [
		table([ _('Field'), _('Value') ], identityRows(status), _('No status available.')),
		E('div', { 'class': 'right' }, [ upButton, ' ', downButton, ' ', leaveButton ])
	]));
}

function renderPeers(status) {
	return card(_('Peers'), table(
		[ _('Public key'), _('Overlay'), _('Endpoint'), _('Transport'), _('Handshake'), _('Rx / Tx') ],
		peerRows(status),
		_('No peers reported.')
	));
}

function renderDiagnostics(log) {
	var logText = (log && (log.log || log.output)) || '';
	var selftest = E('button', { 'class': 'btn cbi-button' }, _('Firewall self-test'));

	selftest.addEventListener('click', function() {
		notifyResult(callSelftest(), _('Self-test completed.'));
	});

	return card(_('Diagnostics'), E('div', {}, [
		E('pre', {
			'class': 'cbi-section',
			'style': 'max-height: 22em; overflow: auto; white-space: pre-wrap;'
		}, logText || _('No log entries.')),
		selftest
	]));
}

return view.extend({
	load: function() {
		return Promise.all([
			callStatus().catch(function() { return { ok: true, joined: false, state: 'not_joined' }; }),
			callLog().catch(function() { return { ok: true, log: '' }; })
		]);
	},

	render: function(data) {
		var status = data[0] || {};
		var log = data[1] || {};
		var joined = status.joined === true || !!status.status;

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('fluxpeer')),
			E('div', { 'class': 'cbi-map-descr' }, _('Mesh subnet router')),
			joined ? renderStatus(status) : renderJoin(),
			renderPeers(status),
			renderDiagnostics(log)
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
