"""RQ worker handlers for BTU Run Later document execution."""

import json

import frappe

from btu.btu_core.doctype.btu_task.btu_task import create_and_run_one_shot


def enqueued_run_later_instance(run_later_key: str) -> None:
	"""Execute a BTU Run Later record (normally invoked from an RQ worker)."""
	# NOTE: This function will normally be running via RQ Workers.

	# Lock down the BTU Run Later record
	# TODO: The called function may contain a SQL Commit.  Which would break this lock.
	#       So I should lock using a different SQL transaction.
	doc_run_later = frappe.get_doc("BTU Run Later", run_later_key, for_update=True)
	# instantiate a class
	# write some logs
	# do some other stuff.
	try:
		if doc_run_later.btu_task:
			frappe.logger("btu").info("Running BTU Task '%s' on web server.", doc_run_later.btu_task)
			doc_btu_task = frappe.get_doc("BTU Task", doc_run_later.btu_task)
			_function_name, succeeded, log_name = doc_btu_task.run_task_on_webserver()
		else:
			frappe.logger("btu").info(
				"Creating and running a One-Shot task in the current thread of execution."
			)
			# Run a One-Shot task, but don't enqueue...we're already in one.
			raw_arguments = doc_run_later.btu_task_arguments
			arguments = json.loads(raw_arguments) if raw_arguments else {}
			task_name = create_and_run_one_shot(
				short_description=doc_run_later.new_task_name,
				function_path=doc_run_later.new_task_function_path,
				arguments=arguments,
				queue_name=None,
			)
			succeeded, log_name = _latest_log_result(task_name)

		# NOTE: Commits could have just happened, which will undo my Locks.

	except Exception as ex:
		# BTU couldn't start (or finish starting) the work.
		frappe.logger("btu").error("Error during enqueued_run_later_instance(): %s", ex)
		succeeded, log_name = False, None

	# The task's own exceptions are caught by the runner and recorded as a Failed Task Log, so the
	# returned success flag, not the absence of an exception, decides the outcome. A run that
	# wrote no log at all (for example, missing mandatory arguments) also counts as a failure.
	if succeeded:
		doc_run_later.last_result = "Success"
		doc_run_later.execution_status = "Completed"
	else:
		frappe.logger("btu").warning(
			"BTU Run Later %s failed (Task Log: %s).", doc_run_later.name, log_name or "none"
		)
		doc_run_later.last_result = "Error"
		doc_run_later.execution_status = "Pending Future" if doc_run_later.can_retry() else "Abandoned"
	try:
		doc_run_later.save()
	finally:
		frappe.db.commit()


def _latest_log_result(task_name: str) -> tuple[bool, str | None]:
	"""Return (succeeded, log name) for the most recent BTU Task Log of task_name."""
	row = frappe.db.get_value(
		"BTU Task Log",
		{"task": task_name},
		["name", "success_fail"],
		order_by="creation desc",
		as_dict=True,
	)
	if not row:
		return False, None
	return row.success_fail == "Success", row.name
