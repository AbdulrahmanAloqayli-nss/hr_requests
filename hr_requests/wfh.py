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
from frappe.utils import add_days, cint, get_first_day, get_last_day, getdate, today

from hr_requests import approval
from hr_requests.utils import default_shift, employee_for_user, working_days

DOCTYPE = "Work From Home Request"
STATUS = "Work From Home"
REQUEST_FIELD = "hr_wfh_request"
PREVIOUS_FIELD = "hr_wfh_previous_status"
# On Employee: an allowance of their own instead of HR Requests Settings' Max Days per Month.
OWN_ALLOWANCE_FIELD = "hr_wfh_own_allowance"
ALLOWANCE_FIELD = "hr_wfh_days_per_month"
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
	],
	"Employee": [
		{
			"fieldname": OWN_ALLOWANCE_FIELD,
			"label": "Own Work From Home Allowance",
			"fieldtype": "Check",
			"insert_after": "holiday_list",
			"description": "Tick to give this employee their own Work From Home days per month instead of "
			"Max Days per Month in HR Requests Settings.",
		},
		{
			"fieldname": ALLOWANCE_FIELD,
			"label": "Work From Home Days per Month",
			"fieldtype": "Int",
			"insert_after": OWN_ALLOWANCE_FIELD,
			"depends_on": f"eval:doc.{OWN_ALLOWANCE_FIELD}",
			"non_negative": 1,
			"description": "Working days this employee may work from home in a calendar month. 0: no limit.",
		},
	],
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


# --- Allowance and balance ------------------------------------------------------------------------


def enabled() -> bool:
	"""Enable Work From Home Balance in HR Requests Settings: own allowances, the report, the form's balance."""
	return approval.settings().enable_wfh_balance


def allowance(employee) -> int | None:
	"""Work From Home working days the employee may have in a calendar month: their own allowance on
	Employee when ticked (and the balance feature is on), else Max Days per Month in HR Requests
	Settings. None: no limit."""
	settings = approval.settings()
	limit = settings.wfh_days_per_month
	if settings.enable_wfh_balance:
		own = frappe.db.get_value("Employee", employee, [OWN_ALLOWANCE_FIELD, ALLOWANCE_FIELD], as_dict=True) or {}
		if cint(own.get(OWN_ALLOWANCE_FIELD)):
			limit = cint(own.get(ALLOWANCE_FIELD))
	return max(limit, 0) or None


def days_in(employee, from_date, to_date, docstatus=1, exclude=None, states=None) -> list:
	"""The working days from_date..to_date of the employee's requests: approved (docstatus 1), waiting
	(docstatus 0) or both (docstatus ("<", 2)), optionally only in these workflow states. Cancelled and
	rejected requests (docstatus 2) never count."""
	from_date, to_date = getdate(from_date), getdate(to_date)
	filters = {"employee": employee, "docstatus": docstatus, "name": ("!=", exclude or ""),
		"from_date": ("<=", to_date), "to_date": (">=", from_date)}  # fmt: skip
	if states:
		filters[approval.STATE_FIELD] = ("in", states)
	days = set()
	for r in frappe.get_all(DOCTYPE, filters=filters, fields=["from_date", "to_date"]):
		days.update(working_days(employee, max(getdate(r.from_date), from_date), min(getdate(r.to_date), to_date)))
	return sorted(days)


def last_day(employee, on_or_before=None):
	"""The last approved Work From Home working day on or before `on_or_before` (default today)."""
	on_or_before = getdate(on_or_before or today())
	for r in frappe.get_all(
		DOCTYPE,
		filters={"employee": employee, "docstatus": 1, "from_date": ("<=", on_or_before)},
		fields=["from_date", "to_date"],
		order_by="to_date desc",
	):
		days = working_days(employee, getdate(r.from_date), min(getdate(r.to_date), on_or_before))
		if days:
			return days[-1]
	return None


def balance(employee, day=None) -> dict:
	"""The employee's Work From Home days in the calendar month of `day` (default today)."""
	day = getdate(day or today())
	start, end = get_first_day(day), get_last_day(day)
	taken = len(days_in(employee, start, end))
	allowed = allowance(employee)
	return frappe._dict(
		month_start=start,
		taken=taken,
		allowed=allowed,
		remaining=None if allowed is None else max(allowed - taken, 0),
		# Sent and not decided yet; drafts the employee has not sent are left out.
		pending=len(days_in(employee, start, end, docstatus=0, states=approval.PENDING)),
		last_day=last_day(employee),
	)


def can_see_balance(employee, user=None) -> bool:
	"""HR, the employee themselves, and their direct manager."""
	user = user or frappe.session.user
	if approval.is_hr(user):
		return True
	own = employee_for_user(user)
	return bool(own) and (own == employee or frappe.db.get_value("Employee", employee, "reports_to") == own)


@frappe.whitelist()
def get_balance(employee, day=None):
	"""For the Work From Home Request form. Nothing for a user who may not see it (no error popup on
	the form), or when the balance feature is off."""
	if not employee or not enabled() or not can_see_balance(employee):
		return None
	return balance(employee, day)
