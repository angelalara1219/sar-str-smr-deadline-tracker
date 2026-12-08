# SAR / STR / SMR Deadline Tracker

A filing deadline tracker for suspicious activity and threshold reports across the US (FinCEN), Canada (FINTRAC), and Australia (AUSTRAC). It works out every case's due date under the right country's rules, counts business days around each country's public holidays, flags what's overdue or due soon, and measures on-time filing by regulator.

**All data in this repo is synthetic.** The cases and analysts are made up.

## Why I built this

At Bitcoin Depot we filed with three regulators, and each one counts time differently. FinCEN gives you 30 calendar days for a SAR. AUSTRAC gives you 3 business days for an SMR, or 24 hours if it relates to terrorism financing. FINTRAC wants STRs "as soon as practicable," with no number attached. I built a multi-country SAR/STR/SMR filing tracker with automatic date-stamping, so nobody had to do that math in their head on a busy day, especially around a holiday in a country they don't live in.

This is a public rebuild of that idea.

— Angela Lara, CAMS

## The rules

| Regulator | Report | Clock starts | Deadline |
|---|---|---|---|
| FinCEN | SAR | Initial detection of facts that may be a basis for filing | 30 calendar days. Banks with no suspect identified may take up to 60 |
| FinCEN | SAR on continuing activity | Filing date of the previous SAR | 120 calendar days (90-day review plus 30 days to file) |
| FinCEN | CTR | The transaction | 15 calendar days |
| FINTRAC | STR | Completing the measures that give reasonable grounds to suspect | As soon as practicable (tracked against an internal target) |
| FINTRAC | Large Cash Transaction Report | The day the cash is received | 15 calendar days |
| FINTRAC | Large Virtual Currency Transaction Report | The day the virtual currency is received | 5 working days |
| AUSTRAC | SMR | The day the suspicion is formed | 3 business days |
| AUSTRAC | SMR related to terrorism financing | Forming the suspicion | 24 hours |
| AUSTRAC | Threshold Transaction Report | The day of the transaction | 10 business days |
| AUSTRAC | IFTI report | The day the instruction is sent or received | 10 business days |

Each rule in [`deadlines/rules.py`](deadlines/rules.py) cites its source: 31 CFR 1020.320 and 1022.320, 31 CFR 1010.306, FinCEN's SAR FAQs, the PCMLTFA and its regulations, FINTRAC's reporting guidance, and the AML/CTF Act 2006.

### A few details that trip people up

- **The no-suspect extension is for banks.** A bank that hasn't identified a suspect can take up to 60 days. The MSB rule has no such extension, so an MSB SAR stays at 30.
- **Business days skip public holidays.** An SMR formed the Wednesday before Easter isn't due Monday. Good Friday and Easter Monday don't count, so it's due the following Wednesday.
- **State and provincial holidays matter too.** The tracker uses national holidays by default. Set a state or province in [`config.json`](config.json) (like `"NSW"` or `"ON"`) to also skip local holidays, such as the Boxing Day substitute in New South Wales or Victoria Day in Ontario.
- **Terrorism-financing SMRs are counted to the hour**, not the day.
- **"As soon as practicable" has no number.** FINTRAC STRs are measured against an internal target (1 working day by default) and labeled that way, so a missed internal target is never reported as a missed legal deadline.
- **Continuing activity reviews are optional.** FinCEN's October 2025 SAR FAQs say institutions aren't required to follow the 90-day review cycle. The tracker only schedules the next SAR for cases flagged for continuing activity.

## What it produces

Every run is date-stamped. [`output/deadline_report.csv`](output/deadline_report.csv) lists each case with its due date, time left, status, and analyst. [`output/summary.md`](output/summary.md) is the version a manager reads:

**Needs attention** (as of December 1, 2026, 9:00 a.m.)

| Case | Regulator | Report | Due | Time left | Status |
|---|---|---|---|---|---|
| CA-2629 | FINTRAC | Large Virtual Currency Transaction Report | 2026-11-09 | 22 days overdue | **Overdue** |
| AU-2602 | AUSTRAC | SMR related to terrorism financing | 2026-12-01 16:45 | 8 hours | **Due today** |

**On-time filing rate**

| Regulator | Filed | On time | Rate |
|---|---|---|---|
| FinCEN | 18 | 17 | 94% |
| FINTRAC | 14 | 11 | 79% |
| AUSTRAC | 16 | 12 | 75% |

The summary also lists every late filing with how late it was, the other open cases in due-date order, and the next due date for each continuing activity SAR.

Statuses: **Filed on time**, **Filed late**, **Overdue**, **Due today**, **Due soon** (within 3 days by default), **Open**, plus **Filed after internal target** and **Past internal target** for FINTRAC STRs.

## Deadlines on your calendar

A tracker only helps if someone opens it. Every run also writes calendar files to [`output/calendar/`](output/calendar/) that you can import into Google Calendar, Outlook, or Apple Calendar. No account access or sign-in needed.

- **`all_open_deadlines.ics`** has every open deadline, for a manager or a shared team calendar.
- **One file per analyst** (like `M_Chen.ics`) has only that analyst's cases.

Each event is titled **"Case US-2615 - Due"** and that's it. No subject names, no report type, no amounts. A calendar invite shouldn't reveal that a SAR exists, and calendars get shared, synced to phones, and seen over shoulders. Anyone working the case knows what "due" means. The details stay in the tracker.

Reminders go off 3 days before and on the day, at 9:00 a.m. (change both in `config.json`). Terrorism-financing SMRs get a timed event at the exact deadline, with reminders a day and an hour ahead. When a continuing activity SAR is scheduled, its next due date goes on the calendar too.

A couple of things to know:
- Outlook and Apple Calendar keep the reminders in the file. Google Calendar uses your default notification settings for imported events instead.
- Re-importing the same file updates events rather than duplicating them in Outlook and Apple Calendar.

## Run it yourself

```bash
pip install -r requirements.txt                     # the holidays library
python -m deadlines.generate                        # writes data/cases.csv
python -m deadlines.tracker                         # as of right now (also writes the calendar files)
python -m deadlines.tracker --as-of 2026-12-01T09:00
python -m unittest discover -s tests
```

To track real cases, replace `data/cases.csv` with your own export. The columns are `case_id`, `report_type`, `institution_type`, `clock_start`, `suspect_identified`, `continuing_activity`, `filed_on`, and `analyst`.

## Tests

The tests check the rules against dates worked out by hand, including:

- a bank SAR with no suspect (60 days) next to an MSB SAR with no suspect (still 30)
- an LVCTR received the Friday before Canada Day
- an SMR formed the Wednesday before Easter
- an SMR over Christmas, with and without New South Wales holidays
- a terrorism-financing SMR filed one minute early and three hours late
- calendar events that show only the case ID and "Due," with reminders 3 days out and on the day

## Notes

- Synthetic data only. Nothing here comes from any employer or real case.
- Calendar-day deadlines aren't pushed past weekends. If one lands on a Saturday, plan to file by Friday.
- These are the general rules as of late 2026. Your institution's procedures and the latest regulator guidance come first.
- This is a portfolio project, not legal advice.

## Related projects

- [FinCEN Advisory and Guidance Tracker](https://github.com/angelalara1219/fincen-advisory-guidance-tracker)
- [CTR and GTO Monitor](https://github.com/angelalara1219/ctr-gto-monitor)

## License

MIT
