// Copyright (c) 2026 Abdulrahman Aloqayli
// SPDX-License-Identifier: MIT
const HR_ROLES = ["HR Manager", "HR User", "System Manager"];
const hr_requests_is_hr = () =>
	frappe.session.user === "Administrator" || HR_ROLES.some((r) => frappe.user.has_role(r));

frappe.query_reports["Work From Home Balance"] = {
	filters: [
		{
			fieldname: "month",
			label: __("Month"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
			description: __("Any day of the month to show."),
		},
		{
			// A manager always sees their own team; only HR can pick another manager.
			fieldname: "manager",
			label: __("Manager"),
			fieldtype: "Link",
			options: "Employee",
			hidden: !hr_requests_is_hr(),
		},
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			hidden: !hr_requests_is_hr(),
		},
		{
			fieldname: "department",
			label: __("Department"),
			fieldtype: "Link",
			options: "Department",
			hidden: !hr_requests_is_hr(),
		},
	],
	onload(report) {
		// HR who manage a team start on their own team; clear Manager to see everyone.
		if (!hr_requests_is_hr()) return;
		frappe.db
			.get_value("Employee", { user_id: frappe.session.user, status: "Active" }, "name")
			.then((r) => {
				const name = r.message && r.message.name;
				if (!name) return;
				frappe.db.count("Employee", { filters: { reports_to: name, status: "Active" } }).then((n) => {
					if (n && !report.get_filter_value("manager")) report.set_filter_value("manager", name);
				});
			});
	},
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "taken_allowed" && data && data.allowed) {
			const color = data.taken >= data.allowed ? "red" : data.taken >= data.allowed * 0.75 ? "orange" : "green";
			value = `<span style="color: var(--${color}-600); font-weight: 600">${value}</span>`;
		}
		return value;
	},
};
