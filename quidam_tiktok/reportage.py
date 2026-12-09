"""Montage façon reportage : vraies photos plein écran avec mouvement lent, une seule narration
continue, sous-titres par groupes de mots, titre d'accroche, fondus enchaînés."""
import os
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import tts

W, H = 1080, 1920
FPS = 30
XFADE = 0.45
END_PAD = 2.8
WORDS_PER_CHUNK = 5

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "..", "fonts")
F_BLACK = os.path.join(FONTS, "Inter-Black.otf")
F_BOLD = os.path.join(FONTS, "Inter-Bold.otf")
F_EXTRA = os.path.join(FONTS, "Inter-ExtraBold.otf")

# Direction artistique Quidam L'Actu (reprise de la carte « guide de sorties » et du logo)
NAVY = (20, 28, 43)
BLUE = (74, 163, 226)       # bleu du logo « L'ACTU »
WHITE = (255, 255, 255)
SOFT = (205, 214, 228)
F_ANTON = os.path.join(FONTS, "Anton-Regular.ttf")
LOGO_FILE = os.path.join(HERE, "..", "assets", "logo.png")
SUB_Y = 1230          # centre des sous-titres (au-dessus de la zone des boutons TikTok)
SAFE_W = 860          # largeur utile (évite la colonne d'icônes à droite)
MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
          "septembre", "octobre", "novembre", "décembre"]


def font(path, size):
    return ImageFont.truetype(path, size)


def _cover(img, w, h):
    r = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def still(photo_path, out_path, scale=2):
    """Photo plein cadre 9:16 en double résolution (mouvement plus fluide), recadrée et non
    encadrée ; léger voile bleu nuit en haut et en bas pour la lisibilité."""
    w, h = W * scale, H * scale
    img = Image.open(photo_path).convert("RGB")
    # marge horizontale gardée pour les travellings sur les photos paysage
    frame = _cover(img, int(w * 1.0), h)
    grad = Image.new("L", (1, h))
    for y in range(h):
        top = max(0.0, 1 - y / (h * 0.14)) * 120
        bottom = max(0.0, (y - h * 0.55) / (h * 0.45)) ** 1.6 * 185
        grad.putpixel((0, y), int(min(255, top + bottom)))
    shade = Image.new("RGB", (w, h), NAVY)
    frame = Image.composite(shade, frame, grad.resize((w, h)))
    frame.save(out_path, quality=92)
    return out_path


def motion_clip(still_path, length, idx, out_path):
    frames = max(1, int(round(length * FPS)))
    moves = [
        ("1.0+0.10*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),           # zoom avant
        ("1.10-0.10*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),          # zoom arrière
        ("1.08", "(iw-iw/zoom)*on/{n}", "ih/2-(ih/zoom/2)"),                   # travelling droite
        ("1.08", "(iw-iw/zoom)*(1-on/{n})", "ih/2-(ih/zoom/2)"),               # travelling gauche
    ]
    z, x, y = (m.format(n=frames) for m in moves[idx % len(moves)])
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", still_path,
         "-vf", f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={FPS},format=yuv420p",
         "-frames:v", str(frames), "-c:v", "libx264", "-preset", "medium", "-crf", "18", out_path],
        check=True,
    )
    return out_path


def _wrap(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if not cur or draw.textlength(t, font=fnt) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _logo(size_h):
    """Logo : fichier assets/logo.png s'il est fourni, sinon recomposé (QUIDAM noir, L'ACTU bleu)."""
    if os.path.exists(LOGO_FILE):
        lg = Image.open(LOGO_FILE).convert("RGBA")
        r = size_h / lg.height
        return lg.resize((int(lg.width * r), size_h), Image.LANCZOS)
    f = font(F_ANTON, int(size_h * 0.42))
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    w1, w2 = tmp.textlength("QUIDAM", font=f), tmp.textlength("L’ACTU", font=f)
    pad = int(size_h * 0.12)
    wd = int(max(w1, w2)) + pad * 2
    lg = Image.new("RGBA", (wd, size_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lg)
    d.rounded_rectangle([0, 0, wd, size_h], int(size_h * 0.16), fill=WHITE + (255,))
    d.text((pad, int(size_h * 0.02)), "QUIDAM", font=f, fill=(10, 10, 12))
    d.text((pad, int(size_h * 0.47)), "L’ACTU", font=f, fill=BLUE)
    return lg


def _date_fr(iso):
    try:
        y, m, dd = iso[:10].split("-")
        return f"{int(dd)} {MONTHS[int(m) - 1]} {y}".upper()
    except Exception:
        return ""


def overlay_png(path, chunk, hook=None, meta=None, label=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lg = _logo(120)
    img.alpha_composite(lg, (60, 80))
    if meta:
        d.text((60 + lg.width + 28, 100), meta, font=font(F_BOLD, 30), fill=WHITE + (235,))
        d.text((60 + lg.width + 28, 146), "quidam-hebdo.com", font=font(F_BOLD, 28), fill=BLUE + (255,))
    if hook:
        y = 300
        lf = font(F_BOLD, 34)
        d.text((60, y), (label or "L'ACTU").upper(), font=lf, fill=BLUE + (255,))
        d.rectangle([60, y + 52, 124, y + 58], fill=BLUE + (255,))
        hf = font(F_BLACK, 82)
        y += 90
        for line in _wrap(d, hook, hf, SAFE_W + 40):
            d.text((60 + 3, y + 4), line, font=hf, fill=(0, 0, 0, 120))
            d.text((60, y), line, font=hf, fill=WHITE + (255,))
            y += 96
    if chunk:
        sf = font(F_EXTRA, 62)
        lines = _wrap(d, chunk, sf, SAFE_W)
        y = SUB_Y - len(lines) * 76 // 2
        for line in lines:
            lw = d.textlength(line, font=sf)
            x = (W - 120 - lw) / 2 + 20
            # petite pastille bleu nuit translucide, ajustée au texte (lisible sur fond clair)
            d.rounded_rectangle([x - 22, y - 6, x + lw + 22, y + 72], 18, fill=NAVY + (165,))
            d.text((x, y), line, font=sf, fill=WHITE + (255,))
            y += 76
    img.save(path)
    return path


def endcard_png(path, alpha=255, meta=None, lines=("L'article complet", "sur quidam-hebdo.com")):
    """Carte de fin dans le style des cartes Quidam (fond bleu nuit, logo, rappel du site)."""
    img = Image.new("RGBA", (W, H), NAVY + (alpha,))
    if alpha < 255:
        img.save(path)
        return path
    d = ImageDraw.Draw(img)
    lg = _logo(260)
    img.alpha_composite(lg, ((W - lg.width) // 2, 560))
    d.text((W // 2, 920), lines[0], font=font(F_BLACK, 72), fill=WHITE, anchor="mm")
    d.text((W // 2, 1010), lines[1], font=font(F_BOLD, 52), fill=BLUE, anchor="mm")
    d.rectangle([W // 2 - 32, 1080, W // 2 + 32, 1086], fill=BLUE)
    d.line([120, 1500, W - 120, 1500], fill=(255, 255, 255, 70), width=2)
    d.text((120, 1530), "PRESSE DU LOT-ET-GARONNE  /  AGEN", font=font(F_BOLD, 30), fill=SOFT)
    img.save(path)
    return path


def _chunks(text):
    words = text.split()
    out, cur = [], []
    for w in words:
        cur.append(w)
        # coupe aux ponctuations fortes ou tous les N mots
        if len(cur) >= WORDS_PER_CHUNK or (w[-1:] in ".!?;:" and len(cur) >= 2):
            out.append(" ".join(cur))
            cur = []
    if cur:
        if out and len(cur) <= 2:
            out[-1] += " " + " ".join(cur)
        else:
            out.append(" ".join(cur))
    return out


MUSIC_FILE = os.path.join(HERE, "..", "assets", "music.mp3")
PAD = (
    "0.045*sin(2*PI*110*t)*(0.65+0.35*sin(2*PI*0.06*t))"
    "+0.035*sin(2*PI*164.81*t)*(0.6+0.4*sin(2*PI*0.045*t+1.3))"
    "+0.03*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.08*t+2.1))"
    "+0.02*sin(2*PI*261.63*t)*(0.5+0.5*sin(2*PI*0.05*t+0.4))"
    "+0.018*sin(2*PI*329.63*t)*(0.5+0.5*sin(2*PI*0.09*t+2.8))"
)


def music_bed(total, out):
    """Nappe musicale discrète sous la voix : assets/music.mp3 si fourni (musique libre de droits),
    sinon une nappe d'ambiance générée."""
    if os.path.exists(MUSIC_FILE):
        src = ["-stream_loop", "-1", "-i", MUSIC_FILE]
        af = "volume=0.22"
    else:
        src = ["-f", "lavfi", "-i", f"aevalsrc='{PAD}':s=44100:d={total + 1}"]
        af = "lowpass=f=900,aecho=0.8:0.6:180|370:0.35|0.2,volume=0.9"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *src, "-t", f"{total:.3f}",
         "-af", f"{af},afade=t=in:d=1.2,afade=t=out:st={max(total - 1.5, 0):.3f}:d=1.5",
         "-ar", "44100", "-ac", "2", out],
        check=True,
    )
    return out


def render(item, script, photo_paths, out_path, workdir):
    os.makedirs(workdir, exist_ok=True)
    beats = script["beats"]
    voice, spans = tts.narrate(beats, os.path.join(workdir, "audio"))
    total = spans[-1][1] + END_PAD
    starts = [0.0] + [s for s, _ in spans[1:]]

    # 1. fonds animés, un par temps
    stills = {}
    clips = []
    for i, b in enumerate(beats):
        pi = b["photo"] % len(photo_paths)
        if pi not in stills:
            stills[pi] = still(photo_paths[pi], os.path.join(workdir, f"still{pi}.jpg"))
        end = starts[i + 1] if i + 1 < len(beats) else total
        length = end - starts[i] + (XFADE if i > 0 else 0)
        clips.append(motion_clip(stills[pi], length, i, os.path.join(workdir, f"bg{i}.mp4")))

    # 2. calque texte (marque, accroche, sous-titres) sur toute la durée
    timeline = []  # (png, durée)
    meta = " / ".join(x for x in (_date_fr(item.get("date") or ""), "LOT-ET-GARONNE") if x)
    label = (item.get("categories") or ["L'actu"])[-1] if item.get("source") in ("site", "recap", "sport") else "L'actu"
    blank = overlay_png(os.path.join(workdir, "ov_blank.png"), None, script["hook"], meta, label)
    first = spans[0][0]
    if first > 0.02:
        timeline.append((blank, first))
    n = 0
    for i, b in enumerate(beats):
        st, en = spans[i]
        nxt = spans[i + 1][0] if i + 1 < len(beats) else total
        chunks = _chunks(b["text"])
        weights = [len(c) + 6 for c in chunks]
        acc = st
        for k, c in enumerate(chunks):
            dur = (en - st) * weights[k] / sum(weights)
            if k == len(chunks) - 1:
                dur = (nxt if i + 1 < len(beats) else en + 0.3) - acc
            hook = script["hook"] if i == 0 else None
            png = overlay_png(os.path.join(workdir, f"ov{n}.png"), c, hook, meta, label if hook else None)
            n += 1
            timeline.append((png, max(dur, 0.05)))
            acc += dur
    # carte de fin en fondu
    end_start = spans[-1][1] + 0.3
    steps = 8
    for k in range(1, steps + 1):
        a = int(255 * k / steps)
        p = endcard_png(os.path.join(workdir, f"end{k}.png"), a if k < steps else 255,
                         lines=item.get("endcard") or ("L'article complet", "sur quidam-hebdo.com"))
        timeline.append((p, 0.05 if k < steps else max(total - end_start - 0.05 * (steps - 1), 0.5)))
    lst = os.path.join(workdir, "overlay.txt")
    with open(lst, "w") as f:
        for p, dur in timeline:
            f.write(f"file '{os.path.abspath(p)}'\nduration {dur:.3f}\n")
        f.write(f"file '{os.path.abspath(timeline[-1][0])}'\n")

    # 3. assemblage : fondus entre fonds, calque texte, voix
    inputs = []
    for c in clips:
        inputs += ["-i", c]
    graph, prev = [], "[0:v]"
    for i in range(1, len(clips)):
        graph.append(
            f"{prev}[{i}:v]xfade=transition=fade:duration={XFADE}:offset={max(starts[i] - XFADE, 0.01):.3f}[x{i}]"
        )
        prev = f"[x{i}]"
    ov_idx, a_idx, m_idx = len(clips), len(clips) + 1, len(clips) + 2
    bed = music_bed(total, os.path.join(workdir, "music.wav"))
    graph.append(f"[{ov_idx}:v]format=rgba,fps={FPS}[ov]")
    graph.append(f"{prev}[ov]overlay=0:0:shortest=0:format=auto,format=yuv420p[v]")
    # la musique s'efface automatiquement quand la voix parle (ducking)
    graph.append(f"[{a_idx}:a]apad,atrim=0:{total:.3f},aformat=channel_layouts=stereo,asplit=2[vo][sc]")
    graph.append(f"[{m_idx}:a][sc]sidechaincompress=threshold=0.03:ratio=6:attack=40:release=600[duck]")
    graph.append("[vo][duck]amix=inputs=2:duration=first:normalize=0[a]")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *inputs,
         "-f", "concat", "-safe", "0", "-i", lst, "-i", voice, "-i", bed,
         "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
         "-t", f"{total:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", out_path],
        check=True,
    )
    return out_path
