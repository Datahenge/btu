// btu_configuration.js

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
