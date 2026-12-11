# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, date_diff, get_first_day, get_last_day, getdate, today

from hr_requests import approval, wfh
from hr_requests.utils import working_days


class WorkFromHomeRequest(Document):
	# What the manager approves: once sent, only HR may change it (approval.validate).
	CONTENT = ("employee", "from_date", "to_date", "reason")

	def validate(self):
		if getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("To Date cannot be before From Date."))
		if approval.is_draft(self):
			days = working_days(self.employee, self.from_date, self.to_date)
			self.days = len(days)
			if not days:
				frappe.throw(_("These days are all holidays or approved leave: nothing to work from home."))
			self.validate_days_back()
			self.validate_overlap()
			self.validate_month_limit(days)
		approval.validate(self)

	def on_update(self):
		approval.on_update(self)

	def on_submit(self):
		approval.on_submit(self)
		wfh.mark(self)

	def on_cancel(self):
		wfh.unmark(self)
		approval.on_cancel(self)

	def summary(self):
		fmt = {"fieldtype": "Date"}
		days = frappe.format(self.from_date, fmt)
		if getdate(self.to_date) != getdate(self.from_date):
			days += f" - {frappe.format(self.to_date, fmt)}"
		return _("work from home on {0}").format(days)

	def validate_days_back(self):
		back = approval.settings().days_back
		if back and not approval.is_hr() and date_diff(today(), self.from_date) > back:
			frappe.throw(_("Work from home can be asked for up to {0} days back. Ask HR for older days.").format(back))

	def others(self, from_date, to_date):
		"""The employee's other open or approved requests overlapping these days."""
		return frappe.get_all(
			self.doctype,
			filters={"employee": self.employee, "docstatus": ("<", 2), "name": ("!=", self.name or ""),
				"from_date": ("<=", to_date), "to_date": (">=", from_date)},  # fmt: skip
			fields=["name", "from_date", "to_date"],
		)

	def validate_overlap(self):
		for other in self.others(self.from_date, self.to_date):
			frappe.throw(
				_("{0} already asks to work from home on some of these days.").format(
					frappe.get_desk_link(self.doctype, other.name)
				),
				title=_("Overlapping Request"),
			)

	def validate_month_limit(self, days):
		"""At most Max Days per Month working days in each calendar month, counting this request and the
		employee's others that are approved or waiting for a decision."""
		limit = approval.settings().wfh_days_per_month
		if not limit:
			return
		month = get_first_day(self.from_date)
		while month <= getdate(self.to_date):
			end = get_last_day(month)
			used = sum(1 for d in days if month <= d <= end)
			for other in self.others(month, end):
				used += len(working_days(self.employee, max(getdate(other.from_date), month), min(getdate(other.to_date), end)))
			if used > limit:
				frappe.throw(
					_("At most {0} work from home days a month: {1} would have {2}.").format(
						limit, _(month.strftime("%B")) + month.strftime(" %Y"), used
					),
					title=_("Monthly Limit"),
				)
			month = add_months(month, 1)
