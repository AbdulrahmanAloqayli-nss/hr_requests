# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Manager approval of Overtime and Work From Home Requests. Run on a bench with ERPNext + HRMS:
bench --site <site> run-tests --module hr_requests.tests.test_requests"""

from datetime import timedelta
from unittest.mock import patch

import frappe
from erpnext.setup.doctype.employee.test_employee import make_employee
from frappe.model.workflow import apply_workflow
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, today

from hr_requests import approval, install, wfh

# Test records the setUp needs (the runner makes them before the tests).
test_dependencies = ["Company", "Employee"]

COMPANY = "_Test Company"
EMPLOYEE_USER = "hr_req_employee@example.com"
MANAGER_USER = "hr_req_manager@example.com"
HOLIDAY_LIST = "_HR Requests Test No Holidays"


def no_holidays():
	"""A Holiday List with no holidays around today. With none on the employee, the company's default
	list applies, and its weekly offs would make the day counts depend on the weekday the tests run."""
	if not frappe.db.exists("Holiday List", HOLIDAY_LIST):
		frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": HOLIDAY_LIST,
			"from_date": add_days(today(), -400), "to_date": add_days(today(), 400)}).insert()  # fmt: skip
	return HOLIDAY_LIST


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
			"default_shift": None})  # fmt: skip
		for doctype in (*approval.DOCTYPES, "Attendance"):
			frappe.db.delete(doctype, {"employee": self.employee})
		frappe.db.delete("Notification Log", {"for_user": ("in", [EMPLOYEE_USER, MANAGER_USER])})
		frappe.db.set_single_value(approval.SETTINGS, {"max_overtime_hours": 8, "wfh_days_per_month": 0,
			"days_back": 30, "escalate_after_days": 3})  # fmt: skip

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
