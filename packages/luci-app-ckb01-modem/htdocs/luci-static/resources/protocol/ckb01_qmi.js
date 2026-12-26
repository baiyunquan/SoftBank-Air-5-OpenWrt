'use strict';
'require form';
'require network';

network.registerErrorCode('TRANSPORT_NOT_READY', _('Modem transport is not ready yet.'));
network.registerErrorCode('ENDPOINT_NOT_CONFIRMED', _('Only measured PCIe endpoint 4 (type 3 / interface 4) is permitted.'));

return network.registerProtocol('ckb01_qmi', {
	getI18n: function() {
		return _('CKB01 5G QMI');
	},

	getIfname: function() {
		return this._ubus('l3_device') || 'rmnet_data0';
	},

	getPackageName: function() {
		return 'ckb01-modem';
	},

	isFloating: function() {
		return true;
	},

	isVirtual: function() {
		return true;
	},

	getDevices: function() {
		return null;
	},

	containsDevice: function(ifname) {
		return (network.getIfnameOf(ifname) == this.getIfname());
	},

	renderFormOptions: function(s) {
		var o;

		o = s.taboption('general', form.Value, 'apn', _('APN'));
		o.placeholder = '3gnet';
		o.default = '3gnet';
		o.validate = function(section_id, value) {
			if (value == null || value === '')
				return true;

			if (!/^[a-zA-Z0-9\-.]*[a-zA-Z0-9]$/.test(value))
				return _('Invalid APN provided');

			return true;
		};

		o = s.taboption('general', form.ListValue, 'endpoint', _('PCIe endpoint'),
			_('Hardware-verified CKB01 endpoint is PCIe type 3 / interface 4.'));
		o.value('4', _('4 (PCIe type 3 / interface 4)'));
		o.default = '4';
		o.rmempty = false;
	}
});
