#!/usr/bin/env python3
"""Auditoria de mídia oficial Lone City 30/12/2026 + planos B Mourning Tide/Overbooked (gate 120s)."""
import hashlib, json, os, re, subprocess, sys
from pathlib import Path
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode
import requests

ROOT = Path("lone-city-30-12-audit")
MEDIA = ROOT / "media"
ROOT.mkdir(parents=True, exist_ok=True); MEDIA.mkdir(parents=True, exist_ok=True)
REQ = 120.0
GAMES = {
    "Lone City": ["https://store.steampowered.com/app/3764180/Lone_City/", "https://store.steampowered.com/news/app/3764180/view/675139239859455285"],
    "Mourning Tide": ["https://store.steampowered.com/app/2799050/Mourning_Tide/"],
    "Overbooked": ["https://store.steampowered.com/app/4482970/Overbooked/", "https://store.steampowered.com/app/4915850/Overbooked_Demo/"],
    "99 Nights in the Apocalypse": ["https://store.steampowered.com/app/4362490/"],
    "Massive Frontier": ["https://store.steampowered.com/app/4578730/"],
    "Trouble Thief": ["https://store.steampowered.com/app/5075030/Trouble_Thief/"],
}
EXPLICIT = {
    "Lone City": ["https://www.youtube.com/watch?v=PmC-q79AQIw"],
    "Mourning Tide": ["https://www.youtube.com/watch?v=8D3iN0oh9J8", "https://www.youtube.com/watch?v=R4edXUeTpkI", "https://www.youtube.com/watch?v=eHNBYPzpZpI"],
    "Massive Frontier": ["https://www.youtube.com/watch?v=MKqup5tLcdM"],
}
APPIDS = {"Lone City": ["3764180"], "Mourning Tide": ["2799050"], "Overbooked": ["4482970", "4915850"], "99 Nights in the Apocalypse": ["4362490"], "Massive Frontier": ["4578730"], "Trouble Thief": ["5075030"]}
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}

def norm(u):
    p = urlparse(u.strip()); q = [(k,v) for k,v in parse_qsl(p.query) if not k.lower().startswith(("utm_","feature","si","ref"))]
    return urlunparse((p.scheme.lower(), p.netloc.lower().replace("www.","",1), p.path.rstrip("/") or "/", "", urlencode(q), ""))

def slug(s): return re.sub(r"[^a-z0-9]+","-",s.lower()).strip("-")

def run(cmd, timeout=600):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr

def probe(path):
    code,out,err = run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_type,width,height,r_frame_rate,avg_frame_rate","-of","json",str(path)],120)
    if code: raise RuntimeError(err[-1000:])
    d=json.loads(out); streams=d.get("streams",[]); v=[s for s in streams if s.get("codec_type")=="video"]
    if not v: raise RuntimeError("no video stream")
    s=v[0]; fps_raw=s.get("avg_frame_rate") or s.get("r_frame_rate") or "0/1"
    try:
        a,b=fps_raw.split("/"); fps=float(a)/float(b) if float(b) else 0
    except Exception: fps=0
    return {"duration":float(d["format"]["duration"]),"width":int(s.get("width") or 0),"height":int(s.get("height") or 0),"fps":fps,"has_audio":any(x.get("codec_type")=="audio" for x in streams)}

def steam_candidates(appid):
    urls=[]
    for cc in ["BR","US"]:
        try:
            r=requests.get("https://store.steampowered.com/api/appdetails",params={"appids":appid,"cc":cc,"l":"portuguese"},headers=HEADERS,timeout=30)
            data=(r.json().get(appid) or {}).get("data") or {}
            for m in data.get("movies") or []:
                for k in ["mp4","webm"]:
                    v=m.get(k) or {}
                    if isinstance(v,dict):
                        for q in ["max","480"]:
                            if v.get(q): urls.append(v[q])
            # also scan serialized data for movie CDN mp4/webm links
            blob=json.dumps(data)
            urls += re.findall(r"https?://[^\"' ]+\.(?:mp4|webm)(?:\?[^\"' ]*)?",blob)
        except Exception as e:
            print("steam api error",appid,cc,e,file=sys.stderr)
    return urls

def enumerate_game(name):
    found=[]
    for u in GAMES[name]: found.append(u)
    for u in EXPLICIT.get(name,[]): found.append(u)
    for appid in APPIDS.get(name,[]): found += steam_candidates(appid)
    # yt-dlp enumerate official pages/channels (flat)
    for src in list(GAMES[name])+list(EXPLICIT.get(name,[])):
        code,out,err=run(["yt-dlp","--flat-playlist","--dump-single-json","--no-warnings",src],300)
        if code==0:
            try:
                d=json.loads(out)
                entries=d.get("entries") or [d]
                for e in entries:
                    if not e: continue
                    u=e.get("webpage_url") or e.get("url")
                    if u and str(u).startswith("http"): found.append(u)
            except Exception: pass
        else:
            print("enumerate failed",name,src,err[-500:],file=sys.stderr)
    seen=set(); out=[]
    for u in found:
        u=u.replace("\\/","/")
        n=norm(u)
        if n not in seen:
            seen.add(n); out.append(u)
    return out

def download(url,dest_base):
    # direct media file
    if re.search(r"\.(mp4|webm|mov)(\?|$)",url,re.I):
        ext="."+re.search(r"\.(mp4|webm|mov)",url,re.I).group(1).lower()
        dest=dest_base.with_suffix(ext)
        with requests.get(url,headers=HEADERS,timeout=120,stream=True) as r:
            r.raise_for_status()
            with open(dest,"wb") as f:
                for chunk in r.iter_content(1024*1024): f.write(chunk)
        return dest
    tmpl=str(dest_base)+".%(ext)s"
    code,out,err=run(["yt-dlp","--no-playlist","--no-warnings","-f","bv*[height<=1080]+ba/b[height<=1080]/b","--merge-output-format","mp4","-o",tmpl,url],900)
    if code: raise RuntimeError(err[-1500:])
    files=sorted(dest_base.parent.glob(dest_base.name+".*"))
    files=[f for f in files if f.suffix.lower() in {".mp4",".webm",".mkv",".mov"}]
    if not files: raise RuntimeError("download produced no media file")
    return max(files,key=lambda p:p.stat().st_size)

def main():
    report={"topic":"Ultimate Hunting 27/12/2026 (+ Merge Match March)","required_unique_seconds":REQ,"total_unique_validated_seconds":0,"decision":"REPROVED","games":{},"errors":[]}
    seen_hashes={}
    for name in GAMES:
        g={"decision":"REPROVED","total_unique_validated_seconds":0,"candidates":[],"media":[]}
        report["games"][name]=g
        try: candidates=enumerate_game(name)
        except Exception as e:
            report["errors"].append({"game":name,"stage":"enumerate","error":str(e)}); candidates=[]
        g["candidates"]=candidates
        print(name,"candidates",len(candidates),flush=True)
        for i,url in enumerate(candidates,1):
            if g["total_unique_validated_seconds"]>=REQ and name==list(GAMES)[0]:
                pass
            item={"url":url,"normalized_url":norm(url),"counted_unique_seconds":0,"valid":False}
            g["media"].append(item)
            try:
                dest=download(url,MEDIA/f"{slug(name)}-{i:02d}")
                info=probe(dest); h=hashlib.sha256(dest.read_bytes()).hexdigest()
                item.update(info); item["file"]=str(dest); item["sha256"]=h; item["size_bytes"]=dest.stat().st_size
                valid = info["duration"]>0 and info["width"]>=1280 and info["height"]>=720
                item["valid"]=bool(valid)
                if valid and h not in seen_hashes:
                    seen_hashes[h]=url; item["counted_unique_seconds"]=round(info["duration"],3)
                    g["total_unique_validated_seconds"]=round(g["total_unique_validated_seconds"]+info["duration"],3)
                elif h in seen_hashes:
                    item["duplicate_of"]=seen_hashes[h]
                print(name,i,url,info,"counted",item["counted_unique_seconds"],flush=True)
            except Exception as e:
                item["error"]=str(e)[-1500:]; print("ERROR",name,url,e,file=sys.stderr,flush=True)
        g["decision"]="APPROVED" if g["total_unique_validated_seconds"]>=REQ else "REPROVED"
    first=list(GAMES)[0]
    report["total_unique_validated_seconds"]=report["games"][first]["total_unique_validated_seconds"]
    report["decision"]=report["games"][first]["decision"]
    (ROOT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
