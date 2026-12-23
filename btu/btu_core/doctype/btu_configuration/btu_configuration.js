// btu_configuration.js

// The text beside one suggested prefix: the prefix, then which Tasks use it and what they call.
// MultiCheck puts a label into the page as HTML, so every value is escaped.
const BTU_SHOWN_TASKS = 3;
function btuDescribeSuggestion(each) {
	const esc = frappe.utils.escape_html;
	const functions = each.functions || [];
	const shown = functions.slice(0, BTU_SHOWN_TASKS)
		.map((use) => `${esc(use.task)} calls <code>${esc(use.function_string)}</code>`);
	const hidden = each.count - shown.length;
	const used = each.count == 1
		? __('Used by 1 BTU Task')
		: __('Used by {0} BTU Tasks', [each.count]);
	const more = hidden > 0 ? __('and {0} more', [hidden]) : '';
	return `<b>${esc(each.prefix)}</b><br><span class="text-muted">${used}: ${[shown.join('; '), more].filter(Boolean).join('; ')}</span>`;
}

// Copyright (c) 2021-2026, Datahenge LLC and contributors
// For license information, please see license.txt

frappe.ui.form.on('BTU Configuration', {

	refresh: function(frm) {
		frm.set_query('queue_name', 'btu.btu_core.form_options.get_rq_queue_names');
		frm.events.add_button_list_failed_jobs(frm);
		frm.events.add_button_describe_job(frm);
		frm.events.add_button_delete_failed_jobs(frm);
		frm.events.show_scheduler_status(frm);
		frm.events.show_frappe_scheduler_warning(frm);
		frm.events.show_task_policy(frm);
		frm.events.add_button_site_config_suggestion(frm);
	}

	,add_button_site_config_suggestion: function (frm) {
		// A top-level button, separate from the Security tab's "add to the table": this one makes a command
		// for site_config.json, the list a System Manager cannot change from the Desk.
		frm.add_custom_button(__('Suggest site_config.json List'), () => frm.events.show_site_config_suggestion(frm));
	}

	,show_site_config_suggestion: function (frm) {
		frappe.xcall('btu.btu_core.task_policy.get_task_prefix_suggestions').then((suggestions) => {
			if (!suggestions.length) {
				frappe.msgprint(__('No BTU Tasks outside the btu package were found, so there is nothing to suggest. "btu" is always allowed and need not be listed.'));
				return;
			}
			const esc = frappe.utils.escape_html;
			const policy = (frm.doc.__onload || {}).btu_task_policy || {};
			const current = policy.source === 'site_config' ? (policy.prefixes || []) : [];
			const options = suggestions.map((each) => ({
				label: btuDescribeSuggestion(each),
				value: each.prefix,
				checked: !each.risky,
			}));
			const dialog = new frappe.ui.Dialog({
				title: __('Suggested site_config.json List'),
				size: 'large',
				fields: [
					{fieldtype: 'HTML', fieldname: 'help', options: `<p class="text-muted">${__('A System Manager cannot change this list from the Desk: it lives in {0} on the server. Built from the function paths of your existing Tasks. Entries that give Tasks operating-system access (such as os or subprocess) start unticked. "btu" is always allowed and need not be listed.', ['<b><code>site_config.json</code></b>'])}</p>` +
						(current.length ? `<p class="text-warning">${__('{0} already sets: {1}. Running the command replaces it.', ['<b><code>site_config.json</code></b>', `<code>${esc(current.join(', '))}</code>`])}</p>` : '')},
					{fieldtype: 'MultiCheck', fieldname: 'choices', label: __('Prefixes'), options: options, columns: 1},
					{fieldtype: 'HTML', fieldname: 'command'},
				],
				primary_action_label: __('Copy command'),
				primary_action: () => {
					if (!dialog.command_text) {
						frappe.show_alert({message: __('Choose at least one prefix.'), indicator: 'orange'});
						return;
					}
					frappe.utils.copy_to_clipboard(dialog.command_text);
				},
			});
			const refresh = () => {
				const chosen = dialog.get_value('choices') || [];
				frappe.xcall('btu.btu_core.task_policy.get_site_config_command', {prefixes: JSON.stringify(chosen)}).then((result) => {
					dialog.command_text = result.command;
					dialog.get_field('command').$wrapper.html(result.command
						? `<p>${__('Run this on the server:')}</p><pre style="white-space: pre-wrap;">${esc(result.command)}</pre>`
						: `<p class="text-muted">${__('Choose at least one prefix.')}</p>`);
				});
			};
			dialog.get_field('choices').$wrapper.on('change', 'input', refresh);
			dialog.show();
			refresh();
		});
	}

	,show_task_policy: function (frm) {
		// Security tab: say what limits which functions Tasks may call, and where that limit comes from.
		const policy = (frm.doc.__onload || {}).btu_task_policy;
		const field = frm.get_field('task_policy_html');
		if (!policy || !field) {
			return;
		}
		const esc = frappe.utils.escape_html;
		const lines = [];
		if (!policy.enforced) {
			lines.push(`<div class="alert alert-warning"><b>${__('Unrestricted.')}</b> ` +
				__('A Task can call any Python function on this server, and scheduled Tasks run as {0}. Anyone who can write a BTU Task can therefore run any code the worker can.', [esc(policy.scheduled_task_user)]) +
				` ${__('To restrict it, use "Suggest from existing Tasks" below, or set {0} in site_config.json.', [`<code>${esc(policy.site_config_key)}</code>`])}</div>`);
		} else if (policy.source === 'site_config') {
			const extra = policy.additional_prefixes || [];
			lines.push(`<div class="alert alert-info"><b>${__('Locked by site_config.json.')}</b> ` +
				__('A System Manager cannot remove these: {0}. "btu" is always allowed.', [`<code>${esc(policy.prefixes.join(', ') || '-')}</code>`]) +
				` ${extra.length
					? __('The table below adds more restrictions: a function must also be under one of {0}.', [`<code>${esc(extra.join(', '))}</code>`])
					: __('The table below can add more restrictions on top of them, but never remove any.')}</div>`);
			const outside = policy.additional_prefixes_outside_site_config || [];
			if (outside.length) {
				lines.push(`<div class="alert alert-warning">${__('Not covered by the site_config.json list, so nothing under them can run: {0}', [`<code>${esc(outside.join(', '))}</code>`])}</div>`);
			}
		} else {
			lines.push(`<div class="alert alert-info"><b>${__('Restricted by the table below.')}</b> ` +
				__('Allowed prefixes: {0}. "btu" is always allowed.', [`<code>${esc(policy.prefixes.join(', '))}</code>`]) +
				` ${__('A System Manager can edit this table. For a limit they cannot change, set {0} in site_config.json: {1}', [`<code>${esc(policy.site_config_key)}</code>`, `<code>${esc(policy.site_config_example)}</code>`])}</div>`);
		}
		for (const problem of policy.problems || []) {
			lines.push(`<div class="alert alert-danger">${esc(problem)}</div>`);
		}
		if (policy.runs_as_administrator) {
			lines.push(`<div class="alert alert-warning">${__('Scheduled Tasks run as Administrator. Create a dedicated, low-privilege user and choose it in "Run Scheduled Tasks As" (Misc tab).')}</div>`);
		}
		if (!policy.enforced && (policy.risky_tasks || []).length) {
			const items = policy.risky_tasks.map((each) => `<li>${esc(each.task)}: <code>${esc(each.function_string)}</code></li>`).join('');
			lines.push(`<div class="alert alert-warning">${__('These Tasks call functions that can run commands or change files:')}<ul>${items}</ul></div>`);
		}
		field.$wrapper.html(lines.join(''));
	}

	,btn_suggest_task_prefixes: function (frm) {
		// Propose prefixes from the Tasks that exist, and preview what an allow-list would block.
		frappe.xcall('btu.btu_core.task_policy.get_task_prefix_suggestions').then((suggestions) => {
			if (!suggestions.length) {
				frappe.msgprint(__('No BTU Tasks outside the btu package were found, so there is nothing to suggest.'));
				return;
			}
			const existing = (frm.doc.allowed_task_prefixes || []).map((row) => row.prefix);
			const options = suggestions.map((each) => ({
				label: btuDescribeSuggestion(each),
				value: each.prefix,
				checked: !each.risky && !existing.includes(each.prefix),
			}));
			const chosen = (dialog) => (dialog.get_value('choices') || []).concat(existing);
			const dialog = new frappe.ui.Dialog({
				title: __('Suggested Allowed Prefixes'),
				fields: [
					{fieldtype: 'HTML', fieldname: 'help', options: `<p class="text-muted">${__('Built from the function paths of your existing Tasks. Entries that give Tasks operating-system access (such as os or subprocess) start unticked.')}</p>`},
					{fieldtype: 'MultiCheck', fieldname: 'choices', label: __('Prefixes'), options: options, columns: 1},
					{fieldtype: 'Button', fieldname: 'preview_button', label: __('Preview: which Tasks would be blocked?'), click: () => {
						frappe.xcall('btu.btu_core.task_policy.preview_task_prefixes', {prefixes: JSON.stringify(chosen(dialog))}).then((result) => {
							const esc = frappe.utils.escape_html;
							const html = result.blocked.length
								? `<p class="text-danger">${__('{0} of {1} Tasks would be blocked:', [result.blocked.length, result.total])}</p><ul>` +
									result.blocked.map((each) => `<li>${esc(each.task)}: <code>${esc(each.function_string)}</code></li>`).join('') + '</ul>'
								: `<p class="text-success">${__('No Task would be blocked ({0} checked). This checks the text of each path only.', [result.total])}</p>`;
							dialog.get_field('preview').$wrapper.html(html);
						});
					}},
					{fieldtype: 'HTML', fieldname: 'preview'},
				],
				primary_action_label: __('Add to table'),
				primary_action: () => {
					for (const prefix of dialog.get_value('choices') || []) {
						if (!existing.includes(prefix)) {
							frm.add_child('allowed_task_prefixes', {prefix: prefix});
						}
					}
					frm.refresh_field('allowed_task_prefixes');
					frm.dirty();
					dialog.hide();
					frappe.show_alert({message: __('Added. Review the table, then Save to turn the allow-list on.'), indicator: 'green'});
				},
			});
			dialog.show();
		});
	}

	,show_frappe_scheduler_warning: function (frm) {
		// BTU marks stuck runs Timeout from Frappe's own scheduler. If it's off, say so.
		if (!(frm.doc.__onload || {}).frappe_scheduler_inactive) {
			return;
		}
		frm.set_intro(
			__("Frappe's scheduler is not running on this site (disabled, paused, or in maintenance mode). BTU uses it to mark stuck runs as Timeout; without it, a crashed run stays In-Progress and blocks later runs of its Task. Enable it with: bench --site {0} enable-scheduler", [frappe.boot.sitename || 'YOUR_SITE']),
			'orange'
		);
	}

	,show_scheduler_status: function (frm) {
		// Webserver mode: a ping cannot be answered, so disable the button and show the last poll.
		const status = (frm.doc.__onload || {}).btu_scheduler_status;
		if (!status || !status.poll_mode) {
			return;
		}
		const button = frm.get_field('btn_send_ping');
		if (button && button.$input) {
			button.$input.prop('disabled', true);
			button.set_description(__('Unavailable in webserver mode: the scheduler cannot answer a ping.'));
		}
		if (status.last_poll_utc) {
			frm.dashboard.set_headline_alert(
				__('BTU Scheduler (webserver mode) last polled {0} seconds ago.', [status.seconds_since_poll]),
				status.polling ? 'green' : 'red'
			);
		} else {
			frm.dashboard.set_headline_alert(__('BTU Scheduler (webserver mode): no poll recorded yet.'), 'red');
		}
	}

	,add_button_list_failed_jobs: function (frm) {
		// This function adds a button "List Failed RQ Jobs"
		frm.add_custom_button(__('List Failed RQ Jobs'), () => {
			frappe.call({
					type:"GET",
					method:"btu.btu_core.rq_admin.list_failed_jobs",
				}).done(() => {
					frm.reload_doc();
				}).fail(() => {
					console.log("Error while listing Failed RQ Jobs.")					
				});
		}, 'Redis Queue');
	}

	,add_button_describe_job: function (frm) {

		frm.add_custom_button(__('Describe Job'), () => {

			var my_dialog = new frappe.ui.Dialog({
				title: 'Describe Job',
				width: 100,
				fields: [
					{
						fieldtype: 'Autocomplete',
						fieldname: 'queue_name',
						label: __('Queue'),
						default: 'default',
						reqd: 1,
					},
					{
						'fieldtype': 'Data',
						'fieldname': 'job_id',
						'label': __('Job Id'),					
						reqd: 1
					}
				]
			});

			my_dialog.fields_dict.queue_name.set_query(
				'btu.btu_core.form_options.get_rq_queue_names'
			);

			my_dialog.set_primary_action(__('Show'), args => {

				frappe.call({
					type:"POST",
					method:"btu.btu_core.rq_admin.print_job_details",
					args: {
						"queue_name": args.queue_name,
						"job_id": args.job_id
					}
				}).done(() => {
					my_dialog.hide();
				}).fail(() => {
					my_dialog.hide();
				});
			});

			my_dialog.show();

		}, 'Redis Queue');
	}

	,add_button_delete_failed_jobs: function (frm) {
		// This function adds a button "Deleted Failed RQ Jobs"
		frm.add_custom_button(__('Delete Failed RQ Jobs'), () => {

			var my_dialog = new frappe.ui.Dialog({
				title: 'Delete Failed RQ Jobs',
				width: 100,
				fields: [
					{
						'fieldtype': 'Date',
						'fieldname': 'date_from',
						'label': __('From Date'),
						'default': frappe.datetime.add_days(frappe.datetime.get_today(), -28),
						reqd: 1
					},
					{
						'fieldtype': 'Date',
						'fieldname': 'date_to',
						'label': __('To Date'),
						'default': frappe.datetime.add_days(frappe.datetime.get_today(), -1),
						reqd: 1
					},
					{
						'fieldtype': 'Data',
						'fieldname': 'wildcard_text',
						'label': __('Wildcard Text'),					
						reqd: 0
					}

				]
			});

			my_dialog.set_primary_action(__('Run'), args => {

				frappe.call({
					type:"DELETE",
					method:"btu.btu_core.rq_admin.remove_failed_jobs",
					args: { 
						"date_from": args.date_from,
						"date_to": args.date_to,
						"wildcard_text": args.wildcard_text
					}
				}).done(() => {
					my_dialog.hide();
				}).fail(() => {
					my_dialog.hide();
				});
			});

			my_dialog.show();

		}, 'Redis Queue');

	}  //end of function

});
