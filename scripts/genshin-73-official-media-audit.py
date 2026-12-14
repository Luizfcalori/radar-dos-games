import hashlib
import html
import json
import re
import subprocess
import sys
import traceback
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

ROOT = Path("genshin-73-audit")
MEDIA = ROOT / "media"
ROOT.mkdir(parents=True, exist_ok=True)
MEDIA.mkdir(parents=True, exist_ok=True)
REPORT = ROOT / "report.json"
REQUIRED = 120
MAX_SAMPLE_SECONDS = 130
PAGE_TIMEOUT = 20
MEDIA_TIMEOUT = 75
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/json,*/*"
}

sources = {
    "PlayStation Store": {
        "pages": [
            "https://store.playstation.com/en-us/concept/10000896/",
            "https://www.playstation.com/en-us/games/genshin-impact/"
        ],
        "attempts": [], "validated_unique_seconds": 0.0
    },
    "PlayStation Blog": {
        "pages": [
            "https://blog.playstation.com/?s=Genshin+Impact",
            "https://blog.playstation.com/tag/genshin-impact/",
            "https://blog.playstation.com/archive/2019/08/01/get-your-first-look-at-genshin-impact-a-new-open-world-adventure-coming-to-playstation-next-year/feed/",
            "https://blog.playstation.com/2020/08/06/genshin-impact-hits-ps4-this-fall/"
        ],
        "attempts": [], "validated_unique_seconds": 0.0
    },
    "Xbox": {
        "pages": [
            "https://www.xbox.com/en-US/games/store/genshin-impact/9N7TFFRRZCC9/0010"
        ],
        "attempts": [], "validated_unique_seconds": 0.0
    },
    "Xbox Wire": {
        "pages": [
            "https://news.xbox.com/en-us/?s=genshin+impact",
            "https://news.xbox.com/en-us/2024/11/19/genshin-impact-xbox-game-pass-ultimate-rewards/",
            "https://news.xbox.com/en-us/2024/08/20/genshin-impact-coming-to-xbox-on-november-20/"
        ],
        "attempts": [], "validated_unique_seconds": 0.0
    },
    "HoYoverse oficial": {
        "pages": [
            "https://genshin.hoyoverse.com/",
            "https://genshin.hoyoverse.com/en/news",
            "https://genshin.hoyoverse.com/en/news/detail/167646",
            "https://genshin.hoyoverse.com/en/news/detail/167569",
            "https://genshin.hoyoverse.com/pt/news/detail/167646",
            "https://genshin.hoyoverse.com/pt/news/detail/167569",
            "https://genshin.hoyoverse.com/m/en/news/detail/167646",
            "https://genshin.hoyoverse.com/en/news/detail/167566",
            "https://genshin.hoyoverse.com/en/news/detail/167656",
            "https://genshin.hoyoverse.com/en/news/detail/168248",
            "https://genshin.hoyoverse.com/en/news/detail/168261"
        ],
        "attempts": [], "validated_unique_seconds": 0.0
    },
    "YouTube oficial": {
        "pages": ["https://www.youtube.com/@GenshinImpact/videos"],
        "attempts": [], "validated_unique_seconds": 0.0
    }
}
candidates = []
seen_urls = set()
media_rows = []
errors = []
seen_hashes = {}
total = 0.0
session = requests.Session()

def command(args, timeout=MEDIA_TIMEOUT):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        class Result:
            returncode = 1
            stdout = ""
            stderr = str(exc)
        return Result()

def add_candidate(url, label, source, kind):
    url = html.unescape(url).replace("\\/", "/").replace("\\u0026", "&")
    url = url.rstrip("),.;]}")
    if not url.startswith("http") or url in seen_urls:
        return
    parsed = urlparse(url)
    if kind == "direct" and not re.search(r"\.(?:mp4|m3u8|webm)(?:$|[?#])", parsed.path + ("?" + parsed.query if parsed.query else ""), re.I):
        return
    seen_urls.add(url)
    candidates.append({"url": url, "label": label, "source": source, "kind": kind})

def normalize_body(body):
    body = html.unescape(body)
    body = body.replace("\\u0026", "&").replace("\\/", "/").replace("\\u003d", "=")
    return body

def extract_from_page(body, page, source):
    body = normalize_body(body)
    # Find all direct MP4/HLS/WebM references, including JSON-escaped CDN URLs.
    direct_pattern = r'https?://[^\s"\'<>\\]+?\.(?:mp4|m3u8|webm)(?:\?[^\s"\'<>\\]*)?'
    direct = set(re.findall(direct_pattern, body, flags=re.I))
    # Also capture relative media paths when they are explicitly in video/source fields.
    for raw in re.findall(r'(?i)(?:src|source|videoUrl|video_url|playUrl|play_url|manifest)\s*["\']?\s*[:=]\s*["\']([^"\']+\.(?:mp4|m3u8|webm)(?:\?[^"\']*)?)', body):
        direct.add(urljoin(page, raw.replace("\\/", "/")))
    embed_pattern = r'https?://(?:www\.)?(?:youtube\.com/(?:watch\?v=|embed/)[A-Za-z0-9_-]+|youtu\.be/[A-Za-z0-9_-]+)'
    embeds = set(re.findall(embed_pattern, body, flags=re.I))
    # Official blog/news pages sometimes expose only a YouTube thumbnail; use its video ID as a candidate URL.
    thumbnail_ids = set(re.findall(r'https?://i\.ytimg\.com/vi/([A-Za-z0-9_-]{11})/', body, flags=re.I))
    embeds.update("https://www.youtube.com/watch?v=" + video_id for video_id in thumbnail_ids)
    # Include iframe/embed URLs and discoverable official detail pages on HoYoverse.
    for url in sorted(direct):
        add_candidate(url, "Mídia direta encontrada em " + page, source, "direct")
    for url in sorted(embeds):
        embed_source = "PlayStation Blog" if source == "PlayStation Blog" else "YouTube oficial"
        add_candidate(url, "Vídeo incorporado/miniatura referenciada em " + page, embed_source, "youtube")
    detail_pages = set()
    if "hoyoverse.com" in urlparse(page).netloc:
        for detail_id in re.findall(r'/(?:m/)?(?:en|pt|ja|es|kr|zh-cn|zh-tw)?/?news/detail/(\d+)', body, flags=re.I):
            detail_pages.add("https://genshin.hoyoverse.com/en/news/detail/" + detail_id)
    return {"direct_media_discovered": len(direct), "youtube_embeds_discovered": len(embeds), "detail_pages_discovered": sorted(detail_pages)}

def save_report(decision="INCOMPLETE", fatal_error=None):
    for source, data in sources.items():
        data["candidate_urls_discovered"] = sum(1 for c in candidates if c["source"] == source)
        data["unique_urls_attempted"] = len(data["attempts"])
        data["videos_validated"] = sum(1 for row in media_rows if row["source"] == source and row.get("ffprobe_ok") and row.get("has_video"))
        data["unique_videos_counted"] = sum(1 for row in media_rows if row["source"] == source and row.get("counted_unique_seconds", 0) > 0)
        data["seconds_by_validated_video"] = [
            {"url": row["url"], "seconds": row.get("counted_unique_seconds", 0), "sha256": row.get("sha256")}
            for row in media_rows if row["source"] == source and row.get("counted_unique_seconds", 0) > 0
        ]
        data["validated_unique_seconds"] = round(float(data["validated_unique_seconds"]), 3)
    report = {
        "game": "Genshin Impact",
        "version": "7.3 The World She Loves",
        "posting_date": "2026-12-16",
        "required_unique_seconds": REQUIRED,
        "sample_cap_per_video_seconds": MAX_SAMPLE_SECONDS,
        "deduplication": "global URL deduplication plus SHA-256 content deduplication",
        "source_breakdown_seconds": {key: value["validated_unique_seconds"] for key, value in sources.items()},
        "total_unique_validated_seconds": round(total, 3),
        "decision": decision,
        "sources": sources,
        "candidate_inventory": candidates,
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

    for url, label in [
        ("https://www.youtube.com/watch?v=v-8PXQzDsRg", "Trailer oficial versão 7.3"),
        ("https://www.youtube.com/watch?v=OCC5F4cqTdc", "Events Overview oficial"),
        ("https://www.youtube.com/watch?v=Zi0amxcAoqs", "Special Program oficial")
    ]:
        add_candidate(url, label, "YouTube oficial", "youtube")

    # Fetch every explicitly configured official page, then crawl discovered HoYoverse 7.3 news detail pages.
    page_queue = []
    for source, data in sources.items():
        if source == "YouTube oficial":
            continue
        for page in data["pages"]:
            page_queue.append((source, page))
    visited_pages = set()
    while page_queue:
        source, page = page_queue.pop(0)
        if page in visited_pages:
            continue
        visited_pages.add(page)
        try:
            response = session.get(page, headers=HEADERS, timeout=PAGE_TIMEOUT)
            info = {
                "url": page, "http_status": response.status_code,
                "final_url": response.url,
                "redirect_chain": [item.status_code for item in response.history]
            }
            sources[source].setdefault("page_checks", []).append(info)
            response.raise_for_status()
            extracted = extract_from_page(response.text, response.url, source)
            info.update(extracted)
            if source == "HoYoverse oficial":
                for discovered in extracted["detail_pages_discovered"]:
                    if discovered not in visited_pages and len(visited_pages) + len(page_queue) < 45:
                        page_queue.append((source, discovered))
        except Exception as exc:
            sources[source].setdefault("page_errors", []).append({"url": page, "error": str(exc)})
            errors.append({"source": source, "stage": "page_fetch", "url": page, "error": str(exc)})

    # List official channel entries without authentication; no cookies, login, or anti-bot bypass.
    channel = command([
        "yt-dlp", "--flat-playlist", "--playlist-end", "100",
        "--dump-single-json", "https://www.youtube.com/@GenshinImpact/videos"
    ], timeout=45)
    sources["YouTube oficial"]["channel_listing"] = {
        "returncode": channel.returncode, "stderr": channel.stderr[-1200:]
    }
    if channel.returncode == 0:
        try:
            entries = json.loads(channel.stdout).get("entries", [])
            for entry in entries:
                title = entry.get("title") or ""
                if any(term in title.lower() for term in ("version 7.3", "the world she loves", "anastasya", "danica")):
                    video_id = entry.get("id")
                    if video_id:
                        add_candidate("https://www.youtube.com/watch?v=" + video_id, title, "YouTube oficial", "youtube")
        except Exception as exc:
            errors.append({"source": "YouTube oficial", "stage": "channel_parse", "error": str(exc)})

    # Persist inventory before downloading so failed/blocked attempts remain auditable.
    save_report("INCOMPLETE")

    for index, candidate in enumerate(candidates):
        output = MEDIA / (str(index).zfill(3) + "-media.mp4")
        if candidate["kind"] == "youtube":
            args = [
                "yt-dlp", "--no-warnings", "--no-playlist",
                "--download-sections", "*0-" + str(MAX_SAMPLE_SECONDS),
                "--force-keyframes-at-cuts", "-f", "best[ext=mp4]/best",
                "--merge-output-format", "mp4", "-o", str(output), candidate["url"]
            ]
        else:
            args = [
                "ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                "-rw_timeout", "20000000", "-i", candidate["url"],
                "-t", str(MAX_SAMPLE_SECONDS),
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c", "copy", str(output)
            ]
        result = command(args, timeout=MEDIA_TIMEOUT)
        attempt = {
            "url": candidate["url"], "label": candidate["label"],
            "returncode": result.returncode, "stderr": result.stderr[-1500:]
        }
        sources[candidate["source"]]["attempts"].append(attempt)

        if result.returncode != 0 or not output.exists() or output.stat().st_size < 20000:
            errors.append({
                "source": candidate["source"], "url": candidate["url"],
                "stage": "download", "error": result.stderr[-1500:] or "Arquivo ausente ou pequeno demais"
            })
            save_report("INCOMPLETE")
            continue

        probe = command([
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration,size",
            "-show_entries", "stream=codec_type,width,height,codec_name",
            "-of", "json", str(output)
        ], timeout=20)
        row = {
            "file": str(output), "source": candidate["source"],
            "url": candidate["url"], "bytes": output.stat().st_size,
            "ffprobe_ok": probe.returncode == 0, "counted_unique_seconds": 0.0
        }
        if probe.returncode != 0:
            row["ffprobe_error"] = probe.stderr[-1000:]
            media_rows.append(row)
            errors.append({"source": candidate["source"], "stage": "ffprobe", "error": probe.stderr[-1000:]})
            save_report("INCOMPLETE")
            continue

        try:
            metadata = json.loads(probe.stdout)
            duration = min(float(metadata.get("format", {}).get("duration", 0)), MAX_SAMPLE_SECONDS)
            has_video = any(stream.get("codec_type") == "video" for stream in metadata.get("streams", []))
            digest = hashlib.sha256(output.read_bytes()).hexdigest()
            row.update({"duration_seconds": round(duration, 3), "has_video": has_video, "sha256": digest})
            if duration > 0 and has_video:
                if digest not in seen_hashes:
                    seen_hashes[digest] = candidate["source"]
                    row["counted_unique_seconds"] = round(duration, 3)
                    sources[candidate["source"]]["validated_unique_seconds"] += duration
                    total += duration
                else:
                    row["duplicate_of_source"] = seen_hashes[digest]
            else:
                row["validation_error"] = "ffprobe não confirmou stream de vídeo e duração positiva"
        except Exception as exc:
            row["validation_error"] = str(exc)
            errors.append({"source": candidate["source"], "stage": "validation", "error": str(exc)})
        media_rows.append(row)
        save_report("INCOMPLETE")

    decision = "APPROVED" if total >= REQUIRED else "REPROVED"
    save_report(decision)

except Exception as exc:
    errors.append({"stage": "fatal", "error": str(exc), "traceback": traceback.format_exc()})
    save_report("INCOMPLETE", str(exc))
    raise

if total < REQUIRED:
    print(f"QUALITY_BLOCK: {total:.3f}s únicos validados; mínimo exigido {REQUIRED}s. Produção bloqueada.", file=sys.stderr, flush=True)
    sys.exit(1)
