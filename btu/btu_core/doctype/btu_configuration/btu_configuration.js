// btu_configuration.js

// The text beside one suggestion: the exact function, then which Tasks call it.
// MultiCheck puts a label into the page as HTML, so every value is escaped.
var BTU_SHOWN_TASKS = 3;  // var, not const: a script evaluated twice must not redeclare it
function btuDescribeSuggestion(each) {
	const esc = frappe.utils.escape_html;
	const shown = (each.tasks || []).slice(0, BTU_SHOWN_TASKS).map(esc);
	const hidden = each.count - shown.length;
	const used = each.count == 1
		? __('Used by 1 BTU Task')
		: __('Used by {0} BTU Tasks', [each.count]);
	const more = hidden > 0 ? __('and {0} more', [hidden]) : '';
	const caveat = each.uncertain
		? `<br><span class="text-muted"><i>${__('Compiled or re-exported: its real name is only checked when it runs.')}</i></span>`
		: '';
	return `<b>${esc(each.prefix)}</b><br><span class="text-muted">${used}: ${[shown.join('; '), more].filter(Boolean).join('; ')}</span>${caveat}`;
}

// ---- Security tab: pure functions that turn the server's policy status into HTML ----------------------
// `headline`, `explanation` and each warning's `html` are built (and escaped) on the server. Everything
// else that comes from a user is escaped here.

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

function btuRender(frm, fieldname, html) {
	const field = frm.get_field(fieldname);
	if (field) {
		field.$wrapper.html(html);
	}
}

function btuValues(prefixes, none_text) {
	const esc = frappe.utils.escape_html;
	return prefixes && prefixes.length
		? prefixes.map((each) => `<code>${esc(each)}</code>`).join(', ')
		: `<i class="text-muted">${none_text}</i>`;
}

function btuWarningBlocks(policy, fieldname) {
	// The warnings that belong beside one DocField. Red is something broken, orange something to consider.
	return (policy.warnings || [])
		.filter((warning) => warning.field === fieldname)
		.map((warning) => `<div class="alert ${warning.severity === 'red' ? 'alert-danger' : 'alert-warning'}">${warning.html}</div>`)
		.join('');
}

function btuPolicySummaryHtml(policy) {
	// One small table: is a list set in each place, where, what it says, and a button to suggest one.
	const esc = frappe.utils.escape_html;
	const state = (prefixes) => (prefixes && prefixes.length ? __('On') : __('Off'));
	const button = (css_class, label, hint) =>
		`<button type="button" class="btn btn-default btn-xs ${css_class}" title="${esc(hint)}">${label}</button>`;
	const site_config_value = policy.site_config_prefixes === null
		? `<i class="text-muted">${__('not set')}</i>`
		: btuValues(policy.site_config_prefixes, __('empty'));
	const rows = [
		[state(policy.site_config_prefixes),
			`<code>site_config.json</code><br><span class="text-muted"><i>${__('key')} <code>${esc(policy.site_config_key)}</code></i></span>`,
			site_config_value,
			button('btu-suggest-site-config', __('Suggest site_config.json List'),
				__('Builds the command that puts a list in site_config.json, where a System Manager cannot change it.'))],
		[state(policy.table_prefixes), __('See table below'), btuValues(policy.table_prefixes, __('empty')),
			button('btu-suggest-table', __('Suggest from existing Tasks'),
				__('Lists the exact functions your Tasks call and previews what a list would block. Nothing changes until you save.'))],
		[__('On'), __('Always allowed'), btuValues(policy.built_in_prefixes, ''), ''],
	];
	const body = rows.map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join('')}</tr>`).join('');
	return `<table class="table table-bordered table-sm" style="max-width: 960px;">` +
		`<thead><tr><th>${__('On/Off')}</th><th>${__('Where the list is set')}</th><th>${__('Current value')}</th><th>${__('Suggestions')}</th></tr></thead>` +
		`<tbody>${body}</tbody></table>` +
		btuWarningBlocks(policy, 'task_policy_html');
}

// The Security tab's section headings are the tab's real headings: make them bigger and bold.
frappe.dom.set_style(`
	.form-layout [data-fieldname="sb_task_policy"] .section-head,
	.form-layout [data-fieldname="sb_task_prefixes"] .section-head {
		font-size: var(--text-2xl, 1.25rem);
		font-weight: 700;
	}
	.form-layout [data-fieldname="allowed_task_prefixes"] .grid-field > .control-label,
	.form-layout [data-fieldname="allowed_task_prefixes"] .grid-field > .help,
	.form-layout [data-fieldname="allowed_task_prefixes"] .grid-field > .grid-description {
		display: none;
	}
`, 'btu-security-headings');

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
		btuStyleBanners(frm);
	}

	,show_site_config_suggestion: function (frm) {
		frappe.xcall('btu.btu_core.task_policy.get_task_prefix_suggestions').then((suggestions) => {
			if (!suggestions.length) {
				frappe.msgprint(__('No BTU Tasks need anything beyond BTU\'s own functions, so there is nothing to suggest.'));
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
					{fieldtype: 'HTML', fieldname: 'help', options: `<p class="text-muted">${__('A System Manager cannot change this list from the Desk: it lives in {0} on the server. Built from the function paths of your existing Tasks, one exact function each.<br>Entries that give Tasks operating-system access (such as os or subprocess) start unticked. BTU\'s own sample and diagnostic functions are always allowed and need not be listed.', ['<b><code>site_config.json</code></b>'])}</p>` +
						(current.length ? `<p class="text-warning">${__('{0} already sets: {1}. Running the command replaces it.', ['<b><code>site_config.json</code></b>', `<code>${esc(current.join(', '))}</code>`])}</p>` : '')},
					{fieldtype: 'MultiCheck', fieldname: 'choices', options: options, columns: 1},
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
			dialog.get_field('choices').$wrapper.find('.control-label').hide();  // the list needs no "Prefixes" label
			dialog.get_field('choices').$wrapper.on('change', 'input', refresh);
			dialog.show();
			refresh();
		});
	}

	,show_task_policy: function (frm) {
		// Security tab: where the list is set. Each warning is shown beside the DocField it is about,
		// and in full at the top of the form.
		const policy = (frm.doc.__onload || {}).btu_task_policy;
		if (!policy) {
			return;
		}
		btuRender(frm, 'task_policy_html', btuPolicySummaryHtml(policy));
		const summary = frm.get_field('task_policy_html').$wrapper;
		summary.find('.btu-suggest-site-config').off('click').on('click', () => frm.events.show_site_config_suggestion(frm));
		summary.find('.btu-suggest-table').off('click').on('click', () => frm.events.show_table_suggestion(frm));
		btuRender(frm, 'task_prefixes_warnings_html', btuWarningBlocks(policy, 'task_prefixes_warnings_html'));
		btuRender(frm, 'scheduled_task_user_warning_html', btuWarningBlocks(policy, 'scheduled_task_user_warning_html'));
		btuRender(frm, 'default_email_account_warning_html', btuWarningBlocks(policy, 'default_email_account_warning_html'));
		frm.events.show_security_banner(frm, policy);
	}

	,show_security_banner: function (frm, policy) {
		// The warnings, up top with the other warnings: one block each, with a link to the setting it is about.
		const esc = frappe.utils.escape_html;
		for (const warning of policy.warnings || []) {
			const color = warning.severity === 'red' ? 'red' : 'orange';
			frm.dashboard.set_headline_alert(
				`${warning.short} <a href="#" class="btu-go-to" data-goto="${esc(warning.goto || '')}">${__('Go to it')}</a>`,
				color,
				true
			);
		}
		frm.layout.message.find('.btu-go-to').off('click').on('click', (event) => {
			event.preventDefault();
			frm.scroll_to_field($(event.currentTarget).attr('data-goto'));
		});
	}

	,show_table_suggestion: function (frm) {
		// Propose exact functions from the Tasks that exist, and preview what an allow-list would block.
		// Only exact functions are ever suggested: a module would also allow what is added to it later.
		const existing = (frm.doc.allowed_task_prefixes || []).map((row) => row.prefix).filter(Boolean);
		frappe.xcall('btu.btu_core.task_policy.get_task_prefix_suggestions', {exclude: JSON.stringify(existing)}).then((suggestions) => {
			if (!suggestions.length) {
				frappe.msgprint(existing.length
					? __('Every function your Tasks call is already covered by the table, so there is nothing new to suggest.')
					: __('No BTU Tasks need anything beyond BTU\'s own functions, so there is nothing to suggest.'));
				return;
			}
			const options = suggestions.map((each) => ({
				label: btuDescribeSuggestion(each),
				value: each.prefix,
				checked: !each.risky,
			}));
			const chosen = () => (dialog.get_value('choices') || []).concat(existing);
			// Always shown, and redrawn as you tick: what the list would block. A Task the table already
			// covers is never counted, so it never gets a red warning.
			const preview = () => {
				frappe.xcall('btu.btu_core.task_policy.preview_task_prefixes', {prefixes: JSON.stringify(chosen())}).then((result) => {
					const esc = frappe.utils.escape_html;
					const html = result.blocked.length
						? `<p class="text-danger">${__('{0} of {1} Tasks would be blocked:', [result.blocked.length, result.total])}</p><ul>` +
							result.blocked.map((each) => `<li>${esc(each.task)}: <code>${esc(each.function_string)}</code></li>`).join('') + '</ul>'
						: `<p class="text-success">${__('No Task would be blocked ({0} checked). This checks the text of each path only.', [result.total])}</p>`;
					// Nothing here promises more than was checked: some functions can only be judged when they run.
					const caveat = result.uncertain_count
						? `<p class="text-muted"><i>${__('{0} of these call compiled or re-exported functions, whose real names BTU can only check when they run. If the list refuses one, the message says what to add.', [result.uncertain_count])}</i></p>`
						: '';
					dialog.get_field('preview').$wrapper.html(html + caveat);
				});
			};
			const dialog = new frappe.ui.Dialog({
				title: __('Suggested Allowed Prefixes'),
				fields: [
					{fieldtype: 'HTML', fieldname: 'help', options: `<p class="text-muted">${__('Built from the function paths of your existing Tasks.<br>Entries that give Tasks operating-system access (such as os or subprocess) start unticked.')}</p>`},
					{fieldtype: 'HTML', fieldname: 'preview'},
					{fieldtype: 'MultiCheck', fieldname: 'choices', options: options, columns: 1},
				],
				primary_action_label: __('Add and save'),
				primary_action: () => {
					// Saving writes the whole form, so only save for the user when nothing else on it was
					// waiting to be saved. Otherwise add the rows and leave the Save to them.
					const was_dirty = frm.is_dirty();
					const to_add = (dialog.get_value('choices') || []).filter((prefix) => !existing.includes(prefix));
					dialog.hide();
					if (!to_add.length) {
						frappe.show_alert({message: __('Nothing was ticked, so nothing was added.'), indicator: 'orange'});
						return;
					}
					for (const prefix of to_add) {
						frm.add_child('allowed_task_prefixes', {prefix: prefix});
					}
					frm.refresh_field('allowed_task_prefixes');
					frm.dirty();
					if (was_dirty) {
						frappe.show_alert({message: __('Added. The form has other unsaved changes, so review them and Save.'), indicator: 'orange'});
						return;
					}
					frm.save().then(() => {
						frappe.show_alert({message: __('Added and saved.'), indicator: 'green'});
					});
				},
			});
			dialog.get_field('choices').$wrapper.find('.control-label').hide();  // the list needs no "Prefixes" label
			dialog.get_field('choices').$wrapper.on('change', 'input', preview);
			dialog.show();
			preview();
		});
	}

	,show_frappe_scheduler_warning: function (frm) {
		// BTU marks stuck runs Timeout from Frappe's own scheduler. If it's off, say so.
		if (!(frm.doc.__onload || {}).frappe_scheduler_inactive) {
			return;
		}
		frm.dashboard.set_headline_alert(
			__("Frappe's scheduler is not running on this site (disabled, paused, or in maintenance mode). BTU uses it to mark stuck runs as Timeout; without it, a crashed run stays In-Progress and blocks later runs of its Task. Enable it with: bench --site {0} enable-scheduler", [frappe.boot.sitename || 'YOUR_SITE']),
			'orange',
			true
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
				status.polling ? 'green' : 'red',
				true
			);
		} else {
			frm.dashboard.set_headline_alert(__('BTU Scheduler (webserver mode): no poll recorded yet.'), 'red', true);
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
