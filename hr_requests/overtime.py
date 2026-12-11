# Copyright (c) 2026 Abdulrahman Aloqayli
# SPDX-License-Identifier: MIT

"""Overtime windows: from / to time on a day, ending the next day when `to` is at or before `from`.

No Frappe imports, so it can be tested on its own.
"""

from datetime import date, datetime, time, timedelta


def as_time(value) -> time | None:
	"""A Time field's value as the database (timedelta), the client ("18:30" / "18:30:00.000000") or
	Python (time) gives it."""
	if value in (None, ""):
		return None
	if isinstance(value, time):
		return value
	if isinstance(value, timedelta):
		seconds = int(value.total_seconds()) % 86400
		return time(seconds // 3600, seconds // 60 % 60, seconds % 60)
	parts = str(value).strip().split(".")[0].split(":")
	h, m, s = (int(p) for p in (parts + ["0", "0"])[:3])
	return time(h, m, s)


def window(day: date, start, end) -> tuple[datetime, datetime]:
	"""(from, to) datetimes. An end at or before the start is on the next day (22:00 to 02:00)."""
	start, end = as_time(start), as_time(end)
	begin, finish = datetime.combine(day, start), datetime.combine(day, end)
	if finish <= begin:
		finish += timedelta(days=1)
	return begin, finish


def hours(begin: datetime, finish: datetime) -> float:
	"""Length in hours, to 2 decimals (whole minutes)."""
	return round(int((finish - begin).total_seconds() // 60) / 60, 2)


def overlaps(a: tuple[datetime, datetime], b: tuple[datetime, datetime]) -> bool:
	"""Whether two windows share any time (touching ends do not)."""
	return a[0] < b[1] and b[0] < a[1]
