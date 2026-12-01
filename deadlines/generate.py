"""Make a synthetic case list for the deadline tracker.

A mix of filed and open reports for FinCEN, FINTRAC and AUSTRAC, dated around the sample
"as of" date of December 1, 2026, plus a few hand-picked edge cases: a bank SAR with no
suspect identified, a terrorism-financing SMR, and Australian and Canadian deadlines that run
over public holidays. Nothing here comes from a real case or a former employer.
"""

import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

from .rules import RULES, due

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SEED = 1219
AS_OF = datetime(2026, 12, 1, 9, 0)
ANALYSTS = ["J. Rivera", "M. Chen", "S. Patel", "A. Okafor", "L. Nguyen"]
FIELDS = ["case_id", "report_type", "institution_type", "clock_start", "suspect_identified",
          "continuing_activity", "filed_on", "analyst"]

MIX = {"US_SAR": 14, "US_CTR": 8, "CA_STR": 6, "CA_LCTR": 3, "CA_LVCTR": 5,
       "AU_SMR": 8, "AU_TTR": 4, "AU_IFTI": 3}

EDGE_CASES = [
    # bank SAR, no suspect yet: 60 days instead of 30
    {"report_type": "US_SAR", "institution_type": "bank", "clock_start": "2026-10-20",
     "suspect_identified": "no", "filed_on": ""},
    # terrorism-financing SMR: 24 hours, counted to the hour
    {"report_type": "AU_SMR_TF", "clock_start": "2026-11-30T16:45", "filed_on": ""},
    # LVCTR received the Friday before Canada Day
    {"report_type": "CA_LVCTR", "clock_start": "2026-06-26", "filed_on": "2026-07-06"},
    # SMR formed the Wednesday before Easter: Good Friday and Easter Monday don't count
    {"report_type": "AU_SMR", "clock_start": "2026-04-01", "filed_on": "2026-04-08"},
    # continuing activity SAR coming due
    {"report_type": "US_SAR_CONTINUING", "institution_type": "msb", "clock_start": "2026-08-10",
     "filed_on": "", "continuing_activity": "yes"},
]


def main():
    rng = random.Random(SEED)
    cases = []
    for code, n in MIX.items():
        for _ in range(n):
            start = AS_OF.date() - timedelta(days=rng.randint(0, 75))
            case = {"report_type": code, "clock_start": start.isoformat(),
                    "institution_type": rng.choice(["msb", "msb", "bank"]) if code.startswith("US") else "",
                    "suspect_identified": "yes" if code == "US_SAR" else "",
                    "continuing_activity": "yes" if code == "US_SAR" and rng.random() < 0.3 else ""}
            _, due_at, _ = due(case)
            due_day = due_at.date() if isinstance(due_at, datetime) else due_at
            if due_day < AS_OF.date() or rng.random() < 0.6:
                # most closed out; a few filed late, and a couple left overdue
                roll = rng.random()
                if roll < 0.82:
                    filed = due_day - timedelta(days=rng.randint(0, max(0, (due_day - start).days)))
                elif roll < 0.93:
                    filed = due_day + timedelta(days=rng.randint(1, 4))
                else:
                    filed = None
                if filed and filed > AS_OF.date():
                    filed = None
                case["filed_on"] = filed.isoformat() if filed and filed >= start else ""
            else:
                case["filed_on"] = ""
            cases.append(case)
    cases.extend(dict(c) for c in EDGE_CASES)
    rng.shuffle(cases)
    prefix = {"US": "US", "CA": "CA", "AU": "AU"}
    for i, c in enumerate(cases, 1):
        c["case_id"] = f"{prefix[RULES[c['report_type']].country]}-{2600 + i}"
        c["analyst"] = rng.choice(ANALYSTS)
        for k in FIELDS:
            c.setdefault(k, "")
    DATA.mkdir(exist_ok=True)
    with open(DATA / "cases.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(sorted(cases, key=lambda c: c["case_id"]))
    print(f"Wrote {len(cases)} synthetic cases to data/cases.csv")


if __name__ == "__main__":
    main()
