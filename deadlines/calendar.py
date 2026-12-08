"""Turn open filing deadlines into calendar files (.ics).

Import the file into Google Calendar, Outlook, or Apple Calendar and every open deadline shows
up on your calendar, with a reminder a few days before and another on the day.

Every event is titled "Case <ID> - Due" and nothing else. No subject names, no report type, no
amounts. SAR confidentiality rules mean a calendar invite shouldn't reveal that a report exists,
and calendars get shared, synced to phones, and seen over shoulders. Anyone working the case
knows what "due" means; anyone else learns nothing. The details stay in the tracker.

Two kinds of files are written to output/calendar/:

    all_open_deadlines.ics    every open deadline, for a manager or a shared team calendar
    <analyst>.ics             one file per analyst with only their own cases
"""

import re
from datetime import date, datetime, timedelta
from pathlib import Path

PRODID = "-//Angela Lara//SAR STR SMR Deadline Tracker//EN"


def _text(value: str) -> str:
    """Escape text the way the iCalendar format expects."""
    return (value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\n", "\\n"))


def _duration(td: timedelta) -> str:
    """A timedelta as an iCalendar duration, like -P2DT15H."""
    sign = "-" if td < timedelta(0) else ""
    td = abs(td)
    days, rest = td.days, td.seconds
    hours, minutes = rest // 3600, (rest % 3600) // 60
    out = f"{sign}P"
    if days:
        out += f"{days}D"
    if hours or minutes or not days:
        out += "T"
        if hours:
            out += f"{hours}H"
        if minutes or not hours:
            out += f"{minutes}M"
    return out


def _alarm(trigger: timedelta, title: str) -> list:
    return ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_text(title)}",
            f"TRIGGER:{_duration(trigger)}", "END:VALARM"]


def deadline_events(rows: list) -> list:
    """One event per open deadline: unfiled cases, plus the next SAR on continuing activity."""
    events = []
    for r in rows:
        if not r["filed_on"]:
            hourly = r.get("_rule") == "AU_SMR_TF"
            when = datetime.fromisoformat(r["due"]) if hourly else date.fromisoformat(r["due"])
            events.append({"case_id": r["case_id"], "when": when, "analyst": r["analyst"],
                           "uid": f"{r['case_id']}-due"})
        if r.get("next_continuing_sar_due"):
            events.append({"case_id": r["case_id"],
                           "when": date.fromisoformat(r["next_continuing_sar_due"]),
                           "analyst": r["analyst"], "uid": f"{r['case_id']}-continuing-due"})
    return sorted(events, key=lambda e: (str(e["when"]), e["case_id"]))


def to_ics(events: list, as_of: datetime, remind_days_before: int = 3,
           remind_time: str = "09:00") -> str:
    hh, mm = (int(x) for x in remind_time.split(":"))
    at_time = timedelta(hours=hh, minutes=mm)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:Filing deadlines"]
    stamp = as_of.strftime("%Y%m%dT%H%M%SZ")
    for e in events:
        title = f"Case {e['case_id']} - Due"
        lines += ["BEGIN:VEVENT", f"UID:{e['uid']}@sar-str-smr-deadline-tracker", f"DTSTAMP:{stamp}",
                  f"SUMMARY:{_text(title)}", "TRANSP:TRANSPARENT"]
        if isinstance(e["when"], datetime):
            # Counted to the hour (terrorism-financing SMR): a short event at the exact deadline,
            # with reminders a day ahead and an hour ahead, since a few days ahead is too late.
            lines += [f"DTSTART:{e['when'].strftime('%Y%m%dT%H%M%S')}",
                      f"DTEND:{(e['when'] + timedelta(minutes=15)).strftime('%Y%m%dT%H%M%S')}"]
            lines += _alarm(-timedelta(days=1), title) + _alarm(-timedelta(hours=1), title)
        else:
            # An all-day event on the due date. Triggers count from midnight at the start of
            # that day, so adding the reminder time lands each alert at, say, 9:00 a.m.
            lines += [f"DTSTART;VALUE=DATE:{e['when'].strftime('%Y%m%d')}",
                      f"DTEND;VALUE=DATE:{(e['when'] + timedelta(days=1)).strftime('%Y%m%d')}"]
            if remind_days_before:
                lines += _alarm(at_time - timedelta(days=remind_days_before), title)
            lines += _alarm(at_time, title)
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def _file_name(analyst: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", analyst).strip("_") or "unassigned"


def write_calendars(rows: list, as_of: datetime, out_dir: Path, cfg: dict | None = None) -> list:
    cal_cfg = (cfg or {}).get("calendar") or {}
    days_before = cal_cfg.get("remind_days_before", 3)
    remind_time = cal_cfg.get("remind_time", "09:00")
    folder = out_dir / "calendar"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.ics"):
        old.unlink()
    events = deadline_events(rows)
    written = [folder / "all_open_deadlines.ics"]
    written[0].write_text(to_ics(events, as_of, days_before, remind_time), encoding="utf-8", newline="")
    for analyst in sorted({e["analyst"] for e in events}):
        path = folder / f"{_file_name(analyst)}.ics"
        mine = [e for e in events if e["analyst"] == analyst]
        path.write_text(to_ics(mine, as_of, days_before, remind_time), encoding="utf-8", newline="")
        written.append(path)
    return written
