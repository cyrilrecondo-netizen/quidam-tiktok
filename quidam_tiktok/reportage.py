"""Montage façon reportage : vraies photos plein écran avec mouvement lent, une seule narration
continue, sous-titres par groupes de mots, titre d'accroche, fondus enchaînés."""
import os
import subprocess

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import tts

W, H = 1080, 1920
FPS = 30
XFADE = 0.45
END_PAD = 0.9
WORDS_PER_CHUNK = 5

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "..", "fonts")
F_BLACK = os.path.join(FONTS, "Inter-Black.otf")
F_BOLD = os.path.join(FONTS, "Inter-Bold.otf")
F_EXTRA = os.path.join(FONTS, "Inter-ExtraBold.otf")

ACCENT = (230, 30, 45)
BRAND = "QUIDAM L'ACTU"
SUB_Y = 1250          # centre des sous-titres (au-dessus de la zone des boutons TikTok)
SAFE_W = 860          # largeur utile (évite la colonne d'icônes à droite)


def font(path, size):
    return ImageFont.truetype(path, size)


def _cover(img, w, h):
    r = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def still(photo_path, out_path, scale=2):
    """Image 9:16 en double résolution (mouvement plus fluide)."""
    w, h = W * scale, H * scale
    img = Image.open(photo_path).convert("RGB")
    if img.width / img.height <= 0.8:
        frame = _cover(img, w, h)
    else:
        # photo paysage : nette sur toute la largeur, fond flouté de la même photo
        frame = _cover(img, w, h).filter(ImageFilter.GaussianBlur(40 * scale))
        frame = Image.blend(frame, Image.new("RGB", (w, h), (0, 0, 0)), 0.35)
        r = w / img.width
        fg = img.resize((w, int(img.height * r)), Image.LANCZOS)
        if fg.height > h * 0.62:
            fg = _cover(fg, w, int(h * 0.62))
        frame.paste(fg, (0, int(h * 0.40) - fg.height // 2))
    # dégradé sombre en bas et en haut pour la lisibilité
    grad = Image.new("L", (1, h))
    for y in range(h):
        top = max(0, 1 - y / (h * 0.16)) * 150
        bottom = max(0, (y - h * 0.48) / (h * 0.52)) * 210
        grad.putpixel((0, y), int(min(255, top + bottom)))
    shade = Image.new("RGB", (w, h), (0, 0, 0))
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


def overlay_png(path, chunk, hook=None):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # marque
    bf = font(F_BLACK, 34)
    bw = d.textlength(BRAND, font=bf)
    d.rounded_rectangle([50, 90, 50 + bw + 50, 150], 14, fill=ACCENT + (255,))
    d.text((75, 99), BRAND, font=bf, fill="white")
    # accroche
    if hook:
        hf = font(F_BLACK, 76)
        y = 230
        for line in _wrap(d, hook.upper(), hf, SAFE_W + 60):
            d.text((60, y), line, font=hf, fill="white", stroke_width=5, stroke_fill=(0, 0, 0, 230))
            y += 88
    # sous-titre
    if chunk:
        sf = font(F_EXTRA, 64)
        lines = _wrap(d, chunk, sf, SAFE_W)
        total_h = len(lines) * 78
        y = SUB_Y - total_h // 2
        for line in lines:
            lw = d.textlength(line, font=sf)
            x = (W - 120 - lw) / 2 + 20
            d.text((x, y), line, font=sf, fill="white", stroke_width=6, stroke_fill=(0, 0, 0, 255))
            y += 78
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
    blank = overlay_png(os.path.join(workdir, "ov_blank.png"), None, script["hook"])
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
                dur = nxt - acc
            hook = script["hook"] if i == 0 else None
            png = overlay_png(os.path.join(workdir, f"ov{n}.png"), c, hook)
            n += 1
            timeline.append((png, max(dur, 0.05)))
            acc += dur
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
