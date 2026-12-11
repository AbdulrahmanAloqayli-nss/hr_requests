# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, date_diff, getdate, today

from hr_requests import approval, overtime
from hr_requests.utils import default_shift, is_holiday


class OvertimeRequest(Document):
	# What the manager approves: once sent, only HR may change it (approval.validate).
	CONTENT = ("employee", "overtime_date", "from_time", "to_time", "reason")

	def validate(self):
		begin, finish = overtime.window(getdate(self.overtime_date), self.from_time, self.to_time)
		self.hours = overtime.hours(begin, finish)
		self.day_type = "Holiday" if is_holiday(self.employee, self.overtime_date) else "Working Day"
		if self.docstatus == 0:
			self.fill_attendance()
		if approval.is_draft(self):
			self.validate_limits()
			self.validate_overlap(begin, finish)
			self.validate_outside_shift(begin, finish)
		approval.validate(self)

	def on_update(self):
		approval.on_update(self)

	def on_submit(self):
		approval.on_submit(self)

	def on_cancel(self):
		approval.on_cancel(self)

	def summary(self):
		return _("overtime on {0} ({1} h)").format(frappe.format(self.overtime_date, {"fieldtype": "Date"}), self.hours)

	def fill_attendance(self):
		"""The shift and punches of the day, for the approver to compare with the hours asked for."""
		row = frappe.db.get_value(
			"Attendance",
			{"employee": self.employee, "attendance_date": self.overtime_date, "docstatus": 1},
			["name", "status", "shift", "in_time", "out_time"],
			as_dict=True,
			order_by="in_time desc",
		)
		self.attendance = row.name if row else None
		self.attendance_status = row.status if row else None
		self.check_in = row.in_time if row else None
		self.check_out = row.out_time if row else None
		self.shift = (row.shift if row else None) or default_shift(self.employee, self.overtime_date)

	def validate_limits(self):
		s = approval.settings()
		if overtime.as_time(self.from_time) == overtime.as_time(self.to_time):
			frappe.throw(_("From Time and To Time are the same."), title=_("No Hours"))
		if s.max_overtime_hours and self.hours > s.max_overtime_hours:
			frappe.throw(_("At most {0} hours of overtime can be asked for in one request.").format(s.max_overtime_hours))
		if s.days_back and not approval.is_hr() and date_diff(today(), self.overtime_date) > s.days_back:
			frappe.throw(_("Overtime can be asked for up to {0} days back. Ask HR for an older day.").format(s.days_back))

	def validate_overlap(self, begin, finish):
		"""No other open or approved request for the same time (a window can cross midnight, so the days
		either side are checked too)."""
		day = getdate(self.overtime_date)
		for other in frappe.get_all(
			self.doctype,
			filters={"employee": self.employee, "docstatus": ("<", 2), "name": ("!=", self.name or ""),
				"overtime_date": ("between", [add_days(day, -1), add_days(day, 1)])},  # fmt: skip
			fields=["name", "overtime_date", "from_time", "to_time"],
		):
			if overtime.overlaps((begin, finish), overtime.window(getdate(other.overtime_date), other.from_time, other.to_time)):
				frappe.throw(
					_("{0} already asks for overtime at this time.").format(
						frappe.get_desk_link(self.doctype, other.name)
					),
					title=_("Overlapping Request"),
				)

	def validate_outside_shift(self, begin, finish):
		"""On a working day, overtime is time outside the shift."""
		if self.day_type == "Holiday" or not self.shift:
			return
		start, end = frappe.db.get_value("Shift Type", self.shift, ["start_time", "end_time"])
		if start is None or end is None:
			return
		day = getdate(self.overtime_date)
		# A night shift that started the day before can still be running in the morning.
		for shift_day in (add_days(day, -1), day):
			if overtime.overlaps((begin, finish), overtime.window(getdate(shift_day), start, end)):
				frappe.throw(
					_("Overtime must be outside the shift {0} ({1} - {2}).").format(
						self.shift, overtime.as_time(start).strftime("%H:%M"), overtime.as_time(end).strftime("%H:%M")
					),
					title=_("Inside the Shift"),
				)
