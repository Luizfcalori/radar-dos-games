import hashlib
import html
import json
import re
import subprocess
import sys
import traceback
from pathlib import Path

import requests

ROOT = Path("genshin-73-audit")
MEDIA = ROOT / "media"
ROOT.mkdir(parents=True, exist_ok=True)
MEDIA.mkdir(parents=True, exist_ok=True)
REPORT = ROOT / "report.json"
REQUIRED = 120

sources = {
    "PlayStation Store": {
        "pages": [
            "https://store.playstation.com/en-us/concept/10000896/",
            "https://www.playstation.com/en-us/games/genshin-impact/"
        ],
        "attempts": [], "validated_unique_seconds": 0.0
    },
    "Xbox": {
        "pages": [
            "https://www.xbox.com/en-US/games/store/genshin-impact/9N7TFFRRZCC9/0010",
            "https://news.xbox.com/en-us/2024/11/19/genshin-impact-xbox-game-pass-ultimate-rewards/"
        ],
        "attempts": [], "validated_unique_seconds": 0.0
    },
    "YouTube oficial": {
        "pages": ["https://www.youtube.com/@GenshinImpact/videos"],
        "attempts": [], "validated_unique_seconds": 0.0
    }
}
candidates = []
media_rows = []
errors = []
seen_hashes = {}
total = 0.0

def command(args, timeout=600):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        class Result:
            returncode = 1
            stdout = ""
            stderr = str(exc)
        return Result()

def add_candidate(url, label, source, kind):
    if not url or not url.startswith("http"):
        return
    if any(item["url"] == url for item in candidates):
        return
    candidates.append({
        "url": url, "label": label, "source": source, "kind": kind
    })

def save_report(decision="INCOMPLETE", fatal_error=None):
    report = {
        "game": "Genshin Impact",
        "version": "7.3 The World She Loves",
        "posting_date": "2026-12-16",
        "required_unique_seconds": REQUIRED,
        "source_breakdown_seconds": {
            key: round(float(value["validated_unique_seconds"]), 3)
            for key, value in sources.items()
        },
        "total_unique_validated_seconds": round(total, 3),
        "decision": decision,
        "sources": sources,
        "media": media_rows,
        "errors": errors,
        "fatal_error": fatal_error
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    return report

try:
    brief_path = Path("production/manual-brief-genshin-impact-version-7-3-the-world-she-loves-2026-12-16.json")
    brief = json.loads(brief_path.read_text(encoding="utf-8"))
    REQUIRED = int(brief.get("minimum_unique_video_seconds", 120))

    yt_items = [
        ("https://www.youtube.com/watch?v=v-8PXQzDsRg", "Trailer oficial versão 7.3 (~319s)"),
        ("https://www.youtube.com/watch?v=OCC5F4cqTdc", "Events Overview oficial"),
        ("https://www.youtube.com/watch?v=Zi0amxcAoqs", "Special Program oficial")
    ]
    for url, label in yt_items:
        add_candidate(url, label, "YouTube oficial", "youtube")

    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
    }

    for source in ("PlayStation Store", "Xbox"):
        for page in sources[source]["pages"]:
            try:
                response = requests.get(page, headers=headers, timeout=45)
                page_info = {
                    "url": page,
                    "http_status": response.status_code,
                    "final_url": response.url,
                    "redirect_chain": [item.status_code for item in response.history]
                }
                sources[source].setdefault("page_checks", []).append(page_info)
                response.raise_for_status()
                body = html.unescape(response.text).replace("\\\\u0026", "&").replace("\\\\/", "/")
                direct_pattern = r"https?://[^\\s<>\\\"']+\\.(?:mp4|m3u8|webm)(?:\\?[^\\s<>\\\"']*)?"
                embed_pattern = r"https?://(?:www\\.)?(?:youtube\\.com/(?:watch\\?v=|embed/)[A-Za-z0-9_-]+|youtu\\.be/[A-Za-z0-9_-]+)"
                direct = set(re.findall(direct_pattern, body, flags=re.I))
                embeds = set(re.findall(embed_pattern, body, flags=re.I))
                page_info["direct_media_discovered"] = len(direct)
                page_info["youtube_embeds_discovered"] = len(embeds)
                for url in sorted(direct):
                    add_candidate(url, "Vídeo direto incorporado na página oficial " + page, source, "direct")
                for url in sorted(embeds):
                    add_candidate(url, "Vídeo incorporado na página oficial " + page, source, "youtube")
            except Exception as exc:
                sources[source].setdefault("page_errors", []).append({"url": page, "error": str(exc)})
                errors.append({"source": source, "stage": "page_fetch", "url": page, "error": str(exc)})

    channel = command([
        "yt-dlp", "--flat-playlist", "--playlist-end", "100",
        "--dump-single-json", "https://www.youtube.com/@GenshinImpact/videos"
    ], timeout=180)
    sources["YouTube oficial"]["channel_listing"] = {
        "returncode": channel.returncode,
        "stderr": channel.stderr[-1500:]
    }
    if channel.returncode == 0:
        try:
            entries = json.loads(channel.stdout).get("entries", [])
            for entry in entries:
                title = entry.get("title") or ""
                if "version 7.3" in title.lower() or "the world she loves" in title.lower():
                    video_id = entry.get("id")
                    if video_id:
                        add_candidate(
                            "https://www.youtube.com/watch?v=" + video_id,
                            title, "YouTube oficial", "youtube"
                        )
        except Exception as exc:
            errors.append({"source": "YouTube oficial", "stage": "channel_parse", "error": str(exc)})

    for index, candidate in enumerate(candidates):
        output = MEDIA / (str(index).zfill(3) + "-media.mp4")
        if candidate["kind"] == "youtube":
            args = [
                "yt-dlp", "--no-warnings", "--no-playlist",
                "-f", "best[ext=mp4]/best",
                "--merge-output-format", "mp4",
                "-o", str(output), candidate["url"]
            ]
        else:
            args = [
                "ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                "-rw_timeout", "30000000", "-i", candidate["url"],
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c", "copy", str(output)
            ]

        result = command(args, timeout=900)
        attempt = {
            "url": candidate["url"],
            "label": candidate["label"],
            "returncode": result.returncode,
            "stderr": result.stderr[-1800:]
        }
        sources[candidate["source"]]["attempts"].append(attempt)

        if result.returncode != 0 or not output.exists() or output.stat().st_size < 20000:
            errors.append({
                "source": candidate["source"],
                "url": candidate["url"],
                "stage": "download",
                "error": result.stderr[-1800:] or "Arquivo ausente ou pequeno demais"
            })
            continue

        probe = command([
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size",
            "-show_entries", "stream=codec_type,width,height,codec_name",
            "-of", "json", str(output)
        ], timeout=60)

        row = {
            "file": str(output),
            "source": candidate["source"],
            "url": candidate["url"],
            "bytes": output.stat().st_size,
            "ffprobe_ok": probe.returncode == 0,
            "counted_unique_seconds": 0.0
        }

        if probe.returncode != 0:
            row["ffprobe_error"] = probe.stderr[-1500:]
            media_rows.append(row)
            errors.append({"source": candidate["source"], "stage": "ffprobe", "error": probe.stderr[-1500:]})
            continue

        try:
            metadata = json.loads(probe.stdout)
            duration = float(metadata.get("format", {}).get("duration", 0))
            has_video = any(stream.get("codec_type") == "video" for stream in metadata.get("streams", []))
            digest = hashlib.sha256(output.read_bytes()).hexdigest()
            row.update({
                "duration_seconds": round(duration, 3),
                "has_video": has_video,
                "sha256": digest
            })
            if duration > 0 and has_video:
                if digest not in seen_hashes:
                    seen_hashes[digest] = candidate["source"]
                    row["counted_unique_seconds"] = round(duration, 3)
                    sources[candidate["source"]]["validated_unique_seconds"] += duration
                    total += duration
                else:
                    row["duplicate_of_source"] = seen_hashes[digest]
        except Exception as exc:
            row["validation_error"] = str(exc)
            errors.append({"source": candidate["source"], "stage": "validation", "error": str(exc)})
        media_rows.append(row)

    decision = "APPROVED" if total >= REQUIRED else "REPROVED"
    save_report(decision)

except Exception as exc:
    errors.append({"stage": "fatal", "error": str(exc), "traceback": traceback.format_exc()})
    save_report("INCOMPLETE", str(exc))
    raise

if total < REQUIRED:
    print(
        f"QUALITY_BLOCK: {total:.3f}s únicos validados; mínimo exigido {REQUIRED}s. Produção bloqueada.",
        file=sys.stderr,
        flush=True
    )
    sys.exit(1)
