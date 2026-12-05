#!/usr/bin/env python3
import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from media import steam_candidates, download, stream_download, probe_info

APP_ID = 3384600
OUT = Path("steam-audit")
OUT.mkdir(exist_ok=True)

def identity(url):
    path = urlparse(url).path
    extra = re.search(r"/store_item_assets/steam/apps/3384600/extras/([a-f0-9]{32})\.(?:mp4|webm)$", path, re.I)
    if extra:
        return "extra:" + extra.group(1).lower()
    trailer = re.search(r"/store_trailers/(\d+)/(\d+)/([^/]+)/(\d+)/", path)
    if trailer:
        return "trailer:" + ":".join(trailer.groups())
    return None

candidates = steam_candidates(APP_ID, "video")
unique = {}
for url, evidence, label in candidates:
    host = (urlparse(url).hostname or "").lower()
    ident = identity(url)
    if not ident or not (host == "steamstatic.com" or host.endswith(".steamstatic.com")):
        continue
    previous = unique.get(ident)
    if previous is None or (url.lower().endswith(".mp4") and not previous[0].lower().endswith(".mp4")):
        unique[ident] = (url, evidence, label)

rows = []
for number, (ident, (url, evidence, label)) in enumerate(sorted(unique.items()), 1):
    dest = OUT / f"clip_{number:02d}.mp4"
    info = (stream_download(url, dest, "https://store.steampowered.com/app/3384600/")
            if urlparse(url).path.lower().endswith((".m3u8", ".mpd"))
            else download(url, dest, "https://store.steampowered.com/app/3384600/"))
    row = {
        "identity": ident,
        "url": url,
        "evidence": evidence,
        "label": label,
        "downloaded": bool(info),
        "duration_seconds": info.get("duration") if info else None,
        "width": info.get("width") if info else None,
        "height": info.get("height") if info else None,
        "sha256": hashlib.sha256(dest.read_bytes()).hexdigest() if info else None,
        "local_file": str(dest) if info else None,
    }
    if info:
        sheet = OUT / f"clip_{number:02d}_contact.png"
        vf = "fps=1/5,scale=320:-1,tile=4x8"
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-i", str(dest),
            "-vf", vf, "-frames:v", "1", str(sheet)
        ], check=False, timeout=120)
        row["contact_sheet"] = str(sheet) if sheet.exists() else None
    rows.append(row)

report = {
    "app_id": APP_ID,
    "candidate_count_from_steam_collector": len(candidates),
    "unique_exact_app_steam_videos": len(unique),
    "downloaded_unique_videos": sum(bool(x["downloaded"]) for x in rows),
    "unique_duration_seconds": round(sum(float(x["duration_seconds"] or 0) for x in rows), 3),
    "videos": rows,
}
(OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
