# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Manager approval of Overtime and Work From Home Requests. Run on a bench with ERPNext + HRMS:
bench --site <site> run-tests --module hr_requests.tests.test_requests"""

from datetime import timedelta
from unittest.mock import patch

import frappe
from erpnext.setup.doctype.employee.test_employee import make_employee
from frappe.model.workflow import apply_workflow, get_transitions
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, get_first_day, getdate, today

from hr_requests import approval, install, wfh

# Frappe makes these test records (with what they need) before the tests run.
test_dependencies = ["Company", "Employee"]

COMPANY = "_Test Company"
EMPLOYEE_USER = "hr_req_employee@example.com"
MANAGER_USER = "hr_req_manager@example.com"


def no_holidays():
	"""A Holiday List with no holidays, so every day is a working day whatever the company's list says."""
	name = "_HR Requests No Holidays"
	if not frappe.db.exists("Holiday List", name):
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": name, "from_date": add_days(today(), -400),
			"to_date": add_days(today(), 400)}).insert()  # fmt: skip
	return name


def clear_workflow_cache():
	for doctype in approval.DOCTYPES:
		frappe.cache.hdel("workflow", doctype)
		frappe.clear_cache(doctype=doctype)


class TestRequests(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.addClassCleanup(clear_workflow_cache)  # runs before the class rollback
		install.setup()

	def setUp(self):
		frappe.set_user("Administrator")
		self.employee = make_employee(EMPLOYEE_USER, company=COMPANY)
		self.manager = make_employee(MANAGER_USER, company=COMPANY)
		frappe.db.set_value("Employee", self.employee, {"reports_to": self.manager, "holiday_list": no_holidays(),
			wfh.OWN_ALLOWANCE_FIELD: 0, wfh.ALLOWANCE_FIELD: 0,
			"default_shift": None})  # fmt: skip
		for doctype in (*approval.DOCTYPES, "Attendance"):
			frappe.db.delete(doctype, {"employee": self.employee})
		frappe.db.delete("Notification Log", {"for_user": ("in", [EMPLOYEE_USER, MANAGER_USER])})
		frappe.db.set_single_value(approval.SETTINGS, {"max_overtime_hours": 8, "wfh_days_per_month": 0,
			"days_back": 30, "escalate_after_days": 3, "enable_wfh_balance": 1})  # fmt: skip

	def tearDown(self):
		frappe.set_user("Administrator")

	def as_user(self, user, fn, *args):
		frappe.set_user(user)
		try:
			return fn(*args)
		finally:
			frappe.set_user("Administrator")

	def overtime(self, day=None, start="17:00", end="20:00"):
		return self.as_user(EMPLOYEE_USER, lambda: frappe.get_doc({"doctype": approval.OVERTIME,
			"employee": self.employee, "overtime_date": day or today(), "from_time": start, "to_time": end,
			"reason": "Month end closing"}).insert())  # fmt: skip

	def work_from_home(self, from_date, to_date=None):
		return self.as_user(EMPLOYEE_USER, lambda: frappe.get_doc({"doctype": approval.WFH,
			"employee": self.employee, "from_date": from_date, "to_date": to_date or from_date,
			"reason": "Plumber at home"}).insert())  # fmt: skip

	def act(self, doc, action, user):
		return self.as_user(user, lambda: apply_workflow(frappe.get_doc(doc.doctype, doc.name), action))

	def notified(self, user, text):
		return frappe.db.exists("Notification Log", {"for_user": user, "subject": ("like", f"%{text}%")})

	# --- Overtime -------------------------------------------------------------------------------

	def test_overtime_hours_and_approver(self):
		doc = self.overtime(start="22:00", end="01:30")
		self.assertEqual(doc.hours, 3.5)
		self.assertEqual(doc.approver, MANAGER_USER)
		self.assertEqual(doc.workflow_state, approval.DRAFT)

	def test_manager_approves_overtime(self):
		doc = self.act(self.overtime(), approval.SEND, EMPLOYEE_USER)
		self.assertEqual(doc.workflow_state, approval.PENDING_MANAGER)
		self.assertTrue(self.notified(MANAGER_USER, "asks you to approve"))
		doc = self.act(doc, approval.APPROVE, MANAGER_USER)
		self.assertEqual((doc.docstatus, doc.workflow_state), (1, approval.APPROVED))
		self.assertTrue(self.notified(EMPLOYEE_USER, "approved"))

	def test_rejected_request_is_closed(self):
		doc = self.act(self.act(self.overtime(), approval.SEND, EMPLOYEE_USER), approval.REJECT, MANAGER_USER)
		self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "docstatus"), 2)
		self.overtime()  # the same time can be asked for again

	def test_employee_cannot_approve_own(self):
		doc = self.act(self.overtime(), approval.SEND, EMPLOYEE_USER)
		with self.assertRaises(frappe.ValidationError):
			self.act(doc, approval.APPROVE, EMPLOYEE_USER)

	def test_sent_request_cannot_be_changed_by_employee(self):
		doc = self.act(self.overtime(), approval.SEND, EMPLOYEE_USER)
		frappe.share.add_docshare(doc.doctype, doc.name, EMPLOYEE_USER, read=1, write=1,
			flags={"ignore_share_permission": True})  # fmt: skip

		def change():
			d = frappe.get_doc(doc.doctype, doc.name)
			d.to_time = "23:00"
			d.save()

		with self.assertRaises(frappe.ValidationError):
			self.as_user(EMPLOYEE_USER, change)

	def test_overlapping_overtime_refused(self):
		self.overtime(start="17:00", end="20:00")
		with self.assertRaises(frappe.ValidationError):
			self.overtime(start="19:00", end="21:00")
		self.overtime(start="20:00", end="21:00")  # touching is fine

	def test_overtime_inside_shift_refused(self):
		shift = "_HR Requests Test Shift"
		if not frappe.db.exists("Shift Type", shift):
			frappe.get_doc({"doctype": "Shift Type", "name": shift, "start_time": "08:00:00",
				"end_time": "17:00:00"}).insert()  # fmt: skip
		frappe.db.set_value("Employee", self.employee, "default_shift", shift)
		with self.assertRaises(frappe.ValidationError):
			self.overtime(start="16:00", end="18:00")
		self.assertEqual(self.overtime(start="17:00", end="18:00").shift, shift)

	def test_no_manager_goes_to_hr(self):
		frappe.db.set_value("Employee", self.employee, "reports_to", None)
		doc = self.act(self.overtime(), approval.SEND, EMPLOYEE_USER)
		self.assertEqual(doc.workflow_state, approval.PENDING_HR)
		self.act(doc, approval.APPROVE, "Administrator")

	def test_manager_sees_only_requests_sent_to_them(self):
		doc = self.overtime()
		# Employee is a tree: the manager's User Permission covers their team, but not unsent requests.
		self.assertFalse(frappe.has_permission(doc.doctype, "read", doc.name, user=MANAGER_USER))
		self.assertNotIn(doc.name, [r.name for r in self.as_user(MANAGER_USER, lambda: frappe.get_list(doc.doctype))])
		with self.assertRaises(frappe.PermissionError):
			self.as_user(MANAGER_USER, lambda: frappe.get_doc({"doctype": approval.OVERTIME, "employee": self.employee,
				"overtime_date": add_days(today(), -1), "from_time": "18:00", "to_time": "19:00", "reason": "x"}).insert())  # fmt: skip
		doc = self.act(doc, approval.SEND, EMPLOYEE_USER)
		self.assertTrue(frappe.has_permission(doc.doctype, "read", doc.name, user=MANAGER_USER))
		self.assertIn(doc.name, [r.name for r in self.as_user(MANAGER_USER, lambda: frappe.get_list(doc.doctype))])

	def test_manager_decides_request_they_filed(self):
		doc = self.overtime()
		frappe.db.set_value(doc.doctype, doc.name, "owner", MANAGER_USER)  # filed by the manager for the employee
		doc = self.act(doc, approval.SEND, EMPLOYEE_USER)
		doc = self.act(doc, approval.APPROVE, MANAGER_USER)
		self.assertEqual(doc.docstatus, 1)

	def test_hr_cannot_decide_own_request(self):
		frappe.get_doc("User", EMPLOYEE_USER).add_roles("HR User")
		self.addCleanup(lambda: frappe.get_doc("User", EMPLOYEE_USER).remove_roles("HR User"))
		frappe.db.set_value("Employee", self.employee, "reports_to", None)
		doc = self.act(self.overtime(), approval.SEND, EMPLOYEE_USER)
		self.assertEqual(doc.workflow_state, approval.PENDING_HR)
		self.assertNotIn(approval.APPROVE, [t.action for t in self.as_user(EMPLOYEE_USER, lambda: get_transitions(doc))])
		with self.assertRaises(frappe.ValidationError):
			self.act(doc, approval.APPROVE, EMPLOYEE_USER)
		# Not through the workflow either: the server checks whose request it is.
		def approve_directly():
			d = frappe.get_doc(doc.doctype, doc.name)
			d.workflow_state = approval.APPROVED
			d.submit()

		with self.assertRaises(frappe.ValidationError):
			self.as_user(EMPLOYEE_USER, approve_directly)

	def test_cancelled_request_shows_cancelled(self):
		doc = self.act(self.act(self.overtime(), approval.SEND, EMPLOYEE_USER), approval.APPROVE, MANAGER_USER)
		doc.reload()
		doc.cancel()
		self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, ["docstatus", "workflow_state"]),
			(2, approval.CANCELLED))  # fmt: skip

	def test_escalate_after_days(self):
		doc = self.act(self.overtime(), approval.SEND, EMPLOYEE_USER)
		frappe.db.set_value(doc.doctype, doc.name, "sent_on", frappe.utils.add_to_date(None, days=-4))
		approval.escalate()
		self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "workflow_state"), approval.PENDING_HR)

	def test_days_back(self):
		with self.assertRaises(frappe.ValidationError):
			self.overtime(day=add_days(today(), -31))

	# --- Work From Home -------------------------------------------------------------------------

	def test_approval_marks_attendance_and_cancel_undoes_it(self):
		yesterday = add_days(today(), -1)
		absent = frappe.get_doc({"doctype": "Attendance", "employee": self.employee, "attendance_date": yesterday,
			"status": "Absent", "company": COMPANY}).insert()  # fmt: skip
		absent.submit()
		doc = self.work_from_home(yesterday, add_days(today(), 2))
		self.assertEqual(doc.days, 4)
		doc = self.act(self.act(doc, approval.SEND, EMPLOYEE_USER), approval.APPROVE, MANAGER_USER)
		marked = frappe.get_all("Attendance", filters={wfh.REQUEST_FIELD: doc.name, "docstatus": 1},
			fields=["attendance_date", "status"], order_by="attendance_date")  # fmt: skip
		# Yesterday (was Absent) and today; the days to come wait for mark_due.
		self.assertEqual([(getdate(r.attendance_date), r.status) for r in marked],
			[(getdate(yesterday), wfh.STATUS), (getdate(today()), wfh.STATUS)])  # fmt: skip
		with patch.object(frappe.db, "commit"):  # mark_due commits; keep the test's rollback working
			wfh.mark_due()  # nothing new today
		self.assertEqual(frappe.db.count("Attendance", {wfh.REQUEST_FIELD: doc.name, "docstatus": 1}), 2)

		doc.reload()
		doc.cancel()
		self.assertEqual(frappe.db.get_value("Attendance", absent.name, ["status", "docstatus"]), ("Absent", 1))
		self.assertFalse(frappe.db.count("Attendance", {wfh.REQUEST_FIELD: doc.name, "docstatus": 1}))

	def test_wfh_overlap_and_month_limit(self):
		day = getdate(today())
		self.work_from_home(day)
		with self.assertRaises(frappe.ValidationError):
			self.work_from_home(day)
		frappe.db.set_single_value(approval.SETTINGS, "wfh_days_per_month", 1)
		other = day + timedelta(days=1) if (day + timedelta(days=1)).month == day.month else day - timedelta(days=1)
		with self.assertRaises(frappe.ValidationError):
			self.work_from_home(other)

	# --- Work From Home allowance and balance ---------------------------------------------------

	def approved_wfh(self, day):
		return self.act(self.act(self.work_from_home(day), approval.SEND, EMPLOYEE_USER), approval.APPROVE, MANAGER_USER)

	def test_employee_own_allowance(self):
		frappe.db.set_single_value(approval.SETTINGS, "wfh_days_per_month", 1)
		self.assertEqual(wfh.allowance(self.employee), 1)
		frappe.db.set_value("Employee", self.employee, {wfh.OWN_ALLOWANCE_FIELD: 1, wfh.ALLOWANCE_FIELD: 2})
		self.assertEqual(wfh.allowance(self.employee), 2)
		start = get_first_day(today())
		self.work_from_home(start)
		self.work_from_home(add_days(start, 1))  # the settings' 1 would refuse this one
		with self.assertRaises(frappe.ValidationError):
			self.work_from_home(add_days(start, 2))
		frappe.db.set_value("Employee", self.employee, wfh.ALLOWANCE_FIELD, 0)
		self.assertIsNone(wfh.allowance(self.employee))  # 0: no limit
		self.work_from_home(add_days(start, 2))

	def test_balance_counts_only_approved(self):
		frappe.db.set_single_value(approval.SETTINGS, "wfh_days_per_month", 3)
		start = get_first_day(today())
		self.approved_wfh(start)
		self.act(self.work_from_home(add_days(start, 1)), approval.SEND, EMPLOYEE_USER)  # waiting
		cancelled = self.approved_wfh(add_days(start, 2))
		cancelled.reload()
		cancelled.cancel()
		self.act(self.act(self.work_from_home(add_days(start, 3)), approval.SEND, EMPLOYEE_USER), approval.REJECT,
			MANAGER_USER)  # fmt: skip
		self.work_from_home(add_days(start, 4))  # a draft, not sent: neither taken nor waiting
		b = wfh.balance(self.employee)
		self.assertEqual((b.taken, b.allowed, b.remaining, b.pending), (1, 3, 2, 1))
		self.assertEqual(b.last_day, start)
		# Another month: nothing taken there.
		self.assertEqual(wfh.balance(self.employee, add_months(start, 1)).taken, 0)

	def test_manager_balance_report(self):
		from frappe.desk.query_report import run

		from hr_requests.hr_requests.report.work_from_home_balance import work_from_home_balance as report

		frappe.db.set_single_value(approval.SETTINGS, "wfh_days_per_month", 4)
		start = get_first_day(today())
		self.approved_wfh(start)
		# Through the desk, as the manager: the report's and Frappe's permission checks.
		data = self.as_user(MANAGER_USER, lambda: run(report.REPORT, filters={"month": today()}))["result"]
		self.assertEqual([r["employee"] for r in data], [self.employee])
		row = data[0]
		self.assertEqual(row["taken_allowed"], "1 / 4")
		self.assertEqual((getdate(row["last_date"]), row["last_weekday"]), (start, start.strftime("%A")))
		# Someone with no team sees nobody, and can't look at another manager's team.
		_columns, data, *_rest = self.as_user(EMPLOYEE_USER, report.execute, {"month": today(), "manager": self.manager})
		self.assertEqual(data, [])
		# HR can pick the manager.
		_columns, data, *_rest = report.execute({"month": today(), "manager": self.manager})
		self.assertEqual([r["employee"] for r in data], [self.employee])

	def test_balance_only_for_employee_manager_and_hr(self):
		self.assertEqual(self.as_user(EMPLOYEE_USER, wfh.get_balance, self.employee).taken, 0)
		self.assertEqual(self.as_user(MANAGER_USER, wfh.get_balance, self.employee).taken, 0)
		self.assertIsNone(self.as_user(EMPLOYEE_USER, wfh.get_balance, self.manager))

	def test_balance_feature_can_be_turned_off(self):
		from hr_requests.hr_requests.report.work_from_home_balance import work_from_home_balance as report

		frappe.db.set_single_value(approval.SETTINGS, {"wfh_days_per_month": 1, "enable_wfh_balance": 0})
		frappe.db.set_value("Employee", self.employee, {wfh.OWN_ALLOWANCE_FIELD: 1, wfh.ALLOWANCE_FIELD: 5})
		self.assertEqual(wfh.allowance(self.employee), 1)  # the own allowance is ignored
		self.assertIsNone(self.as_user(EMPLOYEE_USER, wfh.get_balance, self.employee))
		with self.assertRaises(frappe.ValidationError):
			report.execute({"month": today()})
		frappe.db.set_single_value(approval.SETTINGS, "enable_wfh_balance", 1)
		self.assertEqual(wfh.allowance(self.employee), 5)
