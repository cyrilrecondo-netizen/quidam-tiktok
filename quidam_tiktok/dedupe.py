"""Évite de publier deux vidéos sur le même sujet (ex. deux articles sur Golfech le même jour)."""
import re
import unicodedata

STOP = set("""
alors aussi avec avoir avant cette comme dans depuis donc elle elles encore entre etre fait faire leur leurs mais meme moins notre nous pour plus sans selon sont tout tous toute toutes tres vous apres deux trois quand quoi dont ainsi
annee annees france francais francaise ville departement lot garonne lotetgaronne agen agenais villeneuve article projet premier premiere nouveau nouvelle nouveaux grand grande
conseil municipal maire mairie commune communes president presidente semaine samedi dimanche vendredi lundi mardi mercredi jeudi
""".split())


def _plain(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def keywords(article):
    text = _plain(article["title"] + " " + article.get("excerpt", ""))
    words = re.findall(r"[a-z0-9]{4,}", text)
    return {w for w in words if w not in STOP}


def title_keywords(article):
    return {w for w in re.findall(r"[a-z0-9]{4,}", _plain(article["title"])) if w not in STOP}


def is_duplicate(article, others):
    """Même sujet si un mot rare du titre est commun aux deux titres ET que le vocabulaire
    titre + chapô se recoupe nettement, ou si les titres partagent 2 mots significatifs."""
    tk, kw = title_keywords(article), keywords(article)
    for o in others:
        otk, okw = title_keywords(o), keywords(o)
        shared_title = tk & otk
        overlap = len(kw & okw) / max(1, min(len(kw), len(okw)))
        # un mot significatif commun aux deux titres (ex. « golfech », « agriculture ») suffit
        if {w for w in shared_title if len(w) >= 5} or overlap >= 0.35:
            return True
    return False
