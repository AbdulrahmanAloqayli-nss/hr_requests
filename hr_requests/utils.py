# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Employee lookups the two requests share."""

import frappe
from frappe.utils import add_days, date_diff, getdate


def default_shift(employee, from_date, to_date=None):
	"""The employee's shift for these days when there is only one: the shift of their active Shift
	Assignments, if they all have the same one, else (no assignment) their Default Shift. None when
	there are several."""
	if not employee or not from_date:
		return None
	to_date = to_date or from_date
	assigned = set(
		frappe.get_all(
			"Shift Assignment",
			filters={"employee": employee, "docstatus": 1, "status": "Active", "start_date": ("<=", to_date)},
			or_filters=[["end_date", "is", "not set"], ["end_date", ">=", from_date]],
			pluck="shift_type",
		)
	)
	if len(assigned) == 1:
		return assigned.pop()
	if assigned:
		return None
	return frappe.db.get_value("Employee", employee, "default_shift") or None


def is_holiday(employee, day) -> bool:
	"""A holiday in the employee's Holiday List (or the company's)."""
	from erpnext.setup.doctype.employee.employee import is_holiday as _is_holiday

	return bool(_is_holiday(employee, getdate(day), raise_exception=False))


def leave_days(employee, from_date, to_date) -> set:
	"""Days of approved leave, without the half day of a half-day leave (the other half is worked)."""
	days = set()
	for leave in frappe.get_all(
		"Leave Application",
		filters={"employee": employee, "docstatus": 1, "status": "Approved", "from_date": ("<=", to_date),
			"to_date": (">=", from_date)},  # fmt: skip
		fields=["from_date", "to_date", "half_day", "half_day_date"],
	):
		for i in range(date_diff(leave.to_date, leave.from_date) + 1):
			day = getdate(add_days(leave.from_date, i))
			if not (leave.half_day and leave.half_day_date and getdate(leave.half_day_date) == day):
				days.add(day)
	return days


def working_days(employee, from_date, to_date) -> list:
	"""The days from_date..to_date that are neither holidays nor approved leave."""
	on_leave = leave_days(employee, from_date, to_date)
	days = []
	for i in range(date_diff(to_date, from_date) + 1):
		day = getdate(add_days(from_date, i))
		if day not in on_leave and not is_holiday(employee, day):
			days.append(day)
	return days


def employee_for_user(user=None):
	return frappe.db.get_value("Employee", {"user_id": user or frappe.session.user, "status": "Active"}, "name")
