# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT


def before_tests():
	"""bench run-tests --app hr_requests runs only this app's before_tests: complete the setup wizard
	on a fresh site (company, fiscal year, warehouse types) as HRMS's own tests do."""
	from hrms.tests.test_utils import before_tests as hrms_before_tests

	hrms_before_tests()
