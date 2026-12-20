import re
from calendar import monthrange
from datetime import date, timedelta


def parse_due_date(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Invalid due date")
    return date.fromisoformat(value)


def valid_recurrence(task):
    mode, interval, unit = (task[field] for field in ("repeat_mode", "repeat_interval", "repeat_unit"))
    if mode is None:
        return interval is None and unit is None
    return (
        (mode == "after_completion" or (mode == "fixed" and task["due_date"] is not None))
        and type(interval) is int and 1 <= interval <= 365
        and unit in ("days", "weeks", "months")
    )


def roll_due_date(task, today):
    fixed = task["repeat_mode"] == "fixed"
    base = parse_due_date(task["due_date"]) if fixed else today
    interval, unit = task["repeat_interval"], task["repeat_unit"]
    if unit != "months":
        days = interval * (7 if unit == "weeks" else 1)
        multiples = max(1, (today - base).days // days + 1) if fixed else 1
        return base + timedelta(days=days * multiples)

    def advance(multiples):
        year, month = divmod(base.year * 12 + base.month - 1 + interval * multiples, 12)
        anchor = task["repeat_anchor"] if fixed else base.day
        return date(year, month + 1, min(anchor, monthrange(year, month + 1)[1]))

    months_elapsed = (today.year - base.year) * 12 + today.month - base.month
    multiples = max(1, months_elapsed // interval) if fixed else 1
    next_due = advance(multiples)
    return advance(multiples + 1) if fixed and next_due <= today else next_due


def calendar_text(tasks, now):
    due_tasks = [task for task in tasks if not task["done"] and task["due_date"]]
    if not due_tasks:
        return None

    def escape(value):
        return (value.replace("\\", "\\\\").replace("\r\n", "\n").replace("\r", "\n")
                .replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,"))

    def fold(line):
        size = 0
        for char in line:
            length = len(char.encode("utf-8"))
            if size + length > 75:
                yield "\r\n "
                size = 1
            yield char
            size += length

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Our House//House To-dos//EN"]
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    for task in due_tasks:
        lines.extend(("BEGIN:VEVENT", f"UID:{escape(task['id'])}@house-todos", f"DTSTAMP:{stamp}",
                      f"DTSTART;VALUE=DATE:{task['due_date'].replace('-', '')}", f"SUMMARY:{escape(task['title'])}",
                      "END:VEVENT"))
    lines.append("END:VCALENDAR")
    return "\r\n".join("".join(fold(line)) for line in lines) + "\r\n"
