// Copyright (c) 2026 Abdulrahman Aloqayli
// SPDX-License-Identifier: MIT
frappe.ui.form.on("Work From Home Request", {
	onload(frm) {
		hr_requests_fill_employee(frm);
	},
	refresh(frm) {
		hr_requests_intro(frm);
	},
	from_date(frm) {
		if (frm.doc.from_date && (!frm.doc.to_date || frm.doc.to_date < frm.doc.from_date)) {
			frm.set_value("to_date", frm.doc.from_date);
		}
	},
});

// For a new request, the employee of the user filling it in.
function hr_requests_fill_employee(frm) {
	if (!frm.is_new() || frm.doc.employee) return;
	frappe.db
		.get_value("Employee", { user_id: frappe.session.user, status: "Active" }, "name")
		.then((r) => {
			if (r.message && r.message.name && !frm.doc.employee) frm.set_value("employee", r.message.name);
		});
}

// Who decides the request.
function hr_requests_intro(frm) {
	frm.set_intro("");
	if (frm.is_new() || frm.doc.docstatus !== 0) return;
	const state = frm.doc.workflow_state;
	if (!state || state === "Draft") {
		frm.set_intro(
			frm.doc.approver
				? __("Send for Approval when it is ready: {0} decides it.", [frm.doc.approver])
				: __("The employee has no manager with a user (Reports To): HR decides this request."),
			"blue"
		);
	} else if (state === "Pending Manager") {
		frm.set_intro(__("Waiting for {0}.", [frm.doc.approver]), "orange");
	} else if (state === "Pending HR") {
		frm.set_intro(__("Waiting for HR."), "orange");
	}
}
