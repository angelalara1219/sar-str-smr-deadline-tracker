"""Work out the filing deadline and status for every open and filed report.

Reads data/cases.csv, applies the rules in rules.py, and writes a date-stamped report to
output/. Each case gets a due date, how much time is left, and a status:

    Filed on time | Filed late | Overdue | Due today | Due soon | Open

Usage:
    python -m deadlines.tracker                        # as of right now
    python -m deadlines.tracker --as-of 2026-12-01T09:00
"""

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from .calendar import write_calendars
from .rules import RULES, due

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUTPUT = ROOT / "output"
CONFIG = ROOT / "config.json"

FIELDS = ["case_id", "country", "regulator", "report", "clock_start", "due", "time_left",
          "status", "filed_on", "next_continuing_sar_due", "analyst", "note", "checked_at"]


def load_config(path: Path = CONFIG) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def as_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, datetime.min.time()) if isinstance(value, date) else datetime.fromisoformat(value)


def describe_left(due_at, as_of: datetime, hourly: bool) -> str:
    if hourly:
        hours = (as_datetime(due_at) - as_of).total_seconds() / 3600
        return f"{hours:.0f} hours" if hours >= 0 else f"{-hours:.0f} hours overdue"
    days = (due_at - as_of.date()).days
    if days < 0:
        return f"{-days} day{'s' if days != -1 else ''} overdue"
    return "today" if days == 0 else f"{days} day{'s' if days != 1 else ''}"


def status_for(case: dict, rule, due_at, as_of: datetime, due_soon_days: int) -> str:
    hourly = rule.unit == "hours"
    filed = case.get("filed_on", "").strip()
    if filed:
        filed_at = datetime.fromisoformat(filed)
        late = filed_at > due_at if hourly else filed_at.date() > due_at
        if not late:
            return "Filed on time"
        if hourly:
            return f"Filed late ({(filed_at - due_at).total_seconds() / 3600:.0f} hours)"
        n = (filed_at.date() - due_at).days
        if rule.unit == "asap":
            return f"Filed after internal target ({n} day{'s' if n != 1 else ''})"
        return f"Filed late ({n} day{'s' if n != 1 else ''})"
    if hourly:
        if as_of > due_at:
            return "Overdue"
        return "Due today" if (due_at - as_of) <= timedelta(hours=24) else "Open"
    days = (due_at - as_of.date()).days
    if days < 0:
        return "Past internal target" if rule.unit == "asap" else "Overdue"
    if days == 0:
        return "Due today"
    return "Due soon" if days <= due_soon_days else "Open"


def track(cases: list, as_of: datetime, cfg: dict) -> list:
    rows = []
    for case in cases:
        rule, due_at, note = due(case, cfg["asap_target_working_days"], cfg.get("subdivisions") or {})
        hourly = rule.unit == "hours"
        status = status_for(case, rule, due_at, as_of, cfg["due_soon_days"])
        next_cont = ""
        if (case["report_type"] in {"US_SAR", "US_SAR_CONTINUING"} and case.get("filed_on")
                and case.get("continuing_activity", "").lower() == "yes"):
            next_cont = (datetime.fromisoformat(case["filed_on"]).date()
                         + timedelta(days=RULES["US_SAR_CONTINUING"].amount)).isoformat()
        rows.append({
            "case_id": case["case_id"],
            "country": rule.country,
            "regulator": rule.regulator,
            "report": rule.report,
            "clock_start": case["clock_start"],
            "due": due_at.strftime("%Y-%m-%d %H:%M") if hourly else due_at.isoformat(),
            "time_left": "" if case.get("filed_on") else describe_left(due_at, as_of, hourly),
            "status": status,
            "filed_on": case.get("filed_on", ""),
            "next_continuing_sar_due": next_cont,
            "analyst": case.get("analyst", ""),
            "note": note,
            "checked_at": as_of.strftime("%Y-%m-%d %H:%M"),
            "_rule": rule.code,
            "_sort": as_datetime(due_at),
        })
    return rows


def summary(rows: list, as_of: datetime) -> str:
    lines = ["# Filing deadline report", "", f"Checked {as_of.strftime('%Y-%m-%d %H:%M')}. "
             f"{len(rows)} synthetic cases across FinCEN, FINTRAC and AUSTRAC.", ""]

    open_rows = sorted((r for r in rows if not r["filed_on"]), key=lambda r: r["_sort"])
    urgent = [r for r in open_rows if r["status"] in {"Overdue", "Past internal target", "Due today", "Due soon"}]
    lines += ["## Needs attention", ""]
    if urgent:
        lines += ["| Case | Regulator | Report | Due | Time left | Status | Analyst |", "|---|---|---|---|---|---|---|"]
        for r in urgent:
            lines.append(f"| {r['case_id']} | {r['regulator']} | {r['report']} | {r['due']} | "
                         f"{r['time_left']} | **{r['status']}** | {r['analyst']} |")
    else:
        lines.append("Nothing overdue or due in the next few days.")

    later = [r for r in open_rows if r["status"] == "Open"]
    lines += ["", "## Other open cases", ""]
    if later:
        lines += ["| Case | Regulator | Report | Due | Time left | Analyst | Note |", "|---|---|---|---|---|---|---|"]
        for r in later:
            lines.append(f"| {r['case_id']} | {r['regulator']} | {r['report']} | {r['due']} | "
                         f"{r['time_left']} | {r['analyst']} | {r['note']} |")
    else:
        lines.append("None.")

    filed = [r for r in rows if r["filed_on"]]
    by_reg = defaultdict(Counter)
    for r in filed:
        by_reg[r["regulator"]]["total"] += 1
        by_reg[r["regulator"]]["on_time"] += r["status"] == "Filed on time"
    lines += ["", "## On-time filing rate", "",
              "FINTRAC STRs have no fixed day count (\"as soon as practicable\"), so they're measured "
              "against the internal target in config.json.", "", "| Regulator | Filed | On time | Rate |", "|---|---|---|---|"]
    for reg in ["FinCEN", "FINTRAC", "AUSTRAC"]:
        c = by_reg[reg]
        if c["total"]:
            lines.append(f"| {reg} | {c['total']} | {c['on_time']} | {c['on_time'] / c['total']:.0%} |")
    late = [r for r in filed if r["status"] != "Filed on time"]
    if late:
        lines += ["", "### Late filings", "", "| Case | Report | Due | Filed | Late by |", "|---|---|---|---|---|"]
        for r in sorted(late, key=lambda r: r["case_id"]):
            lines.append(f"| {r['case_id']} | {r['report']} | {r['due']} | {r['filed_on']} | {r['status'].split('(')[1][:-1]}{' (internal target)' if 'target' in r['status'] else ''} |")

    cont = sorted((r for r in rows if r["next_continuing_sar_due"]), key=lambda r: r["next_continuing_sar_due"])
    if cont:
        lines += ["", "## Continuing activity SARs", "",
                  "For SARs flagged for continuing activity review, the next SAR is due 120 days after "
                  "the previous filing (a 90-day review plus 30 days to file).", "",
                  "| Case | Previous SAR filed | Next SAR due |", "|---|---|---|"]
        for r in cont:
            lines.append(f"| {r['case_id']} | {r['filed_on'][:10]} | {r['next_continuing_sar_due']} |")
    return "\n".join(lines) + "\n"


def run(as_of: datetime, data_dir: Path = DATA, out_dir: Path = OUTPUT, cfg: dict | None = None) -> list:
    cfg = cfg or load_config()
    with open(data_dir / "cases.csv", newline="", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))
    rows = track(cases, as_of, cfg)
    out_dir.mkdir(exist_ok=True)
    with open(out_dir / "deadline_report.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["_sort"]))
    (out_dir / "summary.md").write_text(summary(rows, as_of), encoding="utf-8")
    write_calendars(rows, as_of, out_dir, cfg)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", default=datetime.now().strftime("%Y-%m-%dT%H:%M"))
    args = ap.parse_args()
    rows = run(datetime.fromisoformat(args.as_of))
    counts = Counter(r["status"].split(" (")[0] for r in rows)
    print(", ".join(f"{n} {s.lower()}" for s, n in counts.most_common()))
    print("Wrote output/deadline_report.csv, output/summary.md and calendar files in output/calendar/")


if __name__ == "__main__":
    main()
