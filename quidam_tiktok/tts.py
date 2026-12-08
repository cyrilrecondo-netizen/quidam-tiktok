"""Voix off. Par défaut Kyutai Pocket TTS (voix française « estelle », gratuite, usage commercial
autorisé). Si voices/quidam.wav existe (enregistrement d'une voix consentante), elle est clonée.
TTS_ENGINE=edge pour revenir à la voix Microsoft Edge."""
import asyncio
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
CUSTOM_VOICE = os.path.join(HERE, "..", "voices", "quidam.wav")
ENGINE = os.environ.get("TTS_ENGINE", "pocket")
GAP = 0.32  # respiration entre deux phrases (s)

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
    audio = model.generate_audio(state, text)
    scipy.io.wavfile.write(wav, model.sample_rate, audio.numpy())


def _say_edge(text, wav):
    import edge_tts

    mp3 = wav[:-4] + ".mp3"
    voice = os.environ.get("TTS_VOICE", "fr-FR-VivienneMultilingualNeural")
    asyncio.run(edge_tts.Communicate(text, voice, rate="-4%").save(mp3))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, wav], check=True)


def narrate(beats, workdir):
    """Synthétise chaque temps puis assemble une piste unique.
    Renvoie (chemin audio, [(début, fin) de chaque temps])."""
    os.makedirs(workdir, exist_ok=True)
    parts, spans, t = [], [], 0.0
    say = _say_edge if ENGINE == "edge" else _say_pocket
    for i, b in enumerate(beats):
        wav = os.path.join(workdir, f"b{i}.wav")
        say(b["text"], wav)
        # normalisation : même format pour tout, léger nettoyage des silences de bord
        norm = os.path.join(workdir, f"b{i}n.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-af",
             "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
             "silenceremove=start_periods=1:start_threshold=-45dB,areverse",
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
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-af",
         "highpass=f=70,acompressor=threshold=-20dB:ratio=3:attack=5:release=120,loudnorm=I=-15:TP=-1.5",
         "-ar", "44100", out],
        check=True,
    )
    return out, spans
