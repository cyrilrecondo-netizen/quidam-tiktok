"""Banc d'essai des voix : chaque variante lit le même texte, puis Whisper retranscrit l'audio
et on mesure le taux de mots mal prononcés ou avalés (WER) et le débit.
  python -m quidam_tiktok.voice_lab  -> out/voice-lab/*.mp3 + rapport.md
"""
import asyncio
import json
import os
import re
import subprocess
import unicodedata

TEXT = [
    "« C'est un match perdu. »",
    "La centrale de Golfech n'accueillera pas de nouveaux réacteurs EPR2.",
    "Le président de la République a finalement tranché en faveur de la Gironde, et du site de Blaye.",
    "Pour Frédéric Péchavy, président de la CCI de Lot-et-Garonne, le poids politique a fait pencher la balance.",
    "Près de la moitié des salariés de la centrale habitent pourtant dans l'Agenais.",
    "Retrouvez son analyse complète sur Quidam.",
]
OUT = "out/voice-lab"


def edge(voice, rate, pitch="+0Hz"):
    def run(sentences, wav):
        import edge_tts

        mp3 = wav[:-4] + ".src.mp3"
        text = " ".join(sentences)
        asyncio.run(edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(mp3))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ar", "44100", "-ac", "1", wav], check=True)
    return run


def _join(parts, wav, gap=0.28):
    """Assemble des phrases avec une courte respiration et des fondus (aucun silence sec)."""
    lst = wav + ".txt"
    silence = wav + ".gap.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                    "-t", str(gap), silence], check=True)
    with open(lst, "w") as f:
        for i, p in enumerate(parts):
            f.write(f"file '{os.path.abspath(p)}'\n")
            if i < len(parts) - 1:
                f.write(f"file '{os.path.abspath(silence)}'\n")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                    "-ar", "44100", "-ac", "1", wav], check=True)


def _clean(src, dst):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af",
                    "silenceremove=start_periods=1:start_threshold=-60dB,areverse,"
                    "silenceremove=start_periods=1:start_threshold=-60dB,areverse,"
                    "afade=t=in:d=0.02,areverse,afade=t=in:d=0.06,areverse",
                    "-ar", "44100", "-ac", "1", dst], check=True)


_pocket = {}


def pocket(max_tokens):
    def run(sentences, wav):
        import scipy.io.wavfile
        from pocket_tts import TTSModel

        if "m" not in _pocket:
            _pocket["m"] = TTSModel.load_model(language="french")
            _pocket["s"] = _pocket["m"].get_state_for_audio_prompt("estelle")
        m, s = _pocket["m"], _pocket["s"]
        parts = []
        for i, t in enumerate(sentences):
            raw = f"{wav}.{i}.raw.wav"
            scipy.io.wavfile.write(raw, m.sample_rate, m.generate_audio(s, t, max_tokens=max_tokens).numpy())
            _clean(raw, f"{wav}.{i}.wav")
            parts.append(f"{wav}.{i}.wav")
        _join(parts, wav)
    return run


_cb = {}


def chatterbox(cfg, exag):
    def run(sentences, wav):
        import torchaudio
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        if "m" not in _cb:
            _cb["m"] = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
        m = _cb["m"]
        parts = []
        for i, t in enumerate(sentences):
            raw = f"{wav}.{i}.raw.wav"
            torchaudio.save(raw, m.generate(t, language_id="fr", cfg_weight=cfg, exaggeration=exag), m.sr)
            _clean(raw, f"{wav}.{i}.wav")
            parts.append(f"{wav}.{i}.wav")
        _join(parts, wav)
    return run


def variants(group):
    if group == "edge":
        return {
            "edge-vivienne-lent": edge("fr-FR-VivienneMultilingualNeural", "-10%"),
            "edge-vivienne": edge("fr-FR-VivienneMultilingualNeural", "-4%"),
            "edge-denise-lent": edge("fr-FR-DeniseNeural", "-10%"),
            "edge-remy-lent": edge("fr-FR-RemyMultilingualNeural", "-10%"),
            "edge-henri-lent": edge("fr-FR-HenriNeural", "-8%"),
            "edge-eloise-lent": edge("fr-FR-EloiseNeural", "-10%"),
        }
    if group == "pocket":
        return {"pocket-estelle-phrase": pocket(50), "pocket-estelle-long": pocket(160)}
    return {"chatterbox-pose": chatterbox(0.5, 0.35)}


def _norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.replace("’", "'").replace("epr2", "epr 2").replace("epr deux", "epr 2")
    return re.findall(r"[a-z0-9]+", s)


def wer(ref, hyp):
    r, h = _norm(ref), _norm(hyp)
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    return d[-1][-1] / max(1, len(r))


def main():
    group = os.environ.get("LAB_GROUP", "edge")
    os.makedirs(OUT, exist_ok=True)
    from faster_whisper import WhisperModel

    asr = WhisperModel(os.environ.get("WHISPER_MODEL", "medium"), device="cpu", compute_type="int8")
    ref = " ".join(TEXT)
    results = {}
    for name, fn in variants(group).items():
        wav = os.path.join(OUT, f"{name}.wav")
        try:
            fn(TEXT, wav)
        except Exception as e:  # une variante qui échoue ne bloque pas les autres
            print(f"ÉCHEC {name}: {e}")
            continue
        segs, _ = asr.transcribe(wav, language="fr", beam_size=5, condition_on_previous_text=False)
        hyp = " ".join(s.text.strip() for s in segs)
        dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                             "-of", "csv=p=0", wav]).strip())
        results[name] = {"wer": round(wer(ref, hyp), 3), "mots_min": round(len(_norm(ref)) / dur * 60),
                         "duree": round(dur, 1), "transcription": hyp}
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-b:a", "128k",
                        os.path.join(OUT, f"{name}.mp3")], check=True)
        for f in os.listdir(OUT):
            if f.startswith(name) and not f.endswith(".mp3"):
                os.remove(os.path.join(OUT, f))
        print(name, results[name])
    with open(os.path.join(OUT, f"resultats-{group}.json"), "w") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
