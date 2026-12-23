#!/usr/bin/env python3
"""Check every first message before it reaches the sheet - so the first contact stays a request, not a pitch.

Under the Israeli spam law (Communications Law 30א(ב)) the one message you may send a business without
consent must contain ONLY a request to agree to receive offers. So the code rejects a first message that has:
- a price, a number with ₪/ש"ח/%/$, or words like הנחה / מבצע / חינם
- a link (http, www, .co.il, .com) - no sales page in the first message
- more than 6 lines
and requires:
- one question asking permission (contains "?")
- who is writing (the business name from the profile)
- a way to say no ("הסר", "לא רלוונטי", "לא מעוניין")
It also flags a personal line that mentions a number or a superlative not found in the lead's reviews.

Usage: python3 check_messages.py <dir>/leads.json --sender "<שם העסק השולח>"
Exit 1 if any message must be fixed.
"""
import argparse, json, re, sys
from pathlib import Path

ap = argparse.ArgumentParser(); ap.add_argument("leads"); ap.add_argument("--sender", required=True)
a = ap.parse_args()
leads = json.loads(Path(a.leads).read_text(encoding="utf-8"))
PRICE = re.compile(r"(\d[\d,.]*\s*(₪|ש\"ח|ש״ח|שקל|%|\$))|(₪\s*\d)|הנחה|מבצע|חינם|מחיר|רק היום|רק השבוע")
LINK = re.compile(r"https?://|www\.|\.co\.il|\.com\b|\.io\b|bit\.ly", re.I)
OPTOUT = re.compile(r"הסר|לא רלוונטי|לא מעוניינ|לא מתאים לך|פשוט תכתב|תענ[הו] לא")
bad = 0; checked = 0
for l in leads:
    msg = (l.get("הודעת פנייה") or "").strip()
    if not msg:
        continue
    checked += 1
    issues = []
    if PRICE.search(msg): issues.append("❌ מחיר/הצעה בהודעה הראשונה - ההודעה הראשונה היא רק בקשת רשות")
    if LINK.search(msg): issues.append("❌ לינק בהודעה הראשונה")
    if len([x for x in msg.splitlines() if x.strip()]) > 6: issues.append("❌ יותר מ-6 שורות")
    if "?" not in msg: issues.append("❌ אין שאלה שמבקשת רשות")
    if a.sender not in msg: issues.append(f"❌ לא כתוב מי פונה ({a.sender})")
    if not OPTOUT.search(msg): issues.append("❌ אין דרך לסרב (\"אם לא רלוונטי, תכתבו הסר\")")
    line = l.get("שורה אישית") or ""
    src = " ".join(l.get("_reviews") or []) + " " + (l.get("שם העסק") or "")
    for num in re.findall(r"\d+", line):
        if num not in src and num != str(l.get("ביקורות")) and num != str(l.get("דירוג")):
            issues.append(f"⚠️ בשורה האישית מספר שלא מופיע בביקורות: {num}")
    if re.search(r"הכי טוב|מדהים|מושלם|הטוב ביותר|מספר 1", line):
        issues.append("⚠️ חנופה בשורה האישית - עובדה אחת מהביקורות, לא מחמאה")
    if issues:
        bad += sum(1 for i in issues if i.startswith("❌"))
        print(f"{l.get('שם העסק')}:")
        for i in issues: print("   " + i)
print(f"\nנבדקו {checked} הודעות · {bad} לתיקון חובה")
sys.exit(1 if bad else 0)
