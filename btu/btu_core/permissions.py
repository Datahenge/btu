"""Permission guard for BTU controller methods that the browser or an API client can call."""

# Copyright (c) 2021-2026, Datahenge LLC and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


def authorize_doc_method(doc: Document, ptype: str = "write") -> None:
	"""Guard a ``@frappe.whitelist()`` controller method. Call this first, in every one.

	Frappe's ``run_doc_method`` builds ``doc`` from JSON in the request body, then checks only that
	the caller may *read* it. Nothing in that JSON can be trusted: not the field values, and not the
	child rows. So this function:

	1. rejects a document that is not saved, since the database holds nothing to trust;
	2. reloads ``doc`` from the database, discarding everything the request supplied; and
	3. requires ``ptype`` permission on the reloaded document.

	The reload comes before the permission check because document-level permission rules can read
	the document's own fields, and those would otherwise still be the caller's.

	Do not call this from methods that BTU's own code runs on behalf of ordinary users (for example
	``BTUTask.run_task_on_webserver``). Put it in a ``btn_*`` wrapper that only a request reaches.

	Raises:
		frappe.ValidationError: the document is not saved.
		frappe.DoesNotExistError: the request named a document that is not in the database.
		frappe.PermissionError: the caller lacks ``ptype`` permission on it.
	"""
	if doc.is_new():
		frappe.throw(_("Save {0} before using this action.").format(_(doc.doctype)), frappe.ValidationError)
	doc.reload()
	doc.check_permission(ptype)
