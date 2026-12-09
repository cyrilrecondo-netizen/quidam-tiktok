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
            photos.append(source.download(url, os.path.join(work, f"photo{k}")))
        except Exception as e:
            print(f"Photo ignorée ({e})")
    if not photos:
        print(f"Pas de photo, ignoré : {item['title']}")
        return None
    sc = write(item)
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
    ap.add_argument("--test", type=int, default=0, help="générer N vidéos test sans publier")
    ap.add_argument("--source", choices=["site", "instagram"], default=None)
    args = ap.parse_args()

    if args.voices:
        from . import render
        render.voice_samples("out")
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
    """Nouveaux contenus uniquement, sans doublon de sujet sur 48 h, publiés via Buffer."""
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
              if now - dt.datetime.fromisoformat(r["at"]) < dt.timedelta(hours=48)]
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
                buffer.publish_tiktok(out, caption)
            recent.append({"title": a["title"], "excerpt": a.get("excerpt", ""), "at": now.isoformat()})
            done += 1
        except Exception:
            traceback.print_exc()
            seen.discard(a["id"])  # nouvel essai au prochain passage
    state["seen"] = sorted(seen)[-500:]
    state["recent"] = recent
    save_full_state(state)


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
