// Copyright (c) 2026 Abdulrahman Aloqayli
// SPDX-License-Identifier: MIT
// The employee is filled in for whoever has one; the hours follow the times as they are typed (the
// server works them out again on save).
frappe.ui.form.on("Overtime Request", {
	onload(frm) {
		hr_requests_fill_employee(frm);
	},
	refresh(frm) {
		hr_requests_intro(frm);
	},
	from_time: set_hours,
	to_time: set_hours,
});

function set_hours(frm) {
	const { from_time, to_time } = frm.doc;
	if (!from_time || !to_time) return;
	const minutes = (t) => {
		const [h, m] = t.split(":").map(Number);
		return h * 60 + m;
	};
	let diff = minutes(to_time) - minutes(from_time);
	if (diff <= 0) diff += 24 * 60; // ends the next day
	frm.set_value("hours", Math.round((diff / 60) * 100) / 100);
}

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
