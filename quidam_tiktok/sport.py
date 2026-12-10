"""Contenus sport à partir de données officielles et factuelles (aucun article d'autres médias).

SU Agen (PRO D2) : site officiel de la LNR, prod2.lnr.fr
  - calendrier de la journée en cours (bloc « score-slider », JSON intégré à la page)
  - classement général (tableau HTML)
  - feuille de match (score, bonus, faits de match en JSON intégré)

Deux types de vidéos :
  - avant-match : le jour du match (ou la veille au soir) ;
  - résultat : dès que la feuille de match indique « Match terminé ».
Les photos d'illustration viennent uniquement des articles SUA de Quidam ; une carte
« tableau d'affichage » aux couleurs de Quidam L'Actu est générée en première image.
"""
import datetime as dt
import html
import json
import os
import re
from zoneinfo import ZoneInfo

import requests
from PIL import Image, ImageDraw

from . import reportage

BASE = "https://prod2.lnr.fr"
UA = {"User-Agent": "Mozilla/5.0 (compatible; quidam-tiktok/1.0)"}
PARIS = ZoneInfo("Europe/Paris")
CLUB = "agen"
CLUB_NAME = "SU Agen"

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def _get(url):
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    return r.text


def _attr_json(page, tag, name):
    i = page.find("<" + tag)
    if i < 0:
        return None
    j = page.find(name + "='", i)
    if j < 0:
        return None
    j += len(name) + 2
    k = page.find("'", j)
    return json.loads(html.unescape(page[j:k]))


def _slug(url):
    return (url or "").rstrip("/").split("/club/")[-1]


# ---------------------------------------------------------------- données

def current_matches():
    """Matches de la journée en cours (date, heure, diffuseur, statut, score, lien)."""
    page = _get(f"{BASE}/calendrier-et-resultats")
    weeks = _attr_json(page, "score-slider", ":weeks") or [{}]
    out = []
    for m in _attr_json(page, "score-slider", ":matches") or []:
        kick = (m.get("timer") or {}).get("firstPeriodStartDate")
        out.append({
            "id": m["id"],
            "week": weeks[0].get("name", ""),
            "home": m["hosting_club"]["name"], "home_slug": _slug(m["hosting_club"]["url"]),
            "away": m["visiting_club"]["name"], "away_slug": _slug(m["visiting_club"]["url"]),
            "kickoff": dt.datetime.fromisoformat(kick) if kick else None,
            "time": m.get("time", ""),
            "tv": [b["name"] for b in m.get("broadcasters", [])],
            "status": m.get("status"),
            "score": m.get("score"),
            "link": m.get("link"),
            "postponed": m.get("is_postponed"),
        })
    return out


def standings():
    """Classement général : rang, club, points, joués, G/N/P, bonus, marqués, encaissés, diff, forme."""
    page = _get(f"{BASE}/classement")
    rows = page.split("table-line--ranking-scrollable")[1:]
    table = []
    for n, row in enumerate(rows, 1):
        m = re.search(r'href="https://prod2\.lnr\.fr/club/([^"]+)"[^>]*>\s*([^<]+?)\s*</a>', row)
        if not m:
            continue
        nums = re.findall(r'<div class="[^"]*">\s*([+-]?\d+)\s*</div>', row)[:9]
        hist = row.split("next-match")[0]
        form_links = [(u, l.upper()) for u, l in re.findall(
            r'href=["\']?(https://prod2\.lnr\.fr/feuille-de-match/[^"\'\s>]+).*?matches-history__match--([vdn])\b',
            hist, re.S)]
        if len(nums) < 9:
            continue
        pts, j, g, nul, p, bonus, pm, pe, diff = (int(x) for x in nums)
        table.append({"rank": n, "slug": m.group(1), "name": html.unescape(m.group(2)),
                      "pts": pts, "played": j, "won": g, "drawn": nul, "lost": p, "bonus": bonus,
                      "pf": pm, "pa": pe, "diff": diff,
                      "form": "".join(x[1] for x in form_links),
                      "last_links": [x[0] for x in form_links]})
    return table


def match_sheet(url):
    """Feuille de match : statut, journée, date, score, bonus et faits de match."""
    page = _get(url)
    info = re.search(r'match-header__season-day">\s*([^<]+?)\s*</div>', page)
    score = re.search(r'title--large[^"]*">\s*(\d+)\s*-\s*(\d+)\s*</div>', page)
    names = re.findall(r'class="match-header-club__title">([^<]+)</a>', page)
    bonus_l = re.search(r'match-header__bonus--left">(.*?)</div>\s*<div class="match-header__title', page, re.S)
    bonus_r = re.search(r'match-header__bonus--right">(.*?)</div>\s*</div>\s*</div>', page, re.S)
    facts = _attr_json(page, "header-timeline", ":game-facts") or []
    return {
        "info": info.group(1) if info else "",
        "finished": bool(info and "terminé" in info.group(1).lower()),
        "home": html.unescape(names[0]) if names else "",
        "away": html.unescape(names[1]) if len(names) > 1 else "",
        "score": (int(score.group(1)), int(score.group(2))) if score else None,
        "bonus_home": bool(bonus_l and "--active" in bonus_l.group(1)),
        "bonus_away": bool(bonus_r and "--active" in bonus_r.group(1)),
        "facts": facts,
        "link": url,
    }


# ---------------------------------------------------------------- texte

def _date_fr(d):
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


def _rank_fr(n):
    return "premier" if n == 1 else f"{n}e"


def _form_fr(form):
    if not form:
        return ""
    v, d, n = form.count("V"), form.count("D"), form.count("N")
    parts = []
    if v:
        parts.append(f"{v} victoire" + ("s" if v > 1 else ""))
    if n:
        parts.append(f"{n} nul" + ("s" if n > 1 else ""))
    if d:
        parts.append(f"{d} défaite" + ("s" if d > 1 else ""))
    return f"sur ses {len(form)} derniers matchs : " + ", ".join(parts)


def _team(table, slug):
    return next((t for t in table if t["slug"] == slug), None)


def _scorers(facts, side):
    tries = {}
    for f in facts:
        if f.get("club") == side and f.get("subtype") == "Essai" and f.get("player"):
            p = f["player"]
            name = f"{p.get('firstName', '').title()} {p.get('lastName', '').title()}".strip()
            tries[name] = tries.get(name, 0) + 1
    return tries


def _cards(facts, side):
    out = []
    for f in facts:
        if f.get("club") == side and "Carton" in (f.get("subtype") or f.get("type") or ""):
            p = f.get("player") or {}
            out.append((f.get("subtype") or f.get("type"), f"{p.get('firstName', '').title()} {p.get('lastName', '').title()}".strip()))
    return out


def prematch_facts(m, table):
    home, away = _team(table, m["home_slug"]), _team(table, m["away_slug"])
    k = m["kickoff"].astimezone(PARIS)
    at_home = m["home_slug"] == CLUB
    sua, opp = (home, away) if at_home else (away, home)
    opp_name = m["away"] if at_home else m["home"]
    lines = [
        f"Compétition : PRO D2, {m['week'].replace('J', 'journée ')}.",
        f"Match : {m['home']} contre {m['away']}, {_date_fr(k)} à {k.hour} h {k.minute:02d}"
        + (f", diffusé sur {', '.join(m['tv'])}" if m["tv"] else "") + ".",
        f"Le {CLUB_NAME} joue {'à domicile, au stade Armandie' if at_home else 'à l’extérieur'}.",
    ]
    for t in (sua, opp):
        if t:
            lines.append(f"{t['name']} : {_rank_fr(t['rank'])} du classement avec {t['pts']} points après "
                         f"{t['played']} matchs ({t['won']} victoires, {t['drawn']} nuls, {t['lost']} défaites), "
                         f"{t['pf']} points marqués, {t['pa']} encaissés, {_form_fr(t['form'])}.")
    if sua and opp:
        gap = abs(sua["pts"] - opp["pts"])
        lines.append(f"Écart au classement entre les deux équipes : {gap} point" + ("s" if gap > 1 else "") + ".")
    return "\n".join(lines), opp_name


def result_facts(sheet, table, week_label):
    at_home = _slug_from_name(sheet["home"]) == CLUB
    side = "home" if at_home else "away"
    sh, sa = sheet["score"]
    sua_pts, opp_pts = (sh, sa) if at_home else (sa, sh)
    opp = sheet["away"] if at_home else sheet["home"]
    res = "victoire" if sua_pts > opp_pts else "défaite" if sua_pts < opp_pts else "match nul"
    bonus = sheet["bonus_home"] if at_home else sheet["bonus_away"]
    lines = [
        f"Compétition : PRO D2, {week_label}.",
        f"Score final : {sheet['home']} {sh}, {sheet['away']} {sa}.",
        f"Résultat pour le {CLUB_NAME} : {res} {'à domicile' if at_home else 'à l’extérieur'} contre {opp}"
        + (" avec le point de bonus" if bonus else "") + ".",
    ]
    tries = _scorers(sheet["facts"], side)
    if tries:
        lines.append(f"Essais du {CLUB_NAME} : " + ", ".join(
            f"{n}" + (f" (doublé)" if c == 2 else f" ({c} essais)" if c > 2 else "") for n, c in tries.items()) + ".")
    opp_tries = sum(_scorers(sheet["facts"], "away" if at_home else "home").values())
    if tries or opp_tries:
        lines.append(f"Nombre d'essais : {sum(tries.values())} pour le {CLUB_NAME}, {opp_tries} pour {opp}.")
    sua = _team(table, CLUB)
    if sua:
        lines.append(f"Classement après ce match : le {CLUB_NAME} est {_rank_fr(sua['rank'])} avec {sua['pts']} points.")
    return "\n".join(lines), opp, res, (sua_pts, opp_pts)


def _slug_from_name(name):
    return CLUB if name.strip().lower() == CLUB_NAME.lower() else name


# ---------------------------------------------------------------- image

def scoreboard_png(path, top, home, away, middle, bottom):
    """Carte tableau d'affichage, plein cadre, aux couleurs de Quidam L'Actu (sans logos de clubs)."""
    W, H = reportage.W, reportage.H
    img = Image.new("RGB", (W, H), reportage.NAVY)
    d = ImageDraw.Draw(img)
    for y in range(H):  # léger dégradé
        c = tuple(int(v + (b - v) * y / H * 0.35) for v, b in zip(reportage.NAVY, (10, 14, 24)))
        d.line([(0, y), (W, y)], fill=c)
    f = reportage.font
    # zone libre entre l'accroche (haut) et les sous-titres (y≈1230)
    big = lambda t: f(reportage.F_BLACK, 64 if len(t) < 18 else 50)
    d.text((W // 2, 660), top.upper(), font=f(reportage.F_BOLD, 40), fill=reportage.BLUE, anchor="mm")
    d.text((W // 2, 760), home.upper(), font=big(home), fill=reportage.WHITE, anchor="mm")
    d.text((W // 2, 895), middle, font=f(reportage.F_ANTON, 140), fill=reportage.BLUE, anchor="mm")
    d.text((W // 2, 1030), away.upper(), font=big(away), fill=reportage.WHITE, anchor="mm")
    d.text((W // 2, 1110), bottom, font=f(reportage.F_BOLD, 34), fill=(200, 210, 225), anchor="mm")
    img.save(path, quality=95)
    return path


# ---------------------------------------------------------------- éléments à publier

def quidam_photos(cat="sua", limit=8):
    """Photos des articles Quidam d'une rubrique (jamais d'autres médias)."""
    from . import source

    try:
        arts = source.fetch_by_category(cat, 20)
    except Exception as e:
        print(f"Photos Quidam indisponibles : {e}")
        return []
    pics = []
    for a in arts:
        pics += a["photos"][:2]
    pics = list(dict.fromkeys(pics))
    import random
    random.shuffle(pics)  # varier d'une vidéo à l'autre
    return pics[:limit]


def candidates(now=None):
    """Renvoie les vidéos sport à produire maintenant : [{key, kind, item, due_hours}]."""
    now = now or dt.datetime.now(PARIS)
    table = standings()
    out = []

    # Avant-match : match du SUA dans les 30 prochaines heures (et pas avant 2 h du coup d'envoi)
    for m in current_matches():
        if CLUB not in (m["home_slug"], m["away_slug"]) or not m["kickoff"] or m["postponed"]:
            continue
        delta = m["kickoff"] - now
        if m["status"] == "not-started" and dt.timedelta(hours=2) < delta < dt.timedelta(hours=int(os.environ.get("SPORT_PRE_HOURS", "30"))):
            facts, opp = prematch_facts(m, table)
            k = m["kickoff"].astimezone(PARIS)
            day = "ce soir" if k.date() == now.date() else _date_fr(k)
            out.append({
                "key": f"pre-{m['id']}",
                "latest": k - dt.timedelta(hours=1),
                "item": {
                    "id": f"sport_pre_{m['id']}",
                    "date": now.isoformat(),
                    "link": m["link"],
                    "title": f"{m['home']} - {m['away']}, {day} à {k.hour} h {k.minute:02d}",
                    "text": "Vidéo d'avant-match. Écris tous les nombres en chiffres. Termine par « Suivez le SUA avec Quidam » (il n'y a pas d'article détaillé). Annonce le match à venir et ses enjeux, uniquement avec "
                            "les faits ci-dessous (classement, forme, horaire, diffusion). Termine en donnant "
                            "rendez-vous et en invitant à suivre le SUA avec Quidam.\n\n" + facts,
                    "categories": ["Sport", "SUA"],
                    "category_slugs": ["sua"],
                    "source": "sport",
                    "endcard": ("Allez le SUA !", "Toute l'actu sur quidam-hebdo.com"),
                    "photo_cat": "sua", "cta": "Suivez le SUA avec Quidam.",
                    "card": ("PRO D2 · " + m["week"].replace("J", "Journée "), m["home"], m["away"],
                             f"{k.hour}H{k.minute:02d}", _date_fr(k).upper() + (" · " + m["tv"][0] if m["tv"] else "")),
                },
            })

    # Résultat : dernier match du SUA terminé, dans les 4 derniers jours
    sua = _team(table, CLUB)
    if sua and sua["last_links"]:
        link = sua["last_links"][-1]
        sheet = match_sheet(link)
        when = re.search(r"(\d{2})/(\d{2})/(\d{4})", sheet["info"])
        played = dt.date(int(when.group(3)), int(when.group(2)), int(when.group(1))) if when else None
        week = re.search(r"J(\d+)", sheet["info"])
        if sheet["finished"] and sheet["score"] and played and (now.date() - played).days <= int(os.environ.get("SPORT_MAX_DAYS", "4")):
            week_label = f"journée {week.group(1)}" if week else ""
            facts, opp, res, (a, b) = result_facts(sheet, table, week_label)
            fid = re.search(r"/(\d+)-[^/]+$", link).group(1)
            out.append({
                "key": f"res-{fid}",
                "latest": None,
                "item": {
                    "id": f"sport_res_{fid}",
                    "date": now.isoformat(),
                    "link": link,
                    "title": f"{CLUB_NAME} : {res} {a}-{b} contre {opp}",
                    "text": "Vidéo de résultat. Écris tous les nombres en chiffres. Termine par « Suivez le SUA avec Quidam » (il n'y a pas d'article détaillé). Raconte le match et ses conséquences au classement, uniquement "
                            "avec les faits ci-dessous ; n'invente aucune action, citation ni minute. "
                            "Écris les scores en chiffres sous la forme « 46 à 21 ».\n\n" + facts,
                    "categories": ["Sport", "SUA"],
                    "category_slugs": ["sua"],
                    "source": "sport",
                    "endcard": ("Allez le SUA !", "Toute l'actu sur quidam-hebdo.com"),
                    "photo_cat": "sua", "cta": "Suivez le SUA avec Quidam.",
                    "card": ("PRO D2 · " + (f"Journée {week.group(1)}" if week else "Résultat"), sheet["home"],
                             sheet["away"], f"{sheet['score'][0]} - {sheet['score'][1]}",
                             "SCORE FINAL · " + _date_fr(played).upper()),
                },
            })
    return out


def numbers_ok(script, facts_text):
    """Garde-fou : tout nombre écrit en chiffres dans la voix off doit figurer dans les faits."""
    allowed = set(re.findall(r"\d+", facts_text))
    said = set(re.findall(r"\d+", " ".join(b["text"] for b in script["beats"]) + " " + script["hook"]))
    bad = said - allowed
    if bad:
        print(f"Nombres absents des faits : {sorted(bad)}")
    return not bad


def template_script(item):
    """Texte de secours sans Gemini, construit uniquement à partir des faits."""
    facts = [l for l in item["text"].split("\n\n", 1)[-1].split("\n") if l.strip()]
    beats = [{"text": l.replace(" : ", ", ", 1), "photo": i} for i, l in enumerate(facts[:6])]
    beats.append({"text": item.get("cta", "Suivez le sport local avec Quidam."), "photo": len(beats)})
    hook = item["title"].split(",")[0][:48]
    return {"hook": hook, "beats": beats,
            "caption": item["title"] + "\n\n" + item.get("tags", "#SUA #SUAgen #ProD2 #Agen #Rugby") + " #Quidam"}


def fact_card(path, top, big, line1, line2=""):
    """Carte d'information plein cadre (classement, chiffre clé) aux couleurs de Quidam L'Actu."""
    W, H = reportage.W, reportage.H
    img = Image.new("RGB", (W, H), reportage.NAVY)
    d = ImageDraw.Draw(img)
    f = reportage.font
    d.text((W // 2, 680), top.upper(), font=f(reportage.F_BOLD, 40), fill=reportage.BLUE, anchor="mm")
    d.text((W // 2, 860), big, font=f(reportage.F_ANTON, 220), fill=reportage.WHITE, anchor="mm")
    d.text((W // 2, 1030), line1, font=f(reportage.F_BLACK, 52), fill=reportage.WHITE, anchor="mm")
    if line2:
        d.text((W // 2, 1100), line2, font=f(reportage.F_BOLD, 36), fill=(200, 210, 225), anchor="mm")
    img.save(path, quality=95)
    return path


def all_candidates():
    """Tous les contenus sport du moment, toutes sources officielles confondues."""
    out = []
    try:
        out += candidates()
    except Exception as e:
        print(f"LNR indisponible : {e}")
    try:
        from . import basket
        # le site FFBB bloque les robots (403 depuis GitHub) : désactivé tant qu'on n'a pas d'accès autorisé
        if os.environ.get("BASKET_ENABLED") == "1":
            out += basket.candidates()
    except Exception as e:
        print(f"FFBB indisponible : {e}")
    try:
        from . import xiii
        out += xiii.candidates()
    except Exception as e:
        print(f"FFR XIII indisponible : {e}")
    try:
        out += weekend_candidates()
    except Exception as e:
        print(f"Week-end : {e}")
    # les derbys passent en premier, puis les résultats, puis les avant-matchs
    out.sort(key=lambda c: (0 if "Derby" in c["item"]["categories"] else 1, 0 if "-res-" in c["key"] or c["key"].startswith("res") else 1))
    return out


# ---------------------------------------------------------------- week-end

def weekend_matches(now):
    """Matches suivis (SUA, Villeneuve XIII) : liste de dicts {sport, home, away, kickoff, score}."""
    from . import xiii

    ms = []
    try:
        table = standings()
        for m in current_matches():
            if CLUB in (m["home_slug"], m["away_slug"]) and m["kickoff"]:
                ms.append({"sport": "PRO D2", "home": m["home"], "away": m["away"],
                           "kickoff": m["kickoff"].astimezone(PARIS), "score": None, "tv": m["tv"]})
        sua = _team(table, CLUB)
        if sua and sua["last_links"]:
            sh = match_sheet(sua["last_links"][-1])
            d = re.search(r"(\d{2})/(\d{2})/(\d{4}) - (\d{2})h(\d{2})", sh["info"])
            if sh["finished"] and sh["score"] and d:
                k = dt.datetime(int(d[3]), int(d[2]), int(d[1]), int(d[4]), int(d[5]), tzinfo=PARIS)
                ms.append({"sport": "PRO D2", "home": sh["home"], "away": sh["away"], "kickoff": k,
                           "score": sh["score"], "tv": []})
    except Exception as e:
        print(f"LNR (week-end) : {e}")
    try:
        events, _ = xiii.page()
        for e in events:
            ms.append({"sport": "SUPER XIII", "home": xiii._nice(e["home"]), "away": xiii._nice(e["away"]),
                       "kickoff": e["kickoff"], "score": e["score"], "tv": []})
    except Exception as e:
        print(f"FFR XIII (week-end) : {e}")
    return ms


def weekend_candidates(now=None):
    """Vendredi : programme du week-end. Lundi : résultats du week-end. Seulement s'il y a au moins 2 matchs."""
    now = now or dt.datetime.now(PARIS)
    force = os.environ.get("SPORT_WEEKEND")  # "programme" ou "resultats" pour les essais
    out = []
    wd = now.weekday()
    if force == "programme" or (not force and wd == 4 and now.hour >= 8):
        ms = [m for m in weekend_matches(now) if m["score"] is None
              and dt.timedelta(0) < m["kickoff"] - now < dt.timedelta(days=3)]
        kind = "programme"
    elif force == "resultats" or (not force and wd == 0 and now.hour >= 8):
        ms = [m for m in weekend_matches(now) if m["score"]
              and dt.timedelta(0) < now - m["kickoff"] < dt.timedelta(days=4)]
        kind = "resultats"
    else:
        return []
    ms.sort(key=lambda m: m["kickoff"])
    if len(ms) < 2:
        return []
    week = now.strftime("%G-%V")
    lines = []
    for m in ms:
        k = m["kickoff"]
        if kind == "programme":
            lines.append(f"{m['sport'].title()} : {m['home']} contre {m['away']}, {_date_fr(k)} à {k.hour} h {k.minute:02d}"
                         + (f", sur {', '.join(m['tv'])}" if m["tv"] else "") + ".")
        else:
            lines.append(f"{m['sport'].title()} : {m['home']} {m['score'][0]}, {m['away']} {m['score'][1]} ({_date_fr(k)}).")
    title = "Le programme sport du week-end" if kind == "programme" else "Les résultats du week-end"
    first = ms[0]
    card_mid = f"{len(ms)} MATCHS"
    out.append({"key": f"we-{kind}-{week}", "latest": None, "item": {
        "id": f"weekend_{kind}_{week}", "date": now.isoformat(), "link": "https://quidam-hebdo.com",
        "title": title, "categories": ["Sport", "Week-end"], "category_slugs": ["sport"], "source": "sport",
        "photo_cat": "sua", "cta": "Suivez le sport local avec Quidam.", "tags": "#Agen #VilleneuveSurLot #SUA #Rugby #RugbyXIII #LotEtGaronne",
        "endcard": ("Tout le sport local", "sur quidam-hebdo.com"),
        "text": ("Vidéo « " + title + " » pour le Lot-et-Garonne. Écris tous les nombres en chiffres. Présente chaque "
                 "match en une phrase, uniquement avec les faits ci-dessous, sans rien inventer. Termine par « Suivez "
                 "le sport local avec Quidam » (il n'y a pas d'article détaillé).\n\n" + "\n".join(lines)),
        "card": ("LE SPORT DU 47", first["home"] if len(ms) == 1 else "SUA · VILLENEUVE XIII", "WEEK-END",
                 card_mid, title.upper()),
    }})
    return out
