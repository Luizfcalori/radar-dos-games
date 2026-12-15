#!/usr/bin/env python3
import hashlib,json,re,subprocess,sys
from pathlib import Path
import requests
ROOT=Path("fatal-fury-reina-audit"); MEDIA=ROOT/"media"; MEDIA.mkdir(parents=True,exist_ok=True)
REQUIRED=120
SOURCES={
 "Steam app 2492040 e DLCs/Season Pass":[
  "https://store.steampowered.com/app/2492040/FATAL_FURY_City_of_the_Wolves/",
  "https://store.steampowered.com/dlc/2492040/"
 ],
 "PlayStation Store":[
  "https://store.playstation.com/pt-br/concept/10009499",
  "https://store.playstation.com/pt-br/product/JP0576-PPSA19359_00-PS5JPGAROU07COTW",
  "https://store.playstation.com/pt-br/product/JP0576-PPSA19359_00-PS5FFCOTWS3NEWED"
 ],
 "Xbox/Microsoft Store":[
  "https://www.xbox.com/pt-BR/games/store/fatal-fury-city-of-the-wolves/9P9M35WVGCK9"
 ],
 "SNK oficial":[
  "https://www.snk-corp.co.jp/us/press/2026/tekken-8-newcomer-reina-the-mysterious-purple-lightning-electrifies-in-fatal-fury-city-of-the-wolves-character-trailer-out-now/",
  "https://www.snk-corp.co.jp/us/games/fatalfury-cotw/products/",
  "https://www.snk-corp.co.jp/us/games/fatalfury-cotw/patchnotes/v3.5.3/"
 ],
 "YouTube oficial SNK":[
  "https://www.youtube.com/@SNKOFFICIAL/videos",
  "https://youtu.be/DsKLICAsKfY",
  "https://www.youtube.com/watch?v=yUfX76Br3I0",
  "https://www.youtube.com/watch?v=0eH34A28Esw"
 ]}
VIDEOS=[
 ("https://youtu.be/DsKLICAsKfY","Reina character trailer (SNK OFFICIAL)","YouTube oficial SNK"),
 ("https://www.youtube.com/watch?v=yUfX76Br3I0","Reina trailer 2 (SNK official channel; validate channel identity)","YouTube oficial SNK"),
 ("https://www.youtube.com/watch?v=0eH34A28Esw","Developer Match - REINA VS NIGHTMARE GEESE (SNK OFFICIAL)","YouTube oficial SNK")]
def cmd(args,timeout=180):
 try:return subprocess.run(args,text=True,capture_output=True,timeout=timeout)
 except Exception as e:
  class R: returncode=1; stdout=""; stderr=str(e)
  return R()
report={"topic":"Fatal Fury: City of the Wolves — Reina","required_unique_seconds":REQUIRED,"source_breakdown_seconds":{},"total_unique_validated_seconds":0.0,"decision":"INCOMPLETE","sources":{},"media":[],"errors":[]}
candidates=[]
for source,urls in SOURCES.items():
 report["sources"][source]={"official_pages":[],"candidate_urls":[],"download_attempts":[],"validated_unique_seconds":0.0}
 for url in urls:
  try:
   x=requests.get(url,headers={"User-Agent":"Mozilla/5.0"},timeout=35)
   report["sources"][source]["official_pages"].append({"url":url,"http_status":x.status_code,"final_url":x.url})
   x.raise_for_status()
   if "youtube.com/@SNKOFFICIAL/videos" in url:
    continue
   # Collect direct video assets embedded in official store/site pages. They will still be
   # attributed to the storefront where discovered and deduplicated globally by SHA-256.
   for media_url in set(re.findall(r'https?://[^"\\s<>]+?\\.(?:mp4|m3u8|webm)(?:\\?[^"\\s<>]*)?',x.text,re.I)):
    candidates.append((media_url,"Embedded official media asset",source,"direct"))
  except Exception as e:
   report["errors"].append({"source":source,"stage":"official_page_fetch","url":url,"error":str(e)})
# Enumerate the SNK OFFICIAL channel for additional Reina/Fatal Fury uploads.
listing=cmd(["yt-dlp","--flat-playlist","--playlist-end","500","--dump-single-json","https://www.youtube.com/@SNKOFFICIAL/videos"],timeout=150)
report["sources"]["YouTube oficial SNK"]["channel_enumeration"]={"returncode":listing.returncode,"stderr":listing.stderr[-2000:]}
if listing.returncode==0:
 try:
  for entry in json.loads(listing.stdout).get("entries",[]):
   title=entry.get("title") or ""
   if re.search(r"reina|fatal fury|city of the wolves",title,re.I):
    vid=entry.get("id")
    if vid:candidates.append(("https://www.youtube.com/watch?v="+vid,title,"YouTube oficial SNK","youtube"))
 except Exception as e:report["errors"].append({"source":"YouTube oficial SNK","stage":"channel_listing_parse","error":str(e)})
for url,label,source in VIDEOS:candidates.append((url,label,source,"youtube"))
# Deduplicate URLs before downloads; identical content from storefront and YouTube will be
# deduplicated again using the SHA-256 of the actual downloaded media.
seen=set(); unique=[]
for c in candidates:
 if c[0] not in seen:seen.add(c[0]);unique.append(c)
hashes={};total=0.0
for i,(url,label,source,kind) in enumerate(unique):
 out=MEDIA/(str(i).zfill(3)+".mp4")
 if kind=="youtube":
  p=cmd(["yt-dlp","--no-warnings","--no-playlist","-f","best[ext=mp4]/best","--merge-output-format","mp4","-o",str(out),url])
 else:
  p=cmd(["ffmpeg","-nostdin","-y","-loglevel","error","-i",url,"-t","180","-map","0:v:0","-map","0:a:0?","-c","copy",str(out)])
 attempt={"url":url,"label":label,"returncode":p.returncode,"stderr":p.stderr[-2000:]}
 report["sources"][source]["download_attempts"].append(attempt)
 if p.returncode!=0 or not out.exists() or out.stat().st_size<20000:
  report["errors"].append({"source":source,"stage":"download","url":url,"error":p.stderr[-2000:] or "Arquivo não criado ou menor que 20KB"})
  continue
 q=cmd(["ffprobe","-v","error","-show_entries","format=duration,size","-show_entries","stream=codec_type","-of","json",str(out)],timeout=40)
 row={"source":source,"url":url,"label":label,"file":str(out),"ffprobe_ok":q.returncode==0,"counted_unique_seconds":0.0}
 if q.returncode!=0:
  row["ffprobe_error"]=q.stderr[-2000:];report["errors"].append({"source":source,"stage":"ffprobe","url":url,"error":q.stderr[-2000:]})
 else:
  try:
   meta=json.loads(q.stdout);secs=float(meta.get("format",{}).get("duration",0))
   has_video=any(s.get("codec_type")=="video" for s in meta.get("streams",[]))
   digest=hashlib.sha256(out.read_bytes()).hexdigest()
   row.update({"duration_seconds":round(secs,3),"has_video":has_video,"sha256":digest})
   if secs>0 and has_video:
    if digest in hashes:row["duplicate_of"]=hashes[digest]
    else:
     hashes[digest]=source;row["counted_unique_seconds"]=round(secs,3)
     report["sources"][source]["validated_unique_seconds"]+=secs;total+=secs
  except Exception as e:row["validation_error"]=str(e)
 report["media"].append(row)
report["source_breakdown_seconds"]={k:round(v["validated_unique_seconds"],3) for k,v in report["sources"].items()}
report["total_unique_validated_seconds"]=round(total,3)
report["decision"]="APPROVED" if total>=REQUIRED else "REPROVED"
(ROOT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\\n",encoding="utf-8")
print(json.dumps(report,ensure_ascii=False,indent=2))
if total<REQUIRED:
 print(f"QUALITY_BLOCK: {total:.3f}s únicos; mínimo {REQUIRED}s.",file=sys.stderr);sys.exit(1)
