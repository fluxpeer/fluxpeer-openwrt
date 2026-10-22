// SPDX-License-Identifier: BSD-3-Clause
'use strict';
'require view';
'require rpc';
'require ui';
'require uci';

var callStatus = rpc.declare({
	object: 'fluxpeer',
	method: 'status',
	expect: { '': {} }
});

var callRoutes = rpc.declare({
	object: 'fluxpeer',
	method: 'routes',
	params: [ 'iface' ],
	expect: { '': {} }
});

var callAdvertise = rpc.declare({
	object: 'fluxpeer',
	method: 'advertise',
	params: [ 'prefix', 'iface' ],
	expect: { '': {} }
});

var callUnadvertise = rpc.declare({
	object: 'fluxpeer',
	method: 'unadvertise',
	params: [ 'prefix', 'iface' ],
	expect: { '': {} }
});

var callExit = rpc.declare({
	object: 'fluxpeer',
	method: 'exit',
	params: [ 'mode' ],
	expect: { '': {} }
});

var callUseExit = rpc.declare({
	object: 'fluxpeer', method: 'use_exit', params: [ 'mode' ], expect: { '': {} }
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

function statusPayload(status) {
	if (!status)
		return {};
	if (status.status)
		return status.status;
	if (status.result)
		return status.result;
	return status;
}

function memberIface(status) {
	var payload = statusPayload(status);
	return (payload.interface || {}).name || '';
}

function subnetList(data) {
	return asArray(data && data.routes).map(function(route) {
		return { prefix: route.prefix, advertised: true, source: 'control' };
	});
}

function ipv4ToNumber(ip) {
	var parts = String(ip || '').split('.');
	var n = 0;
	var i, p;

	if (parts.length !== 4)
		return null;
	for (i = 0; i < 4; i++) {
		p = Number(parts[i]);
		if (!isFinite(p) || p < 0 || p > 255)
			return null;
		n = (n << 8) + p;
	}
	return n >>> 0;
}

function numberToIpv4(n) {
	return [
		(n >>> 24) & 255,
		(n >>> 16) & 255,
		(n >>> 8) & 255,
		n & 255
	].join('.');
}

function prefixFromNetmask(mask) {
	var n = ipv4ToNumber(mask);
	var bits = 0;
	var seenZero = false;
	var i;

	if (n === null)
		return null;
	for (i = 31; i >= 0; i--) {
		if ((n & (1 << i)) !== 0) {
			if (seenZero)
				return null;
			bits++;
		} else {
			seenZero = true;
		}
	}
	return bits;
}

function localSubnets() {
	var sections = uci.sections('network', 'interface') || [];
	var out = [];
	var seen = {};

	sections.forEach(function(section) {
		var ipaddr = asArray(section.ipaddr);
		var netmask = asArray(section.netmask);
		var ifname = section.device || section.ifname || section['.name'] || '-';

		ipaddr.forEach(function(ip, i) {
			var prefix = prefixFromNetmask(netmask[i] || netmask[0] || '255.255.255.0');
			var addr = ipv4ToNumber(ip);
			var mask, cidr;

			if (addr === null || prefix === null)
				return;
			mask = prefix === 0 ? 0 : (0xffffffff << (32 - prefix)) >>> 0;
			cidr = numberToIpv4((addr & mask) >>> 0) + '/' + prefix;
			if (seen[cidr])
				return;
			seen[cidr] = true;
			out.push({ prefix: cidr, advertised: false, source: ifname });
		});
	});

	return out;
}

function mergeSubnets(local, configured) {
	var byPrefix = {};
	var out = [];

	local.forEach(function(item) {
		byPrefix[item.prefix] = item;
		out.push(item);
	});
	configured.forEach(function(item) {
		if (byPrefix[item.prefix]) {
			byPrefix[item.prefix].advertised = true;
			return;
		}
		byPrefix[item.prefix] = item;
		out.push(item);
	});

	return out;
}

function routeList(data) {
	return asArray(data && (data.routes || data.result || []));
}

function routeState(prefix, routes) {
	var i, route, p;

	for (i = 0; i < routes.length; i++) {
		route = routes[i] || {};
		p = pick(route, [ 'prefix', 'cidr', 'subnet' ], '');
		if (p === prefix)
			return route.approved === true ? _('Approved') : _('Pending approval');
	}
	return '-';
}

function button(label, className, handler) {
	var b = E('button', { 'class': 'btn cbi-button ' + className }, label);
	b.addEventListener('click', handler);
	return b;
}

function notify(promise, success) {
	return promise.then(function(res) {
		if (res && res.ok === false)
			throw new Error(res.message || _('Request failed'));
		ui.addNotification(null, E('p', {}, success), 'info');
		return true;
	}).catch(function(err) {
		ui.addNotification(null, E('p', {}, err.message || String(err)), 'danger');
		return false;
	});
}

function renderRows(subnets, routes, id) {
	var rows = [];

	if (!subnets.length) {
		rows.push(E('tr', {}, [
			E('td', { 'colspan': 5, 'class': 'muted' }, _('No advertised subnets configured.'))
		]));
		return rows;
	}

	subnets.forEach(function(item) {
		var action;
		if (item.advertised && routes.some(function(r) { return r.prefix === item.prefix && r.approved === true; })) {
			action = E('span', { 'class': 'muted' }, _('Administrator removal required'));
		} else if (item.advertised) {
			action = button(_('Unadvertise'), 'cbi-button-remove', function() {
				notify(callUnadvertise(item.prefix, id), _('Subnet removed.')).then(function(ok) {
					if (ok) window.location.reload();
				});
			});
		} else {
			action = button(_('Advertise'), 'cbi-button-apply', function() {
				notify(callAdvertise(item.prefix, id), _('Subnet advertised.')).then(function(ok) {
					if (ok) window.location.reload();
				});
			});
		}

		rows.push(E('tr', {}, [
			E('td', {}, item.prefix),
			E('td', {}, item.source || '-'),
			E('td', {}, item.advertised ? _('Advertised') : _('Not advertised')),
			E('td', {}, routeState(item.prefix, routes)),
			E('td', {}, action)
		]));
	});

	return rows;
}

function renderManual(id) {
	var input = E('input', {
		'class': 'cbi-input-text',
		'type': 'text',
		'placeholder': '192.168.1.0/24'
	});
	var apply = button(_('Advertise'), 'cbi-button-apply', function() {
		var prefix = input.value.trim();
		if (!prefix) {
			ui.addNotification(null, E('p', {}, _('Subnet prefix is required.')), 'warning');
			return;
		}
		notify(callAdvertise(prefix, id), _('Subnet advertised.')).then(function(ok) {
			if (ok) window.location.reload();
		});
	});

	return E('div', { 'class': 'cbi-section' }, [
		E('h3', {}, _('Advertise subnet')),
		E('div', { 'class': 'cbi-value' }, [
			E('label', { 'class': 'cbi-value-title' }, _('CIDR')),
			E('div', { 'class': 'cbi-value-field' }, [ input, ' ', apply ])
		])
	]);
}

function renderExit(status) {
	var payload = statusPayload(status);
	var iface = payload.interface || payload;
	var provider = [
		button(_('Force provider on'), 'cbi-button-apply', function() {
			notify(callExit('on'), _('Provider override saved.'));
		}),
		button(_('Follow control approval'), 'cbi-button-reset', function() {
			notify(callExit('follow'), _('Following control approval.'));
		}),
		button(_('Veto provider'), 'cbi-button-remove', function() {
			notify(callExit('veto'), _('Provider veto saved.'));
		})
	];
	var peer = E('input', { 'type': 'text', 'placeholder': _('Exit peer public key (64 hex characters)') });
	var consumer = [
		button(_('Split tunnel (default)'), 'cbi-button-reset', function() {
			notify(callUseExit('off'), _('Split tunnel selected.'));
		}),
		button(_('Use an approved exit automatically'), 'cbi-button-apply', function() {
			notify(callUseExit('auto'), _('Full tunnel selected.'));
		}),
		peer,
		button(_('Use this exit'), 'cbi-button-apply', function() {
			var key = peer.value.trim();
			if (!/^[a-fA-F0-9]{64}$/.test(key)) {
				ui.addNotification(null, E('p', {}, _('Enter a 64-character hex public key.')), 'warning');
				return;
			}
			notify(callUseExit(key), _('Exit peer selected.'));
		})
	];
	function state(value) { return value === true ? _('Yes') : value === false ? _('No') : _('Unknown'); }
	return E('div', { 'class': 'cbi-section' }, [
		E('h3', {}, _('Exit provider')),
		E('p', {}, _('Control-approved exit') + ': ' + state(iface.self_exit)),
		E('p', {}, _('Forwarding/NAT active') + ': ' + state(iface.exit_active)),
		E('p', {}, _('Follow uses control approval; veto refuses provider duty. Force on does not grant control approval.')),
		E('div', {}, provider),
		E('h3', {}, _('Use an exit peer')),
		E('p', {}, _('Internet routing remains split until you explicitly choose an exit. These settings apply to all joined networks.')),
		E('div', {}, consumer)
	]);
}

return view.extend({
	load: function() {
		return Promise.all([callStatus(), uci.load('network').then(localSubnets).catch(function() { return []; })])
			.then(function(values) {
				var status = values[0];
				if (status.ok === false) throw new Error(status.message || _('Unable to read status'));
				return Promise.all(asArray(status.status).map(function(member) {
					var current = { status: member };
					return callRoutes(memberIface(current)).catch(function(err) { return { ok: false, message: err.message || String(err) }; })
						.then(function(routes) { return [current, routes, values[1]]; });
				}));
			});
	},

	render: function(members) {
		var self = this;
		if (!members.length) return E('p', {}, _('No memberships. Join a network first.'));
		return E('div', {}, members.map(function(data) {
			return E('section', {}, [E('h2', {}, memberIface(data[0])), self.renderMember(data)]);
		}));
	},

	renderMember: function(data) {
		var status = data[0] || {};
		var routeData = data[1] || {};
		var routes = routeList(routeData);
		var subnets = mergeSubnets(data[2] || [], subnetList(routeData));
		var id = routeData.iface || memberIface(status);
		if (routeData.ok === false) {
			return E('div', { 'class': 'cbi-map' }, [
				E('h2', {}, _('Subnets')),
				E('p', { 'class': 'alert-message error' }, routeData.message || _('Unable to read route approval state.')),
				renderExit(status)
			]);
		}

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('Subnets')),
			E('div', { 'class': 'cbi-map-descr' }, _('Advertised LAN routes and route approval state')),
			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Advertised subnets')),
				E('table', { 'class': 'table cbi-section-table' }, [
					E('tr', {}, [
						E('th', {}, _('CIDR')),
						E('th', {}, _('Source')),
						E('th', {}, _('Broadcast')),
						E('th', {}, _('Approval')),
						E('th', {}, _('Action'))
					]),
					renderRows(subnets, routes, id)
				])
			]),
			renderManual(id),
			renderExit(status)
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
