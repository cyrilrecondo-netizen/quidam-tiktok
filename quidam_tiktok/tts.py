"""Voix off. Par défaut Kyutai Pocket TTS (voix française « estelle », gratuite, usage commercial
autorisé). Si voices/quidam.wav existe (enregistrement d'une voix consentante), elle est clonée.
TTS_ENGINE=edge pour revenir à la voix Microsoft Edge."""
import asyncio
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
CUSTOM_VOICE = os.path.join(HERE, "..", "voices", "quidam.wav")
# Edge = diction la plus nette au banc d'essai (Whisper), débit journalistique ~150 mots/min
ENGINE = os.environ.get("TTS_ENGINE", "edge")
EDGE_RATE = os.environ.get("TTS_RATE", "-5%")

# Prononciation des noms locaux (appliquée à la voix seulement, jamais aux sous-titres)
LEXICON = {
    "Golfech": "Golfèche",
    "Agenais": "Ajenais",
    "Agenaise": "Ajenaise",
    "Blaye": "Blaille",
    "Péchavy": "Péchavi",
    "SUA": "S U A",
    "CCI 47": "CCI de Lot-et-Garonne",
    "EPR2": "EPR 2",
}


def speakable(text):
    import re as _re

    for k, v in LEXICON.items():
        text = _re.sub(rf"(?<![\w-]){_re.escape(k)}(?![\w-])", v, text)
    text = _re.sub(r"\b(\d{1,2}) ?h ?00\b", r"\1 heures", text)
    text = _re.sub(r"\b(\d{1,2}) ?h ?(\d{2})\b", r"\1 heures \2", text)
    return text.replace("«", "").replace("»", "").replace("  ", " ")
GAP = float(os.environ.get("TTS_GAP", "0.24"))  # respiration entre deux temps (s)
POCKET_MAX_TOKENS = int(os.environ.get("POCKET_MAX_TOKENS", "160"))

_model = None
_state = None


def _pocket():
    global _model, _state
    if _model is None:
        from pocket_tts import TTSModel

        _model = TTSModel.load_model(language="french")
        voice = CUSTOM_VOICE if os.path.exists(CUSTOM_VOICE) else os.environ.get("POCKET_VOICE", "estelle")
        print(f"Voix : {voice}")
        _state = _model.get_state_for_audio_prompt(voice)
    return _model, _state


def _duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]
    )
    return float(out.strip())


def _say_pocket(text, wav):
    import scipy.io.wavfile

    model, state = _pocket()
    # max_tokens élevé : la phrase est générée d'un seul tenant (pas de découpage = pas de coupure)
    audio = model.generate_audio(state, text, max_tokens=POCKET_MAX_TOKENS)
    scipy.io.wavfile.write(wav, model.sample_rate, audio.numpy())


_cb = None


def _say_chatterbox(text, wav):
    global _cb
    import torchaudio

    if _cb is None:
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        _cb = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    kwargs = {"language_id": "fr", "exaggeration": 0.45, "cfg_weight": 0.4}
    if os.path.exists(CUSTOM_VOICE):
        kwargs["audio_prompt_path"] = CUSTOM_VOICE
    audio = _cb.generate(text, **kwargs)
    torchaudio.save(wav, audio, _cb.sr)


def _edge_continuous(beats, workdir):
    """Microsoft Edge : toute la narration en un seul passage (intonation continue),
    les temps sont repérés grâce à l'horodatage des mots."""
    import edge_tts

    voice = os.environ.get("TTS_VOICE", "fr-FR-RemyMultilingualNeural")
    text = " ".join(speakable(b["text"]) for b in beats)
    mp3 = os.path.join(workdir, "voix_edge.mp3")
    marks = []

    async def run():
        com = edge_tts.Communicate(text, voice, rate=EDGE_RATE, boundary="WordBoundary")
        with open(mp3, "wb") as f:
            async for c in com.stream():
                if c["type"] == "audio":
                    f.write(c["data"])
                elif c["type"] == "WordBoundary":
                    marks.append((c["offset"] / 1e7, (c["offset"] + c["duration"]) / 1e7))

    asyncio.run(run())
    out = os.path.join(workdir, "voix.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-af", MASTER, "-ar", "44100", out], check=True)
    # nombre de mots prononcés par temps (approximation par le nombre de mots écrits)
    counts = [len([w for w in speakable(b["text"]).split() if any(ch.isalnum() for ch in w)]) for b in beats]
    total_w = sum(counts)
    scale = len(marks) / max(1, total_w)
    spans, k = [], 0
    for i, c in enumerate(counts):
        a = min(int(round(k * scale)), len(marks) - 1)
        k += c
        b = min(int(round(k * scale)) - 1, len(marks) - 1)
        spans.append((marks[a][0] if i else 0.0, marks[max(a, b)][1]))
    return out, spans


MASTER = "highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=120,loudnorm=I=-15:TP=-1.5"


def _say_edge(text, wav):
    import edge_tts

    mp3 = wav[:-4] + ".mp3"
    voice = os.environ.get("TTS_VOICE", "fr-FR-RemyMultilingualNeural")
    asyncio.run(edge_tts.Communicate(text, voice, rate="-4%").save(mp3))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, wav], check=True)


def narrate(beats, workdir):
    """Synthétise chaque temps puis assemble une piste unique.
    Renvoie (chemin audio, [(début, fin) de chaque temps])."""
    os.makedirs(workdir, exist_ok=True)
    if ENGINE == "edge":
        return _edge_continuous(beats, workdir)
    parts, spans, t = [], [], 0.0
    say = _say_chatterbox if ENGINE == "chatterbox" else _say_pocket
    for i, b in enumerate(beats):
        wav = os.path.join(workdir, f"b{i}.wav")
        say(speakable(b["text"]), wav)
        # normalisation : même format pour tout, léger nettoyage des silences de bord
        norm = os.path.join(workdir, f"b{i}n.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af",
             "silenceremove=start_periods=1:start_threshold=-60dB,areverse,"
             "silenceremove=start_periods=1:start_threshold=-60dB,areverse,"
             "afade=t=in:d=0.02,areverse,afade=t=in:d=0.08,areverse",
             "-ar", "44100", "-ac", "1", norm],
            check=True,
        )
        d = _duration(norm)
        spans.append((t, t + d))
        t += d + GAP
        parts.append(norm)
    lst = os.path.join(workdir, "voix.txt")
    silence = os.path.join(workdir, "gap.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
         "-t", f"{GAP}", silence],
        check=True,
    )
    with open(lst, "w") as f:
        for i, p in enumerate(parts):
            f.write(f"file '{os.path.abspath(p)}'\n")
            if i < len(parts) - 1:
                f.write(f"file '{os.path.abspath(silence)}'\n")
    out = os.path.join(workdir, "voix.wav")
    # légère compression + égalisation pour un rendu « radio », plus doux à l'écoute
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-af", MASTER,
         "-ar", "44100", out],
        check=True,
    )
    return out, spans
