#!/usr/bin/env python3
import hashlib,json,re,subprocess,sys,html
from pathlib import Path
from urllib.parse import urlparse
import requests
ROOT=Path("fatal-fury-reina-audit"); MEDIA=ROOT/"media"; MEDIA.mkdir(parents=True,exist_ok=True)
REQUIRED=120
SOURCES={
 "Steam app 2492040 e DLCs/Season Pass":["https://store.steampowered.com/app/2492040/FATAL_FURY_City_of_the_Wolves/","https://store.steampowered.com/dlc/2492040/"],
 "PlayStation Store":["https://store.playstation.com/pt-br/concept/10009499","https://store.playstation.com/pt-br/product/JP0576-PPSA19359_00-PS5JPGAROU07COTW","https://store.playstation.com/pt-br/product/JP0576-PPSA19359_00-PS5FFCOTWS3NEWED"],
 "Xbox/Microsoft Store":["https://www.xbox.com/pt-BR/games/store/fatal-fury-city-of-the-wolves/9P9M35WVGCK9"],
 "SNK oficial":["https://www.snk-corp.co.jp/us/press/2026/tekken-8-newcomer-reina-the-mysterious-purple-lightning-electrifies-in-fatal-fury-city-of-the-wolves-character-trailer-out-now/","https://www.snk-corp.co.jp/us/games/fatalfury-cotw/products/","https://www.snk-corp.co.jp/us/games/fatalfury-cotw/patchnotes/v3.5.3/"],
 "YouTube oficial SNK":["https://www.youtube.com/@SNKOFFICIAL/videos","https://youtu.be/DsKLICAsKfY","https://www.youtube.com/watch?v=yUfX76Br3I0","https://www.youtube.com/watch?v=0eH34A28Esw"]}
VIDEOS=[
 ("https://youtu.be/DsKLICAsKfY","Reina character trailer","YouTube oficial SNK"),
 ("https://www.youtube.com/watch?v=yUfX76Br3I0","Reina trailer 2","YouTube oficial SNK"),
 ("https://www.youtube.com/watch?v=0eH34A28Esw","Developer Match - REINA VS NIGHTMARE GEESE","YouTube oficial SNK")]
def cmd(args,timeout=180):
 try:return subprocess.run(args,text=True,capture_output=True,timeout=timeout)
 except Exception as e:
  class R: returncode=1; stdout=""; stderr=str(e)
  return R()
report={"topic":"Fatal Fury: City of the Wolves — Reina","required_unique_seconds":REQUIRED,"source_breakdown_seconds":{},"total_unique_validated_seconds":0.0,"decision":"INCOMPLETE","sources":{},"media":[],"errors":[]}
candidates=[]
for source,urls in SOURCES.items():
 report["sources"][source]={"official_pages":[],"candidate_urls":[],"download_attempts":[],"validated_unique_seconds":0.0}
 for page in urls:
  try:
   res=requests.get(page,headers={"User-Agent":"Mozilla/5.0"},timeout=45);res.raise_for_status()
   report["sources"][source]["official_pages"].append({"url":page,"http_status":res.status_code,"final_url":res.url})
   if "youtube.com/@SNKOFFICIAL/videos" in page: continue
   body=html.unescape(res.text).replace("\\/","/")
   # Extract MP4/WebM/HLS assets, including escaped JSON URLs and query-string URLs.
   for u in set(re.findall(r'https?[^"\'\s<>]+?\.(?:mp4|m3u8|webm)(?:\?[^"\'\s<>]*)?',body,re.I)):
    u=u.rstrip("\\);,]")
    candidates.append((u,"Embedded official video asset",source,"direct"))
   # Extract embedded YouTube/Vimeo player links from official storefront/SNK pages.
   for vid in set(re.findall(r'(?:youtube(?:-nocookie)?\.com/(?:embed/|watch\?v=)|youtu\.be/)([A-Za-z0-9_-]{11})',body,re.I)):
    candidates.append(("https://www.youtube.com/watch?v="+vid,"Embedded official video",source,"youtube"))
  except Exception as e:
   report["sources"][source]["official_pages"].append({"url":page,"error":str(e)})
   report["errors"].append({"source":source,"stage":"official_page_fetch","url":page,"error":str(e)})
# Enumerate official SNK channel; keep matching uploads as additional candidates.
listing=cmd(["yt-dlp","--flat-playlist","--playlist-end","500","--dump-single-json","https://www.youtube.com/@SNKOFFICIAL/videos"],150)
report["sources"]["YouTube oficial SNK"]["channel_enumeration"]={"returncode":listing.returncode,"stderr":listing.stderr[-2000:]}
if listing.returncode==0:
 try:
  for e in json.loads(listing.stdout).get("entries",[]):
   title=e.get("title") or ""
   if re.search(r"reina|fatal fury|city of the wolves",title,re.I) and e.get("id"):
    candidates.append(("https://www.youtube.com/watch?v="+e["id"],title,"YouTube oficial SNK","youtube"))
 except Exception as e: report["errors"].append({"source":"YouTube oficial SNK","stage":"channel_listing_parse","error":str(e)})
for u,label,source in VIDEOS:candidates.append((u,label,source,"youtube"))
# Stable URL deduplication before downloading.
seen=set();unique=[]
for c in candidates:
 if c[0] not in seen: seen.add(c[0]);unique.append(c)
for s in report["sources"]: report["sources"][s]["candidate_urls"]=[x[0] for x in unique if x[2]==s]
# Prefer MP4 when the same store asset is exposed in both MP4 and WebM; do not count two encodings.
mp4_bases=set()
for u,_,_,kind in unique:
 if kind=="direct" and ".mp4" in u.lower(): mp4_bases.add(re.sub(r"\.(?:mp4|webm|m3u8)(?:\?.*)?$","",u,flags=re.I))
filtered=[]
for c in unique:
 u,_,_,kind=c
 if kind=="direct" and ".webm" in u.lower() and re.sub(r"\.(?:mp4|webm|m3u8)(?:\?.*)?$","",u,flags=re.I) in mp4_bases: continue
 filtered.append(c)
hashes={};total=0.0;seen_asset_keys={}
for i,(url,label,source,kind) in enumerate(filtered):
 out=MEDIA/(str(i).zfill(3)+".mp4")
 if kind=="youtube":
  # Try distinct public YouTube player clients; some runners are blocked on the default web client.
  p=None; attempts=[]
  for client in ["tv_embedded","ios","android_vr","mweb","web_creator"]:
   p=cmd(["yt-dlp","--no-warnings","--no-playlist","--extractor-args","youtube:player_client="+client,"-f","best[ext=mp4]/best","--merge-output-format","mp4","-o",str(out),url],150)
   attempts.append({"client":client,"returncode":p.returncode,"stderr":p.stderr[-1200:]})
   if p.returncode==0 and out.exists() and out.stat().st_size>=20000: break
  report["sources"][source]["download_attempts"].append({"url":url,"label":label,"fallback_attempts":attempts,"returncode":p.returncode if p else 1})
 else:
  p=cmd(["ffmpeg","-nostdin","-y","-loglevel","error","-i",url,"-t","240","-map","0:v:0","-map","0:a:0?","-c","copy",str(out)],180)
  report["sources"][source]["download_attempts"].append({"url":url,"label":label,"returncode":p.returncode,"stderr":p.stderr[-1500:]})
 if p.returncode!=0 or not out.exists() or out.stat().st_size<20000:
  report["errors"].append({"source":source,"stage":"download","url":url,"error":p.stderr[-2000:] or "Download failed or file smaller than 20KB"})
  continue
 q=cmd(["ffprobe","-v","error","-show_entries","format=duration","-show_entries","stream=codec_type","-of","json",str(out)],40)
 row={"source":source,"url":url,"label":label,"file":str(out),"ffprobe_ok":q.returncode==0,"counted_unique_seconds":0.0}
 if q.returncode:
  row["ffprobe_error"]=q.stderr[-1500:];report["errors"].append({"source":source,"stage":"ffprobe","url":url,"error":q.stderr[-1500:]})
 else:
  try:
   meta=json.loads(q.stdout);secs=float(meta.get("format",{}).get("duration",0));has_video=any(x.get("codec_type")=="video" for x in meta.get("streams",[]))
   digest=hashlib.sha256(out.read_bytes()).hexdigest()
   asset_key=re.sub(r"\.(?:mp4|webm|m3u8)(?:\?.*)?$","",url,flags=re.I)
   row.update({"duration_seconds":round(secs,3),"has_video":has_video,"sha256":digest})
   if secs>0 and has_video:
    if digest in hashes: row["duplicate_of"]=hashes[digest]
    elif asset_key in seen_asset_keys: row["duplicate_of"]=seen_asset_keys[asset_key]
    else:
     hashes[digest]=url;seen_asset_keys[asset_key]=url
     row["counted_unique_seconds"]=round(secs,3)
     report["sources"][source]["validated_unique_seconds"]+=secs;total+=secs
  except Exception as e: row["validation_error"]=str(e)
 report["media"].append(row)
report["source_breakdown_seconds"]={k:round(v["validated_unique_seconds"],3) for k,v in report["sources"].items()}
report["total_unique_validated_seconds"]=round(total,3)
report["decision"]="APPROVED" if total>=REQUIRED else "REPROVED"
(ROOT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(json.dumps(report,ensure_ascii=False,indent=2))
if total<REQUIRED:
 print(f"QUALITY_BLOCK: {total:.3f}s unique; minimum {REQUIRED}s.",file=sys.stderr);sys.exit(1)
