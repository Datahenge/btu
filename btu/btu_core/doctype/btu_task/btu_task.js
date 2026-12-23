// Copyright (c) 2021-2026, Datahenge LLC and contributors
// For license information, please see license.txt

function btuStyleBanners(frm) {
	// The messages at the top look like the warnings beside the fields: Frappe's alert colors (which
	// also follow dark mode), and a step smaller than the form's text (13px, not 14px). Done per form,
	// on its own message area, so other forms' messages are unchanged.
	const alerts = {orange: 'warning', red: 'danger'};
	frm.layout.message.find('.form-message').each((_, element) => {
		const block = $(element);
		block.css('font-size', 'var(--text-sm)');
		for (const [color, alert] of Object.entries(alerts)) {
			if (block.hasClass(color)) {
				block.css({
					'background': `var(--alert-bg-${alert})`,
					'border-color': `var(--alert-bg-${alert})`,
					'color': `var(--alert-text-${alert})`,
				});
			}
		}
	});
}

frappe.ui.form.on('BTU Task', {
	onload(frm) {
		frm.set_query('queue_name', 'btu.btu_core.form_options.get_rq_queue_names');
		if (frm.is_new()) {
			frappe.xcall('btu.btu_core.task_defaults.get_new_task_defaults').then((defaults) => {
				if (!defaults) {
					return;
				}
				for (const [fieldname, value] of Object.entries(defaults)) {
					frm.set_value(fieldname, value);
				}
			});
		}
	},

	refresh(frm) {
		if (frm.doc.docstatus == 1) {
			frm.add_custom_button(__('Unlock (revert to Draft)'), () => frm.events._revert_to_draft(frm));
		}
		frm.events._show_active_run(frm);
		frm.events._show_policy_notice(frm);
		btuStyleBanners(frm);
	},

	_show_policy_notice(frm) {
		// The site may limit which functions Tasks can call (BTU Configuration > Security).
		const notice = (frm.doc.__onload || {}).btu_task_policy_notice;
		if (!notice) {
			return;
		}
		if (notice.blocked) {
			frm.dashboard.set_headline_alert(
				__('This site restricts which functions Tasks may call, and this Task\'s function is not allowed. It cannot be saved or run until it is added to the allow-list (BTU Configuration, Security tab).'),
				'red',
				true
			);
		} else if (notice.risky_module) {
			frm.dashboard.set_headline_alert(
				__('This Task calls a function from "{0}", which can run commands or change files on the server. You can restrict which functions Tasks may call (BTU Configuration, Security tab).', [frappe.utils.escape_html(notice.risky_module)]),
				'orange',
				true
			);
		}
	},

	_show_active_run(frm) {
		// An In-Progress run blocks new runs of this Task (one at a time). Say so, and say until when.
		const run = (frm.doc.__onload || {}).btu_active_run;
		if (!run) {
			return;
		}
		const started = frappe.datetime.str_to_user(run.started);
		const minutes = Math.round(run.max_task_duration / 60);
		frm.dashboard.set_headline_alert(
			__('A run is still In-Progress ({0}, started {1}). New runs are skipped until it finishes, or until BTU marks it Timeout after {2} minutes.',
				[`<a href="/app/btu-task-log/${run.log}">${run.log}</a>`, started, minutes]),
			'orange',
			true
		);
	},

	button_run_on_webserver(frm) {
		frm.events._run_task_on_webserver(frm);
	},

	button_push_into_queue(frm) {
		frappe.call({
			doc: frm.doc,
			method: 'btn_push_into_queue',
			freeze: true,
			freeze_message: __('Submitting to Redis Queue...'),
			error: (r) => {
				frappe.msgprint({
					title: __('Queue submission failed'),
					indicator: 'red',
					message: r?.message || __('Unable to submit task to the Redis queue.'),
				});
			},
		});
	},

	_revert_to_draft(frm) {
		frappe.call({
			doc: frm.doc,
			method: 'revert_to_draft',
			callback: function () {
				frm.reload_doc();
				frm.refresh();
			},
		});
	},

	_run_task_on_webserver(frm) {
		let message = "Running Task '" + frm.doc.name + "' on web server.";
		message += " <br> Will send an Alert on completion (do not refresh your browser).";
		frappe.msgprint(message);
		frappe.call({
			doc: frm.doc,
			method: 'btn_run_on_webserver',
			callback: function (r) {
				let log_message = ` <br>Check log '${r.message[2]}' for details.`;

				if (r.message[1] == true) {
					frappe.show_alert({
						message: __('Task Successful' + log_message),
						indicator: 'green',
					});
				} else {
					frappe.show_alert({
						message: __('Task Failed' + log_message),
						indicator: 'red',
					});
				}
			},
		});
	},
});
