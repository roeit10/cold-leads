#!/usr/bin/env python3
"""Run the Apify Google Maps scraper (compass/crawler-google-places) and save the raw results.

Two modes:
  --estimate   only prints what the run will cost, runs nothing
  (default)    runs, waits, saves <out>/raw.json and prints what came back vs what was asked

The token is read from .env (APIFY_TOKEN=...), never from the command line and never printed.
Employee lead enrichment stays OFF on purpose (it pulls personal data of employees).

Usage:
  python3 run_maps.py --search "מספרה" --search "ברברשופ" --location "Haifa, Israel" --max 60 \
      [--website any|with|without] [--min-stars 0] [--contacts] --out <dir> [--estimate]
"""
import argparse, json, os, sys, time, urllib.request, urllib.error
from pathlib import Path

ACTOR = "compass~crawler-google-places"
# free-plan prices per event, USD (Apify API pricingInfos of the actor, checked 23.12.2026)
PRICE_PLACE, PRICE_FILTER, PRICE_DETAILS, PRICE_CONTACTS, PRICE_REVIEW = 0.004, 0.001, 0.002, 0.002, 0.0005
MAX_REVIEWS = 3  # for the personal line; asking for reviews also triggers the details charge


def token():
    for f in (".env", ".env.local"):
        p = Path(f)
        if p.exists():
            for ln in p.read_text(encoding="utf-8").splitlines():
                if ln.strip().startswith("APIFY_TOKEN="):
                    v = ln.split("=", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v
    return os.environ.get("APIFY_TOKEN", "")


def call(url, tok, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"}, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--search", action="append", required=True)
    ap.add_argument("--location", required=True)
    ap.add_argument("--max", type=int, default=50, help="max places per search term")
    ap.add_argument("--website", choices=["any", "with", "without"], default="any")
    ap.add_argument("--min-stars", type=float, default=0)
    ap.add_argument("--contacts", action="store_true", help="emails + social links from the business website")
    ap.add_argument("--out", required=True)
    ap.add_argument("--estimate", action="store_true")
    a = ap.parse_args()

    n = a.max * len(a.search)
    filters = (a.website != "any") + (a.min_stars > 0)
    per = PRICE_PLACE + PRICE_DETAILS + MAX_REVIEWS * PRICE_REVIEW + PRICE_FILTER * filters + (PRICE_CONTACTS if a.contacts else 0)
    cost = n * per
    print(f"הערכת עלות: עד {n} עסקים ({len(a.search)} חיפושים × {a.max}) · "
          f"{'עם' if a.contacts else 'בלי'} פרטי קשר מהאתר · בערך ${cost:.2f} (+ התחלת ריצה)")
    print("חשבון Apify חינמי = 5$ בחודש. הריצה נעצרת לבד אם הקרדיט נגמר.")
    if a.estimate:
        return

    t = token()
    if not t:
        sys.exit("❌ אין APIFY_TOKEN בקובץ .env - ראו references/apify.md (פותחים את הקובץ ומדביקים שם, לא בצ'אט)")
    inp = {
        "searchStringsArray": a.search,
        "locationQuery": a.location,
        "maxCrawledPlacesPerSearch": a.max,
        "language": "iw",  # the actor's code for Hebrew ("he" is rejected)
        "website": {"any": "allPlaces", "with": "withWebsite", "without": "withoutWebsite"}[a.website],
        "scrapeContacts": a.contacts,
        "maximumLeadsEnrichmentRecords": 0,
        "maxReviews": MAX_REVIEWS,
        "scrapePlaceDetailPage": False,
    }
    if a.min_stars:
        inp["placeMinimumStars"] = {4.0: "four", 4.5: "fourAndHalf", 3.0: "three", 3.5: "threeAndHalf"}.get(a.min_stars, "")
    base = "https://api.apify.com/v2"
    try:
        lim = call(f"{base}/users/me/limits", t)["data"]
        left = lim["limits"]["maxMonthlyUsageUsd"] - lim["current"]["monthlyUsageUsd"]
        reset = lim["monthlyUsageCycle"]["endAt"][:10]
        if left < cost:
            sys.exit(f"❌ נשארו ${max(left, 0):.2f} בקרדיט החודשי של Apify, והריצה עולה עד ${cost:.2f}. "
                     f"מתחדש אחרי {reset}. אפשר להקטין את --max או לשדרג את החשבון.")
        print(f"קרדיט שנשאר החודש: ${left:.2f}")
    except urllib.error.HTTPError as e:
        if e.code == 401:
            sys.exit("❌ Apify החזיר 401 - המפתח ב-.env לא תקין")
    except KeyError:
        pass
    try:
        run = call(f"{base}/acts/{ACTOR}/runs", t, inp)["data"]
    except urllib.error.HTTPError as e:
        sys.exit(f"❌ Apify החזיר {e.code} - {'טוקן לא תקין' if e.code == 401 else 'אין קרדיט חודשי' if e.code in (402, 403) else e.reason}")
    rid, ds = run["id"], run["defaultDatasetId"]
    print(f"רץ... (מזהה ריצה {rid[:6]}…)")
    status = run["status"]
    while status in ("READY", "RUNNING"):
        time.sleep(10)
        status = call(f"{base}/actor-runs/{rid}", t)["data"]["status"]
    items = call(f"{base}/datasets/{ds}/items?clean=true&format=json", t) if status == "SUCCEEDED" else []
    if isinstance(items, dict):
        items = items.get("data", [])
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / "raw.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    usage = call(f"{base}/actor-runs/{rid}", t)["data"].get("usageTotalUsd")
    print(f"סטטוס: {status} · התבקשו עד {n} · חזרו {len(items)} עסקים · עלות בפועל: ${usage if usage is not None else '?'}")
    print(f"נכתב: {out / 'raw.json'}")
    if status != "SUCCEEDED":
        sys.exit(1)


if __name__ == "__main__":
    main()
