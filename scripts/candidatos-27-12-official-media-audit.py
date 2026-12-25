#!/usr/bin/env python3
"""Auditoria de mídia oficial Ultimate Hunting 27/12/2026 + plano B Merge Match March (gate 120s).

Enumera páginas oficiais Steam/site, baixa no runner, valida com ffprobe e soma segundos únicos (dedupe por URL, asset e sha256).
"""
import hashlib, html, json, re, subprocess, sys
from pathlib import Path
import requests

ROOT = Path("candidatos-27-12-audit"); MEDIA = ROOT / "media"
MEDIA.mkdir(parents=True, exist_ok=True)
REQUIRED = 120
GAMES = {
    "Star Trek Voyager Year of Hell": ["https://store.steampowered.com/app/2643390/Star_Trek_Voyager__Across_the_Unknown/"],
    "Vivid World": ["https://store.steampowered.com/app/2468550/Vivid_World/"],
    "Ghost Keeper": ["https://store.steampowered.com/app/2708880/Ghost_Keeper/"],
}
EXPLICIT = {}
APPIDS = {"Star Trek Voyager Year of Hell": ["2643390"], "Vivid World": ["2468550"], "Ghost Keeper": ["2708880"]}

def run_cmd(args, timeout=180):
    try:
        return subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    except Exception as exc:
        class R: returncode = 1; stdout = ""; stderr = str(exc)
        return R()

def asset_key(url):
    return re.sub(r"\.(?:mp4|webm|m3u8)(?:\?.*)?$", "", url, flags=re.I)

report = {"required_unique_seconds": REQUIRED, "games": {}}
for game, pages in GAMES.items():
    slug = re.sub(r"[^a-z0-9]+", "-", game.lower()).strip("-")
    gdir = MEDIA / slug; gdir.mkdir(parents=True, exist_ok=True)
    entry = {"official_pages": [], "candidate_urls": [], "media": [], "errors": [],
             "total_unique_validated_seconds": 0.0, "decision": "INCOMPLETE"}
    candidates = list(EXPLICIT.get(game, []))
    for page in pages:
        try:
            res = requests.get(page, headers={"User-Agent": "Mozilla/5.0"}, timeout=45)
            res.raise_for_status()
            entry["official_pages"].append({"url": page, "http_status": res.status_code})
            body = html.unescape(res.text).replace("\\/", "/").replace("\\u002F", "/")
            for found in set(re.findall(r'https?[^"\'\s<>]+?\.(?:mp4|m3u8|webm)(?:\?[^"\'\s<>]*)?', body, re.I)):
                candidates.append(found.rstrip("\\);,]"))
            for vid in set(re.findall(r'(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=)|youtu\.be/)([A-Za-z0-9_-]{11})', body, re.I)):
                candidates.append("https://www.youtube.com/watch?v=" + vid)
        except Exception as exc:
            entry["official_pages"].append({"url": page, "error": str(exc)})
            entry["errors"].append({"stage": "official_page_fetch", "url": page, "error": str(exc)})
    allowed = APPIDS.get(game, [])
    candidates = [u for u in candidates if "steamstatic.com/store_trailers/" not in u or any("/store_trailers/" + a + "/" in u for a in allowed)]
    seen = set(); unique = []
    for u in candidates:
        if u not in seen: seen.add(u); unique.append(u)
    entry["candidate_urls"] = unique
    mp4_bases = {asset_key(u) for u in unique if ".mp4" in u.lower()}
    filtered = [u for u in unique if not (".webm" in u.lower() and asset_key(u) in mp4_bases)]
    hashes = {}; seen_assets = {}; total = 0.0
    for index, url in enumerate(filtered):
        out = gdir / (str(index).zfill(3) + ".mp4")
        if "youtube.com/watch" in url:
            proc = None
            for client in ["tv_embedded", "ios", "android_vr", "mweb", "web_creator"]:
                proc = run_cmd(["yt-dlp", "--no-warnings", "--no-playlist",
                                "--extractor-args", "youtube:player_client=" + client,
                                "-f", "best[ext=mp4]/best", "--merge-output-format", "mp4",
                                "-o", str(out), url], 150)
                if proc.returncode == 0 and out.exists() and out.stat().st_size >= 20000:
                    break
        else:
            proc = run_cmd(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", url,
                            "-t", "240", "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", str(out)], 180)
        if proc.returncode != 0 or not out.exists() or out.stat().st_size < 20000:
            entry["errors"].append({"stage": "download", "url": url,
                                    "error": (proc.stderr or "")[-1500:]})
            continue
        probe = run_cmd(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                         "-show_entries", "stream=codec_type,width,height", "-of", "json", str(out)], 40)
        row = {"url": url, "file": str(out), "ffprobe_ok": probe.returncode == 0,
               "counted_unique_seconds": 0.0}
        if probe.returncode == 0:
            try:
                meta = json.loads(probe.stdout)
                secs = float(meta.get("format", {}).get("duration", 0))
                vstreams = [s for s in meta.get("streams", []) if s.get("codec_type") == "video"]
                digest = hashlib.sha256(out.read_bytes()).hexdigest()
                row.update({"duration_seconds": round(secs, 3), "sha256": digest,
                            "width": vstreams[0].get("width") if vstreams else None,
                            "height": vstreams[0].get("height") if vstreams else None})
                if secs > 0 and vstreams:
                    if digest in hashes: row["duplicate_of"] = hashes[digest]
                    elif asset_key(url) in seen_assets: row["duplicate_of"] = seen_assets[asset_key(url)]
                    else:
                        hashes[digest] = url; seen_assets[asset_key(url)] = url
                        row["counted_unique_seconds"] = round(secs, 3); total += secs
            except Exception as exc:
                row["validation_error"] = str(exc)
        entry["media"].append(row)
    entry["total_unique_validated_seconds"] = round(total, 3)
    entry["decision"] = "APPROVED" if total >= REQUIRED else "REPROVED"
    report["games"][game] = entry
    print(game, entry["decision"], entry["total_unique_validated_seconds"])

(ROOT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
if not any(g["decision"] == "APPROVED" for g in report["games"].values()):
    print("QUALITY_BLOCK: nenhum candidato atingiu 120s.", file=sys.stderr); sys.exit(1)
