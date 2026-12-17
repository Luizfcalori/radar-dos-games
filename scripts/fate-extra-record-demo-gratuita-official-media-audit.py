#!/usr/bin/env python3
"""Auditoria de mídia oficial — Fate/EXTRA Record — demo gratuita (gate 120s).

Enumera Steam / PlayStation Store / TYPE-MOON / YouTube oficial,
baixa os candidatos no runner, valida com ffprobe e soma apenas segundos
únicos (dedupe por URL, por asset e por sha256 do arquivo baixado).
"""
import hashlib
import html
import json
import re
import subprocess
import sys
from pathlib import Path

import requests

ROOT = Path("fate-extra-record-demo-gratuita-audit")
MEDIA = ROOT / "media"
MEDIA.mkdir(parents=True, exist_ok=True)
REQUIRED = 120
TOPIC = "Fate/EXTRA Record — demo gratuita"

SOURCES = {
    "Steam app 2155070": [
        "https://store.steampowered.com/app/2155070/FateEXTRA_Record/",
    ],
    "PlayStation Store": [
        "https://store.playstation.com/en-us/concept/10019493",
    ],
    "TYPE-MOON oficial": [
        "https://fate-extra-record.typemoon.com/en/",
    ],
    "YouTube oficial TYPE-MOON GAMES e Aniplex": [
        "https://www.youtube.com/watch?v=SZrdBcd1yMs",
        "https://www.youtube.com/watch?v=TFwHt_536A4",
        "https://www.youtube.com/watch?v=Y7ljF-0MZwo",
        "https://www.youtube.com/watch?v=pK0zY924n5A",
    ],
}

EXPLICIT_YOUTUBE = [
    ("https://www.youtube.com/watch?v=SZrdBcd1yMs", "Digital Pre-Order and Demo Release Date Trailer oficial", "YouTube oficial TYPE-MOON GAMES e Aniplex"),
    ("https://www.youtube.com/watch?v=TFwHt_536A4", "Combat Guide Saber oficial", "YouTube oficial TYPE-MOON GAMES e Aniplex"),
    ("https://www.youtube.com/watch?v=Y7ljF-0MZwo", "Caster Battle System Trailer oficial", "YouTube oficial TYPE-MOON GAMES e Aniplex"),
    ("https://www.youtube.com/watch?v=pK0zY924n5A", "Saber Battle System Trailer oficial", "YouTube oficial TYPE-MOON GAMES e Aniplex"),
]


def run_cmd(args, timeout=180):
    try:
        return subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        class Result:
            returncode = 1
            stdout = ""
            stderr = str(exc)
        return Result()


def asset_key(url):
    return re.sub(r"\.(?:mp4|webm|m3u8)(?:\?.*)?$", "", url, flags=re.I)


report = {
    "topic": TOPIC,
    "required_unique_seconds": REQUIRED,
    "source_breakdown_seconds": {},
    "total_unique_validated_seconds": 0.0,
    "decision": "INCOMPLETE",
    "sources": {},
    "media": [],
    "errors": [],
}

candidates = []  # (url, label, source, kind)
for source, urls in SOURCES.items():
    report["sources"][source] = {
        "official_pages": [],
        "candidate_urls": [],
        "download_attempts": [],
        "validated_unique_seconds": 0.0,
    }
    for page in urls:
        try:
            res = requests.get(page, headers={"User-Agent": "Mozilla/5.0"}, timeout=45)
            res.raise_for_status()
            report["sources"][source]["official_pages"].append(
                {"url": page, "http_status": res.status_code, "final_url": res.url}
            )
            body = html.unescape(res.text).replace("\\/", "/").replace("\\u002F", "/")
            for found in set(re.findall(r'https?[^"\'\s<>]+?\.(?:mp4|m3u8|webm)(?:\?[^"\'\s<>]*)?', body, re.I)):
                candidates.append((found.rstrip("\\);,]"), "Embedded official video asset", source, "direct"))
            for vid in set(re.findall(r'(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=)|youtu\.be/)([A-Za-z0-9_-]{11})', body, re.I)):
                candidates.append(("https://www.youtube.com/watch?v=" + vid, "Embedded official video", source, "youtube"))
        except Exception as exc:  # noqa: BLE001
            report["sources"][source]["official_pages"].append({"url": page, "error": str(exc)})
            report["errors"].append({"source": source, "stage": "official_page_fetch", "url": page, "error": str(exc)})

for url, label, source in EXPLICIT_YOUTUBE:
    candidates.append((url, label, source, "youtube"))

seen_urls = set()
unique = []
for cand in candidates:
    if cand[0] not in seen_urls:
        seen_urls.add(cand[0])
        unique.append(cand)

for source in report["sources"]:
    report["sources"][source]["candidate_urls"] = [c[0] for c in unique if c[2] == source]

# Não contar duas codificações do mesmo asset: se há MP4, descartar o WebM gêmeo.
mp4_bases = {asset_key(u) for u, _, _, kind in unique if kind == "direct" and ".mp4" in u.lower()}
filtered = [
    c for c in unique
    if not (c[3] == "direct" and ".webm" in c[0].lower() and asset_key(c[0]) in mp4_bases)
]

hashes = {}
seen_assets = {}
total = 0.0
for index, (url, label, source, kind) in enumerate(filtered):
    out = MEDIA / (str(index).zfill(3) + ".mp4")
    if kind == "youtube":
        proc = None
        attempts = []
        for client in ["tv_embedded", "ios", "android_vr", "mweb", "web_creator"]:
            proc = run_cmd([
                "yt-dlp", "--no-warnings", "--no-playlist",
                "--extractor-args", "youtube:player_client=" + client,
                "-f", "best[ext=mp4]/best", "--merge-output-format", "mp4",
                "-o", str(out), url,
            ], 150)
            attempts.append({"client": client, "returncode": proc.returncode, "stderr": proc.stderr[-1200:]})
            if proc.returncode == 0 and out.exists() and out.stat().st_size >= 20000:
                break
        report["sources"][source]["download_attempts"].append(
            {"url": url, "label": label, "fallback_attempts": attempts, "returncode": proc.returncode if proc else 1}
        )
    else:
        proc = run_cmd([
            "ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", url,
            "-t", "240", "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", str(out),
        ], 180)
        report["sources"][source]["download_attempts"].append(
            {"url": url, "label": label, "returncode": proc.returncode, "stderr": proc.stderr[-1500:]}
        )

    if proc.returncode != 0 or not out.exists() or out.stat().st_size < 20000:
        report["errors"].append({
            "source": source, "stage": "download", "url": url,
            "error": proc.stderr[-2000:] or "Download failed or file smaller than 20KB",
        })
        continue

    probe = run_cmd([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type", "-of", "json", str(out),
    ], 40)
    row = {"source": source, "url": url, "label": label, "file": str(out),
           "ffprobe_ok": probe.returncode == 0, "counted_unique_seconds": 0.0}
    if probe.returncode:
        row["ffprobe_error"] = probe.stderr[-1500:]
        report["errors"].append({"source": source, "stage": "ffprobe", "url": url, "error": probe.stderr[-1500:]})
    else:
        try:
            meta = json.loads(probe.stdout)
            secs = float(meta.get("format", {}).get("duration", 0))
            has_video = any(s.get("codec_type") == "video" for s in meta.get("streams", []))
            digest = hashlib.sha256(out.read_bytes()).hexdigest()
            key = asset_key(url)
            row.update({"duration_seconds": round(secs, 3), "has_video": has_video, "sha256": digest})
            if secs > 0 and has_video:
                if digest in hashes:
                    row["duplicate_of"] = hashes[digest]
                elif key in seen_assets:
                    row["duplicate_of"] = seen_assets[key]
                else:
                    hashes[digest] = url
                    seen_assets[key] = url
                    row["counted_unique_seconds"] = round(secs, 3)
                    report["sources"][source]["validated_unique_seconds"] += secs
                    total += secs
        except Exception as exc:  # noqa: BLE001
            row["validation_error"] = str(exc)
    report["media"].append(row)

report["source_breakdown_seconds"] = {
    name: round(data["validated_unique_seconds"], 3) for name, data in report["sources"].items()
}
report["total_unique_validated_seconds"] = round(total, 3)
report["decision"] = "APPROVED" if total >= REQUIRED else "REPROVED"
(ROOT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
if total < REQUIRED:
    print(f"QUALITY_BLOCK: {total:.3f}s unique; minimum {REQUIRED}s.", file=sys.stderr)
    sys.exit(1)
