import json, os, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
import requests
import common as c

res = json.loads((c.OUT / "result.json").read_text(encoding="utf-8"))
file = Path(res["file"])
if not file.exists():
    sys.exit("الملف الناتج غير موجود")
if res["kind"] == "video" and file.stat().st_size >= int(c.CONFIG["max_video_bytes"]):
    sys.exit("الفيديو أكبر من الحد المسموح: لن يُنشر")
webhook = os.environ.get("MAKE_WEBHOOK", "").strip()
if not webhook.startswith("https://"):
    sys.exit("رابط Make غير موجود أو غير صحيح في Secrets")

tag = f"{res['kind']}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
for attempt in range(3):
    if subprocess.run(["gh", "release", "create", tag, str(file), "--title", res["title"] or tag,
                       "--notes", "auto"]).returncode == 0:
        break
    subprocess.run(["gh", "release", "delete", tag, "--yes", "--cleanup-tag"], capture_output=True)
    if attempt == 2:
        sys.exit("فشل إنشاء Release")
    time.sleep(10 * (attempt + 1))

url = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/{tag}/{file.name}"
payload = {"type": res["kind"], "url": url, "title": res["title"], "description": res["description"]}
for attempt in range(4):
    try:
        requests.post(webhook, json=payload, timeout=60).raise_for_status()
        break
    except requests.RequestException as e:
        if attempt == 3:
            sys.exit(f"فشل الإرسال إلى Make: {type(e).__name__}")
        time.sleep(10 * 2 ** attempt)

c.record_use(res)
print("تم النشر:", url)
