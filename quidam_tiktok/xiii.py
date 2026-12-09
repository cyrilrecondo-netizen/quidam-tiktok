"""Rugby à XIII : Villeneuve XIII RL en Super XIII, données officielles de la FFR XIII
(www.ffr13.fr/competitions/elite1/, calendrier JSON et classement intégrés à la page)."""
import datetime as dt
import html
import os
import re

import requests

from .sport import PARIS, UA, _date_fr, _rank_fr

URL = "https://www.ffr13.fr/competitions/elite1/"
CLUB = "VILLENEUVE XIII RL"
NAME = "Villeneuve XIII"
TAGS = "#VilleneuveXIII #RugbyXIII #SuperXIII #VilleneuveSurLot #LotEtGaronne"

EVENT_RE = re.compile(
    r'"id":(\d+),"journee_id":(\d+),"num_rencontre":"[^"]*","dt_rencontre":"([\d-]+)","time_rencontre":"([\d:]*)"'
    r'[^{}]*?"lb_club_domicile":"([^"]+)"[^{}]*?"lb_club_visiteur":"([^"]+)"[^{}]*?'
    r'"resultat_domicile":("?\d+"?|null),"resultat_visiteur":("?\d+"?|null)[^{}]*?"lb_stade":("[^"]*"|null)')
DAY_RE = re.compile(r'"journee":\{"id":(\d+),"compet_id":\d+,"nm_journee":"(\d+)"')


def _nice(name):
    n = name.title().replace("Xiii", "XIII").replace("Rl", "RL").replace("Rc ", "RC ").replace("Fc ", "FC ")
    n = n.replace(" De ", " de ").replace("So ", "SO ").replace("St ", "Saint-").replace(" - Super XIII", "")
    return n


def _num(v):
    v = v.strip('"')
    return int(v) if v.isdigit() else None


def page():
    r = requests.get(URL, headers=UA, timeout=30)
    r.raise_for_status()
    raw = r.text
    days = dict(DAY_RE.findall(raw))
    events = {}
    for m in EVENT_RE.finditer(raw):
        eid, jid, d, t, home, away, sh, sa, stade = m.groups()
        if CLUB not in (home, away):
            continue
        hh, mm = (t or "00:00").split(":")[:2]
        events[eid] = {"id": eid, "day": days.get(jid, ""),
                       "kickoff": dt.datetime.fromisoformat(d).replace(hour=int(hh), minute=int(mm), tzinfo=PARIS),
                       "home": home, "away": away, "score": (_num(sh), _num(sa)) if _num(sh) is not None else None,
                       "stade": html.unescape(stade.strip('"')).title() if stade != "null" else ""}
    table = {}
    for row in raw.split('<tr class="rank-line">')[1:]:
        cell = lambda c: (re.search(rf'<td class="{c}">\s*([^<]*?)\s*</td>', row) or [None, ""])[1]
        try:
            table[html.unescape(cell("team")).upper()] = {
                "rank": int(cell("rank")), "pts": int(cell("points")), "played": int(cell("played")),
                "won": int(cell("win")), "drawn": int(cell("draw")), "lost": int(cell("lost")),
                "diff": int(cell("diff"))}
        except ValueError:
            continue
    return sorted(events.values(), key=lambda e: e["kickoff"]), table


def _standing(table):
    for k, v in table.items():
        if k.startswith("VILLENEUVE"):
            return v
    return None


def candidates(now=None):
    now = now or dt.datetime.now(PARIS)
    pre_h = int(os.environ.get("SPORT_PRE_HOURS", "30"))
    max_days = int(os.environ.get("SPORT_MAX_DAYS", "2"))
    events, table = page()
    me = _standing(table)
    out = []
    for e in events:
        home, away = _nice(e["home"]), _nice(e["away"])
        at_home = e["home"] == CLUB
        opp = away if at_home else home
        k = e["kickoff"]
        rank = (f"{NAME} est {_rank_fr(me['rank'])} du Super XIII avec {me['pts']} points, "
                f"{me['won']} victoires, {me['drawn']} nuls et {me['lost']} défaites en {me['played']} matchs.") if me else ""
        base = {"date": now.isoformat(), "link": URL, "categories": ["Sport", "Rugby à XIII"],
                "category_slugs": ["sport"], "source": "sport", "tags": TAGS, "photo_cat": "villeneuve-xiii",
                "cta": "Suivez le sport local avec Quidam.", "endcard": ("Tout le sport local", "sur quidam-hebdo.com"),
                "extra_cards": [("Classement · Super XIII", _rank_fr(me["rank"]), f"{me['pts']} points",
                                 f"{me['won']} V · {me['drawn']} N · {me['lost']} D")] if me else []}
        facts = [f"Compétition : Super XIII, le championnat de France élite de rugby à XIII, journée {e['day']}."]
        delta = k - now
        if e["score"] is None and dt.timedelta(hours=2) < delta < dt.timedelta(hours=pre_h):
            facts += [f"Match : {home} contre {away}, {_date_fr(k)} à {k.hour} h {k.minute:02d}"
                      + (f", au {e['stade']}" if e["stade"] else "") + ".",
                      f"{NAME} joue {'à domicile' if at_home else 'à l’extérieur'}.", rank]
            out.append({"key": f"xiii-pre-{e['id']}", "latest": k - dt.timedelta(hours=1), "item": {
                **base, "id": f"xiii_pre_{e['id']}", "title": f"{NAME} défie {opp}",
                "text": "Vidéo d'avant-match de rugby à XIII. Écris tous les nombres en chiffres. Annonce le match "
                        "uniquement avec les faits ci-dessous. Termine par « Suivez le sport local avec Quidam » "
                        "(il n'y a pas d'article détaillé).\n\n" + "\n".join(f for f in facts if f),
                "card": (f"SUPER XIII · J{e['day']}", home, away, f"{k.hour}H{k.minute:02d}", _date_fr(k).upper())}})
        elif e["score"] and 0 <= (now - k).days <= max_days:
            sh, sa = e["score"]
            us, them = (sh, sa) if at_home else (sa, sh)
            res = "victoire" if us > them else "défaite" if us < them else "match nul"
            facts += [f"Score final : {home} {sh}, {away} {sa}.",
                      f"Pour {NAME} : {res} {'à domicile' if at_home else 'à l’extérieur'} contre {opp}, {us} à {them}.",
                      rank]
            out.append({"key": f"xiii-res-{e['id']}", "latest": None, "item": {
                **base, "id": f"xiii_res_{e['id']}", "title": f"{NAME} : {res} {us}-{them} contre {opp}",
                "text": "Vidéo de résultat de rugby à XIII. Écris tous les nombres en chiffres. Raconte le résultat "
                        "uniquement avec les faits ci-dessous ; n'invente aucune action ni joueur. Termine par "
                        "« Suivez le sport local avec Quidam » (il n'y a pas d'article détaillé).\n\n"
                        + "\n".join(f for f in facts if f),
                "card": (f"SUPER XIII · J{e['day']}", home, away, f"{sh} - {sa}", "SCORE FINAL · " + _date_fr(k).upper())}})
    return out
