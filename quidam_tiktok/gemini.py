"""Écrit le texte façon reportage avec l'API Gemini (offre gratuite).
Sans clé GEMINI_API_KEY, ou en cas d'erreur, on revient au script par modèles."""
import json
import os
import re
import time

import requests

BASE = "https://generativelanguage.googleapis.com/v1beta"

PROMPT = """Tu es journaliste pour Quidam, média local du Lot-et-Garonne (Agen, Villeneuve-sur-Lot).
À partir du contenu ci-dessous, écris la voix off d'une courte vidéo TikTok façon reportage télé.

Règles :
- Français naturel, fluide, à l'oral, ton posé et chaleureux, comme un reportage de journal télévisé local.
- Une seule narration continue de 70 à 110 mots (30 à 40 secondes), découpée en 4 à 6 « temps ».
- Chaque temps fait une ou deux phrases et s'enchaîne naturellement avec le suivant (pas de liste).
- Phrases courtes et simples (20 mots maximum), faciles à dire à voix haute, avec une ponctuation
  claire (virgules, points) qui marque les respirations d'un présentateur. Pas de parenthèses,
  pas de tirets, pas d'abréviations ni de sigles obscurs (écris « la CCI » mais « le président » plutôt que « PDG »).
- Le premier temps accroche immédiatement (le fait le plus fort), sans « Bonjour ».
- Le dernier temps conclut et invite à lire la suite sur Quidam.
- N'invente AUCUN fait, chiffre, nom ou citation : utilise uniquement le contenu fourni.
- Pas d'opinion. Respecte la présomption d'innocence (conditionnel, « mis en cause »).
- Écris les nombres et sigles comme ils se prononcent si besoin (ex. « SUA » reste « SUA »).
- Pour chaque temps, choisis la photo la plus adaptée parmi {n_photos} photos (index 0 à {last}), en variant.
- "hook" : titre écran de 3 à 7 mots, percutant, sans point final.
- "caption" : légende TikTok de 1 à 2 phrases (max 250 caractères), puis 4 à 6 hashtags locaux pertinents.

Réponds uniquement en JSON :
{{"hook": "...", "beats": [{{"text": "...", "photo": 0}}], "caption": "...", "hashtags": ["#Agen", "..."]}}

CONTENU :
Titre : {title}
{text}
"""

_model_cache = None


def _pick_model(key):
    global _model_cache
    if _model_cache:
        return _model_cache
    if os.environ.get("GEMINI_MODEL"):
        _model_cache = [os.environ["GEMINI_MODEL"]]
        return _model_cache
    r = requests.get(f"{BASE}/models", params={"key": key, "pageSize": 200}, timeout=30)
    r.raise_for_status()
    names = []
    for m in r.json().get("models", []):
        name = m["name"].split("/")[-1]
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        if "flash" not in name or any(x in name for x in ("image", "tts", "live", "audio", "exp", "thinking", "8b")):
            continue
        names.append(name)

    def score(n):
        v = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        ver = float(v.group(1)) if v else 0
        # on préfère « flash » à « flash-lite », et les versions stables aux previews
        return (ver, "lite" not in n, "preview" not in n, "latest" in n)

    names.sort(key=score, reverse=True)
    if not names:
        raise RuntimeError("Aucun modèle Gemini Flash disponible")
    # meilleur modèle d'abord, puis un « lite » plus rapide en secours
    lite = [n for n in names if "lite" in n]
    _model_cache = [names[0]] + lite[:1]
    print(f"Modèles Gemini : {_model_cache}")
    return _model_cache


def _apos(t):
    """Rétablit les apostrophes parfois perdues (« s apprête » -> « s’apprête »)."""
    return re.sub(r"\b([lsdnjmtcLSDNJMTC]|[Qq]u) (?=[aeiouyhéèêàâîôûAEIOUYHÉÈÊÀÂÎÔÛ])", r"\1’", t)


def write_script(item):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    n = max(1, len(item["photos"]))
    prompt = PROMPT.format(n_photos=n, last=n - 1, title=item["title"], text=item["text"][:6000])
    models = _pick_model(key)
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": float(os.environ.get("GEMINI_TEMPERATURE", "0.6")),
                             "responseMimeType": "application/json"},
    }
    # l'offre gratuite renvoie parfois 429/503 : on réessaie avec une attente croissante
    r = None
    for model in models:
        for attempt in range(2):
            try:
                r = requests.post(f"{BASE}/models/{model}:generateContent", params={"key": key},
                                  json=body, timeout=100)
            except requests.exceptions.RequestException as e:
                print(f"Gemini {model} : {e}")
                r = None
                time.sleep(10)
                continue
            if r.status_code not in (429, 500, 503):
                break
            time.sleep(15 * (attempt + 1))
        if r is not None and r.ok:
            break
    if r is None:
        raise RuntimeError("Gemini injoignable")
    r.raise_for_status()
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    data = json.loads(text)
    beats = [
        {"text": _apos(b["text"].strip()), "photo": int(b.get("photo", 0)) % n}
        for b in data["beats"]
        if b.get("text", "").strip()
    ]
    if not 3 <= len(beats) <= 8:
        raise ValueError("Script Gemini inattendu")
    tags = [t if t.startswith("#") else "#" + t for t in data.get("hashtags", [])] + ["#Quidam"]
    tags = " ".join(dict.fromkeys(t.replace(" ", "") for t in tags))
    caption = (re.sub(r"(\s#\w+)+\s*$", "", data.get("caption", item["title"])).strip() + "\n\n" + tags).strip()
    return {"hook": _apos(data.get("hook", item["title"]).strip()), "beats": beats, "caption": caption[:2200]}
