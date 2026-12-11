# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

app_name = "hr_requests"
app_title = "HR Requests"
app_publisher = "Abdulrahman Aloqayli"
app_description = "Overtime and Work From Home requests with manager approval for Frappe HRMS"
app_email = "35288751+t1nk333r@users.noreply.github.com"
app_license = "mit"

required_apps = ["hrms"]

# The approval workflows and the Attendance fields an approved Work From Home Request fills in.
after_install = "hr_requests.install.setup"
after_migrate = "hr_requests.install.setup"
before_uninstall = "hr_requests.install.before_uninstall"

scheduler_events = {
	# Work From Home days that have come: mark their Attendance (wfh.mark_due).
	"hourly": ["hr_requests.wfh.mark_due"],
	# Requests the manager left waiting too long go to HR (approval.escalate).
	"daily": ["hr_requests.approval.escalate"],
}

# A fresh test site needs the setup wizard done before ERPNext's test records can be made.
before_tests = "hr_requests.tests.setup.before_tests"

# A user without an HR role sees their own requests and the ones sent to them for approval, not their
# whole team's (hr_requests.permissions).
has_permission = {
	"Overtime Request": "hr_requests.permissions.has_permission",
	"Work From Home Request": "hr_requests.permissions.has_permission",
}
permission_query_conditions = {
	"Overtime Request": "hr_requests.permissions.query_conditions",
	"Work From Home Request": "hr_requests.permissions.query_conditions",
}
