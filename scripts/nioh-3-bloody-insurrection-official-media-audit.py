import hashlib, html, json, re, subprocess, sys, traceback
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests

ROOT=Path("nioh-3-audit"); MEDIA=ROOT/"media"; ROOT.mkdir(exist_ok=True); MEDIA.mkdir(exist_ok=True)
REPORT=ROOT/"report.json"; REQUIRED=120; CAP=130
HEADERS={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
PAGES={
 "Steam oficial":[
  "https://store.steampowered.com/app/3681010/Nioh_3/?cc=us&l=english",
  "https://store.steampowered.com/app/4003950/Nioh_3_Hell_Rising/?cc=us&l=english",
  "https://store.steampowered.com/dlc/3681010/?cc=us&l=english",
  "https://store.steampowered.com/api/appdetails?appids=3681010&cc=us&l=en",
  "https://store.steampowered.com/api/appdetails?appids=4003950&cc=us&l=en",
  "https://store.steampowered.com/news/app/3681010/",
  "https://store.steampowered.com/news/app/3681010/view/716796267953389636"
 ],
 "PlayStation oficial":[
  "https://store.playstation.com/pt-br/concept/10014010/",
  "https://store.playstation.com/pt-br/product/EP4108-PPSA32785_00-NIOH3DLC00000001",
  "https://www.playstation.com/pt-br/games/nioh-3/",
  "https://www.playstation.com/en-is/games/nioh-3/"
 ],
 "KOEI TECMO America":[
  "https://www.koeitecmoamerica.com/news/koei-tecmo-celebrates-the-10th-anniversary-of-the-nioh-franchise-by-announcing-bloody-insurrection-dlc-and-nioh-3-complete-edition/",
  "https://www.koeitecmoamerica.com/news/nioh-3s-brutal-and-bloody-first-dlc-hell-rising-launches-worldwide/",
  "https://www.koeitecmoamerica.com/news/travel-to-the-keian-era-with-hell-rising-the-first-dlc-for-nioh-3-coming-aug-19-2026/",
  "https://www.koeitecmoamerica.com/news/open-the-gates-of-hell-and-conquer-the-crucible-in-koei-tecmos-nioh-3-now-available/"
 ],
 "Team NINJA oficial":[
  "https://www.teamninja-studio.com/nioh3/us/",
  "https://www.teamninja-studio.com/nioh3/us/dlc/",
  "https://www.teamninja-studio.com/nioh3/us/news/index.html"
 ]
}
CHANNELS={
 "KOEI TECMO America":"https://www.youtube.com/@KoeiTecmoAmerica/videos",
 "KOEI TECMO Europe":"https://www.youtube.com/@KOEITECMOEUROPE/videos",
 "KOEI TECMO Japan":"https://www.youtube.com/@KOEITECMOofficial/videos",
 "Team NINJA oficial":"https://www.youtube.com/@TeamNINJAStudio/videos"
}
sources={k:{"pages":v,"attempts":[],"validated_unique_seconds":0.0,"page_checks":[]} for k,v in PAGES.items()}
sources["YouTube oficial"]={"pages":list(CHANNELS.values()),"attempts":[],"validated_unique_seconds":0.0,"page_checks":[]}
candidates=[]; seen_urls=set(); rows=[]; errors=[]; hashes={}; visual_library=[]; total=0.0; session=requests.Session()

def run(args,timeout=110):
 try: return subprocess.run(args,capture_output=True,text=True,timeout=timeout)
 except Exception as e:
  class R: returncode=1; stdout=""; stderr=str(e)
  return R()

def add(url,label,source,kind):
 url=html.unescape(url).replace("\\/","/").replace("\\u0026","&").rstrip("),.;]}")
 if not url.startswith("http") or url in seen_urls: return
 if kind=="direct" and not re.search(r"\.(mp4|m3u8|webm)(?:$|[?#])",url,re.I): return
 seen_urls.add(url); candidates.append({"url":url,"label":label,"source":source,"kind":kind})

def extract(body,page,source):
 body=html.unescape(body).replace("\\/","/").replace("\\u0026","&")
 direct=set(re.findall(r'https?://[^\s"\'<>\\]+?\.(?:mp4|m3u8|webm)(?:\?[^\s"\'<>\\]*)?',body,re.I))
 # Exclude decorative site chrome/background loops; keep named teaser/trailer/PV assets.
 def is_decorative(u):
  low=urlparse(u).path.lower()
  return ("/favicon/" in low or re.search(r"/(?:stage|bg-sp|field-sp)\.webm$",low) is not None
          or ("/store_item_assets/" in low and "/extras/" in low))
 direct={u for u in direct if not is_decorative(u)}
 for u in re.findall(r'(?i)(?:src|videoUrl|video_url|playUrl|manifest)\s*[=:]\s*["\']([^"\']+\.(?:mp4|m3u8|webm)(?:\?[^"\']*)?)',body):
  resolved=urljoin(page,u)
  if not is_decorative(resolved): direct.add(resolved)
 ids=set(re.findall(r'(?:youtube\.com/(?:embed/|watch\?v=)|youtu\.be/)([A-Za-z0-9_-]{11})',body,re.I))
 ids.update(re.findall(r'https?://i\.ytimg\.com/vi/([A-Za-z0-9_-]{11})/',body,re.I))
 for u in direct: add(u,"Mídia direta referenciada em "+page,source,"direct")
 for vid in ids: add("https://www.youtube.com/watch?v="+vid,"Vídeo incorporado/referenciado em "+page,"YouTube oficial","youtube")
 return {"direct_media_discovered":len(direct),"youtube_video_ids_discovered":len(ids)}

def visual_frames(path):
 try:
  p=subprocess.run(["ffmpeg","-v","error","-i",str(path),"-vf","fps=1,scale=16:16:flags=area,format=gray","-frames:v",str(CAP),"-f","rawvideo","-pix_fmt","gray","pipe:1"],capture_output=True,timeout=45)
  if p.returncode!=0: return []
  raw=p.stdout; size=256
  return [bytes((v >> 4) for v in raw[i:i+size]) for i in range(0,len(raw)-size+1,size)]
 except Exception: return []

def visual_duplicate(frames, previous):
 if not frames: return None
 for old_source,old_frames in previous:
  if not old_frames: continue
  ratio=min(len(frames),len(old_frames))/max(len(frames),len(old_frames))
  if ratio < 0.94: continue
  n=min(len(frames),len(old_frames)); matches=0
  for i in range(n):
   a,b=frames[i],old_frames[i]
   diff=sum(abs(x-y) for x,y in zip(a,b))/(len(a)*15)
   if diff < 0.12: matches+=1
  if n and matches/n >= 0.88: return old_source
 return None

def report(decision="INCOMPLETE",fatal=None):
 for name,d in sources.items():
  d["candidate_urls_discovered"]=sum(c["source"]==name for c in candidates)
  d["unique_urls_attempted"]=len(d["attempts"])
  d["videos_validated"]=sum(r.get("ffprobe_ok") and r.get("has_video") and r["source"]==name for r in rows)
  d["unique_videos_counted"]=sum(r.get("counted_unique_seconds",0)>0 and r["source"]==name for r in rows)
  d["seconds_by_video"]=[{"title":r.get("label"),"url":r["url"],"seconds":r.get("counted_unique_seconds",0),"sha256":r.get("sha256"),"visual_fingerprint":r.get("visual_fingerprint"),"duplicate_of_source":r.get("duplicate_of_source"),"duplicate_of_visual_source":r.get("duplicate_of_visual_source")} for r in rows if r["source"]==name]
  d["validated_unique_seconds"]=round(d["validated_unique_seconds"],3)
 obj={"game":"Nioh 3","topic":"Bloody Insurrection DLC","posting_date":"2026-12-16","release_date":"2026-12-17","required_unique_seconds":REQUIRED,"sample_cap_per_video_seconds":CAP,"deduplication":"Global URL, SHA-256 and normalized low-resolution visual-frame fingerprint comparison; localized/re-encoded copies count once.","source_breakdown_seconds":{k:v["validated_unique_seconds"] for k,v in sources.items()},"total_unique_validated_seconds":round(total,3),"decision":decision,"sources":sources,"candidate_inventory":candidates,"media":rows,"errors":errors,"fatal_error":fatal}
 REPORT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print(json.dumps(obj,ensure_ascii=False,indent=2),flush=True)

try:
 brief=json.loads(Path("production/manual-brief-nioh-3-bloody-insurrection-2026-12-16.json").read_text(encoding="utf-8"))
 REQUIRED=int(brief.get("minimum_unique_video_seconds",120))
 fixed=[
 ("ra04S_JrvwY","Bloody Insurrection DLC Vol. 2 First Look Trailer","YouTube oficial"),
 ("NKTfluzN7iE","Hell Rising DLC Vol. 1 Launch Trailer","YouTube oficial"),
 ("kbaQTQsoIVc","Hell Rising DLC Vol. 1 First Look Trailer","YouTube oficial"),
 ("UBFe0EMCVg0","Hell Rising DLC Vol. 1 official trailer","YouTube oficial"),
 ("ZuVyVYrVl-U","Nioh 3 Launch Trailer","YouTube oficial")
 ]
 for vid,label,src in fixed: add("https://www.youtube.com/watch?v="+vid,label,src,"youtube")

 for source,pages in PAGES.items():
  for page in pages:
   try:
    r=session.get(page,headers=HEADERS,timeout=25); check={"url":page,"http_status":r.status_code,"final_url":r.url,"bytes":len(r.content)}
    sources[source]["page_checks"].append(check); r.raise_for_status()
    check.update(extract(r.text,r.url,source))
   except Exception as e:
    sources[source].setdefault("page_errors",[]).append({"url":page,"error":str(e)})
    errors.append({"source":source,"stage":"page_fetch","url":page,"error":str(e)})

 # Official channel enumerations: filter all listed Nioh 3-related videos, with no authentication or bypass.
 for owner,url in CHANNELS.items():
  p=run(["yt-dlp","--flat-playlist","--playlist-end","250","--dump-single-json",url],timeout=100)
  sources["YouTube oficial"].setdefault("channel_listing",[]).append({"channel":owner,"returncode":p.returncode,"stderr":p.stderr[-1000:]})
  if p.returncode==0:
   try:
    for e in json.loads(p.stdout).get("entries",[]):
     title=e.get("title") or ""; low=title.lower()
     if any(x in low for x in ["nioh 3","nioh3","hell rising","bloody insurrection","bloody"]):
      vid=e.get("id")
      if vid: add("https://www.youtube.com/watch?v="+vid,title,"YouTube oficial","youtube")
   except Exception as e: errors.append({"source":"YouTube oficial","stage":"channel_parse","error":str(e)})

 report()
 for i,c in enumerate(candidates):
  out=MEDIA/(str(i).zfill(3)+"-media.mp4")
  if c["kind"]=="youtube":
   args=["yt-dlp","--no-warnings","--no-playlist","--download-sections","*0-"+str(CAP),"--force-keyframes-at-cuts","-f","best[ext=mp4]/best","--merge-output-format","mp4","-o",str(out),c["url"]]
  else:
   args=["ffmpeg","-nostdin","-y","-loglevel","error","-rw_timeout","30000000","-i",c["url"],"-t",str(CAP),"-map","0:v:0","-map","0:a:0?","-c","copy",str(out)]
  d=run(args,timeout=140)
  sources[c["source"]]["attempts"].append({"url":c["url"],"label":c["label"],"returncode":d.returncode,"stderr":d.stderr[-1200:]})
  if d.returncode or not out.exists() or out.stat().st_size<20000:
   errors.append({"source":c["source"],"url":c["url"],"stage":"download","error":d.stderr[-1200:] or "Arquivo inexistente/pequeno"})
   report(); continue
  p=run(["ffprobe","-v","error","-show_entries","format=duration,size","-show_entries","stream=codec_type,codec_name","-of","json",str(out)],timeout=25)
  row={"file":str(out),"url":c["url"],"label":c["label"],"source":c["source"],"bytes":out.stat().st_size,"ffprobe_ok":p.returncode==0,"counted_unique_seconds":0.0}
  if p.returncode==0:
   try:
    meta=json.loads(p.stdout); duration=min(float(meta.get("format",{}).get("duration",0)),CAP)
    video=any(x.get("codec_type")=="video" for x in meta.get("streams",[]))
    digest=hashlib.sha256(out.read_bytes()).hexdigest()
    row.update({"duration_seconds":round(duration,3),"has_video":video,"sha256":digest})
    if duration>0 and video:
     frames=visual_frames(out)
     visual_sig=hashlib.sha256(b"".join(frames)).hexdigest() if frames else None
     row["visual_fingerprint"]=visual_sig
     duplicate_visual=visual_duplicate(frames,visual_library) if frames else None
     if digest in hashes:
      row["duplicate_of_source"]=hashes[digest]
     elif duplicate_visual:
      row["duplicate_of_visual_source"]=duplicate_visual
     else:
      hashes[digest]=c["source"]
      if frames: visual_library.append((c["source"],frames))
      row["counted_unique_seconds"]=round(duration,3)
      sources[c["source"]]["validated_unique_seconds"]+=duration; total+=duration
    else: row["validation_error"]="ffprobe não confirmou vídeo e duração positiva"
   except Exception as e: row["validation_error"]=str(e)
  else: row["ffprobe_error"]=p.stderr[-1000:]
  rows.append(row); report()
 decision="APPROVED" if total>=REQUIRED else "REPROVED"
 report(decision)
except Exception as e:
 errors.append({"stage":"fatal","error":str(e),"traceback":traceback.format_exc()}); report("INCOMPLETE",str(e)); raise
if total<REQUIRED:
 print(f"QUALITY_BLOCK: {total:.3f}s únicos; mínimo {REQUIRED}s.",file=sys.stderr,flush=True); sys.exit(1)
