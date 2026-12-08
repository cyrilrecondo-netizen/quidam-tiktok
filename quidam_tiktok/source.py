"""Récupère les nouveaux articles de quidam-hebdo.com via l'API WordPress."""
import html
import re

import requests

API = "https://quidam-hebdo.com/wp-json/wp/v2"
UA = {"User-Agent": "quidam-tiktok/1.0"}

# Rubriques à ne jamais publier automatiquement (risque juridique)
EXCLUDED_CATEGORY_SLUGS = {"faits-divers", "justice"}


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _paragraphs(content_html: str) -> list[str]:
    paras = re.findall(r"<p[^>]*>(.*?)</p>", content_html or "", flags=re.S)
    out = []
    for p in paras:
        t = _clean(p)
        # ignore crédits photo, légendes et lignes trop courtes
        if len(t) < 60 or re.match(r"^(photo|crédit|©)", t, flags=re.I):
            continue
        out.append(t)
    return out


def fetch_latest(per_page: int = 10) -> list[dict]:
    r = requests.get(
        f"{API}/posts",
        params={"per_page": per_page, "_embed": "wp:featuredmedia,wp:term"},
        headers=UA,
        timeout=30,
    )
    r.raise_for_status()
    articles = []
    for p in r.json():
        terms = [t for group in p.get("_embedded", {}).get("wp:term", []) for t in group]
        cats = [t for t in terms if t.get("taxonomy") == "category"]
        media = p.get("_embedded", {}).get("wp:featuredmedia", [{}])[0] or {}
        sizes = media.get("media_details", {}).get("sizes", {})
        image = (sizes.get("large") or sizes.get("full") or {}).get("source_url") or media.get("source_url")
        imgs = re.findall(r'<img[^>]+src="([^"]+/wp-content/uploads/[^"]+)"', p["content"]["rendered"])
        imgs = [u for u in imgs if not re.search(r"-\d{2,3}x\d{2,3}\.", u)]
        photos = list(dict.fromkeys(([image] if image else []) + imgs))
        paragraphs = _paragraphs(p["content"]["rendered"])
        articles.append(
            {
                "photos": photos,
                "text": "\n".join(paragraphs),
                "source": "site",
                "id": p["id"],
                "date": p["date"],
                "link": p["link"],
                "title": _clean(p["title"]["rendered"]),
                "excerpt": _clean(p["excerpt"]["rendered"]).split(" L’article ")[0].rstrip(" […]"),
                "paragraphs": _paragraphs(p["content"]["rendered"]),
                "categories": [_clean(c["name"]) for c in cats],
                "category_slugs": [c["slug"] for c in cats],
                "image": image,
            }
        )
    return articles


def is_publishable(article: dict) -> bool:
    # les slugs du site sont déclinés par zone (ex. faits-divers-agen)
    return not any(s.startswith(x) for s in article["category_slugs"] for x in EXCLUDED_CATEGORY_SLUGS)


def download(url: str, path: str) -> str:
    r = requests.get(url, headers=UA, timeout=60)
    r.raise_for_status()
    with open(path, "wb") as f:
        f.write(r.content)
    return path
