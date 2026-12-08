"""Construit le script de la vidéo et la légende à partir de modèles (sans IA payante)."""
import re

MAX_POINT_CHARS = 150

HASHTAGS = {
    "agen": "#Agen",
    "villeneuve-sur-lot": "#VilleneuveSurLot",
    "sua": "#SUA #Rugby",
    "sport": "#Sport",
    "politique": "#Politique",
    "economie": "#Economie",
    "agriculture": "#Agriculture",
    "culture": "#Culture",
    "environnement": "#Environnement",
    "education": "#Education",
    "societe": "#Societe",
}
BASE_TAGS = "#LotEtGaronne #Actu #Quidam"


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?»])\s+(?=[A-ZÀÂÉÈÊÎÔÛÇ«])", text)
    return [p.strip() for p in parts if p.strip()]


def _shorten(s: str, limit: int = MAX_POINT_CHARS) -> str:
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "…"


def _find_quote(paragraphs: list[str]) -> str | None:
    for p in paragraphs:
        for q in re.findall(r"«\s*([^»]{25,140}?)\s*»", p):
            return f"« {q.strip()} »"
    return None


def build(article: dict, n_points: int = 3) -> dict:
    """Renvoie {'slides': [...], 'caption': str}. Chaque slide: kind, text, voice."""
    slides = [{"kind": "title", "text": article["title"], "voice": article["title"]}]

    # points clés : première phrase de chaque paragraphe significatif
    # phrases complètes et courtes (jamais coupées), une par paragraphe au maximum
    points = []
    for p in article["paragraphs"]:
        for s in _sentences(p):
            if 40 <= len(s) <= MAX_POINT_CHARS and not s.endswith(":"):
                points.append(s)
                break
        if len(points) >= n_points:
            break
    if not points and article["excerpt"]:
        points = [_shorten(s) for s in _sentences(article["excerpt"])[:n_points]]
    # petites liaisons orales pour une narration continue, façon reportage
    links = ["", "Et ce n'est pas tout.", "Autre élément important."]
    for n, pt in enumerate(points):
        lead = links[n] if n < len(links) else ""
        slides.append({"kind": "point", "text": pt, "voice": (lead + " " + pt).strip()})

    quote = _find_quote(article["paragraphs"])
    if quote and all(quote.strip("« »")[:30] not in pt for pt in points):
        slides.append({"kind": "quote", "text": quote, "voice": "Une phrase résume bien la situation : " + quote.strip("« »") + "."})

    slides.append(
        {
            "kind": "cta",
            "text": "L'article complet sur quidam-hebdo.com",
            "voice": "Retrouvez l'article complet sur quidam hebdo point com.",
        }
    )

    tags = []
    for slug in article["category_slugs"]:
        for key, tag in HASHTAGS.items():
            # « agriculture-lot-et-garonne » -> #Agriculture ; zones exactes seulement
            if slug == key or (key not in ("agen", "villeneuve-sur-lot") and slug.startswith(key + "-")):
                tags.append(tag)
        if slug.endswith("-agen") or slug == "agglomeration-dagen":
            tags.append("#Agen")
        if slug.endswith("-villeneuve-sur-lot"):
            tags.append("#VilleneuveSurLot")
    tags = " ".join(dict.fromkeys(tags))
    caption = f"{article['title']}\n\n👉 Article complet sur quidam-hebdo.com (lien en bio)\n\n{tags} {BASE_TAGS}".strip()
    return {"slides": slides, "caption": caption[:2200]}


def build_beats(item):
    """Script de secours (sans Gemini) au format reportage : hook + temps + légende."""
    old = build({**item, "paragraphs": item.get("paragraphs") or item["text"].split("\n")})
    beats, photo = [], 0
    n = max(1, len(item["photos"]))
    for s in old["slides"]:
        if s["kind"] == "cta":
            text = "Tous les détails sont à retrouver sur Quidam."
        else:
            text = s["voice"]
        beats.append({"text": text, "photo": photo % n})
        photo += 1
    t = item["title"].split(" : ")[0] if " : " in item["title"] else item["title"]
    hook = " ".join(t.split()[:7]).strip(" :,;«»")
    return {"hook": hook, "beats": beats, "caption": old["caption"]}
