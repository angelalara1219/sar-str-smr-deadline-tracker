"""Filing deadlines for suspicious activity and threshold reports in the US, Canada and Australia.

Each rule says what starts the clock, how long you have, and whether the count is in calendar
days, business (working) days, or hours. Business days skip weekends and public holidays for
that country. Sources are listed with each rule.

These are the general rules. Your institution's procedures, and any later regulator guidance,
come first.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache

import holidays


@dataclass(frozen=True)
class Rule:
    code: str
    country: str
    regulator: str
    report: str
    clock_starts: str
    amount: int
    unit: str           # "calendar", "business", "hours", or "asap"
    source: str


RULES = {r.code: r for r in [
    Rule("US_SAR", "US", "FinCEN", "Suspicious Activity Report (SAR)",
         "initial detection of facts that may be a basis for filing", 30, "calendar",
         "31 CFR 1020.320(b)(3) (banks), 1022.320(b)(3) (MSBs)"),
    Rule("US_SAR_CONTINUING", "US", "FinCEN", "SAR on continuing activity",
         "filing date of the previous SAR", 120, "calendar",
         "FinCEN SAR FAQs (Oct 2025): optional 90-day review plus 30 days to file"),
    Rule("US_CTR", "US", "FinCEN", "Currency Transaction Report (CTR)",
         "the transaction", 15, "calendar", "31 CFR 1010.306(a)(1)"),
    Rule("CA_STR", "CA", "FINTRAC", "Suspicious Transaction Report (STR)",
         "completing the measures that give reasonable grounds to suspect", 0, "asap",
         "PCMLTFA s. 7; FINTRAC STR guidance: 'as soon as practicable'"),
    Rule("CA_LCTR", "CA", "FINTRAC", "Large Cash Transaction Report (LCTR)",
         "the day the cash is received", 15, "calendar", "PCMLTFR; FINTRAC LCTR guidance"),
    Rule("CA_LVCTR", "CA", "FINTRAC", "Large Virtual Currency Transaction Report (LVCTR)",
         "the day the virtual currency is received", 5, "business", "PCMLTFR; FINTRAC LVCTR guidance"),
    Rule("AU_SMR", "AU", "AUSTRAC", "Suspicious Matter Report (SMR)",
         "the day the suspicion is formed", 3, "business", "AML/CTF Act 2006 s. 41"),
    Rule("AU_SMR_TF", "AU", "AUSTRAC", "SMR related to terrorism financing",
         "forming the suspicion", 24, "hours", "AML/CTF Act 2006 s. 41"),
    Rule("AU_TTR", "AU", "AUSTRAC", "Threshold Transaction Report (TTR)",
         "the day of the transaction", 10, "business", "AML/CTF Act 2006 s. 43"),
    Rule("AU_IFTI", "AU", "AUSTRAC", "International Funds Transfer Instruction (IFTI) report",
         "the day the instruction is sent or received", 10, "business", "AML/CTF Act 2006 s. 45"),
]}

US_SAR_NO_SUSPECT_MAX = 60   # banks only: up to 30 more days to identify a suspect, 60 days max


@lru_cache(maxsize=None)
def holiday_calendar(country: str, subdiv: str | None, year: int):
    return holidays.country_holidays(country, subdiv=subdiv, years=year)


def is_business_day(d: date, country: str, subdiv: str | None = None) -> bool:
    return d.weekday() < 5 and d not in holiday_calendar(country, subdiv, d.year)


def add_business_days(start: date, n: int, country: str, subdiv: str | None = None) -> date:
    """The nth business day after start. The start day itself never counts."""
    d = start
    while n > 0:
        d += timedelta(days=1)
        if is_business_day(d, country, subdiv):
            n -= 1
    return d


def business_days_between(a: date, b: date, country: str, subdiv: str | None = None) -> int:
    """Business days after a, up to and including b. Negative if b is before a."""
    if b == a:
        return 0
    step, sign = (1, 1) if b > a else (-1, -1)
    d, n = a, 0
    while d != b:
        d += timedelta(days=step)
        if is_business_day(d if sign > 0 else d + timedelta(days=1), country, subdiv):
            n += 1
    return n * sign


def due(case: dict, asap_target_days: int = 1, subdivisions: dict | None = None):
    """Return (rule, due date or datetime, note) for one case."""
    subdivisions = subdivisions or {}
    code = case["report_type"]
    rule = RULES[code]
    start = datetime.fromisoformat(case["clock_start"])
    subdiv = subdivisions.get(rule.country)
    note = ""

    if rule.unit == "hours":
        return rule, start + timedelta(hours=rule.amount), note
    if rule.unit == "calendar":
        days = rule.amount
        if (code == "US_SAR" and case.get("institution_type") == "bank"
                and case.get("suspect_identified", "").lower() == "no"):
            days = US_SAR_NO_SUSPECT_MAX
            note = "No suspect identified: bank may take up to 60 days"
        return rule, start.date() + timedelta(days=days), note
    if rule.unit == "business":
        return rule, add_business_days(start.date(), rule.amount, rule.country, subdiv), note
    # "as soon as practicable" has no fixed count, so the tracker uses an internal target
    target = add_business_days(start.date(), asap_target_days, rule.country, subdiv)
    return rule, target, f"No fixed deadline; internal target of {asap_target_days} working day(s)"
