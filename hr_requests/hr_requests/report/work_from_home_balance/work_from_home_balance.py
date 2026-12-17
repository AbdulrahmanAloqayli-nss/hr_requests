# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""A manager's direct reports (Employee.reports_to) and their Work From Home days in a calendar month:
taken / allowed, what is left, what still waits for a decision, and the last day they worked from home.

Taken counts the working days of approved requests in the month (days later in the month that are
already approved count too: they use the allowance). Cancelled and rejected requests never count.
Allowed is the employee's own allowance on Employee, else Max Days per Month in HR Requests Settings.

A manager sees only their own direct reports; the report reads them with no further permission check,
so a manager needs no HR role or User Permission. HR can pick any manager, or leave Manager empty to see
every active employee."""

import frappe
from frappe import _
from frappe.utils import getdate, today

from hr_requests import approval, wfh
from hr_requests.utils import employee_for_user

REPORT = "Work From Home Balance"


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not wfh.enabled():
		frappe.throw(_("Work From Home Balance is turned off in HR Requests Settings."), title=_("Turned Off"))
	day = getdate(filters.month or today())
	data = [row(e, day) for e in employees(filters)]
	return columns(), data, None, None, summary(data)


def employees(filters):
	conditions = {"status": "Active"}
	if approval.is_hr():
		if filters.manager:
			conditions["reports_to"] = filters.manager
		for field in ("company", "department"):
			if filters.get(field):
				conditions[field] = filters.get(field)
	else:
		manager = employee_for_user()
		if not manager:
			frappe.throw(_("Your user is not linked to an active Employee."), title=_("No Employee"))
		conditions["reports_to"] = manager
	return frappe.get_all(
		"Employee",
		filters=conditions,
		fields=["name", "employee_name", "department"],
		order_by="employee_name asc",
	)


def row(employee, day):
	b = wfh.balance(employee.name, day)
	return {
		"employee": employee.name,
		"employee_name": employee.employee_name,
		"department": employee.department,
		"taken_allowed": f"{b.taken} / {_('No limit') if b.allowed is None else b.allowed}",
		"taken": b.taken,
		"allowed": b.allowed,
		"remaining": b.remaining,
		"pending": b.pending,
		"last_date": b.last_day,
		"last_weekday": _(b.last_day.strftime("%A")) if b.last_day else None,
	}


def columns():
	# Employee and Department are Data, not Link: Frappe drops report rows whose links the user's User
	# Permissions don't cover, and a manager's covers only their own Employee unless the tree is current.
	return [
		{"fieldname": "employee", "label": _("Employee"), "fieldtype": "Data", "width": 130},
		{"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 190},
		{"fieldname": "taken_allowed", "label": _("WFH Taken / Allowed"), "fieldtype": "Data", "width": 160},
		{"fieldname": "remaining", "label": _("Remaining"), "fieldtype": "Int", "width": 100},
		{"fieldname": "pending", "label": _("Waiting for Approval"), "fieldtype": "Int", "width": 160},
		{"fieldname": "last_date", "label": _("Last WFH Date"), "fieldtype": "Date", "width": 130},
		{"fieldname": "last_weekday", "label": _("Last WFH Day"), "fieldtype": "Data", "width": 120},
		{"fieldname": "department", "label": _("Department"), "fieldtype": "Data", "width": 150},
		{"fieldname": "taken", "label": _("WFH Taken"), "fieldtype": "Int", "width": 100, "hidden": 1},
		{"fieldname": "allowed", "label": _("WFH Allowed"), "fieldtype": "Int", "width": 100, "hidden": 1},
	]


def summary(data):
	return [
		{"label": _("Employees"), "value": len(data), "datatype": "Int", "indicator": "Blue"},
		{"label": _("WFH Days Taken"), "value": sum(r["taken"] for r in data), "datatype": "Int", "indicator": "Green"},
		{"label": _("Waiting for Approval"), "value": sum(r["pending"] for r in data), "datatype": "Int",
			"indicator": "Orange"},  # fmt: skip
		{"label": _("At Their Limit"), "value": sum(1 for r in data if r["allowed"] and r["taken"] >= r["allowed"]),
			"datatype": "Int", "indicator": "Red"},  # fmt: skip
	]
