'use strict';
'require view';
'require fs';
'require ui';

const actions = [
	[ 'status', _('Refresh status'), false ],
	[ 'probe', _('Run read-only probe'), false ],
	[ 'discover', _('Discover MHI channels'), false ],
	[ 'cellular-up', _('Bring cellular up'), true ],
	[ 'cellular-down', _('Bring cellular down'), true ],
	[ 'radio-auto', _('Restore automatic radio'), true ],
	[ 'radio-n78', _('Temporary n78 test'), true ],
	[ 'profile-cu', _('Activate CU profile'), true ],
	[ 'profile-restore', _('Restore saved profile'), true ]
];

function run(action) {
	return fs.exec('/usr/libexec/ckb01-modem-luci', [ action ]).then(function(reply) {
		let output = (reply.stdout || '') + (reply.stderr ? '\n' + reply.stderr : '');
		if (!output.trim())
			output = _('Command completed with exit code %d').format(reply.code);
		return { code: reply.code, output: output.trim() };
	});
}

return view.extend({
	load: function() {
		return run('status').catch(function(error) {
			return { code: 1, output: error.message || String(error) };
		});
	},

	render: function(initial) {
		let output = E('pre', { 'class': 'cbi-section' }, initial.output || _('No status output'));
		let buttons = actions.map(function(item) {
			let button = E('button', {
				'class': 'btn cbi-button ' + (item[2] ? 'cbi-button-action' : 'cbi-button-neutral'),
				'type': 'button',
				'data-action': item[0]
			}, [ item[1] ]);
			button.addEventListener('click', function() {
				let action = this.dataset.action;
				ui.showModal(_('CKB01 SDX55'), [
					E('p', { 'class': 'spinning' }, _('Running %s…').format(action))
				]);
				run(action).then(function(result) {
					output.textContent = result.output;
					ui.hideModal();
					if (result.code)
						ui.addNotification(null, E('p', _('The command returned exit code %d.').format(result.code)), 'warning');
				}).catch(function(error) {
					ui.hideModal();
					output.textContent = error.message || String(error);
					ui.addNotification(null, E('p', _('Unable to run the modem command.')), 'error');
				});
			});
			return button;
		});
		return E([ E('h2', {}, [ _('CKB01 SDX55 modem') ]),
			E('p', {}, [ _('Read QMI/QRTR state and run the existing guarded modem operations. Profile changes require the USB backup mount.') ]),
			E('div', { 'class': 'cbi-section-descr' }, buttons), output ]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
