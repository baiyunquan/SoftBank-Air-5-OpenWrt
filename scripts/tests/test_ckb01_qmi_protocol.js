/* Exercise the ckb01_qmi LuCI protocol definition with a minimal adapter. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const errors = {};
const registered = {};
const options = [];

class Option {
	constructor(tab, name, title, desc) {
		this.tab = tab;
		this.name = name;
		this.title = title;
		this.desc = desc;
		this.values = [];
	}
	value(k, v) {
		this.values.push([k, v]);
	}
}

const form = {
	Value: function Value() {},
	ListValue: function ListValue() {}
};

const network = {
	registerErrorCode(code, message) {
		errors[code] = message;
	},
	registerProtocol(name, spec) {
		registered[name] = spec;
		return spec;
	},
	getIfnameOf(ifname) {
		return ifname;
	}
};

const source = fs.readFileSync(
	path.join(__dirname, '../../packages/luci-app-ckb01-modem/htdocs/luci-static/resources/protocol/ckb01_qmi.js'),
	'utf8'
);

const proto = new Function('form', 'network', '_', source)(form, network, (s) => s);

assert.equal(proto, registered.ckb01_qmi);
assert(errors.TRANSPORT_NOT_READY && errors.TRANSPORT_NOT_READY.length > 0);
assert(errors.ENDPOINT_NOT_CONFIRMED && errors.ENDPOINT_NOT_CONFIRMED.length > 0);

assert.equal(proto.getI18n(), 'CKB01 5G QMI');
assert.notEqual(proto.getI18n(), 'Unknown');
assert.equal(proto.getPackageName(), 'ckb01-modem');
assert.equal(proto.isFloating(), true);
assert.equal(proto.isVirtual(), true);
assert.equal(proto.getDevices(), null);

const fallbackCtx = { ...proto, _ubus: () => null };
assert.equal(fallbackCtx.getIfname(), 'rmnet_data0');
assert.equal(fallbackCtx.containsDevice('rmnet_data0'), true);
assert.equal(fallbackCtx.containsDevice('wan'), false);

const customCtx = { ...proto, _ubus: (k) => (k === 'l3_device' ? 'rmnet_data1' : null) };
assert.equal(customCtx.getIfname(), 'rmnet_data1');
assert.equal(customCtx.containsDevice('rmnet_data1'), true);
assert.equal(customCtx.containsDevice('rmnet_data0'), false);

const section = {
	taboption(tab, type, name, title, desc) {
		const opt = new Option(tab, name, title, desc);
		opt.type = type;
		options.push(opt);
		return opt;
	}
};

proto.renderFormOptions(section);
const apn = options.find((o) => o.name === 'apn');
const endpoint = options.find((o) => o.name === 'endpoint');
assert(apn && apn.type === form.Value && apn.default === '3gnet');
assert.equal(apn.validate('cellular', ''), true);
assert.equal(apn.validate('cellular', null), true);
assert.equal(apn.validate('cellular', '3gnet'), true);
assert.equal(apn.validate('cellular', 'cmnet.example-1'), true);
assert.equal(apn.validate('cellular', 'bad apn'), 'Invalid APN provided');
assert.equal(apn.validate('cellular', '3gnet-'), 'Invalid APN provided');
assert.equal(apn.validate('cellular', 'foo/bar'), 'Invalid APN provided');

assert(endpoint && endpoint.type === form.ListValue && endpoint.default === '4');
assert.equal(endpoint.rmempty, false);
assert.deepEqual(endpoint.values.map((v) => v[0]), ['4']);

console.log('LuCI ckb01_qmi protocol: registration, errors, ifname, options, and validation passed');
