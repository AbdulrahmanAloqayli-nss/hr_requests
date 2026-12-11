# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from hr_requests import approval, wfh


def setup():
	"""After install and every migrate (idempotent): the Attendance fields and the approval workflows."""
	create_custom_fields(wfh.CUSTOM_FIELDS, update=True)
	approval.setup_workflows()


def before_uninstall():
	approval.remove_workflows()
	for doctype, fields in wfh.CUSTOM_FIELDS.items():
		for field in fields:
			frappe.delete_doc("Custom Field", f"{doctype}-{field['fieldname']}", ignore_missing=True, force=True)
	frappe.db.delete("Scheduled Job Type", {"method": ("like", "hr_requests.%")})
