# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Who may see an Overtime or Work From Home Request.

HRMS gives each employee a User Permission on their own Employee. Employee is a tree (Reports To), so
that permission also covers everyone who reports to them: without these hooks a manager could read,
edit and file requests for their team before anything was sent to them. A user without an HR role sees
only their own requests, and the ones shared with them when they were sent for their approval (a
share is checked after these hooks, so it still grants access).
"""

import frappe

from hr_requests.approval import is_hr


def own_employees(user: str) -> list[str]:
	return frappe.get_all("Employee", filters={"user_id": user}, pluck="name")


def has_permission(doc, ptype=None, user=None, debug=False):
	user = user or frappe.session.user
	if is_hr(user) or not doc.get("employee"):
		return None  # HR, or a new request whose employee is not filled in yet: the roles decide
	return doc.get("employee") in own_employees(user)


def query_conditions(user=None, doctype=None):
	user = user or frappe.session.user
	if is_hr(user):
		return ""
	table = f"`tab{doctype}`"
	return f"{table}.`employee` in (select `name` from `tabEmployee` where `user_id` = {frappe.db.escape(user)})"

