import random, sys
from PIL import Image, ImageDraw, ImageOps
import common as c

W, H = 1080, 1350
# (خلفية لافتة، لون النص فوقها)
VIVID = [((255, 214, 10), (20, 20, 20)), ((255, 87, 87), (255, 255, 255)), ((0, 224, 255), (10, 10, 10)),
         ((190, 255, 0), (10, 10, 10)), ((255, 61, 160), (255, 255, 255)), ((255, 140, 0), (10, 10, 10)),
         ((124, 77, 255), (255, 255, 255))]


def framed_photo(path):
    """الصورة داخل إطار بلون الصورة الغالب (سمك الإطار من config: image_border_px)."""
    b = max(0, int(c.CONFIG.get("image_border_px", 40)))
    inner = (W - 2 * b, H - 2 * b)
    photo = ImageOps.fit(ImageOps.exif_transpose(Image.open(path)).convert("RGB"), inner,
                         method=Image.Resampling.LANCZOS, centering=(0.5, 0.4)).convert("RGBA")
    tint = random.choice([(192, 21, 47), (21, 70, 192)])
    photo = Image.alpha_composite(photo, Image.new("RGBA", inner, tint + (int(255 * c.CONFIG["tint_strength"]),)))
    if not b:
        return photo
    color = c.dominant_color(photo)
    canvas = Image.new("RGBA", (W, H), color + (255,))
    mask = Image.new("L", inner, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, inner[0] - 1, inner[1] - 1), radius=30, fill=255)
    canvas.paste(photo, (b, b), mask)
    ImageDraw.Draw(canvas).rounded_rectangle((b - 3, b - 3, W - b + 2, H - b + 2), radius=33,
                                             outline=c.lighten(color) + (255,), width=3)
    return canvas


def build(row, key, safe):
    text = row.get("نص الصورة", "")
    pal, layer = c.palette(), Image.new("RGBA", (W, H))
    font = c.random_font()
    label, body = c.split_label(text)
    if label:
        bg, fg = random.choice(VIVID)
        head, _ = c.layout([(label, 68, fg)], font, 900, 300)
        main, _ = c.layout([(body, 74, pal["text"])], font, 900, 800)
        group = head[0][4] + 18 + main[0][4]
    else:
        main, group = c.layout([(text, 82, pal["text"])], font, 900, 900)
    mid, path = ("fallback", c.gradient(W, H, c.OUT / "bg_fallback.jpg")) if safe \
        else c.fetch_media("image", row.get("كلمات البحث"))
    img = framed_photo(path)

    y = random.choice([120, (H - group) // 2, H - group - 160])
    if label:
        w, h = head[0][3], head[0][4]
        ImageDraw.Draw(layer).rounded_rectangle((W / 2 - w / 2 - 30, y + 9, W / 2 + w / 2 + 30, y + h + 9),
                                                radius=26, fill=(0, 0, 0, 130))  # ظل
        c.draw_block(layer, head[0], W // 2, y, bg + (255,), radius=26)
        y += h + 18
    c.draw_block(layer, main[0], W // 2, y, pal["box"])
    if c.CONFIG.get("page_name"):
        name, _ = c.layout([(c.CONFIG["page_name"], 36, pal["accent"])], font, 900, 200)
        c.draw_block(layer, name[0], W // 2, H - 115, pal["box"])

    out = c.OUT / "image.jpg"
    final = Image.alpha_composite(img, layer).convert("RGB")
    for quality in (92, 85, 75):
        final.save(out, quality=quality, optimize=True)
        if out.stat().st_size < 8_000_000:
            break
    with Image.open(out) as check:
        if check.size != (W, H):
            raise RuntimeError("أبعاد الصورة غير صحيحة")
    print(f"✔ تم التحقق: {out.stat().st_size / 1e6:.2f} MB")
    return dict(kind="image", file=str(out), key=key, media=mid, music="",
                title=(f"{label}: {body}" if label else text)[:90], description=row.get("الوصف", ""))


def main():
    rows = c.candidates("image", ["نص الصورة"])
    if not rows:
        c.warn("لا توجد صفوف متاحة: كل الصفوف بلغت الحد الأقصى أو لا يوجد جدول صور في data")
        return 0
    technical_failure = False
    for row, key in rows[:6]:
        for safe in (False, False, True):
            try:
                c.save_result(**build(row, key, safe))
                return 0
            except c.RowError as e:
                c.warn(f"تخطيت صفا: {e}")
                break
            except Exception as e:
                technical_failure = True
                c.warn(f"محاولة {'آمنة' if safe else 'عادية'} فشلت: {type(e).__name__}: {str(e)[:300]}")
    return 1 if technical_failure else 0


if __name__ == "__main__":
    sys.exit(main())
