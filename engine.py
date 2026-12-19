# -*- coding: utf-8 -*-
"""Free Arabic video engine: storyboard -> MP4. No paid service, no API key."""
import os, re, subprocess, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = [
    os.path.join(HERE, "fonts", "NotoNaskhArabic-Bold.ttf"),
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Bold.ttf",
]
FONTS_REG = [
    os.path.join(HERE, "fonts", "NotoSansArabic-Regular.ttf"),
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
]


def _font(cands):
    import glob
    for p in cands:
        if os.path.exists(p):
            return p
    for pat in ("/usr/share/fonts/**/NotoNaskhArabic*Bold*.ttf",
                "/usr/share/fonts/**/NotoSansArabic*Bold*.ttf",
                "/usr/share/fonts/**/NotoNaskhArabic*.ttf",
                "/usr/share/fonts/**/NotoSansArabic*.ttf",
                "/usr/share/fonts/**/*Arabic*.ttf"):
        hits = sorted(glob.glob(pat, recursive=True))
        if hits:
            return hits[0]
    raise RuntimeError("font not found: %s" % cands)


# Fixed visual rules for every image this platform generates:
# women fully covered with hair and neck covered, loose full-length clothing,
# face fully visible, no face covering. The words hijab/niqab/Islamic dress are
# deliberately absent: the image model turns them into a face veil.
STYLE = ("warm cinematic photograph, golden hour light, face fully visible, "
         "hair and neck covered by a soft shawl, modest loose full-length clothing, "
         "no exposed skin except face and hands, no text, no letters, no watermark")
BANNED = re.compile(r"\b(hijab|niqab|burqa|islamic dress|veil)\b", re.I)


def log(msg):
    print(msg, flush=True)


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("cmd failed: %s\n%s" % (" ".join(cmd[:6]), p.stderr[-1500:]))
    return p


def audio_dur(path):
    p = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path])
    return float(p.stdout.strip())


def fetch_image(prompt, out_path, seed, w, h, model="flux"):
    prompt = BANNED.sub("", prompt)
    enc = urllib.parse.quote(prompt + ", " + STYLE)
    url = ("https://image.pollinations.ai/prompt/%s?width=%d&height=%d&model=%s&seed=%d&nologo=true&enhance=false"
           % (enc, w, h, model, seed))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    if data[:2] != b"\xff\xd8":
        raise RuntimeError(data[:200].decode("utf-8", "replace"))
    with open(out_path, "wb") as f:
        f.write(data)


def make_images(scenes, img_dir, size, progress, model="flux"):
    os.makedirs(img_dir, exist_ok=True)
    w, h = size
    for i, s in enumerate(scenes):
        path = os.path.join(img_dir, "scene%d.jpg" % s["id"])
        if os.path.exists(path) and os.path.getsize(path) > 20000:
            continue
        ok = False
        for attempt in range(8):
            try:
                fetch_image(s["image_prompt"], path, seed=1000 + s["id"] * 37, w=w, h=h, model=model)
                ok = True
                break
            except Exception as e:
                m = re.search(r"Retry after (\d+)s", str(e))
                wait = (int(m.group(1)) + 3) if m else 22
                log("image %d retry %d (%s)" % (s["id"], attempt + 1, str(e)[:80]))
                time.sleep(wait)
        if not ok:
            raise RuntimeError("image generation failed for scene %d" % s["id"])
        progress(10 + int(50 * (i + 1) / len(scenes)), "صورة المشهد %d من %d جاهزة" % (i + 1, len(scenes)))


def make_tts(scenes, aud_dir, voice, progress):
    import asyncio, edge_tts
    os.makedirs(aud_dir, exist_ok=True)
    for i, s in enumerate(scenes):
        out = os.path.join(aud_dir, "scene%d.mp3" % s["id"])
        if os.path.exists(out) and os.path.getsize(out) > 2000:
            continue
        done = False
        for attempt in range(12):
            try:
                async def go():
                    await edge_tts.Communicate(s["narration"], voice).save(out)
                asyncio.run(go())
                if os.path.getsize(out) > 2000:
                    done = True
                    break
            except Exception as e:
                log("tts %d retry %d %s" % (s["id"], attempt + 1, type(e).__name__))
                time.sleep(2 + attempt)
        if not done:
            raise RuntimeError("voice generation failed for scene %d" % s["id"])
        progress(62 + int(8 * (i + 1) / len(scenes)), "تعليق صوتي %d من %d" % (i + 1, len(scenes)))


def wrap_rtl(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font, direction="rtl") <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def draw_rtl(im, text, font, y, color, max_w, stroke=1, gap=1.28):
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    lines = wrap_rtl(d, text, font, max_w)
    lh = int(font.size * gap)
    for ln in lines:
        w = d.textlength(ln, font=font, direction="rtl")
        x = (im.width - w) / 2
        d.text((x + 2, y + 4), ln, font=font, fill=(0, 0, 0, 170), direction="rtl")
        d.text((x, y), ln, font=font, fill=color, direction="rtl",
               stroke_width=stroke, stroke_fill=(0, 0, 0, 120))
        y += lh
    return y


def make_overlays(scenes, ov_dir, size, progress):
    from PIL import Image, ImageDraw, ImageFont
    os.makedirs(ov_dir, exist_ok=True)
    W, H = size
    fbold, freg = _font(FONTS), _font(FONTS_REG)
    white, gold, dim = (252, 250, 246, 255), (236, 203, 132, 255), (214, 207, 194, 240)
    for i, s in enumerate(scenes):
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        top = int(H * 0.40)
        for y in range(top, H):
            t = (y - top) / (H - top)
            d.line([(0, y), (W, y)], fill=(6, 8, 12, int(238 * (t ** 1.15))))
        for y in range(0, int(H * 0.15)):
            t = 1 - y / (H * 0.15)
            d.line([(0, y), (W, y)], fill=(6, 8, 12, int(60 * t)))
        is_title = (i == 0)
        hfont = ImageFont.truetype(fbold, 96 if is_title else 60)
        sfont = ImageFont.truetype(freg, 46 if is_title else 38)
        srcfont = ImageFont.truetype(freg, 25)
        max_w = int(W * 0.88)
        blocks = []
        if s.get("headline"):
            blocks.append((s["headline"], hfont, white, 2, 30))
        if s.get("sub"):
            blocks.append((s["sub"], sfont, gold, 1, 16))
        if s.get("source"):
            blocks.append((s["source"], srcfont, dim, 1, 0))
        if not blocks:
            continue
        layout, total = [], 0
        for text, font, color, stroke, gap in blocks:
            lines = wrap_rtl(d, text, font, max_w)
            lh = int(font.size * 1.28)
            layout.append((lines, font, color, stroke, lh))
            total += lh * len(lines) + gap
        total -= blocks[-1][4]
        y = int(H * 0.865) - total
        d.line([(W / 2 - 42, y - 26), (W / 2 + 42, y - 26)], fill=(236, 203, 132, 170), width=2)
        for lines, font, color, stroke, lh in layout:
            for ln in lines:
                w = d.textlength(ln, font=font, direction="rtl")
                x = (W - w) / 2
                d.text((x + 2, y + 4), ln, font=font, fill=(0, 0, 0, 170), direction="rtl")
                d.text((x, y), ln, font=font, fill=color, direction="rtl",
                       stroke_width=stroke, stroke_fill=(0, 0, 0, 120))
                y += lh
            y += 0 if font is srcfont else (30 if font is hfont else 16)
        im.save(os.path.join(ov_dir, "scene%d.png" % s["id"]))
        progress(72 + int(8 * (i + 1) / len(scenes)), "نص المشهد %d" % (i + 1))


def timing_table(scenes, aud_dir, target):
    raw = {s["id"]: audio_dur(os.path.join(aud_dir, "scene%d.mp3" % s["id"])) for s in scenes}
    pad = (target - sum(raw.values())) / len(raw)
    pad = max(0.50, min(1.6, pad))
    out = {}
    for s in scenes:
        d = raw[s["id"]]
        out[s["id"]] = {"audio": round(d, 2), "lead": round(pad * 0.55, 2), "dur": round(d + pad, 2)}
    return out


def make_clips(scenes, img_dir, ov_dir, clip_dir, size, fps, timing, progress):
    os.makedirs(clip_dir, exist_ok=True)
    W, H = size
    for i, s in enumerate(scenes):
        dur = timing[s["id"]]["dur"]
        frames = max(1, int(round(dur * fps)))
        zmax = 1.13
        if i % 2 == 0:
            z = "1+%.4f*on/%d" % (zmax - 1, frames)
        else:
            z = "%.4f-%.4f*on/%d" % (zmax, zmax - 1, frames)
        x = "iw/2-(iw/zoom/2)"
        y = "ih/2-(ih/zoom/2)"
        fc = ("[0:v]crop=iw:ih*0.92:0:0,scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,"
              "zoompan=z='%s':x='%s':y='%s':d=1:s=%dx%d:fps=%d,"
              "unsharp=5:5:0.55:5:5:0.0,eq=saturation=1.06:contrast=1.03[bg];"
              "[bg][1:v]overlay=0:0,fade=t=in:st=0:d=0.40,fade=t=out:st=%.2f:d=0.45,format=yuv420p"
              % (W * 2, H * 2, W * 2, H * 2, z, x, y, W, H, fps, dur - 0.45))
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-loop", "1", "-framerate", str(fps), "-t", "%.3f" % dur, "-i",
             os.path.join(img_dir, "scene%d.jpg" % s["id"]),
             "-loop", "1", "-framerate", str(fps), "-t", "%.3f" % dur, "-i",
             os.path.join(ov_dir, "scene%d.png" % s["id"]),
             "-filter_complex", fc, "-t", "%.3f" % dur, "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
             "-r", str(fps), os.path.join(clip_dir, "scene%d.mp4" % s["id"])])
        progress(80 + int(12 * (i + 1) / len(scenes)), "مشهد %d من %d" % (i + 1, len(scenes)))


def make_final(scenes, clip_dir, aud_dir, out_path, progress):
    total = 0.0
    lst = os.path.join(clip_dir, "list.txt")
    with open(lst, "w") as f:
        for s in scenes:
            f.write("file '%s'\n" % os.path.join(clip_dir, "scene%d.mp4" % s["id"]))
    silent = os.path.join(clip_dir, "video.mp4")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
         "-i", lst, "-c", "copy", silent])

    # narration track
    inputs, filters, mixes = [], [], []
    t = 0.0
    for i, s in enumerate(scenes):
        inputs += ["-i", os.path.join(aud_dir, "scene%d.mp3" % s["id"])]
        delay = int(round((t + s["_lead"]) * 1000))
        filters.append("[%d:a]aresample=48000,adelay=%d|%d,apad=whole_dur=%.3f[n%d]" % (i, delay, delay, s["_total"], i))
        mixes.append("[n%d]" % i)
        t += s["_dur"]
    fc = ";".join(filters) + ";" + "".join(mixes) + \
         "amix=inputs=%d:normalize=0:duration=longest,atrim=0:%.3f,asetpts=N/SR/TB[out]" % (len(mixes), s["_total"])
    narr = os.path.join(aud_dir, "narration.wav")
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + inputs +
        ["-filter_complex", fc, "-map", "[out]", "-ac", "2", narr])

    # soft ambient bed generated locally (no music licensing)
    bed = os.path.join(aud_dir, "bed.wav")
    D = s["_total"] + 1
    bed_fc = ("[0:a][1:a][2:a]amix=inputs=3:normalize=0[m];[m]tremolo=f=0.13:d=0.55[t];"
              "[t]lowpass=f=1100[l];[l]aecho=0.8:0.85:600|1200:0.35|0.22[e];"
              "[e]volume=0.30[v];[v]afade=t=in:st=0:d=1.2[v2];"
              "[v2]afade=t=out:st=%.2f:d=1.6[out]" % (s["_total"] - 1.7))
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "sine=f=220:d=%.3f" % D,
         "-f", "lavfi", "-i", "sine=f=277.18:d=%.3f" % D,
         "-f", "lavfi", "-i", "sine=f=329.63:d=%.3f" % D,
         "-filter_complex", bed_fc, "-map", "[out]", "-ac", "2", bed])

    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-i", silent, "-i", narr, "-i", bed,
         "-filter_complex",
         "[1:a][2:a]amix=inputs=2:duration=first:normalize=0,"
         "loudnorm=I=-16:TP=-1.5:LRA=11,alimiter=limit=0.95[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
         "-b:a", "160k", "-ar", "48000", "-shortest", "-movflags", "+faststart", out_path])
    progress(100, "الفيديو جاهز")


def build(storyboard, workdir, progress=lambda p, m: None):
    """storyboard: {scenes:[{id,narration,headline,sub,source,image_prompt}], target, voice, size, fps}"""
    size = tuple(storyboard.get("size", (720, 1280)))
    fps = storyboard.get("fps", 25)
    scenes = storyboard["scenes"]
    img_dir = os.path.join(workdir, "img")
    aud_dir = os.path.join(workdir, "audio")
    ov_dir = os.path.join(workdir, "ov")
    clip_dir = os.path.join(workdir, "clips")
    for d in (img_dir, aud_dir, ov_dir, clip_dir):
        os.makedirs(d, exist_ok=True)

    progress(5, "جاري توليد الصور")
    make_images(scenes, img_dir, size, progress, model=storyboard.get("model", "flux"))
    progress(61, "جاري توليد التعليق الصوتي")
    make_tts(scenes, aud_dir, storyboard["voice"], progress)
    progress(71, "جاري كتابة النصوص على الشاشة")
    make_overlays(scenes, ov_dir, size, progress)

    timing = timing_table(scenes, aud_dir, storyboard.get("target", 38))
    total = sum(t["dur"] for t in timing.values())
    for s in scenes:
        s["_dur"] = timing[s["id"]]["dur"]
        s["_lead"] = timing[s["id"]]["lead"]
        s["_total"] = round(total, 3)

    progress(80, "جاري تركيب المقاطع")
    make_clips(scenes, img_dir, ov_dir, clip_dir, size, fps, timing, progress)
    progress(93, "جاري التجميع النهائي")
    out = os.path.join(workdir, "video.mp4")
    make_final(scenes, clip_dir, aud_dir, out, progress)
    return out
