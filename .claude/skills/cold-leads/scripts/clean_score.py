#!/usr/bin/env python3
"""Raw Google Maps results -> one clean, scored lead list.

- removes duplicates (place_id, then phone, then website domain) and closed places
- drops places whose category does not match (--keep words; empty = keep all)
- normalizes Israeli phones to 05X-XXXXXXX / 0X-XXXXXXX and marks mobile vs landline
  (a mobile number may belong to a sole proprietor - personal data, handle with care)
- scores 0-10 with the rubric in rubric.json (written by Claude from the wizard answers)
- writes leads.json + leads.csv (UTF-8 with BOM, opens correctly in Excel and Google Sheets)

Usage: python3 clean_score.py <dir>/raw.json <dir>/rubric.json --keep "מספרה,ברבר,barber" --source "Google Maps" --out <dir>
"""
import argparse, csv, json, re
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

COLUMNS = ["place_id", "שם העסק", "קטגוריה", "עיר", "כתובת", "טלפון", "סוג טלפון", "אתר", "מייל",
           "אינסטגרם", "פייסבוק", "דירוג", "ביקורות", "לינק במפות", "ציון", "למה הציון", "שורה אישית",
           "הודעת פנייה", "סטטוס", "תאריך פנייה", "מקור", "תאריך איסוף", "הערות"]


def phone(raw):
    d = re.sub(r"\D", "", raw or "")
    if d.startswith("972"):
        d = "0" + d[3:]
    if not d or len(d) < 9:
        return "", ""
    if d.startswith("05") and len(d) == 10:
        return f"{d[:3]}-{d[3:]}", "נייד"
    if d.startswith("07") and len(d) == 10:
        return f"{d[:3]}-{d[3:]}", "קווי"
    if len(d) == 9:
        return f"{d[:2]}-{d[2:]}", "קווי"
    return d, "לא ידוע"


def domain(url):
    try:
        return urlparse(url if "://" in url else "http://" + url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


# a social page, link hub, chat or booking platform in the "website" field is not a website of their own
NOT_A_SITE = ("instagram.com", "facebook.com", "fb.com", "fb.me", "tiktok.com", "wa.me", "whatsapp.com", "linktr.ee",
              "youtube.com", "t.me", "google.com", "goo.gl", "bit.ly", "calmark.io", "calmark.co.il", "booksy.com",
              "fresha.com", "cal.mk", "point-app.net", "amjo.io", "zenat.app", "shmormakom.com", "easy.co.il", "d.co.il", "b144.co.il",
              "israelbusinessguide.com", "waze.com")


def own_site(url, shared=()):
    """shared = domains that 3+ different places in this run point to: a directory or platform we don't know by name"""
    d = domain(url or "")
    return bool(d) and d not in shared and not any(d == x or d.endswith("." + x) for x in NOT_A_SITE)


def first(lst):
    """First item of a list. Emails arrive as {"value": ..., "type": ...}, social links as plain strings."""
    v = lst[0] if isinstance(lst, list) and lst else (lst if isinstance(lst, str) else "")
    return v.get("value", "") if isinstance(v, dict) else v


def score(p, rubric):
    s, why = rubric.get("base", 0), []
    has_site = bool(p["אתר"])
    if "no_website" in rubric and not has_site:
        s += rubric["no_website"]; why.append(f"אין אתר {rubric['no_website']:+}")
    if "has_website" in rubric and has_site:
        s += rubric["has_website"]; why.append(f"יש אתר {rubric['has_website']:+}")
    r, n = p["דירוג"] or 0, p["ביקורות"] or 0
    g = rubric.get("healthy")  # {"min_rating":4.3,"min_reviews":30,"points":2}
    if g and r >= g["min_rating"] and n >= g["min_reviews"]:
        s += g["points"]; why.append(f"{r}★ / {n} ביקורות {g['points']:+}")
    t = rubric.get("too_small")  # {"max_reviews":5,"points":-2}
    if t and n < t["max_reviews"]:
        s += t["points"]; why.append(f"פחות מ-{t['max_reviews']} ביקורות {t['points']:+}")
    if "has_email" in rubric and p["מייל"]:
        s += rubric["has_email"]; why.append(f"יש מייל {rubric['has_email']:+}")
    if "has_instagram" in rubric and p["אינסטגרם"]:
        s += rubric["has_instagram"]; why.append(f"יש אינסטגרם {rubric['has_instagram']:+}")
    return max(0, min(10, s)), " · ".join(why)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("raw"); ap.add_argument("rubric")
    ap.add_argument("--keep", default=""); ap.add_argument("--source", default="Google Maps")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    raw = json.loads(Path(a.raw).read_text(encoding="utf-8"))
    rubric = json.loads(Path(a.rubric).read_text(encoding="utf-8"))
    keep = [k.strip().lower() for k in a.keep.split(",") if k.strip()]
    today = date.today().strftime("%d.%m.%Y")
    places = {}
    for it in raw:
        places.setdefault(domain(it.get("website") or ""), set()).add(it.get("placeId"))
    shared = {d for d, ids in places.items() if d and len(ids) >= 3}
    seen_id, seen_phone, seen_dom = set(), set(), set()
    leads, dropped = [], {"כפילות": 0, "סגור": 0, "לא בקטגוריה": 0}
    for it in raw:
        if it.get("permanentlyClosed") or it.get("temporarilyClosed"):
            dropped["סגור"] += 1; continue
        cats = " ".join([it.get("categoryName") or ""] + (it.get("categories") or [])).lower()
        if keep and not any(k in cats or k in (it.get("title") or "").lower() for k in keep):
            dropped["לא בקטגוריה"] += 1; continue
        ph, kind = phone(it.get("phoneUnformatted") or it.get("phone"))
        web = it.get("website") or ""
        site = web if own_site(web, shared) else ""
        dom = domain(site)
        pid = it.get("placeId") or ""
        if (pid and pid in seen_id) or (ph and ph in seen_phone) or (dom and dom in seen_dom):
            dropped["כפילות"] += 1; continue
        seen_id.add(pid); seen_phone.add(ph); seen_dom.add(dom)
        p = {"place_id": pid, "שם העסק": it.get("title", ""), "קטגוריה": it.get("categoryName", ""),
             "עיר": it.get("city", ""), "כתובת": it.get("address", ""), "טלפון": ph, "סוג טלפון": kind,
             "אתר": site, "מייל": first(it.get("emails")),
             "אינסטגרם": first(it.get("instagrams")) or (web if "instagram.com" in web else ""), "פייסבוק": first(it.get("facebooks")) or (web if "facebook.com" in web else ""),
             "דירוג": it.get("totalScore"), "ביקורות": it.get("reviewsCount") or 0, "לינק במפות": it.get("url", ""),
             "שורה אישית": "", "הודעת פנייה": "", "סטטוס": "חדש", "תאריך פנייה": "",
             "מקור": f"{a.source} (ציבורי)", "תאריך איסוף": today,
             "הערות": f"במקום אתר: {web}" if web and not site else ""}
        p["ציון"], p["למה הציון"] = score(p, rubric)
        p["_reviews"] = [re.sub(r"\s*<br\s*/?>\s*", " ", rv["text"]) for rv in (it.get("reviews") or []) if rv.get("text")][:3]
        leads.append(p)
    leads.sort(key=lambda x: (-x["ציון"], -(x["ביקורות"] or 0)))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / "leads.json").write_text(json.dumps(leads, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(out / "leads.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore"); w.writeheader(); w.writerows(leads)
    mob = sum(1 for l in leads if l["סוג טלפון"] == "נייד")
    print(f"כיסוי: {len(raw)} חזרו מ-Apify · {len(leads)} לידים נקיים · הוסרו: "
          + ", ".join(f"{k} {v}" for k, v in dropped.items()))
    print(f"עם מייל: {sum(1 for l in leads if l['מייל'])} · בלי אתר: {sum(1 for l in leads if not l['אתר'])} · "
          f"טלפון נייד: {mob} (ייתכן עוסק יחיד - מידע אישי)")
    print("ציון 7+: " + str(sum(1 for l in leads if l["ציון"] >= 7)))
    print(f"נכתב: {out / 'leads.json'} · {out / 'leads.csv'}")


if __name__ == "__main__":
    main()
