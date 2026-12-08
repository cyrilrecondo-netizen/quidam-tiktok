"""Point d'entrée.

  python -m quidam_tiktok.main --test 3   -> génère 3 vidéos test, ne publie rien
  python -m quidam_tiktok.main            -> nouveaux articles uniquement (publication branchée plus tard)
"""
import argparse
import json
import os

from . import dedupe, render, script, source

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


def make_video(article, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join("build", str(article["id"]))
    os.makedirs(work, exist_ok=True)
    photo = None
    if article["image"]:
        photo = source.download(article["image"], os.path.join(work, "photo"))
    sc = script.build(article)
    out = os.path.join(out_dir, f"{article['id']}.mp4")
    render.render(article, sc, photo, out, work)
    with open(os.path.join(out_dir, f"{article['id']}.txt"), "w") as f:
        f.write(sc["caption"] + "\n\n---\n" + article["link"] + "\n")
    print(f"OK {article['id']} {article['title']}")
    return out, sc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", action="store_true", help="échantillons de voix")
    ap.add_argument("--test", type=int, default=0, help="générer N vidéos test sans publier")
    args = ap.parse_args()

    articles = [a for a in source.fetch_latest(30) if source.is_publishable(a)]
    if args.voices:
        render.voice_samples("out")
        return
    if args.test:
        chosen = []
        for a in articles:
            if dedupe.is_duplicate(a, chosen):
                print(f"Doublon ignoré : {a['title']}")
                continue
            chosen.append(a)
            if len(chosen) == args.test:
                break
        for a in chosen:
            make_video(a, "out")
        return

    seen = load_state()
    if not seen:  # premier lancement : on mémorise l'existant sans rien publier
        save_state({a["id"] for a in articles})
        print("État initialisé.")
        return
    for a in reversed(articles):
        if a["id"] in seen:
            continue
        make_video(a, "out")
        # TODO: publication via Buffer une fois le compte connecté
        seen.add(a["id"])
    save_state(seen)


if __name__ == "__main__":
    main()
