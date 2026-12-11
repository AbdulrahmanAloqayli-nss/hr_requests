# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Overtime windows. Plain Python: python -m unittest hr_requests.tests.test_overtime"""

import unittest
from datetime import date, datetime, time, timedelta

from hr_requests.overtime import as_time, hours, overlaps, window

DAY = date(2026, 12, 10)


def at(hour, minute=0, day=DAY):
	return datetime.combine(day, time(hour, minute))


class TestOvertime(unittest.TestCase):
	def test_evening(self):
		begin, finish = window(DAY, "17:00", "20:30")
		self.assertEqual((begin, finish), (at(17), at(20, 30)))
		self.assertEqual(hours(begin, finish), 3.5)

	def test_past_midnight_ends_next_day(self):
		begin, finish = window(DAY, "22:00:00", "02:00:00")
		self.assertEqual(finish, at(2, day=DAY + timedelta(days=1)))
		self.assertEqual(hours(begin, finish), 4)

	def test_same_times_is_a_whole_day(self):
		self.assertEqual(hours(*window(DAY, "08:00", "08:00")), 24)

	def test_minutes_round_to_two_decimals(self):
		self.assertEqual(hours(*window(DAY, "17:00", "17:20")), 0.33)

	def test_time_field_values(self):
		self.assertEqual(as_time(timedelta(hours=18, minutes=5)), time(18, 5))
		self.assertEqual(as_time("18:05:07.000000"), time(18, 5, 7))
		self.assertEqual(as_time("7:30"), time(7, 30))
		self.assertEqual(as_time(time(9)), time(9))
		self.assertIsNone(as_time(""))

	def test_overlap(self):
		shift = window(DAY, "08:00", "17:00")
		self.assertTrue(overlaps(window(DAY, "16:00", "19:00"), shift))
		self.assertFalse(overlaps(window(DAY, "17:00", "19:00"), shift))  # touching ends
		self.assertFalse(overlaps(window(DAY, "06:00", "08:00"), shift))

	def test_overlap_across_midnight(self):
		night = window(DAY - timedelta(days=1), "22:00", "06:00")  # yesterday's night shift
		self.assertTrue(overlaps(window(DAY, "05:00", "07:00"), night))
		self.assertFalse(overlaps(window(DAY, "06:00", "07:00"), night))


if __name__ == "__main__":
	unittest.main()
