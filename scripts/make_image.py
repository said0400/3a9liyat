import random, sys
from PIL import Image, ImageOps
import common as c

W, H = 1080, 1350


def build(row, key, safe):
    text = row.get("نص الصورة", "")
    pal, layer = c.palette(), Image.new("RGBA", (W, H))
    font = c.random_font()
    blocks, total = c.layout([(text, 82, pal["text"])], font, 900, 900)
    mid, path = ("fallback", c.gradient(W, H, c.OUT / "bg_fallback.jpg")) if safe \
        else c.fetch_media("image", row.get("كلمات البحث"))

    img = ImageOps.fit(ImageOps.exif_transpose(Image.open(path)).convert("RGB"), (W, H),
                       method=Image.Resampling.LANCZOS, centering=(0.5, 0.4)).convert("RGBA")
    tint = random.choice([(192, 21, 47), (21, 70, 192)])
    img = Image.alpha_composite(img, Image.new("RGBA", img.size, tint + (int(255 * c.CONFIG["tint_strength"]),)))

    y = random.choice([120, (H - total) // 2, H - total - 160])
    c.draw_block(layer, blocks[0], W // 2, y, pal["box"])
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
                title=text[:90], description=row.get("الوصف", ""))


def main():
    rows = c.candidates("images.csv", "image", ["نص الصورة"])
    if not rows:
        c.warn("لا توجد صفوف متاحة: كل الصفوف بلغت الحد الأقصى. أضف صفوفا جديدة إلى data/images.csv")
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
