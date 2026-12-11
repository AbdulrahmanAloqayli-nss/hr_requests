# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Overtime hours per employee for a date range: on working days, on holidays, and in all. By default
only approved requests; Status Pending shows what still waits for a decision. Only the requests the
user may read (User Permissions apply)."""

import frappe
from frappe import _
from frappe.utils import flt, get_first_day, get_last_day, getdate, today

DOCTYPE = "Overtime Request"
PENDING = ("Draft", "Pending Manager", "Pending HR")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.from_date = getdate(filters.from_date or get_first_day(today()))
	filters.to_date = getdate(filters.to_date or get_last_day(today()))
	if filters.from_date > filters.to_date:
		frappe.throw(_("From Date cannot be after To Date."))
	conditions = {"overtime_date": ("between", [filters.from_date, filters.to_date])}
	for field in ("company", "employee", "department"):
		if filters.get(field):
			conditions[field] = filters.get(field)
	status = filters.status or "Approved"
	if status == "Approved":
		conditions["docstatus"] = 1
	elif status == "Pending":
		conditions["docstatus"] = 0
	else:
		conditions["docstatus"] = ("<", 2)
	requests = frappe.get_list(
		DOCTYPE,
		filters=conditions,
		fields=["employee", "employee_name", "department", "day_type", "hours"],
		order_by="employee_name asc",
		limit_page_length=0,
	)
	rows = {}
	for r in requests:
		row = rows.setdefault(
			r.employee,
			{"employee": r.employee, "employee_name": r.employee_name, "department": r.department, "requests": 0,
				"working_day_hours": 0.0, "holiday_hours": 0.0, "total_hours": 0.0},  # fmt: skip
		)
		row["requests"] += 1
		row["holiday_hours" if r.day_type == "Holiday" else "working_day_hours"] += flt(r.hours)
		row["total_hours"] += flt(r.hours)
	data = list(rows.values())
	return columns(), data, None, None, summary(data)


def columns():
	return [
		{"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 140},
		{"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 180},
		{"fieldname": "department", "label": _("Department"), "fieldtype": "Link", "options": "Department", "width": 150},
		{"fieldname": "requests", "label": _("Requests"), "fieldtype": "Int", "width": 90},
		{"fieldname": "working_day_hours", "label": _("Working Day Hours"), "fieldtype": "Float", "precision": 2, "width": 150},
		{"fieldname": "holiday_hours", "label": _("Holiday Hours"), "fieldtype": "Float", "precision": 2, "width": 130},
		{"fieldname": "total_hours", "label": _("Total Hours"), "fieldtype": "Float", "precision": 2, "width": 120},
	]


def summary(data):
	def total(label, field, indicator):
		return {"label": label, "value": round(sum(r[field] for r in data), 2), "datatype": "Float",
			"indicator": indicator}  # fmt: skip

	return [
		{"label": _("Employees"), "value": len(data), "datatype": "Int", "indicator": "Blue"},
		total(_("Working Day Hours"), "working_day_hours", "Blue"),
		total(_("Holiday Hours"), "holiday_hours", "Orange"),
		total(_("Total Hours"), "total_hours", "Green"),
	]
