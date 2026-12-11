# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

from frappe.model.document import Document


class HRRequestsSettings(Document):
	def validate(self):
		for field in ("max_overtime_hours", "wfh_days_per_month", "days_back", "escalate_after_days"):
			self.set(field, max(int(self.get(field) or 0), 0))
