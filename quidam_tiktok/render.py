"""Monte une vidéo verticale 1080x1920 : photo de l'article + cartes texte + voix off gratuite."""
import asyncio
import json
import os
import subprocess
import textwrap

import edge_tts
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 30
VOICE = os.environ.get("TTS_VOICE", "fr-FR-HenriNeural")
RATE = os.environ.get("TTS_RATE", "+8%")

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "..", "fonts")
F_BLACK = os.path.join(FONTS, "Inter-Black.otf")
F_BOLD = os.path.join(FONTS, "Inter-Bold.otf")
F_MED = os.path.join(FONTS, "Inter-Medium.otf")

# Charte provisoire, à caler sur la première vidéo de @quidam.lactu
ACCENT = (230, 30, 45)      # rouge
INK = (255, 255, 255)
PANEL = (12, 12, 14, 215)
BRAND = "QUIDAM L'ACTU"


def font(path, size):
    return ImageFont.truetype(path, size)


def wrap(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=fnt) <= max_w:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_text(draw, text, path, max_w, max_h, start, minimum=40, spacing=1.18):
    size = start
    while size >= minimum:
        fnt = font(path, size)
        lines = wrap(draw, text, fnt, max_w)
        h = len(lines) * size * spacing
        if h <= max_h:
            return fnt, lines, size
        size -= 4
    fnt = font(path, minimum)
    return fnt, wrap(draw, text, fnt, max_w), minimum


def background(photo_path):
    if photo_path and os.path.exists(photo_path):
        img = Image.open(photo_path).convert("RGB")
    else:
        img = Image.new("RGB", (W, H), (25, 25, 30))
    # photo nette en haut (format 4:5 recadré), fond flouté plein écran
    bg = img.copy()
    r = max(W / bg.width, H / bg.height)
    bg = bg.resize((int(bg.width * r) + 1, int(bg.height * r) + 1))
    bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
    bg = bg.filter(ImageFilter.GaussianBlur(28))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.45)

    top_h = 860
    fg = img.copy()
    r = max(W / fg.width, top_h / fg.height)
    fg = fg.resize((int(fg.width * r) + 1, int(fg.height * r) + 1))
    fg = fg.crop(((fg.width - W) // 2, (fg.height - top_h) // 2, (fg.width - W) // 2 + W, (fg.height - top_h) // 2 + top_h))
    bg.paste(fg, (0, 180))
    return bg


def card(base, slide, idx, total):
    img = base.copy().convert("RGBA")
    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)

    # bandeau marque
    d.rectangle([0, 0, W, 180], fill=(10, 10, 12, 255))
    d.rectangle([60, 70, 76, 120], fill=ACCENT + (255,))
    d.text((96, 62), BRAND, font=font(F_BLACK, 52), fill=INK)

    # barre de progression
    seg = (W - 120 - (total - 1) * 10) / total
    for i in range(total):
        x = 60 + i * (seg + 10)
        d.rounded_rectangle([x, 150, x + seg, 158], 4, fill=(ACCENT + (255,)) if i <= idx else (255, 255, 255, 90))

    # panneau texte
    top, bottom = 930, 1580
    d.rounded_rectangle([40, top, W - 40, bottom], 36, fill=PANEL)
    kind, text = slide["kind"], slide["text"]
    label = {"title": "ACTU", "point": "L'ESSENTIEL", "quote": "ILS L'ONT DIT", "cta": "À LIRE"}[kind]
    lf = font(F_BLACK, 34)
    lw = d.textlength(label, font=lf)
    d.rounded_rectangle([90, top + 50, 90 + lw + 44, top + 110], 12, fill=ACCENT + (255,))
    d.text((112, top + 58), label, font=lf, fill=INK)

    path = F_BLACK if kind in ("title", "cta") else F_BOLD
    start = 78 if kind == "title" else 66
    fnt, lines, size = fit_text(d, text, path, W - 260, bottom - top - 190, start)
    y = top + 150
    for line in lines:
        d.text((90, y), line, font=fnt, fill=INK)
        y += int(size * 1.18)

    d.text((90, 1610), "quidam-hebdo.com", font=font(F_MED, 40), fill=(255, 255, 255, 220))
    return Image.alpha_composite(img, over).convert("RGB")


async def _tts(text, path):
    await edge_tts.Communicate(text, VOICE, rate=RATE).save(path)


def duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path]
    )
    return float(json.loads(out)["format"]["duration"])


def render(article, script, photo_path, out_path, workdir):
    os.makedirs(workdir, exist_ok=True)
    base = background(photo_path)
    slides = script["slides"]
    parts = []
    for i, s in enumerate(slides):
        png = os.path.join(workdir, f"s{i}.png")
        mp3 = os.path.join(workdir, f"s{i}.mp3")
        mp4 = os.path.join(workdir, f"s{i}.mp4")
        card(base, s, i, len(slides)).save(png)
        asyncio.run(_tts(s["voice"], mp3))
        dur = duration(mp3) + 0.45
        frames = int(dur * FPS)
        # léger zoom lent (effet Ken Burns) pour éviter une image figée
        vf = (
            f"scale=1188:2112,zoompan=z='min(zoom+0.0006,1.06)':d={frames}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={FPS},format=yuv420p"
        )
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", png, "-i", mp3,
             "-vf", vf, "-af", "apad", "-t", f"{dur:.2f}", "-r", str(FPS),
             "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-c:a", "aac", "-b:a", "160k", "-ar", "44100", mp4],
            check=True,
        )
        parts.append(mp4)
    lst = os.path.join(workdir, "list.txt")
    with open(lst, "w") as f:
        f.writelines(f"file '{os.path.abspath(p)}'\n" for p in parts)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
         "-c", "copy", "-movflags", "+faststart", out_path],
        check=True,
    )
    return out_path
