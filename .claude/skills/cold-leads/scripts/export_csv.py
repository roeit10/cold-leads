#!/usr/bin/env python3
"""leads.json -> leads.csv with the fixed columns (after the personal lines and messages were added).

Usage: python3 export_csv.py <dir>/leads.json
"""
import csv, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from clean_score import COLUMNS

p = Path(sys.argv[1]); leads = json.loads(p.read_text(encoding="utf-8"))
with open(p.with_name("leads.csv"), "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore"); w.writeheader(); w.writerows(leads)
print(f"נכתב: {p.with_name('leads.csv')} · {len(leads)} לידים · {sum(1 for l in leads if l.get('הודעת פנייה'))} עם הודעת פנייה")
