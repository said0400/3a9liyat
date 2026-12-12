import colorsys, csv, hashlib, io, json, os, random, re, subprocess, time
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps, features

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
FONT_DIR = ROOT / "assets" / "fonts"
GF = "https://raw.githubusercontent.com/google/fonts/main/ofl/"
FONTS = {
    "Cairo": "cairo/Cairo%5Bslnt%2Cwght%5D.ttf", "Tajawal": "tajawal/Tajawal-Bold.ttf",
    "Almarai": "almarai/Almarai-ExtraBold.ttf", "Amiri": "amiri/Amiri-Bold.ttf",
    "Changa": "changa/Changa%5Bwght%5D.ttf", "Lalezar": "lalezar/Lalezar-Regular.ttf",
}
DEFAULTS = {"page_name": "", "video_overlay_opacity": 0.35, "tint_strength": 0.18,
            "music_volume": 0.8, "max_uses_per_row": 2, "max_video_bytes": 3000000,
            "min_sign_font_px": 38, "words_per_line": 7, "image_border_px": 40,
            "tint_mode": "random"}


class RowError(Exception):
    """مشكلة في بيانات الصف نفسه: يتخطاه الكود ويجرب صفا آخر."""


def warn(msg):
    print(f"::warning::{msg}", flush=True)


def load_config():
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig")))
    except Exception as e:
        warn(f"تعذر قراءة config.json ({type(e).__name__}): استعملت الإعدادات الافتراضية")
    return cfg


CONFIG = load_config()
RTL = {"direction": "rtl", "language": "ar"} if features.check("raqm") else {}
if not RTL:
    warn("مكتبة raqm غير متوفرة: قد تظهر الحروف العربية مقطعة")

# ---------------------------------------------------------------- السجل
def history(kind):
    try:
        h = json.loads((ROOT / "history" / f"{kind}.json").read_text(encoding="utf-8"))
    except Exception:
        h = {}
    rows = h.get("rows", {})
    if isinstance(rows, list):  # صيغة قديمة
        rows = {k: 1 for k in rows}
    return {"rows": rows, "media": h.get("media", []), "music": h.get("music", [])}


def record_use(res):
    """يسجل أن المحتوى نُشر: عدد استعمال الصف، والخلفية، والموسيقى."""
    kind = res["kind"]
    h = history(kind)
    h["rows"][res["key"]] = h["rows"].get(res["key"], 0) + 1
    if res.get("media") and res["media"] != "fallback":
        h["media"] = (h["media"] + [res["media"]])[-5000:]
    if res.get("music"):
        h["music"] = [res["music"]] if res.get("music_reset") else h["music"] + [res["music"]]
    (ROOT / "history").mkdir(exist_ok=True)
    (ROOT / "history" / f"{kind}.json").write_text(
        json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- الجدول
TABLE_EXT = {".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".xls", ".ods", ".json"}
REQUIRED = {"video": {"عنوان الفيديو", "علامة1"}, "image": {"نص الصورة"}}
EMPTY = {"—", "–", "-", "_", "ـ", "x", "null", "none", "nan", "n/a", "لا يوجد"}


def _clean(v):
    v = " ".join(("" if v is None else str(v)).split())
    return "" if v.lower() in EMPTY else v


def strip_number(s):
    """يزيل الترقيم الموجود في النص (1. أو 2- أو ٣)) حتى لا يتكرر مع ترقيم الفيديو."""
    return re.sub(r"^\s*[\d٠-٩]+\s*[\.\-\):]\s*", "", s)


STYLE_WORDS = set("low key cool warm tone mood moody dark dim light lighting dramatic cozy somber calm soft "
                  "golden cold blue tense shadow background tranquil serene deep subtle strong bold".split())


def search_phrases(query):
    """كلمات البحث قد تكون عدة عبارات مفصولة بفواصل: نجرب كل عبارة وحدها، ونتجاهل عبارات الأجواء العامة."""
    parts = [p.strip() for p in re.split(r"[,،;|]", query or "") if p.strip()]
    good = [p for p in parts if not all(w.lower() in STYLE_WORDS for w in p.split())]
    random.shuffle(good)
    return (good or parts)[:4]


def _norm_header(k):
    k = " ".join(str(k or "").replace("\ufeff", "").split())
    return re.sub(r"^علامة\s*(\d)$", r"علامة\1", k)


def _read_text(path):
    data = path.read_bytes()
    for enc in ("utf-8-sig", "cp1256"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _read_tables(path):
    """يرجع قائمة جداول (كل جدول قائمة صفوف). ملفات Excel قد تحتوي عدة أوراق."""
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv", ".txt"):
        text = _read_text(path)
        delimiter = max(",;\t|", key=text.split("\n", 1)[0].count)  # Excel قد يستعمل ; أو Tab
        return [list(csv.DictReader(io.StringIO(text), delimiter=delimiter))]
    if ext == ".json":
        data = json.loads(_read_text(path))
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list)), [])
        return [[r for r in data if isinstance(r, dict)]]
    import pandas as pd  # xlsx, xlsm, xls, ods
    sheets = pd.read_excel(path, sheet_name=None, dtype=str, keep_default_na=False)
    return [df.to_dict("records") for df in sheets.values()]


def load_rows(kind):
    """يقرأ كل جداول مجلد data (أي اسم وأي صيغة) ويأخذ التي أعمدتها تناسب النوع.
    الملفات التي يبدأ اسمها بـ _ جداول تجريبية: تُستعمل فقط إذا لم يوجد غيرها."""
    required = REQUIRED[kind]
    files = sorted(p for p in (ROOT / "data").rglob("*")
                   if p.is_file() and p.suffix.lower() in TABLE_EXT and not p.name.startswith(("~$", ".")))
    for examples in (False, True):
        rows = []
        for p in files:
            if p.name.startswith("_") != examples:
                continue
            try:
                tables = _read_tables(p)
            except Exception as e:
                warn(f"تعذرت قراءة {p.name}: {type(e).__name__}")
                continue
            for table in tables:
                clean = [{_norm_header(k): _clean(v) for k, v in r.items() if k is not None} for r in table]
                if clean and required <= set(clean[0]):
                    print(f"جدول {kind}: {p.name} ({len(clean)} صف)")
                    rows += clean
        if rows:
            if examples:
                warn("لم أجد جدولك في مجلد data فاستعملت الجدول التجريبي")
            return rows
    warn(f"لا يوجد جدول {kind} في مجلد data (الأعمدة المطلوبة: {' و'.join(sorted(required))})")
    return []


def candidates(kind, key_fields):
    """الصفوف بالترتيب: غير المستعملة أولا بترتيب الجدول، ثم المستعملة مرة بشكل عشوائي.
    الصف الذي بلغ الحد الأقصى (مرتان) لا يظهر."""
    counts, limit = history(kind)["rows"], int(CONFIG["max_uses_per_row"])
    fresh, reused, seen = [], [], set()
    for row in load_rows(kind):
        joined = " ".join(row.get(k, "") for k in key_fields).strip()
        if not joined:
            continue
        key = hashlib.sha256(joined.encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        used = counts.get(key, 0)
        if used == 0:
            fresh.append((row, key))
        elif used < limit:
            reused.append((row, key))
    random.shuffle(reused)
    return fresh + reused


# ---------------------------------------------------------------- الشبكة
def download(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            with requests.get(url, stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            return path
        except requests.RequestException as e:
            if attempt == 2:
                raise RuntimeError(f"فشل التحميل: {type(e).__name__}")
            time.sleep(5)


def get_json(url, **kw):
    r = requests.get(url, timeout=60, **kw)
    r.raise_for_status()
    return r.json()


def pexels(kind, query, page):
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return []
    url = "https://api.pexels.com/videos/search" if kind == "video" else "https://api.pexels.com/v1/search"
    data = get_json(url, headers={"Authorization": key},
                    params={"query": query, "orientation": "portrait", "per_page": 40, "page": page})
    if kind == "image":
        return [(f"pexels-{p['id']}", p["src"]["original"], 0) for p in data.get("photos", [])]
    found = []
    for v in data.get("videos", []):
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4"
                 and f.get("width") and f.get("height") and f["height"] >= f["width"]]
        if files:
            best = min(files, key=lambda f: abs(f["height"] - 1920))
            found.append((f"pexels-{v['id']}", best["link"], v.get("duration", 0)))
    return found


def pixabay(kind, query, page):
    key = os.getenv("PIXABAY_API_KEY")
    if not key:
        return []
    url = "https://pixabay.com/api/videos/" if kind == "video" else "https://pixabay.com/api/"
    params = {"key": key, "q": query[:100], "per_page": 40, "page": page, "safesearch": "true"}
    if kind == "image":
        params["orientation"] = "vertical"
    found = []
    for h in get_json(url, params=params).get("hits", []):
        if kind == "image":
            found.append((f"pixabay-{h['id']}", h["largeImageURL"], 0))
        else:
            tiers = h.get("videos", {})
            link = next((tiers[t]["url"] for t in ("large", "medium", "small") if tiers.get(t, {}).get("url")), None)
            if link:
                found.append((f"pixabay-{h['id']}", link, h.get("duration", 0)))
    return found


def probe(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams",
                            "-show_format", str(path)], capture_output=True, text=True, timeout=60, check=True)
        return json.loads(r.stdout)
    except Exception:
        return None


def has_stream(info, kind):
    return bool(info) and any(s.get("codec_type") == kind for s in info.get("streams", []))


def duration_of(info):
    try:
        return float(info["format"].get("duration") or 0)
    except Exception:
        return 0.0


def _valid(kind, path):
    try:
        if kind == "video":
            info = probe(path)
            return has_stream(info, "video") and duration_of(info) > 0.5
        with Image.open(path) as im:
            im.verify()
        return True
    except Exception:
        return False


def _try_download(kind, items):
    random.shuffle(items)
    ext = "mp4" if kind == "video" else "jpg"
    for mid, url, _ in items[:3]:
        dest = OUT / f"bg.{ext}"
        try:
            download(url, dest)
            if _valid(kind, dest):
                return mid, dest
        except Exception as e:
            print("download failed:", type(e).__name__)
    return None


def gradient(w, h, path):
    """خلفية احتياطية متدرجة تُستعمل إذا تعذر جلب أي خلفية."""
    hue = random.random()
    top = rgb(hue, 0.7, 0.6)
    bottom = rgb((hue + random.uniform(0.1, 0.4)) % 1, 0.8, 0.15)
    g = Image.linear_gradient("L").resize((w, h))
    path.parent.mkdir(parents=True, exist_ok=True)
    ImageOps.colorize(g, bottom, top).save(path, quality=92)
    return path


def dominant_color(img):
    """اللون الغالب في الصورة، مع تقوية بسيطة ليظهر الإطار بوضوح."""
    small = img.convert("RGB").resize((64, 64))
    q = small.quantize(colors=6)
    pal = q.getpalette()
    found = sorted(q.getcolors(), reverse=True)
    hsv = None
    for _, i in found:
        cand = colorsys.rgb_to_hsv(*(x / 255 for x in pal[i * 3:i * 3 + 3]))
        hsv = hsv or cand
        if 0.18 < cand[2] < 0.95:
            hsv = cand
            break
    h, s, v = hsv
    return rgb(h, min(1.0, s * 1.25 + 0.05), min(0.9, max(0.45, v)))


def lighten(color, amount=0.35):
    return tuple(int(c + (255 - c) * amount) for c in color)


def fetch_media(kind, query):
    """(معرف، مسار). تفضّل خلفية جديدة، ثم قديمة، ثم تدرجا لونيا ولا تفشل أبدا."""
    OUT.mkdir(exist_ok=True)
    used = set(history(kind)["media"])
    sources, old = [pexels, pixabay], []
    for q in dict.fromkeys([*search_phrases(query), "nature landscape"]):
        for page in (1, 2, 3):
            random.shuffle(sources)
            for source in sources:
                try:
                    items = source(kind, q, page)
                except Exception as e:  # لا نطبع الرابط لأنه قد يحتوي المفتاح
                    print(source.__name__, "failed:", type(e).__name__)
                    continue
                fresh = [i for i in items if i[0] not in used]
                old += [i for i in items if i[0] in used]
                if fresh:
                    got = _try_download(kind, fresh)
                    if got:
                        return got
    if old:
        got = _try_download(kind, old)
        if got:
            warn("لم أجد خلفية جديدة فأعدت استعمال خلفية قديمة")
            return got
    warn("تعذر جلب خلفية (تحقق من المفاتيح وكلمات البحث) فاستعملت خلفية متدرجة")
    size = (1080, 1920) if kind == "video" else (1080, 1350)
    return "fallback", gradient(*size, OUT / "bg_fallback.jpg")


# ---------------------------------------------------------------- الخطوط والنص
def font_files():
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    pick = lambda: sorted(p for p in FONT_DIR.glob("*") if p.suffix.lower() in (".ttf", ".otf"))
    files = pick()
    if not files:
        for name, u in FONTS.items():
            try:
                download(GF + u, FONT_DIR / f"{name}.ttf")
            except Exception:
                pass
        files = pick()
    if not files:
        files = [Path(p) for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",) if Path(p).exists()]
    return files


def random_font():
    files = font_files()
    random.shuffle(files)
    for p in files:
        try:
            ImageFont.truetype(str(p), 40)
            return p
        except Exception:
            warn(f"خط غير صالح: {p.name}")
    raise RuntimeError("لا يوجد خط صالح في assets/fonts")


def font(path, size):
    f = ImageFont.truetype(str(path), size)
    try:
        f.set_variation_by_name("Bold")
    except Exception:
        pass
    return f


def rgb(h, s, v):
    return tuple(int(c * 255) for c in colorsys.hsv_to_rgb(h, s, v))


def palette():
    h = random.random()
    return {"accent": rgb(h, 0.45, 1), "text": rgb(random.random(), 0.08, 1),
            "box": rgb((h + 0.5) % 1, 0.7, 0.18) + (175,)}


def wrap(text, n=None):
    n = n or int(CONFIG.get("words_per_line", 7))
    w = text.split()
    return [" ".join(w[i:i + n]) for i in range(0, len(w), n)]


def wrap_fit(text, f, draw, max_w, n):
    """يلف النص: 7 كلمات كحد أقصى في السطر، وينزل سطرا جديدا إذا ضاق العرض."""
    lines, cur = [], []
    for w in text.split():
        if cur and (len(cur) >= n or draw.textlength(" ".join(cur + [w]), font=f, **RTL) > max_w):
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    return lines + [" ".join(cur)] if cur else lines


def layout(items, font_path, max_w, max_h):
    """items = [(النص، الحجم، اللون[، أدنى حجم بالبكسل])].
    يصغر الخط حتى يتسع كل شيء. العنصر الذي له أدنى حجم لا ينزل عنه أبدا: يزيد عدد الأسطر بدل تصغير الخط،
    وإذا لم يتسع حتى بالحجم الأدنى يُرفض الصف."""
    draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    items = [(*it, 0) if len(it) == 3 else tuple(it) for it in items]
    lowest = min((mp / size if mp else 0.3) for _, size, _, mp in items)
    n = int(CONFIG.get("words_per_line", 7))
    scale = 1.0
    while True:
        blocks, total, fits = [], 0, True
        for text, size, color, mp in items:
            f = font(font_path, max(mp or 10, int(size * scale)))
            lines = wrap_fit(text, f, draw, max_w - 60, n) if mp else wrap(text, n)
            if not lines:
                raise RowError("نص فارغ")
            lh = int(f.size * (1.5 if mp else 1.65))
            width = max(draw.textlength(l, font=f, **RTL) for l in lines)
            fits &= width <= max_w - 60
            h = lh * len(lines) + (22 if mp else 30)
            blocks.append((lines, f, lh, width, h, color))
            total += h + (20 if mp else 28)
        if fits and total <= max_h:
            return blocks, total
        if scale <= lowest + 1e-9:
            break
        scale = max(lowest, scale - 0.03)
    raise RowError("النص طويل جدا ولا يتسع حتى بأدنى حجم خط، اختصره")


def split_label(text, max_words=6):
    """'حقيقة نفسية : النص' -> ('حقيقة نفسية', 'النص'). بدون نقطتين يرجع (None, النص)."""
    m = re.match(r"^\s*([^:：]{1,60}?)\s*[:：]\s*(.+)$", text, re.S)
    if m and len(m.group(1).split()) <= max_words and m.group(2).strip():
        return m.group(1).strip(), m.group(2).strip()
    return None, text


def draw_block(img, block, cx, y, box, radius=None):
    lines, f, lh, width, h, color = block
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((cx - width / 2 - 30, y, cx + width / 2 + 30, y + h),
                        radius=radius or random.choice([8, 24, 45]), fill=box)
    top = (h - lh * len(lines)) / 2
    for i, line in enumerate(lines):
        d.text((cx, y + top + lh * i + lh / 2), line, font=f, fill=color, anchor="mm",
               stroke_width=2, stroke_fill=(0, 0, 0, 220), **RTL)


def save_result(**data):
    OUT.mkdir(exist_ok=True)
    (OUT / "result.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        mb = Path(data["file"]).stat().st_size / 1e6
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"- **{data['kind']}**: {data['title']} — {mb:.2f} MB\n")
