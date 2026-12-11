# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Attendance for an approved Work From Home Request.

Each working day of the request (no holiday, no approved leave) gets Attendance with status Work From
Home, linked to the request in REQUEST_FIELD:
- no Attendance that day: a new one, with the employee's shift when they have only one;
- an Absent one (e.g. auto attendance found no punches): it becomes Work From Home, its status before
  kept in PREVIOUS_FIELD;
- any other status (Present: they came in; leave; Half Day): left as it is.
HRMS refuses Attendance for a future day, so days still to come are marked when they arrive
(mark_due, hourly). Marked at the start of the day, the day then has Attendance, and auto attendance
leaves it alone.

Cancelling the request cancels the Attendance it made and turns the Absent ones it changed back.
"""

import frappe
from frappe import _
from frappe.utils import add_days, getdate, today

from hr_requests.utils import default_shift, working_days

DOCTYPE = "Work From Home Request"
STATUS = "Work From Home"
REQUEST_FIELD = "hr_wfh_request"
PREVIOUS_FIELD = "hr_wfh_previous_status"
# How far back mark_due looks for days it could not mark yet (e.g. the scheduler was off).
RESYNC_DAYS = 7

CUSTOM_FIELDS = {
	"Attendance": [
		{
			"fieldname": REQUEST_FIELD,
			"label": "Work From Home Request",
			"fieldtype": "Link",
			"options": DOCTYPE,
			"insert_after": "attendance_request",
			"read_only": 1,
			"allow_on_submit": 1,
			"no_copy": 1,
			"search_index": 1,
		},
		{
			"fieldname": PREVIOUS_FIELD,
			"label": "Status Before Work From Home",
			"fieldtype": "Data",
			"insert_after": REQUEST_FIELD,
			"read_only": 1,
			"hidden": 1,
			"allow_on_submit": 1,
			"no_copy": 1,
		},
	]
}


def mark(doc, through=None, since=None):
	"""Mark the request's working days up to `through` (default today). Each day on its own: one that
	fails (HRMS refuses it, e.g. a day before joining) is logged on the request, the others go on."""
	through = min(getdate(doc.to_date), getdate(through or today()))
	start = max(getdate(doc.from_date), getdate(since)) if since else getdate(doc.from_date)
	if start > through:
		return
	for day in working_days(doc.employee, start, through):
		frappe.db.savepoint("hr_wfh_day")
		try:
			mark_day(doc, day)
		except Exception:
			frappe.db.rollback(save_point="hr_wfh_day")
			frappe.log_error(title=_("Work From Home Attendance not marked"), reference_doctype=DOCTYPE,
				reference_name=doc.name)  # fmt: skip
			doc.add_comment(
				"Comment",
				_("Attendance for {0} could not be marked Work From Home; see the Error Log.").format(
					frappe.format(day, {"fieldtype": "Date"})
				),
			)


def mark_day(doc, day):
	rows = frappe.get_all(
		"Attendance",
		filters={"employee": doc.employee, "attendance_date": day, "docstatus": 1},
		fields=["name", "status", REQUEST_FIELD],
	)
	if any(r.get(REQUEST_FIELD) == doc.name for r in rows):
		return
	if rows:
		for r in rows:
			if r.status == "Absent":
				frappe.db.set_value("Attendance", r.name, {"status": STATUS, REQUEST_FIELD: doc.name, PREVIOUS_FIELD: r.status})
		return
	attendance = frappe.get_doc(
		{
			"doctype": "Attendance",
			"employee": doc.employee,
			"attendance_date": day,
			"status": STATUS,
			"company": doc.company,
			"shift": default_shift(doc.employee, day),
			REQUEST_FIELD: doc.name,
		}
	)
	attendance.flags.ignore_permissions = True
	attendance.insert()
	attendance.submit()


def unmark(doc):
	"""The request was cancelled: undo what mark() did."""
	for row in frappe.get_all(
		"Attendance", filters={REQUEST_FIELD: doc.name, "docstatus": 1}, fields=["name", PREVIOUS_FIELD]
	):
		if row.get(PREVIOUS_FIELD):
			frappe.db.set_value("Attendance", row.name, {"status": row.get(PREVIOUS_FIELD), REQUEST_FIELD: None,
				PREVIOUS_FIELD: None})  # fmt: skip
		else:
			attendance = frappe.get_doc("Attendance", row.name)
			attendance.flags.ignore_permissions = True
			attendance.cancel()


def mark_due():
	"""Hourly: the approved requests' days that have come."""
	day = getdate(today())
	since = add_days(day, -RESYNC_DAYS)
	for name in frappe.get_all(
		DOCTYPE, filters={"docstatus": 1, "from_date": ("<=", day), "to_date": (">=", since)}, pluck="name"
	):
		mark(frappe.get_doc(DOCTYPE, name), through=day, since=since)
		frappe.db.commit()  # one request's days at a time; a later failure keeps what was marked
