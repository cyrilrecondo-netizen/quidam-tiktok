"""Lit les publications du compte Instagram pro de Quidam L'Actu
(API Instagram avec connexion Instagram, jeton dans INSTAGRAM_TOKEN)."""
import os
import re

import requests

GRAPH = "https://graph.instagram.com"
FIELDS = (
    "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,"
    "children{media_type,media_url,thumbnail_url}"
)


def available():
    return bool(os.environ.get("INSTAGRAM_TOKEN"))


def _photo_urls(post):
    urls = []
    kids = post.get("children", {}).get("data") or [post]
    for k in kids:
        if k.get("media_type") == "VIDEO":
            if k.get("thumbnail_url"):
                urls.append(k["thumbnail_url"])
        elif k.get("media_url"):
            urls.append(k["media_url"])
    return urls


def _title_from_caption(caption):
    first = caption.strip().split("\n")[0]
    first = re.sub(r"#\w+", "", first).strip()
    return first[:140] or "Quidam L'Actu"


def fetch_latest(limit=15):
    r = requests.get(
        f"{GRAPH}/me/media",
        params={"fields": FIELDS, "limit": limit, "access_token": os.environ["INSTAGRAM_TOKEN"]},
        timeout=30,
    )
    r.raise_for_status()
    items = []
    for p in r.json().get("data", []):
        caption = p.get("caption") or ""
        photos = _photo_urls(p)
        if not caption or not photos:
            continue
        items.append(
            {
                "id": f"ig_{p['id']}",
                "date": p.get("timestamp"),
                "link": p.get("permalink"),
                "title": _title_from_caption(caption),
                "text": re.sub(r"(#\w+\s*)+$", "", caption).strip(),
                "excerpt": caption[:300],
                "photos": photos,
                "categories": [],
                "category_slugs": [],
                "source": "instagram",
            }
        )
    return items


def refresh_token():
    """Prolonge le jeton de 60 jours (à appeler au moins une fois par mois)."""
    r = requests.get(
        f"{GRAPH}/refresh_access_token",
        params={"grant_type": "ig_refresh_token", "access_token": os.environ["INSTAGRAM_TOKEN"]},
        timeout=30,
    )
    r.raise_for_status()
    return r.json()
