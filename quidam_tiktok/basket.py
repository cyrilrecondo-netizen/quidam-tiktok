"""Basket : équipes du Lot-et-Garonne au niveau national, données officielles de la FFBB
(competitions.ffbb.com, données JSON intégrées aux pages équipe).

Produit des candidats au même format que sport.candidates() :
avant-match (dans les 30 h) et résultat (dans les 2 jours), avec mise en avant des derbys
quand deux équipes suivies se rencontrent.
"""
import datetime as dt
import html
import os
import re

import requests

from .sport import PARIS, UA, _date_fr, _rank_fr

BASE = "https://competitions.ffbb.com"

TEAMS = [
    {"key": "gabm-nm2", "path": "/ligues/naq/comites/0047/clubs/naq0047037/equipes/200000005334559",
     "official": "GARONNE AVENIR BASKET DU MARMANDAIS", "name": "Garonne Avenir Basket Marmandais",
     "short": "le GABM", "comp": "Nationale masculine 2", "tags": "#GABM #Marmande #Basket #NM2"},
    {"key": "gabm-nf2", "path": "/ligues/naq/comites/0047/clubs/naq0047037/equipes/200000005334780",
     "official": "GARONNE AVENIR BASKET DU MARMANDAIS", "name": "Garonne Avenir Basket Marmandais",
     "short": "les filles du GABM", "comp": "Nationale féminine 2", "tags": "#GABM #Marmande #Basket #NF2"},
    {"key": "bbm-nm2", "path": "/ligues/naq/comites/0047/clubs/naq0047067/equipes/200000005334591",
     "official": "BEYSSAC BEAUPUY MARMANDE", "name": "Beyssac Beaupuy Marmande",
     "short": "le BBM", "comp": "Nationale masculine 2", "tags": "#BBM #Marmande #Basket #NM2"},
]

MATCH_RE = re.compile(
    r'\{"id":"(\d+)","date_rencontre":"([^"]+)","joue":(true|false),"numero":"[^"]*","numeroJournee":"(\d+)",'
    r'"resultatEquipe1":"?([^",]*)"?,"resultatEquipe2":"?([^",]*)"?,.*?"nomEquipe1":"([^"]+)","nomEquipe2":"([^"]+)"')
RANK_RE = re.compile(
    r'"matchJoues":"(\d+)","difference":"(-?\d+)","gagnes":"(\d+)".*?"perdus":"(\d+)","points":"(\d+)"'
    r'.*?"position":"(\d+)".*?"organisme_nom":"([^"]+)"')


def _clean(name):
    """« IE - CTC ... - 2 » -> nom lisible."""
    n = re.sub(r"^IE - (CTC [^-]+ - )?", "", name)
    n = re.sub(r" - \d+$", "", n)
    return n.title().replace(" De ", " de ").replace(" Du ", " du ").replace(" Des ", " des ")


def team_page(team):
    r = requests.get(BASE + team["path"], headers=UA, timeout=30)
    r.raise_for_status()
    raw = r.text.replace('\\"', '"')
    matches = {}
    for m in MATCH_RE.finditer(raw):
        mid, date, played, day, s1, s2, n1, n2 = m.groups()
        matches[mid] = {
            "id": mid, "kickoff": dt.datetime.fromisoformat(date).replace(tzinfo=PARIS),
            "played": played == "true", "day": int(day),
            "score": (int(s1), int(s2)) if s1.isdigit() and s2.isdigit() else None,
            "home": n1, "away": n2, "link": f"{BASE}/competitions/match/{mid}",
        }
    ranking = {}
    for m in RANK_RE.finditer(raw):
        j, diff, g, p, pts, pos, org = m.groups()
        ranking.setdefault(html.unescape(org), {"played": int(j), "won": int(g), "lost": int(p),
                                                "pts": int(pts), "rank": int(pos), "diff": int(diff)})
    return sorted(matches.values(), key=lambda x: x["kickoff"]), ranking


def _is(team, name):
    return name.startswith(team["official"])


def _derby(m):
    tracked = [t for t in TEAMS if _is(t, m["home"]) or _is(t, m["away"])]
    return len({t["official"] for t in tracked}) > 1


def _rank_line(name, r):
    if not r:
        return ""
    return (f"{name} : {_rank_fr(r['rank'])} de sa poule, {r['won']} victoires et {r['lost']} défaites "
            f"en {r['played']} matchs.")


def candidates(now=None):
    now = now or dt.datetime.now(PARIS)
    pre_h = int(os.environ.get("SPORT_PRE_HOURS", "30"))
    max_days = int(os.environ.get("SPORT_MAX_DAYS", "2"))
    out, done = [], set()
    for team in TEAMS:
        try:
            matches, ranking = team_page(team)
        except Exception as e:
            print(f"FFBB indisponible pour {team['key']} : {e}")
            continue
        mine = ranking.get(team["official"])
        for m in matches:
            if m["id"] in done:
                continue
            derby = _derby(m)
            home, away = _clean(m["home"]), _clean(m["away"])
            at_home = _is(team, m["home"])
            opp = away if at_home else home
            k = m["kickoff"]
            label = "Derby" if derby else "Basket"
            base = {
                "date": now.isoformat(), "link": BASE + team["path"],
                "categories": ["Sport", label], "category_slugs": ["sport"], "source": "sport",
                "endcard": ("Tout le sport local", "sur quidam-hebdo.com"),
                "tags": team["tags"], "photo_cat": "basket", "cta": "Suivez le sport local avec Quidam.",
                "extra_cards": [("Classement · " + team["comp"], _rank_fr(mine["rank"]) if mine else "",
                                 f"{mine['won']} victoires · {mine['lost']} défaites" if mine else "",
                                 _clean(team["official"]))] if mine else [],
            }
            facts = [f"Compétition : {team['comp']}, journée {m['day']}."]
            if derby:
                facts.append("C'est un derby du Marmandais : les deux clubs sont voisins, en Lot-et-Garonne.")
            delta = k - now
            if not m["played"] and dt.timedelta(hours=2) < delta < dt.timedelta(hours=pre_h):
                facts += [
                    f"Match : {home} reçoit {away}, {_date_fr(k)} à {k.hour} h {k.minute:02d}.",
                    f"Pour {team['short']}, c'est un match {'à domicile' if at_home else 'à l’extérieur'}.",
                    _rank_line(_clean(team["official"]), mine),
                ]
                done.add(m["id"])
                out.append({"key": f"bb-pre-{m['id']}", "latest": k - dt.timedelta(hours=1), "item": {
                    **base, "id": f"basket_pre_{m['id']}",
                    "title": (f"Derby : {home} - {away}" if derby else f"{team['short'].capitalize()} défie {opp}"),
                    "text": "Vidéo d'avant-match de basket. Écris tous les nombres en chiffres. Annonce le match "
                            "uniquement avec les faits ci-dessous. Termine par « Suivez le sport local avec "
                            "Quidam » (il n'y a pas d'article détaillé).\n\n" + "\n".join(f for f in facts if f),
                    "card": (team["comp"].upper() + f" · J{m['day']}", home, away,
                             f"{k.hour}H{k.minute:02d}", _date_fr(k).upper()),
                }})
            elif m["played"] and m["score"] and 0 <= (now - k).days <= max_days:
                s1, s2 = m["score"]
                us, them = (s1, s2) if at_home else (s2, s1)
                res = "victoire" if us > them else "défaite"
                facts += [
                    f"Score final : {home} {s1}, {away} {s2}.",
                    f"Pour {team['short']} : {res} {'à domicile' if at_home else 'à l’extérieur'} "
                    f"contre {opp}, {us} à {them}.",
                    _rank_line(_clean(team["official"]), mine),
                ]
                done.add(m["id"])
                out.append({"key": f"bb-res-{m['id']}", "latest": None, "item": {
                    **base, "id": f"basket_res_{m['id']}",
                    "title": f"{team['short'].capitalize()} : {res} {us}-{them} contre {opp}",
                    "text": "Vidéo de résultat de basket. Écris tous les nombres en chiffres. Raconte le résultat "
                            "uniquement avec les faits ci-dessous ; n'invente aucune action ni joueur. Termine par "
                            "« Suivez le sport local avec Quidam » (il n'y a pas d'article détaillé).\n\n"
                            + "\n".join(f for f in facts if f),
                    "card": (team["comp"].upper() + f" · J{m['day']}", home, away, f"{s1} - {s2}",
                             "SCORE FINAL · " + _date_fr(k).upper()),
                }})
    return out
