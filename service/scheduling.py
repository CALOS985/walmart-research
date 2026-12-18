"""Keyword schedule validation and Beijing wall-clock occurrences."""
import calendar
import math
import re
from datetime import date, datetime, time, timedelta, timezone
from itertools import islice


BEIJING = timezone(timedelta(hours=8))
KINDS = ("daily", "weekly", "monthly", "dates", "interval")


def _days(values, lo, hi, message):
    if (not isinstance(values, list) or not 1 <= len(values) <= hi - lo + 1 or
            any(type(v) is not int or not lo <= v <= hi for v in values)):
        raise ValueError(message)
    return sorted(set(values))


def _normalize(kind, value, options):
    if options is None:
        options = {}
    if not isinstance(options, dict):
        raise ValueError("采集计划格式无效。")
    if kind == "off":
        return "09:00", None
    if kind not in KINDS:
        raise ValueError("请选择有效的采集方式。")
    if kind == "interval":
        # Older schedules can contain fractional hours.
        if type(value) not in (str, int, float) or len(str(value)) > 16:
            raise ValueError("间隔须为 1–720 小时。")
        try:
            hours = float(value)
        except ValueError:
            raise ValueError("间隔须为 1–720 小时。") from None
        if not math.isfinite(hours) or not 1 <= hours <= 720:
            raise ValueError("间隔须为 1–720 小时。")
        return str(value), None

    times = options.get("times", [value])
    if not isinstance(times, list) or not 1 <= len(times) <= 4:
        raise ValueError("请设置 1–4 个采集时间。")
    if any(not isinstance(t, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t) for t in times):
        raise ValueError("采集时间须为 HH:MM，例如 09:00。")
    normalized = {"times": sorted(set(times))}
    if kind == "weekly":
        normalized["weekdays"] = _days(options.get("weekdays"), 1, 7, "请至少选择一个星期几。")
    elif kind == "monthly":
        normalized["monthdays"] = _days(options.get("monthdays"), 0, 31, "请选择每月的采集日或月末。")
    elif kind == "dates":
        dates = options.get("dates")
        if not isinstance(dates, list) or not 1 <= len(dates) <= 60:
            raise ValueError("请选择 1–60 个采集日期。")
        for day in dates:
            if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
                raise ValueError("采集日期须为 YYYY-MM-DD。")
            try:
                date.fromisoformat(day)
            except ValueError:
                raise ValueError(f"采集日期 {day} 不存在。") from None
        normalized["dates"] = sorted(set(dates))
    return normalized["times"][0], normalized


def _calendar_days(kind, options, day):
    if kind == "dates":
        for value in options["dates"]:
            yield date.fromisoformat(value)
        return
    while True:
        if kind == "daily" or (kind == "weekly" and day.isoweekday() in options["weekdays"]):
            yield day
        elif kind == "monthly":
            # Zero denotes month-end. Visiting actual days skips missing dates
            # and emits a matching date only once even when month-end is selected.
            days = options["monthdays"]
            if day.day in days or (0 in days and day.day == calendar.monthrange(day.year, day.month)[1]):
                yield day
        if day == date.max:
            return
        day += timedelta(days=1)


def _occurrences(kind, value, options, base):
    if kind == "off":
        return
    if kind == "interval":
        step = timedelta(hours=float(value))
        while True:
            base += step
            yield base
    clocks = [time.fromisoformat(t) for t in options["times"]]
    for day in _calendar_days(kind, options, base.astimezone(BEIJING).date()):
        for clock in clocks:
            instant = datetime.combine(day, clock, BEIJING)
            if instant > base:
                yield instant


def _upcoming(kind, value, options, base, limit):
    base = base or datetime.now(timezone.utc)
    if base.utcoffset() is None:
        raise ValueError("计划基准时间必须包含时区。")
    slots = _occurrences(kind, value, options, base.astimezone(timezone.utc))
    return [slot.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            for slot in islice(slots, limit)]


def upcoming(kind, value, options=None, *, base=None, limit=3):
    """Return strictly future UTC occurrences, empty for a completed dated plan."""
    value, options = _normalize(kind, value, options)
    return _upcoming(kind, value, options, base, limit)


def requested_plan(payload, previous=None):
    """Apply identical validation and occurrence rules to previews and saves."""
    previous = previous or {}
    kind = payload.get("schedule_kind", previous.get("schedule_kind"))
    value = payload.get("schedule_value", previous.get("schedule_value"))
    value, options = _normalize(kind, value, payload.get("schedule_options"))
    slots = _upcoming(kind, value, options, None, 3)
    if kind == "dates" and not slots:
        raise ValueError("所选日期的采集时间均已过去，请选择未来的日期或时间。")
    return dict(schedule_kind=kind, schedule_value=value, schedule_options=options), slots
