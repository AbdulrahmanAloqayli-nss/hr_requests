# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Manager approval of Overtime Request and Work From Home Request.

Each follows the same workflow: Draft -> Send for Approval -> Pending Manager (the employee's Reports
To, saved in `approver`) -> Approve (submitted) / Reject. A request goes to Pending HR instead when the
employee has no manager with a user, or when the manager leaves it longer than Escalate After Days
(HR Requests Settings). HR (DECIDERS) decides the requests in Pending HR, and may also decide any in
Pending Manager.

- Once sent, only HR may change what the manager is approving (CONTENT of each doctype): the workflow's
  allow_edit is checked in the form only, so a REST save is checked here.
- The approver gets the request shared with them (read, write, submit), so a manager needs no HR role.
- A rejected request is closed (docstatus 2, like a cancelled one), so the employee can send a new one
  for the same days.
- Whoever has to act next gets an in-app notification (Notification Log, never emailed).
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, cstr, now_datetime

SETTINGS = "HR Requests Settings"
OVERTIME, WFH = "Overtime Request", "Work From Home Request"
DOCTYPES = (OVERTIME, WFH)
WORKFLOWS = {OVERTIME: "Overtime Request Approval", WFH: "Work From Home Request Approval"}
APPROVER_FIELD = "approver"
STATE_FIELD = "workflow_state"
DRAFT, PENDING_MANAGER, PENDING_HR, APPROVED, REJECTED = "Draft", "Pending Manager", "Pending HR", "Approved", "Rejected"
# An approved request that was cancelled (set by on_cancel). Rejected is closed by on_update instead, so
# it keeps docstatus 0 in the workflow.
CANCELLED = "Cancelled"
STATE_STYLES = {DRAFT: "", PENDING_MANAGER: "Warning", PENDING_HR: "Warning", APPROVED: "Success", REJECTED: "Danger",
	CANCELLED: "Inverse"}  # fmt: skip
PENDING = (PENDING_MANAGER, PENDING_HR)
DECIDED = (APPROVED, REJECTED)
SEND, APPROVE, REJECT = "Send for Approval", "Approve", "Reject"
# Decide the requests sent to HR, and may change a request after it was sent.
DECIDERS = ("System Manager", "HR Manager", "HR User")
# Told about the requests that need HR's decision.
HR_ROLES = ("HR Manager", "HR User")


def settings():
	"""HR Requests Settings, with the field defaults while nobody has saved the form."""
	raw = frappe.db.get_singles_dict(SETTINGS)

	def number(field, default):
		value = raw.get(field)
		return default if value in (None, "") else max(cint(value), 0)

	return frappe._dict(
		max_overtime_hours=number("max_overtime_hours", 8),
		wfh_days_per_month=number("wfh_days_per_month", 0),
		enable_wfh_balance=bool(number("enable_wfh_balance", 1)),
		days_back=number("days_back", 30),
		escalate_after_days=number("escalate_after_days", 3),
	)


def is_hr(user: str | None = None) -> bool:
	user = user or frappe.session.user
	return user == "Administrator" or bool(set(DECIDERS) & set(frappe.get_roles(user)))


def approver_for(employee: str) -> str | None:
	"""The user of the employee's Reports To, if they have one and it is not the employee."""
	manager, own_user = frappe.db.get_value("Employee", employee, ["reports_to", "user_id"]) or (None, None)
	user = frappe.db.get_value("Employee", manager, "user_id") if manager else None
	return user if user and user != own_user else None


def employee_user(employee: str) -> str | None:
	return frappe.db.get_value("Employee", employee, "user_id")


def is_own(doc, user: str | None = None) -> bool:
	"""The request is for the user's own Employee."""
	user = user or frappe.session.user
	return bool(doc.get("employee")) and employee_user(doc.employee) == user


def is_draft(doc) -> bool:
	"""Still being written by the employee: new, or saved but not yet sent."""
	before = None if doc.is_new() else doc.get_doc_before_save()
	return doc.docstatus == 0 and (before.get(STATE_FIELD) if before else None) in (None, "", DRAFT)


# --- Document events (called from the controllers) -----------------------------------------------


def validate(doc):
	before = None if doc.is_new() else doc.get_doc_before_save()
	if is_draft(doc):
		# Set from Reports To on every save of a draft, including the one that sends it: the field is read
		# only in the form, not on the server, so a value sent by the client must never pick the approver.
		doc.set(APPROVER_FIELD, approver_for(doc.employee))
	elif before:
		doc.set(APPROVER_FIELD, before.get(APPROVER_FIELD))
		# cstr: a REST save sends dates, times and numbers as text, the saved document has typed values.
		if before.get(STATE_FIELD) in PENDING and doc.get(STATE_FIELD) in DECIDED and is_own(doc):
			frappe.throw(_("You can't approve or reject your own request."), title=_("Not Allowed"))
		if doc.docstatus == 0 and not is_hr() and any(cstr(doc.get(f)) != cstr(before.get(f)) for f in doc.CONTENT):
			frappe.throw(_("This request was already sent. Only HR can change it now."), title=_("Not Allowed"))


def on_update(doc):
	"""Tell whoever has to act next."""
	if not doc.has_value_changed(STATE_FIELD) or not doc.get(STATE_FIELD):
		return
	state = doc.get(STATE_FIELD)
	if state == PENDING_MANAGER and doc.get(APPROVER_FIELD):
		doc.db_set("sent_on", now_datetime(), update_modified=False)
		frappe.share.add_docshare(doc.doctype, doc.name, doc.get(APPROVER_FIELD), read=1, write=1, submit=1,
			flags={"ignore_share_permission": True})  # fmt: skip
		notify([doc.get(APPROVER_FIELD)], _("{0} asks you to approve {1}").format(doc.employee_name, doc.summary()), doc)
	elif state == PENDING_HR:
		doc.db_set("sent_on", now_datetime(), update_modified=False)
		notify(hr_users([doc]), _("{0} of {1} needs HR's decision").format(doc.summary(), doc.employee_name), doc)
	elif state == REJECTED:
		# Closed like a cancelled request: the overlap checks ignore it, so the employee can send a new one.
		doc.db_set("docstatus", 2)
		notify([employee_user(doc.employee)], _("Your request was rejected: {0}").format(doc.summary()), doc)


def on_submit(doc):
	notify([employee_user(doc.employee)], _("Your request was approved: {0}").format(doc.summary()), doc)


def on_cancel(doc):
	# Frappe skips the workflow on cancel, so the state would stay Approved.
	if frappe.db.exists("Workflow Document State", {"parent": WORKFLOWS[doc.doctype], "state": CANCELLED}):
		doc.db_set(STATE_FIELD, CANCELLED, update_modified=False)
	notify([employee_user(doc.employee)], _("Your approved request was cancelled: {0}").format(doc.summary()), doc)


# --- Notifications -------------------------------------------------------------------------------


def notify(users, subject, doc=None, link=None):
	"""In-app notifications ("Alert": shown in the bell, never emailed). Clicking one opens `doc`, or
	`link` (a desk path) for a notification about several requests."""
	for user in sorted({u for u in users if u and u != "Guest"}):
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"for_user": user,
				"type": "Alert",
				"subject": subject,
				"document_type": doc.doctype if doc else None,
				"document_name": doc.name if doc else None,
				"link": link,
			}
		).insert(ignore_permissions=True)


def hr_users(docs=()):
	"""Enabled HR users; given documents, only those who may read at least one (User Permissions can
	limit an HR user to a company, and a notification names the employee)."""
	users = frappe.get_all(
		"Has Role", filters={"role": ("in", HR_ROLES), "parenttype": "User"}, pluck="parent", distinct=True
	)
	users = frappe.get_all("User", filters={"name": ("in", users or [""]), "enabled": 1, "user_type": "System User"},
		pluck="name")  # fmt: skip
	if not docs:
		return users
	return [u for u in users if any(frappe.has_permission(d.doctype, "read", d, user=u) for d in docs)]


def list_link(doctype, **filters):
	from urllib.parse import urlencode

	return f"/app/{frappe.scrub(doctype).replace('_', '-')}?" + urlencode(filters)


# --- Escalation ----------------------------------------------------------------------------------


def escalate():
	"""Daily: requests waiting for the manager longer than Escalate After Days go to HR."""
	days = settings().escalate_after_days
	if not days:
		return
	cutoff = add_to_date(now_datetime(), days=-days)
	for doctype in DOCTYPES:
		names = frappe.get_all(
			doctype, filters={"docstatus": 0, STATE_FIELD: PENDING_MANAGER, "sent_on": ("<=", cutoff)}, pluck="name"
		)
		docs = []
		for name in names:
			# Not a workflow transition: nobody acted, the time passed.
			doc = frappe.get_doc(doctype, name)
			doc.db_set({STATE_FIELD: PENDING_HR, "sent_on": now_datetime()})
			doc.add_comment("Workflow", _("{0}: the manager did not decide within {1} day(s)").format(_(PENDING_HR), days))
			notify([doc.get(APPROVER_FIELD)], _("{0} of {1} went to HR: it waited {2} day(s) for you").format(
				doc.summary(), doc.employee_name, days), doc)  # fmt: skip
			docs.append(doc)
		for user in hr_users():
			count = sum(1 for d in docs if frappe.has_permission(doctype, "read", d, user=user))
			if count:
				notify(
					[user],
					_("{0} {1}(s) were not decided by the managers and need HR's decision").format(count, _(doctype)),
					link=list_link(doctype, **{STATE_FIELD: PENDING_HR}),
				)


# --- Workflow ------------------------------------------------------------------------------------


def setup_workflows():
	"""Make each doctype's approval workflow if it is missing. An existing one is left as it is, so
	changes HR makes to it in the desk stay."""
	for doctype, name in WORKFLOWS.items():
		if not frappe.db.exists("Workflow", name):
			frappe.get_doc(approval_workflow(name, doctype)).insert(ignore_permissions=True)


def remove_workflows():
	for name in WORKFLOWS.values():
		frappe.delete_doc("Workflow", name, ignore_missing=True, force=True)


# Frappe's "self approval" is about who created the request. The rule here is about whose request it is:
# a manager or HR may decide a request they filed for someone else, but nobody decides their own. So
# every transition allows self approval, the HR ones carry this condition (the manager ones are for the
# approver, who is never the employee), and validate() checks it on the server too.
NOT_OWN = 'frappe.db.get_value("Employee", doc.employee, "user_id") != frappe.session.user'


def update_workflows():
	"""Bring workflows made by an earlier version up to date (patch): the Cancelled state, self approval
	by who the request is for rather than who created it, and Cancelled on requests already cancelled.
	Other changes HR made to the workflows stay."""
	for doctype, name in WORKFLOWS.items():
		if not frappe.db.exists("Workflow", name):
			continue
		approval_workflow(name, doctype)  # makes the Workflow State records, Cancelled among them
		workflow = frappe.get_doc("Workflow", name)
		if not any(s.state == CANCELLED for s in workflow.states):
			workflow.append("states", {"state": CANCELLED, "doc_status": "2", "allow_edit": "HR Manager"})
		for t in workflow.transitions:
			if t.state in PENDING and t.next_state in DECIDED and not t.allow_self_approval:
				t.allow_self_approval = 1
				if not t.condition:
					t.condition = NOT_OWN
		workflow.save(ignore_permissions=True)
		frappe.db.set_value(doctype, {"docstatus": 2, STATE_FIELD: APPROVED}, STATE_FIELD, CANCELLED,
			update_modified=False)  # fmt: skip


def approval_workflow(name: str, doctype: str) -> dict:
	for state, style in STATE_STYLES.items():
		if not frappe.db.exists("Workflow State", state):
			frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert(
				ignore_permissions=True
			)
	for action in (SEND, APPROVE, REJECT):
		if not frappe.db.exists("Workflow Action Master", action):
			frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
				ignore_permissions=True
			)
	employees = [r for r in ("Employee", "Employee Self Service") if frappe.db.exists("Role", r)]
	submitters = [r for r in (*employees, "HR User", "HR Manager") if frappe.db.exists("Role", r)]
	hr = [r for r in DECIDERS if frappe.db.exists("Role", r)]
	states = [{"state": DRAFT, "doc_status": "0", "allow_edit": r} for r in submitters]
	states += [
		*({"state": PENDING_MANAGER, "doc_status": "0", "allow_edit": r} for r in hr),
		*({"state": PENDING_HR, "doc_status": "0", "allow_edit": r} for r in hr),
		{"state": APPROVED, "doc_status": "1", "allow_edit": "HR Manager"},
		{"state": REJECTED, "doc_status": "0", "allow_edit": "HR Manager"},
		{"state": CANCELLED, "doc_status": "2", "allow_edit": "HR Manager"},
	]
	has_manager, is_manager = f"doc.{APPROVER_FIELD}", f"doc.{APPROVER_FIELD} == frappe.session.user"
	transitions = []
	for role in submitters:
		transitions += [
			{"state": DRAFT, "action": SEND, "next_state": PENDING_MANAGER, "allowed": role, "condition": has_manager,
				"allow_self_approval": 1},  # fmt: skip
			{"state": DRAFT, "action": SEND, "next_state": PENDING_HR, "allowed": role,
				"condition": f"not {has_manager}", "allow_self_approval": 1},  # fmt: skip
		]
	for action, state in ((APPROVE, APPROVED), (REJECT, REJECTED)):
		for role in employees:  # the manager decides through their own Employee role
			transitions.append({"state": PENDING_MANAGER, "action": action, "next_state": state, "allowed": role,
				"condition": is_manager, "allow_self_approval": 1})  # fmt: skip
		for role in hr:
			for from_state in PENDING:
				transitions.append({"state": from_state, "action": action, "next_state": state, "allowed": role,
					"condition": NOT_OWN, "allow_self_approval": 1})  # fmt: skip
	return {
		"doctype": "Workflow",
		"workflow_name": name,
		"document_type": doctype,
		"workflow_state_field": STATE_FIELD,
		"is_active": 1,
		"send_email_alert": 0,  # notify() tells the right person; Frappe's alert mails every Employee
		"states": states,
		"transitions": transitions,
	}
