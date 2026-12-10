"""Point d'entrée.

  python -m quidam_tiktok.main --test 3      -> génère 3 vidéos test, ne publie rien
  python -m quidam_tiktok.main --voices      -> échantillons de voix
  python -m quidam_tiktok.main               -> nouveaux contenus uniquement (publication branchée plus tard)

Source : Instagram de Quidam L'Actu si INSTAGRAM_TOKEN est défini, sinon le site quidam-hebdo.com
(forcer avec --source site|instagram).
"""
import argparse
import json
import os
import traceback

from . import dedupe, gemini, instagram, reportage, script, source

STATE = "state/published.json"


def load_state():
    if os.path.exists(STATE):
        with open(STATE) as f:
            return set(json.load(f))
    return set()


def save_state(ids):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(sorted(ids), f)


def fetch(src):
    if src == "instagram":
        return instagram.fetch_latest(20)
    return [a for a in source.fetch_latest(30) if source.is_publishable(a) and a["photos"]]


def write(item):
    try:
        sc = gemini.write_script(item)
        if sc:
            print("Texte : Gemini")
            return sc
    except Exception:
        traceback.print_exc()
        print("Gemini indisponible, texte par modèles")
    return script.build_beats(item)


def make_video(item, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join("build", str(item["id"]))
    os.makedirs(work, exist_ok=True)
    photos = []
    for k, url in enumerate(item["photos"][:8]):
        try:
            if os.path.exists(url):  # image générée localement (ex. tableau d'affichage)
                photos.append(url)
                continue
            photos.append(source.download(url, os.path.join(work, f"photo{k}")))
        except Exception as e:
            print(f"Photo ignorée ({e})")
    if not photos:
        print(f"Pas de photo, ignoré : {item['title']}")
        return None
    sc = item.get("script") or write(item)
    out = os.path.join(out_dir, f"{item['id']}.mp4")
    reportage.render(item, sc, photos, out, work)
    with open(os.path.join(out_dir, f"{item['id']}.txt"), "w") as f:
        f.write(sc["caption"] + "\n\n---\nAccroche : " + sc["hook"] + "\n\n")
        f.write("\n".join(b["text"] for b in sc["beats"]) + "\n\n" + (item["link"] or "") + "\n")
    print(f"OK {item['id']} {item['title']}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", action="store_true", help="échantillons de voix")
    ap.add_argument("--recap", action="store_true", help="récap du jour")
    ap.add_argument("--recap-if-due", action="store_true", help="récap du jour s'il est 17 h passées et pas encore fait")
    ap.add_argument("--sport", action="store_true", help="vidéos sport (SU Agen)")
    ap.add_argument("--sport-test", action="store_true", help="vidéos sport sans publier")
    ap.add_argument("--test", type=int, default=0, help="générer N vidéos test sans publier")
    ap.add_argument("--source", choices=["site", "instagram"], default=None)
    args = ap.parse_args()

    # le passage continu (worker.yml) a la main : le passage programmé ne fait rien et ne touche pas à l'état
    if os.environ.get("GITHUB_WORKFLOW") == "Publication automatique" and os.path.exists("scripts/worker-on"):
        print("Passage continu actif : rien à faire ici.")
        if os.path.exists(STATE):
            os.remove(STATE)
        return

    if args.voices:
        from . import render
        render.voice_samples("out")
        return

    if args.recap:
        run_recap()
        return

    if args.recap_if_due:
        import datetime as dt
        from zoneinfo import ZoneInfo

        now = dt.datetime.now(ZoneInfo("Europe/Paris"))
        state = load_full_state()
        if now.hour >= 17 and now.hour < 18 and state.get("recap_day") != now.date().isoformat():
            state["recap_day"] = now.date().isoformat()
            save_full_state(state)
            run_recap()
        return

    if args.sport and os.environ.get("SPORT_ENABLED", "1") != "1":
        print("Sport désactivé (variable SPORT_ENABLED).")
        return

    if args.sport or args.sport_test:
        run_sport(dry=args.sport_test)
        return

    src = args.source or ("instagram" if instagram.available() else "site")
    print(f"Source : {src}")
    items = fetch(src)

    if args.test:
        chosen = []
        for a in items:
            if dedupe.is_duplicate(a, chosen):
                print(f"Doublon ignoré : {a['title']}")
                continue
            chosen.append(a)
            if len(chosen) == args.test:
                break
        for a in chosen:
            make_video(a, "out")
        return

    run_production(items)


def run_production(items):
    """Nouveaux contenus uniquement, sans doublon de sujet sur 7 jours, publiés via Buffer."""
    import datetime as dt

    from . import buffer

    state = load_full_state()
    seen = set(state["seen"])
    if not seen:  # premier lancement : on mémorise l'existant sans rien publier
        state["seen"] = [a["id"] for a in items]
        save_full_state(state)
        print("État initialisé : les contenus existants ne seront pas publiés.")
        return
    now = dt.datetime.now(dt.timezone.utc)
    recent = [r for r in state["recent"]
              if now - dt.datetime.fromisoformat(r["at"]) < dt.timedelta(days=7)]
    max_per_run = int(os.environ.get("MAX_PER_RUN", "2"))
    done = 0
    for a in reversed(items):  # du plus ancien au plus récent
        if a["id"] in seen:
            continue
        seen.add(a["id"])
        if dedupe.is_duplicate(a, recent):
            print(f"Doublon ignoré : {a['title']}")
            continue
        if done >= max_per_run:
            seen.discard(a["id"])  # traité au prochain passage
            continue
        try:
            out = make_video(a, "out")
            if out and buffer.available():
                caption = open(out[:-4] + ".txt", encoding="utf-8").read().split("\n---")[0].strip()
                buffer.publish_tiktok(out, caption, due_at=next_slot(state))
            recent.append({"title": a["title"], "excerpt": a.get("excerpt", ""), "at": now.isoformat()})
            state.setdefault("published", []).append(a["id"])
            done += 1
        except Exception:
            traceback.print_exc()
            seen.discard(a["id"])  # nouvel essai au prochain passage
    if done == 0:
        done += fill_queue(state, items, recent, now)
    state["seen"] = sorted(seen)[-500:]
    state["recent"] = recent
    state["published"] = state.get("published", [])[-300:]
    save_full_state(state)


def fill_queue(state, items, recent, now):
    """Jours creux : si moins de 2 créneaux sont déjà réservés à venir, on ajoute un article
    Quidam récent (moins de 10 jours) jamais passé en vidéo. Un seul par passage."""
    import datetime as dt

    from . import buffer

    future = [x for x in state.get("slots", []) if dt.datetime.fromisoformat(x) > now]
    if len(future) >= 2:
        return 0
    done_ids = set(state.get("published", []))
    for a in items:  # du plus récent au plus ancien
        age = now - dt.datetime.fromisoformat(a["date"]).replace(tzinfo=dt.timezone.utc)
        if a["id"] in done_ids or age > dt.timedelta(days=10) or dedupe.is_duplicate(a, recent):
            continue
        try:
            out = make_video(a, "out")
            if out and buffer.available():
                caption = open(out[:-4] + ".txt", encoding="utf-8").read().split("\n---")[0].strip()
                buffer.publish_tiktok(out, caption, due_at=next_slot(state))
            state.setdefault("published", []).append(a["id"])
            recent.append({"title": a["title"], "excerpt": a.get("excerpt", ""), "at": now.isoformat()})
            print(f"Complément (article récent) : {a['title']}")
            return 1
        except Exception:
            traceback.print_exc()
            state.setdefault("published", []).append(a["id"])  # on ne réessaie pas en boucle
            return 0
    return 0


# créneaux de publication (heure de Paris), partagés par tous les contenus
SLOTS = [7, 9, 12, 14, 16, 19, 21]  # + récap 18 h 30 = 8 vidéos/jour maximum


def next_slot(state, hours=None):
    """Prochain créneau libre (au moins 10 min dans le futur), en UTC ISO 8601."""
    import datetime as dt
    from zoneinfo import ZoneInfo

    paris = ZoneInfo("Europe/Paris")
    now = dt.datetime.now(paris)
    taken = set(state.get("slots", []))
    for day in range(0, 4):
        base = (now + dt.timedelta(days=day)).date()
        for h in hours or SLOTS:
            t = dt.datetime(base.year, base.month, base.day, h, 0, tzinfo=paris)
            key = t.isoformat()
            if t > now + dt.timedelta(minutes=10) and key not in taken:
                state.setdefault("slots", []).append(key)
                state["slots"] = state["slots"][-60:]
                return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def run_recap():
    """Récap du jour : les infos publiables du jour (ou de la veille) en une vidéo, programmée à 18 h 30."""
    import datetime as dt

    from . import buffer

    items = [a for a in source.fetch_latest(30) if source.is_publishable(a) and a["photos"]]
    today = dt.date.today().isoformat()
    yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    pick = [a for a in items if a["date"][:10] == today]
    if len(pick) < 2:
        pick += [a for a in items if a["date"][:10] == yesterday][: 3 - len(pick)]
    # jamais de doublon : on écarte les sujets déjà passés en vidéo seule (ou proches d'un sujet récent)
    state = load_full_state()
    done_ids = set(state.get("published", []))
    recent = state.get("recent", [])
    chosen = []
    for a in pick:
        if a["id"] in done_ids or dedupe.is_duplicate(a, recent):
            print(f"Déjà traité, hors récap : {a['title']}")
            continue
        if not dedupe.is_duplicate(a, chosen):
            chosen.append(a)
    chosen = chosen[:4]
    if len(chosen) < 2:
        print("Pas assez d'infos pour un récap aujourd'hui.")
        return
    recap = {
        "id": f"recap_{today}",
        "date": dt.datetime.now().isoformat(),
        "link": "https://quidam-hebdo.com",
        "title": "L'essentiel du jour en Lot-et-Garonne",
        "text": "Récapitulatif de plusieurs informations du jour, à présenter comme un court journal "
                "en enchaînant les sujets (un ou deux temps par sujet) :\n\n"
                + "\n\n".join(f"SUJET : {a['title']}\n{a['text'][:1500]}" for a in chosen),
        "excerpt": " ".join(a["title"] for a in chosen),
        "photos": [a["photos"][0] for a in chosen],
        "categories": ["L'essentiel"],
        "category_slugs": [],
        "source": "recap",
    }
    out = make_video(recap, "out")
    if out and buffer.available():
        caption = open(out[:-4] + ".txt", encoding="utf-8").read().split("\n---")[0].strip()
        from zoneinfo import ZoneInfo

        paris = ZoneInfo("Europe/Paris")
        now = dt.datetime.now(paris)
        due = now.replace(hour=18, minute=30, second=0, microsecond=0)
        due_at = due.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if due > now else None
        buffer.publish_tiktok(out, caption, due_at=due_at)
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        state.setdefault("published", []).extend(a["id"] for a in chosen)
        state.setdefault("recent", []).extend(
            {"title": a["title"], "excerpt": a.get("excerpt", ""), "at": now_iso} for a in chosen)
        state["recap_day"] = dt.date.today().isoformat()
        save_full_state(state)


def run_sport(dry=False):
    """Vidéos sport (SU Agen, données officielles LNR) : avant-match et résultat, une par passage."""
    import datetime as dt

    from . import buffer, sport

    state = load_full_state()
    done = set(state.get("sport", []))
    cands = sport.all_candidates()
    photo_cache = {}
    for c in cands:
        if c["key"] in done and not dry:
            continue
        item = c["item"]
        work = os.path.join("build", str(item["id"]))
        os.makedirs(work, exist_ok=True)
        cards = [sport.scoreboard_png(os.path.join(work, "card.jpg"), *item["card"])]
        for n, fc in enumerate(item.get("extra_cards", [])):
            cards.append(sport.fact_card(os.path.join(work, f"fact{n}.jpg"), *fc))
        cat = item.get("photo_cat", "sua")
        if cat not in photo_cache:
            photo_cache[cat] = sport.quidam_photos(cat)
        item["photos"] = cards + photo_cache[cat]
        try:
            sc = gemini.write_script(item)
            if not sc or not sport.numbers_ok(sc, item["text"]):
                sc = None
        except Exception:
            traceback.print_exc()
            sc = None
        item["script"] = sc or sport.template_script(item)
        print(item["title"], "\n", "\n".join(b["text"] for b in item["script"]["beats"]))
        out = make_video(item, "out")
        if dry or not out:
            continue
        if buffer.available():
            due = next_slot(state)
            if c["latest"] and due:
                latest_utc = c["latest"].astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                if due > latest_utc:
                    due = None  # créneau trop tardif : publication immédiate
            caption = open(out[:-4] + ".txt", encoding="utf-8").read().split("\n---")[0].strip()
            buffer.publish_tiktok(out, caption, due_at=due)
        done.add(c["key"])
        state["sport"] = sorted(done)[-200:]
        save_full_state(state)
        break  # une vidéo sport par passage


def load_full_state():
    if os.path.exists(STATE):
        with open(STATE) as f:
            data = json.load(f)
        if isinstance(data, list):
            data = {"seen": data, "recent": []}
        return data
    return {"seen": [], "recent": []}


def save_full_state(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
