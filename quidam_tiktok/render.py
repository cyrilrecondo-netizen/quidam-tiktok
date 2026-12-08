"""Monte une vidéo verticale 1080x1920 : photo de l'article, cartes texte avec
sous-titres animés mot à mot, voix off gratuite (Edge TTS) et fondus entre les cartes."""
import asyncio
import json
import os
import subprocess

import edge_tts
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 30
XFADE = 0.3          # durée du fondu entre deux cartes (s)
TAIL = 0.55          # respiration après chaque phrase (s)
VOICE = os.environ.get("TTS_VOICE", "fr-FR-VivienneMultilingualNeural")
RATE = os.environ.get("TTS_RATE", "-4%")
PITCH = os.environ.get("TTS_PITCH", "+0Hz")

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "..", "fonts")
F_BLACK = os.path.join(FONTS, "Inter-Black.otf")
F_BOLD = os.path.join(FONTS, "Inter-Bold.otf")
F_MED = os.path.join(FONTS, "Inter-Medium.otf")

# Charte provisoire, à caler sur la première vidéo de @quidam.lactu
ACCENT = (230, 30, 45)
INK = (255, 255, 255)
DIM = (255, 255, 255, 120)
PANEL = (12, 12, 14, 215)
BRAND = "QUIDAM L'ACTU"
LABELS = {"title": "ACTU", "point": "L'ESSENTIEL", "quote": "ILS L'ONT DIT", "cta": "À LIRE"}

PANEL_TOP, PANEL_BOTTOM = 930, 1580
TEXT_X, TEXT_MAX_W = 90, W - 260


def font(path, size):
    return ImageFont.truetype(path, size)


def wrap_words(draw, words, fnt, max_w):
    lines, cur = [], []
    for w in words:
        test = " ".join(cur + [w])
        if not cur or draw.textlength(test, font=fnt) <= max_w:
            cur.append(w)
        else:
            lines.append(cur)
            cur = [w]
    if cur:
        lines.append(cur)
    return lines


def fit(draw, words, path, max_w, max_h, start, minimum=40, spacing=1.18):
    size = start
    while size > minimum:
        fnt = font(path, size)
        lines = wrap_words(draw, words, fnt, max_w)
        if len(lines) * size * spacing <= max_h:
            return fnt, lines, size
        size -= 4
    fnt = font(path, minimum)
    return fnt, wrap_words(draw, words, fnt, max_w), minimum


def _cover(img, w, h):
    r = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1))
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def background(photo_path):
    if photo_path and os.path.exists(photo_path):
        img = Image.open(photo_path).convert("RGB")
    else:
        img = Image.new("RGB", (W, H), (25, 25, 30))
    bg = _cover(img, W, H).filter(ImageFilter.GaussianBlur(28))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.45)
    bg.paste(_cover(img, W, 860), (0, 180))
    return bg


def chrome(base, idx, total, kind):
    """Carte sans le texte principal : bandeau, progression, panneau, étiquette."""
    img = base.copy().convert("RGBA")
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    d.rectangle([0, 0, W, 180], fill=(10, 10, 12, 255))
    d.rectangle([60, 70, 76, 120], fill=ACCENT + (255,))
    d.text((96, 62), BRAND, font=font(F_BLACK, 52), fill=INK)
    seg = (W - 120 - (total - 1) * 10) / total
    for i in range(total):
        x = 60 + i * (seg + 10)
        d.rounded_rectangle([x, 150, x + seg, 158], 4, fill=(ACCENT + (255,)) if i <= idx else (255, 255, 255, 90))
    d.rounded_rectangle([40, PANEL_TOP, W - 40, PANEL_BOTTOM], 36, fill=PANEL)
    label = LABELS[kind]
    lf = font(F_BLACK, 34)
    lw = d.textlength(label, font=lf)
    d.rounded_rectangle([90, PANEL_TOP + 50, 90 + lw + 44, PANEL_TOP + 110], 12, fill=ACCENT + (255,))
    d.text((112, PANEL_TOP + 58), label, font=lf, fill=INK)
    d.text((90, 1610), "quidam-hebdo.com", font=font(F_MED, 40), fill=(255, 255, 255, 220))
    return Image.alpha_composite(img, over)


def text_frame(chrome_img, layout, spoken):
    """Mots déjà prononcés en blanc, mot en cours en rouge, la suite estompée.
    spoken = index du mot en cours (-1 : rien encore ; >= nb mots : tout en blanc)."""
    fnt, lines, size = layout
    img = chrome_img.copy()
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    y, k = PANEL_TOP + 150, 0
    space = d.textlength(" ", font=fnt)
    for line in lines:
        x = TEXT_X
        for w in line:
            fill = INK + (255,) if k < spoken else (ACCENT + (255,) if k == spoken else DIM)
            d.text((x, y), w, font=fnt, fill=fill)
            x += d.textlength(w, font=fnt) + space
            k += 1
        y += int(size * 1.18)
    return Image.alpha_composite(img, over).convert("RGB")


async def _tts(text, mp3):
    """Synthèse + horodatage de chaque mot (en secondes)."""
    com = edge_tts.Communicate(text, VOICE, rate=RATE, pitch=PITCH, boundary="WordBoundary")
    marks = []
    with open(mp3, "wb") as f:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                marks.append((chunk["offset"] / 1e7, chunk["text"]))
    return marks


def duration(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path])
    return float(json.loads(out)["format"]["duration"])


def _norm(w):
    return "".join(c for c in w.lower() if c.isalnum())


def word_times(words, marks):
    """Associe à chaque mot affiché l'instant où la voix le prononce."""
    times, j, last = [], 0, 0.0
    for w in words:
        nw = _norm(w)
        found = None
        if nw:
            for k in range(j, min(j + 9, len(marks))):
                nm = _norm(marks[k][1])
                if nm and (nm in nw or nw in nm):
                    found = k
                    break
        if found is not None:
            last = marks[found][0]
            j = found + 1
        times.append(last)
    return times


def slide_clip(base, slide, idx, total, workdir):
    mp3 = os.path.join(workdir, f"s{idx}.mp3")
    marks = asyncio.run(_tts(slide["voice"], mp3))
    dur = duration(mp3) + TAIL
    ch = chrome(base, idx, total, slide["kind"])
    words = slide["text"].split()
    path = F_BLACK if slide["kind"] in ("title", "cta") else F_BOLD
    layout = fit(ImageDraw.Draw(ch), words, path, TEXT_MAX_W, PANEL_BOTTOM - PANEL_TOP - 190,
                 78 if slide["kind"] == "title" else 66)
    karaoke = slide["kind"] != "cta" and len(marks) >= len(words) * 0.6

    # suite d'images (index du mot en cours, durée)
    if karaoke:
        times = [min(t, dur) for t in word_times(words, marks)]
        frames = [(-1, max(times[0], 0.04))]
        for k in range(len(words)):
            end = times[k + 1] if k + 1 < len(words) else min(times[k] + 0.35, dur)
            frames.append((k, max(end - times[k], 0.04)))
        used = sum(s for _, s in frames)
        frames.append((len(words), max(dur - used, 0.1)))
    else:
        frames = [(len(words), dur)]

    lst = os.path.join(workdir, f"s{idx}.txt")
    cache = {}
    with open(lst, "w") as f:
        for spoken, secs in frames:
            if spoken not in cache:
                png = os.path.join(workdir, f"s{idx}_{spoken + 1}.png")
                text_frame(ch, layout, spoken).save(png)
                cache[spoken] = png
            f.write(f"file '{os.path.abspath(cache[spoken])}'\nduration {secs:.3f}\n")
        f.write(f"file '{os.path.abspath(cache[frames[-1][0]])}'\n")

    mp4 = os.path.join(workdir, f"s{idx}.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-i", mp3,
         "-vf", f"fps={FPS},format=yuv420p", "-af", "apad", "-t", f"{dur:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19",
         "-c:a", "aac", "-b:a", "160k", "-ar", "44100", mp4],
        check=True,
    )
    return mp4, dur


def _frames_for(words, times, start, end):
    """Images d'une carte entre start et end (temps absolus) : liste (mot en cours, durée)."""
    frames = [(-1, max(times[0] - start, 0.04))] if words else []
    for k in range(len(words)):
        nxt = times[k + 1] if k + 1 < len(words) else min(times[k] + 0.4, end)
        frames.append((k, max(nxt - times[k], 0.04)))
    used = sum(x for _, x in frames)
    frames.append((len(words), max(end - start - used, 0.05)))
    return frames


def render(article, script, photo_path, out_path, workdir):
    """Une seule voix off continue (un seul passage de synthèse, intonation naturelle),
    les cartes s'enchaînent en fondu au rythme de la narration."""
    os.makedirs(workdir, exist_ok=True)
    base = background(photo_path)
    slides = script["slides"]
    mp3 = os.path.join(workdir, "voix.mp3")
    narration = " ".join(s["voice"] for s in slides)
    marks = asyncio.run(_tts(narration, mp3))
    total = duration(mp3) + 0.8

    # instant de début de chaque carte = premier mot de sa phrase dans la voix
    starts, per_slide, j = [], [], 0
    for s in slides:
        vwords = s["voice"].split()
        j0 = j
        times = []
        for w in vwords:
            nw = _norm(w)
            for k in range(j, min(j + 5, len(marks))):
                nm = _norm(marks[k][1])
                if nw and nm and (nm in nw or nw in nm):
                    j = k + 1
                    break
        starts.append(marks[j0][0] if j0 < len(marks) else (starts[-1] + 1 if starts else 0))
        per_slide.append((j0, j))
    starts[0] = 0.0

    clips = []
    for i, s in enumerate(slides):
        st = starts[i]
        en = starts[i + 1] if i + 1 < len(slides) else total
        ch = chrome(base, i, len(slides), s["kind"])
        words = s["text"].split()
        path = F_BLACK if s["kind"] in ("title", "cta") else F_BOLD
        layout = fit(ImageDraw.Draw(ch), words, path, TEXT_MAX_W, PANEL_BOTTOM - PANEL_TOP - 190,
                     78 if s["kind"] == "title" else 66)
        j0, j1 = per_slide[i]
        local = marks[j0:j1]
        if s["kind"] != "cta" and len(local) >= len(words) * 0.6:
            times = [min(max(t, st), en) for t in word_times(words, local)]
            frames = _frames_for(words, times, st, en)
        else:
            frames = [(len(words), en - st)]
        # chaque carte (sauf la dernière) déborde de XFADE pour le fondu
        if i + 1 < len(slides):
            k, d = frames[-1]
            frames[-1] = (k, d + XFADE)
        lst = os.path.join(workdir, f"s{i}.txt")
        cache = {}
        with open(lst, "w") as f:
            for spoken, secs in frames:
                if spoken not in cache:
                    png = os.path.join(workdir, f"s{i}_{spoken + 1}.png")
                    text_frame(ch, layout, spoken).save(png)
                    cache[spoken] = png
                f.write(f"file '{os.path.abspath(cache[spoken])}'\nduration {secs:.3f}\n")
            f.write(f"file '{os.path.abspath(cache[frames[-1][0]])}'\n")
        length = sum(x for _, x in frames)
        mp4 = os.path.join(workdir, f"s{i}.mp4")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
             "-vf", f"fps={FPS},format=yuv420p", "-t", f"{length:.3f}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "19", mp4],
            check=True,
        )
        clips.append(mp4)

    inputs, vf, prev = [], [], "[0:v]"
    for p in clips:
        inputs += ["-i", p]
    for i in range(1, len(clips)):
        out = f"[v{i}]"
        vf.append(f"{prev}[{i}:v]xfade=transition=fade:duration={XFADE}:offset={starts[i]:.3f}{out}")
        prev = out
    graph = ";".join(vf) if vf else "[0:v]null[vout]"
    vmap = prev if vf else "[vout]"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-i", mp3, "-filter_complex", graph,
         "-map", vmap, "-map", f"{len(clips)}:a", "-af", "apad", "-t", f"{total:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out_path],
        check=True,
    )
    return out_path


SAMPLE_VOICES = [
    ("fr-FR-VivienneMultilingualNeural", "-4%"),
    ("fr-FR-RemyMultilingualNeural", "-4%"),
    ("fr-FR-DeniseNeural", "-6%"),
    ("fr-FR-EloiseNeural", "-6%"),
    ("fr-FR-HenriNeural", "+8%"),
]
SAMPLE_TEXT = (
    "Bonsoir à tous. Ce samedi, les joueurs du SUA vous donnent rendez-vous place Foch "
    "pour une séance de dédicaces. Une belle occasion de rencontrer l'équipe avant le match. "
    "Retrouvez tous les détails sur quidam hebdo point com."
)


def voice_samples(out_dir):
    global VOICE, RATE
    os.makedirs(out_dir, exist_ok=True)
    for i, (voice, rate) in enumerate(SAMPLE_VOICES, 1):
        VOICE, RATE = voice, rate
        name = voice.replace("fr-FR-", "").replace("MultilingualNeural", "").replace("Neural", "")
        asyncio.run(_tts(SAMPLE_TEXT, os.path.join(out_dir, f"voix-{i}-{name}.mp3")))
