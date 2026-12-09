"""Statistiques de publication du site sur 30 jours (volume par jour, part du sport)."""
import collections
import datetime as dt

import requests

API = "https://quidam-hebdo.com/wp-json/wp/v2"
since = (dt.datetime.utcnow() - dt.timedelta(days=30)).strftime("%Y-%m-%dT00:00:00")
cats = {}
page = 1
while True:
    r = requests.get(f"{API}/categories", params={"per_page": 100, "page": page, "_fields": "id,slug"}, timeout=30)
    if r.status_code != 200 or not r.json():
        break
    cats.update({c["id"]: c["slug"] for c in r.json()})
    page += 1
posts, page = [], 1
while True:
    r = requests.get(f"{API}/posts", params={"per_page": 100, "page": page, "after": since,
                                              "_fields": "id,date,title,categories,featured_media"}, timeout=30)
    if r.status_code != 200 or not r.json():
        break
    posts += r.json()
    page += 1
per_day = collections.Counter(p["date"][:10] for p in posts)
sport = [p for p in posts if any(cats.get(c, "").startswith(("sport", "sua")) for c in p["categories"])]
excl = [p for p in posts if any(cats.get(c, "").startswith(("faits-divers", "justice")) for c in p["categories"])]
print(f"TOTAL {len(posts)} articles sur 30 jours, {len(sport)} sport, {len(excl)} faits divers/justice, "
      f"{sum(1 for p in posts if not p['featured_media'])} sans photo")
for d in sorted(per_day):
    print("JOUR", d, per_day[d])
for p in sport[:15]:
    print("SPORT", p["date"][:10], p["title"]["rendered"][:90])
print("CATS", sorted({cats.get(c) for p in posts for c in p["categories"]}))
