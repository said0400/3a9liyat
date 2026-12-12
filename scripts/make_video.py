import os, random, subprocess, sys
from PIL import Image
import common as c

W, H, FPS, OUTRO, AUDIO_BR = 1080, 1920, 30, 3, 96_000
DURATIONS = {3: 10, 4: 12, 5: 13}
KEYS = ["عنوان الفيديو"] + [f"علامة{i}" for i in range(1, 6)]
AUDIO_EXT = {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".oga", ".opus", ".flac", ".wma",
             ".aiff", ".aif", ".amr", ".ac3", ".mka", ".mp4", ".webm"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}


def render_layers(row, signs):
    title = row.get("عنوان الفيديو") or row.get("عنوان النشر")
    if not title:
        raise c.RowError("عنوان الفيديو فارغ")
    font, pal = c.random_font(), c.palette()
    floor = int(c.CONFIG.get("min_sign_font_px", 38))  # لا ينزل خط العلامات عنه أبدا
    items = [(title, 78, pal["accent"], 40)] + [(f"{i}. {s}", 58, pal["text"], floor) for i, s in enumerate(signs, 1)]
    # هوامش جانبية 150، ومن الارتفاع 170 إلى 1620 لتفادي واجهة ريلز وتيك توك
    blocks, total = c.layout(items, font, 780, 1450)
    # قريب من المنتصف، ويملأ المساحة العلوية والسفلية إذا طال النص
    y = max(170, min((H - total) // 2 - 30 + random.randint(-25, 25), 1620 - total))
    c.OUT.mkdir(exist_ok=True)
    paths = []
    for i, block in enumerate(blocks):
        img = Image.new("RGBA", (W, H))
        c.draw_block(img, block, W // 2, y, pal["box"])
        y += block[4] + 20
        paths.append(c.OUT / f"layer{i}.png")
        img.save(paths[-1])
    outro = [(row.get("نص الختام") or "أيها تنقصك؟ أعد المشاهدة", 82, pal["accent"])]
    if c.CONFIG.get("page_name"):
        outro.append((c.CONFIG["page_name"], 44, pal["text"]))
    blocks, total = c.layout(outro, font, 780, 900)
    img, y = Image.new("RGBA", (W, H)), (H - total) // 2 - 40
    for block in blocks:
        c.draw_block(img, block, W // 2, y, pal["box"])
        y += block[4] + 28
    paths.append(c.OUT / "outro.png")
    img.save(paths[-1])
    return paths


def animate(start, end):
    d = 0.45
    left = f"max(0,1-(t-{start})/{d})" if start else "0"
    x, y = random.choice([(f"-200*{left}", "0"), (f"200*{left}", "0"), ("0", f"120*{left}"), ("0", "0")])
    fades = f"fade=t=in:st={start}:d={d}:alpha=1," if start else ""
    if end:
        fades += f"fade=t=out:st={end - 0.3}:d=0.3:alpha=1,"
    return fades, x, y


def background(safe, query, total):
    """يرجع (المعرف، وسائط الإدخال، السرعة). الفيديو الطويل يُسرَّع ويُقص، والقصير يُبطَّأ ويُكرَّر."""
    if safe:
        mid, path = "fallback", c.gradient(W, H, c.OUT / "bg_fallback.jpg")
    else:
        mid, path = c.fetch_media("video", query)
    if path.suffix.lower() in (".jpg", ".jpeg", ".png"):
        return mid, ["-loop", "1", "-framerate", str(FPS), "-t", str(total), "-i", str(path)], 1.0
    dur = c.duration_of(c.probe(path))
    ratio = dur / total
    speed = min(1.5, max(0.75, ratio))
    if ratio > 1.5:
        pre = ["-ss", f"{random.uniform(0, max(0.0, dur - total * speed - 0.2)):.2f}"]
    else:
        pre = ["-stream_loop", "-1"]
    return mid, [*pre, "-i", str(path)], speed


def make_tint():
    """طبقة لون: أحمر أو أزرق أو الاثنان ممزوجان بتدرج ناعم في الوسط دون أي خط فاصل."""
    mode = c.CONFIG.get("tint_mode", "random")
    if mode not in ("red", "blue", "blend"):
        mode = random.choice(["red", "blue", "blend"])
    red, blue = (192, 21, 47), (21, 70, 192)
    top, bottom = {"red": (red, red), "blue": (blue, blue)}.get(mode, random.choice([(red, blue), (blue, red)]))
    col = Image.new("RGB", (1, H))
    for y in range(H):
        u = min(1.0, max(0.0, (y / (H - 1) - 0.15) / 0.7))
        m = u * u * (3 - 2 * u)  # انتقال ناعم يبدأ عند 15% وينتهي عند 85% من الارتفاع
        col.putpixel((0, y), tuple(round(a + (b - a) * m) for a, b in zip(top, bottom)))
    img = col.resize((W, H), Image.NEAREST).convert("RGBA")
    img.putalpha(int(255 * c.CONFIG["tint_strength"]))
    c.OUT.mkdir(exist_ok=True)
    path = c.OUT / "tint.png"
    img.save(path)
    return path


def motion(total, speed):
    n = int(total * FPS)
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    z, x, y = random.choice([
        (f"1+0.14*on/{n}", cx, cy),            # تقريب
        (f"1.14-0.14*on/{n}", cx, cy),         # تبعيد
        ("1.14", f"(iw-iw/zoom)*on/{n}", cy),  # تحريك أفقي
        ("1.14", cx, f"(ih-ih/zoom)*on/{n}"),  # تحريك عمودي
    ])
    return (f"setpts=(PTS-STARTPTS)/{speed:.3f},fps={FPS},"
            f"scale=1620:2880:force_original_aspect_ratio=increase,crop=1620:2880,"
            f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={FPS},"
            f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.22:t=fill,setsar=1")


def pick_music():
    """موسيقى عشوائية دون تكرار حتى تنتهي كل الملفات ثم تبدأ الدورة من جديد."""
    folder = c.ROOT / "assets" / "music"
    valid = []
    for p in sorted(folder.rglob("*")):
        if p.is_file() and p.suffix.lower() in AUDIO_EXT:
            info = c.probe(p)
            if c.has_stream(info, "audio"):
                valid.append((p.relative_to(folder).as_posix(), p, c.duration_of(info)))
            else:
                c.warn(f"ملف موسيقى غير صالح تم تخطيه: {p.name}")
    if not valid:
        return None
    used = set(c.history("video")["music"])
    pool = [v for v in valid if v[0] not in used]
    reset = not pool
    return (*random.choice(pool or valid), reset)


def pick_overlay():
    files = [p for p in (c.ROOT / "assets" / "overlays").rglob("*") if p.suffix.lower() in VIDEO_EXT]
    random.shuffle(files)
    return next((p for p in files if c.has_stream(c.probe(p), "video")), None)


def compress(raw, final, total):
    """ضغط بمرورين إلى أقل من الحد، وإن لزم تصغير الأبعاد."""
    limit = int(c.CONFIG["max_video_bytes"])
    target = limit * 0.88
    for attempt in range(6):
        vb = max(250_000, int((target * 8 / total - AUDIO_BR) * 0.95))
        vf = ["-vf", "scale=720:1280:flags=lanczos"] if attempt >= 3 else []
        log = str(c.OUT / "pass")
        base = ["ffmpeg", "-y", "-v", "error", "-i", str(raw), *vf, "-c:v", "libx264", "-preset", "medium",
                "-b:v", str(vb), "-pix_fmt", "yuv420p", "-r", str(FPS)]
        subprocess.run([*base, "-pass", "1", "-passlogfile", log, "-an", "-f", "null", os.devnull],
                       check=True, timeout=900)
        subprocess.run([*base, "-maxrate", str(int(vb * 1.25)), "-bufsize", str(vb * 2), "-pass", "2",
                        "-passlogfile", log, "-c:a", "aac", "-b:a", "96k", "-ar", "44100",
                        "-movflags", "+faststart", str(final)], check=True, timeout=900)
        size = final.stat().st_size
        print(f"ضغط {attempt + 1}: {size / 1e6:.2f} MB")
        if size < limit:
            return
        target *= min(0.9, limit * 0.85 / size)
    raise RuntimeError("تعذر ضغط الفيديو تحت الحد المسموح")


def verify(path, total):
    limit = int(c.CONFIG["max_video_bytes"])
    info = c.probe(path)
    if not info:
        return ["الملف غير صالح"]
    problems = []
    if path.stat().st_size >= limit:
        problems.append(f"الحجم {path.stat().st_size} أكبر من الحد {limit}")
    video = [s for s in info["streams"] if s["codec_type"] == "video"]
    if not video or video[0].get("codec_name") != "h264":
        problems.append("لا يوجد مسار فيديو h264")
    if not c.has_stream(info, "audio"):
        problems.append("لا يوجد مسار صوت")
    dur = c.duration_of(info)
    if abs(dur - total) > 0.7 or not 9.5 <= dur <= 13.5:
        problems.append(f"المدة {dur:.1f} ثانية غير صحيحة")
    return problems


def build(row, key, signs, layers, safe):
    total = DURATIONS[len(signs)]
    switch = total - OUTRO
    mid, inputs, speed = background(safe, row.get("كلمات البحث"), total)
    inputs += ["-loop", "1", "-framerate", str(FPS), "-t", str(total), "-i", str(make_tint())]
    filters = [f"[0:v]{motion(total, speed)}[bg]", "[1:v]format=rgba[tint]", "[bg][tint]overlay[base]"]
    n, last = 2, "base"

    overlay = None if safe else pick_overlay()
    if overlay:
        inputs += ["-stream_loop", "-1", "-i", str(overlay)]
        filters.append(f"[{n}:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,"
                       f"crop={W}:{H},setsar=1,format=rgba,"
                       f"colorchannelmixer=aa={c.CONFIG['video_overlay_opacity']}[ov]")
        filters.append(f"[{last}][ov]overlay=shortest=0[mix]")
        last, n = "mix", n + 1

    step = (switch - 0.6) / (len(signs) + 0.5)
    times = [(0, switch)] + [(round(0.6 + i * step, 2), switch) for i in range(len(signs))] + [(switch, None)]
    for path, (start, end) in zip(layers, times):
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", str(total), "-i", str(path)]
        fades, x, y = animate(start, end)
        filters.append(f"[{n}:v]format=rgba,{fades}null[l{n}]")
        filters.append(f"[{last}][l{n}]overlay=x='{x}':y='{y}'[v{n}]")
        last, n = f"v{n}", n + 1

    music = None if safe else pick_music()
    if music:
        name, path, dur, _ = music
        if dur > total + 2:
            inputs += ["-ss", f"{random.uniform(0, dur - total - 0.5):.2f}", "-i", str(path)]
        else:
            inputs += ["-stream_loop", "-1", "-i", str(path)]
        filters.append(f"[{n}:a]aresample=44100,aformat=channel_layouts=stereo,"
                       f"volume={c.CONFIG['music_volume']},afade=t=in:d=0.3,"
                       f"afade=t=out:st={total - 0.8}:d=0.8[a]")
        amap = "[a]"
    else:
        inputs += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
        amap = f"{n}:a"

    raw, final = c.OUT / "raw.mp4", c.OUT / "video.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters),
                    "-map", f"[{last}]", "-map", amap, "-t", str(total), "-r", str(FPS),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", str(raw)], check=True, timeout=900)
    compress(raw, final, total)
    problems = verify(final, total)
    if problems:
        raise RuntimeError("فشل التحقق: " + " | ".join(problems))
    raw.unlink(missing_ok=True)
    print(f"✔ تم التحقق: {final.stat().st_size / 1e6:.2f} MB، {total} ثانية")
    return dict(kind="video", file=str(final), key=key, media=mid,
                music=music[0] if music else "", music_reset=bool(music and music[3]),
                title=(row.get("عنوان النشر") if len(row.get("عنوان النشر", "")) <= 100 else "") or row["عنوان الفيديو"],
                description=row.get("الوصف") or row.get("عنوان النشر", ""))


def main():
    rows = c.candidates("video", KEYS)
    if not rows:
        c.warn("لا توجد صفوف متاحة: كل الصفوف بلغت الحد الأقصى. أضف صفوفا جديدة إلى data/videos.csv")
        return 0
    technical_failure = False
    for row, key in rows[:6]:
        signs = [c.strip_number(row[k]) for k in KEYS[1:] if row.get(k)]
        if len(signs) not in DURATIONS:
            c.warn(f"تخطيت صفا: عدد العلامات {len(signs)} (المطلوب 3 إلى 5)")
            continue
        try:
            layers = render_layers(row, signs)
        except c.RowError as e:
            c.warn(f"تخطيت صفا: {e}")
            continue
        for safe in (False, False, True):
            try:
                c.save_result(**build(row, key, signs, layers, safe))
                return 0
            except Exception as e:
                technical_failure = True
                c.warn(f"محاولة {'آمنة' if safe else 'عادية'} فشلت: {type(e).__name__}: {str(e)[:300]}")
    return 1 if technical_failure else 0


if __name__ == "__main__":
    sys.exit(main())
