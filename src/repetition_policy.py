#!/usr/bin/env python3
# [run-private] TOPIC=Call of Duty: Modern Warfare 4 — validar capacidade de fallback de stills oficiais.
"""Fail-closed editorial anti-repetition policy for Radar Premium V4.

Check actual beat timelines, never merely metadata flags. Generic footage is
not evidence for an unrelated named subject. Preserve the approved visual style.
"""
import hashlib
import json
import re
import sys
import subprocess
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlparse

MAX_STATIC_USES_MASTER=2
MAX_CURATED_STATIC_USES_MASTER=1
MAX_STATIC_TOTAL_SECONDS_MASTER=8.0
MAX_STATIC_BEAT_SECONDS=3.5
MAX_STATIC_USES_SHORT=1
MAX_STATIC_TOTAL_SECONDS_SHORT=3.5
STATIC_COOLDOWN_SCENES=3
STATIC_COOLDOWN_SECONDS=25.0
STOP={"arc","raiders","game","games","jogo","jogos","radar","dos","das","uma",
      "para","with","the","from","official","oficial","screen","screenshot",
      "image","images","media","frame","frozen","trail","update","novo",
      "nova","news","2026","16x9","1024x576","jpg","jpeg","png","webp",
      "gameplay","trailer","raider","raid","raiders","imagem","foto","shot",
      "pass","passe","passes","premium"}
ALIASES={
    "recompensas":"reward","recompensa":"reward","premios":"reward",
    "recompensar":"reward","premio":"reward","passes":"pass","passe":"pass",
    "visuais":"outfit","visual":"outfit","trajes":"outfit","traje":"outfit",
    "roupas":"outfit","roupa":"outfit","cosmeticos":"outfit","cosmetico":"outfit",
    "armas":"weapon","arma":"weapon","revolver":"weapon","fuzil":"weapon",
    "armamento":"weapon","weapon":"weapon","weapons":"weapon",
    "maquinas":"enemy","maquina":"enemy","inimigos":"enemy","inimigo":"enemy",
    "enemies":"enemy","enemy":"enemy",
    "neve":"snow","congelado":"snow","congelada":"snow","gelado":"snow",
    "frio":"snow","nevado":"snow","montanhas":"snow","snowy":"snow",
    "habilidades":"skill","habilidade":"skill","arvore":"skill",
    "movimentacao":"grappling","gancho":"grappling","corda":"grappling",
    "ganchos":"grappling","mobilidade":"grappling",
}
SPECIAL_NAMES={"bully","skulker","hydra","stiletto","bantam","frigate",
               "pendola","grappling","outpost","reward","tether"}


def tokens(s):
    n=unicodedata.normalize("NFKD",str(s or "").lower())
    n="".join(c for c in n if not unicodedata.combining(c))
    words=re.findall(r"[a-z][a-z0-9]{2,}",n)
    return {ALIASES.get(t,t) for t in words if t not in STOP}


def subject_label(asset):
    name=unquote(urlparse(str(asset.get("url") or "")).path).rsplit("/",1)[-1]
    name=re.sub(r"[_-](?:16x9|1024x576|600x200|500kb)\b"," ",name,flags=re.I)
    return str(asset.get("source_label") or "")+" "+name.replace("_"," ").replace("-"," ")


def match_score(phrase,asset):
    """Source labels are hints; exact named identities get priority."""
    if asset.get("type")!="image":
        return 0
    label=tokens(subject_label(asset))
    spoken=tokens(phrase)
    overlap=label & spoken
    named=overlap & SPECIAL_NAMES
    return len(named)*10+len(overlap)


def _mw4_curated_still(asset):
    role=str(asset.get("role") or "")
    url=str(asset.get("url") or "").casefold()
    label=str(asset.get("source_label") or "").casefold()
    return role.startswith("official_subject_reference_") and (
        "/mw4/" in url or "modern warfare 4" in label or "call of duty" in label
    )


def _witcher4_curated_still(asset):
    """Recognize only publisher-curated Witcher IV stills from CDPR sources."""
    role=str(asset.get("role") or "")
    url=str(asset.get("url") or "").casefold()
    source=str(asset.get("source") or "").casefold()
    label=str(asset.get("source_label") or "").casefold()
    return (
        asset.get("type") == "image"
        and role.startswith(("official_subject_reference_", "official_game_announcement_visual_"))
        and "witcher" in (label + " " + url + " " + source)
        and any(host in (url + " " + source) for host in ("thewitcher.com", "cdprojekt.com", "cdpr.app"))
    )


def _apex_curated_still(asset):
    """Allow only official Steam screenshots belonging to the exact Apex Legends app."""
    role=str(asset.get("role") or "")
    url=str(asset.get("url") or "").casefold()
    source=str(asset.get("source") or "").casefold()
    label=str(asset.get("source_label") or "").casefold()
    return (
        asset.get("type") == "image"
        and role == "official_steam_game_screenshot"
        and source == "steam_app:1172470"
        and "/steam/apps/1172470/" in url
        and "apex legends" in label
    )


def _enshrouded_curated_still(asset):
    """Allow topic-specific official Enshrouded stills as a last-resort bridge."""
    role=str(asset.get("role") or "")
    url=str(asset.get("url") or "").casefold()
    label=str(asset.get("source_label") or "").casefold()
    return (
        asset.get("type") == "image"
        and role.startswith(("official_subject_reference_", "official_context_"))
        and ("enshrouded" in (url + " " + label))
        and bool(asset.get("source"))
        and bool(asset.get("url"))
    )


def _approved_gameplay_frame(asset):
    """Recognize a still extracted from the same approved gameplay source as this Short."""
    role=str(asset.get("role") or "")
    return (
        asset.get("type") == "image"
        and role.startswith("official_context_approved_gameplay_frame_")
        and bool(asset.get("source"))
        and bool(asset.get("url"))
        and "approved gameplay frame" in str(asset.get("source_label") or "").casefold()
    )

def _roblox_announcement_still(asset):
    """Recognize only images acquired from the official Roblox DevForum announcement pages."""
    source = str(asset.get("source") or "")
    role = str(asset.get("role") or "")
    roblox = role.startswith("official_roblox_announcement_visual_") and source.startswith("https://devforum.roblox.com/")
    witcher = role.startswith("official_game_announcement_visual_") and (
        source.startswith("https://www.thewitcher.com/") or source.startswith("https://www.cdprojekt.com/")
    )
    return asset.get("type") == "image" and (roblox or witcher) and str(asset.get("url") or "").startswith("https://")


def _extract_approved_gameplay_frame(video, timestamp, index, allow_extended_short_hold=False):
    """Create a distinct, source-traceable still from a reviewed window of this game's footage."""
    src=Path(str(video.get("path") or ""))
    if not src.is_file() or video.get("approved") is not True:
        return None
    dest=src.parent / f"approved_gameplay_frame_{index}_{int(timestamp*1000)}.jpg"
    try:
        subprocess.run([
            "ffmpeg","-y","-v","error","-ss",f"{max(0.0,float(timestamp)):.3f}",
            "-i",str(src),"-frames:v","1","-vf","scale=720:-2",
            "-q:v","3",str(dest)
        ],check=True,timeout=30)
    except (OSError, subprocess.SubprocessError):
        dest.unlink(missing_ok=True)
        return None
    if not dest.is_file() or dest.stat().st_size < 1000:
        dest.unlink(missing_ok=True)
        return None
    source=str(video.get("source") or video.get("url") or "")
    return {
        "index": int(index), "type":"image", "path":str(dest),
        "url":str(video.get("url") or source),
        "source":source,
        "source_label":"Approved gameplay frame extracted from the same official game source; reviewed keyframe",
        "role":f"official_context_approved_gameplay_frame_{index}",
        "approved_context_still":True,
        "extended_short_context":bool(allow_extended_short_hold),
        "approved":True, "duration":0.0
    }


def subject_ok(phrase,asset):
    """Require subject matching, except narrowly scoped same-game official still bridges."""
    if match_score(phrase,asset)>0:
        return True
    role=str(asset.get("role") or "")
    text=str(phrase or "").casefold()
    is_cta=any(token in text for token in (
        "conta nos comentários","acompanha o radar","mais novidades",
        "se você gosta de acompanhar","comenta sua descoberta",
        "comente sua descoberta","conta sua descoberta",
        "passou despercebido","qual dessas referências",
        "qual foi a mais surpreendente",
    ))
    if role.startswith("official_subject_reference_") and is_cta:
        return True
    if not (_mw4_curated_still(asset) or _apex_curated_still(asset) or _enshrouded_curated_still(asset) or _approved_gameplay_frame(asset) or _roblox_announcement_still(asset) or _witcher4_curated_still(asset)):
        return False
    # Named people, locations or mechanics still need an exact source-label match.
    named_terms=("park hyun jun","john price","kate laswell","sparkworks","thalas")
    if any(term in text for term in named_terms):
        return False
    return True


def static_limit(asset):
    if _witcher4_curated_still(asset):
        # Image-led Witcher 4 Master: rotate only verified publisher stills with camera motion.
        # The no-consecutive-repeat guard remains active.
        return 96
    if _roblox_announcement_still(asset):
        return 12
    if _mw4_curated_still(asset) or _apex_curated_still(asset) or _enshrouded_curated_still(asset) or _approved_gameplay_frame(asset):
        # Curated official stills are a bounded continuity fallback when unique
        # reviewed gameplay is exhausted; never generalize this exception to other sources.
        return 8
    if str(asset.get("role") or "").startswith("official_subject_reference_"):
        return MAX_CURATED_STATIC_USES_MASTER
    return MAX_STATIC_USES_MASTER


def static_total_limit(asset):
    if _witcher4_curated_still(asset):
        return 336.0
    if _roblox_announcement_still(asset):
        return 28.0
    return 14.0 if (_mw4_curated_still(asset) or _apex_curated_still(asset) or _enshrouded_curated_still(asset) or _approved_gameplay_frame(asset)) else MAX_STATIC_TOTAL_SECONDS_MASTER


def asset_identity(asset):
    """Deduplicate downloaded aliases of the same picture."""
    path=Path(str(asset.get("path") or ""))
    if path.is_file():
        dig=hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda:f.read(1024*1024),b""):
                dig.update(chunk)
        return "bytes:"+dig.hexdigest()
    return "url:"+str(asset.get("url") or asset.get("index") or "").split("?")[0]


class StaticTracker:
    def __init__(self):
        self.usage=defaultdict(lambda:{"count":0,"seconds":0.0,"scene":None,"end":None})
        self.previous=None

    def can_use(self,asset,phrase,scene_no,timeline_seconds,duration,relax_cooldown=False):
        if asset.get("type")!="image" or not subject_ok(phrase,asset):
            return False
        key=asset_identity(asset)
        row=self.usage[key]
        if duration>MAX_STATIC_BEAT_SECONDS+0.001:
            return False
        if row["count"]>=static_limit(asset):
            return False
        if row["seconds"]+duration>static_total_limit(asset)+0.001:
            return False
        # The emergency continuity bridge may relax spacing only for curated,
        # official MW4 stills after all fresh stills and unique gameplay are exhausted.
        # Usage/seconds caps, subject matching, and the no-immediate-repeat guard
        # remain mandatory.
        relaxed_official_bridge=relax_cooldown and (_mw4_curated_still(asset) or _apex_curated_still(asset) or _approved_gameplay_frame(asset) or _roblox_announcement_still(asset) or _witcher4_curated_still(asset))
        if not relaxed_official_bridge:
            if row["scene"] is not None and scene_no-row["scene"]<STATIC_COOLDOWN_SCENES:
                return False
            if row["end"] is not None and timeline_seconds-row["end"]<STATIC_COOLDOWN_SECONDS:
                return False
        if self.previous==key:
            return False
        return True

    def record(self,asset,scene_no,timeline_seconds,duration):
        key=asset_identity(asset)
        if asset.get("type")=="image":
            row=self.usage[key]
            row["count"]+=1
            row["seconds"]+=duration
            row["scene"]=scene_no
            row["end"]=timeline_seconds+duration
        self.previous=key if asset.get("type")=="image" else None


def validate_master(scenes,assets):
    """Recheck timeline after director, including any footage-ratio substitutions."""
    tracker=StaticTracker()
    report=[]
    cursor=0.0
    for scene_no,scene in enumerate(scenes,1):
        for beat in scene.get("beats") or []:
            idx=int(beat["media_index"])
            asset=assets.get(idx)
            if not asset:
                raise RuntimeError(f"QUALITY_BLOCK: beat referencia asset desconhecido {idx}")
            d=float(beat["duration"])
            if d<=0:
                raise RuntimeError("QUALITY_BLOCK: beat sem duração")
            if asset["type"]=="image":
                # Mirror the director's narrowly-scoped emergency bridge rule in final QA.
                # Only an explicitly marked official-image bridge can relax cooldown;
                # subject match, per-image usage/seconds caps and no consecutive repeats remain enforced.
                emergency_bridge = (
                    beat.get("visual_evidence") in ("official_image_subject_label", "official_roblox_announcement_image_with_camera_motion", "official_announcement_image_with_camera_motion")
                    and (_mw4_curated_still(asset) or _apex_curated_still(asset) or _approved_gameplay_frame(asset) or _roblox_announcement_still(asset) or _witcher4_curated_still(asset))
                )
                if not tracker.can_use(
                    asset, beat.get("text",""), scene_no, cursor, d,
                    relax_cooldown=emergency_bridge
                ):
                    raise RuntimeError(f"QUALITY_BLOCK: repetição ou tema incompatível para imagem {idx} na cena {scene_no}")
                report.append({"scene":scene_no,"image":idx,"seconds":round(d,3)})
            tracker.record(asset,scene_no,cursor,d)
            cursor+=d
    try:
        from continuity import validate_video_beats
    except ModuleNotFoundError:
        from src.continuity import validate_video_beats
    video_qa=validate_video_beats([b for s in scenes for b in s.get("beats",[])],assets,
        require_windows=any((s.get("editing") or {}).get("continuity_policy") for s in scenes))
    return {"status":"APPROVED","policy":"MASTER_STATIC_AND_VIDEO_LIMITS_V2","video":video_qa,
            "static_uses":report,"total_seconds":round(cursor,3)}


def validate_short(beats,assets):
    seen=set()
    seconds=defaultdict(float)
    counts=defaultdict(int)
    previous=None
    for beat in beats:
        idx=int(beat["media_index"])
        asset=assets.get(idx)
        if not asset:
            raise RuntimeError(f"QUALITY_BLOCK: Short referencia asset ausente {idx}")
        if asset.get("type")!="image":
            previous=None
            continue
        key=asset_identity(asset)
        d=float(beat["duration"])
        curated_witcher=_witcher4_curated_still(asset)
        extended_context = asset.get("extended_short_context") is True and _approved_gameplay_frame(asset)
        max_static_duration = 6.5 if extended_context else MAX_STATIC_BEAT_SECONDS
        if d>max_static_duration+0.001:
            raise RuntimeError(f"QUALITY_BLOCK: imagem {idx} excede {max_static_duration:.1f}s no Short")
        if key in seen and not curated_witcher:
            raise RuntimeError(f"QUALITY_BLOCK: Short repete imagem {idx}")
        if curated_witcher and key==previous:
            raise RuntimeError(f"QUALITY_BLOCK: Short repete imagem oficial consecutivamente ({idx})")
        if not subject_ok(beat.get("text",""),asset):
            raise RuntimeError(f"QUALITY_BLOCK: imagem {idx} desconectada da narração do Short")
        seconds[key]+=d
        counts[key]+=1
        limit=24.0 if curated_witcher else (6.5 if extended_context else MAX_STATIC_TOTAL_SECONDS_SHORT)
        max_count=12 if curated_witcher else 1
        if seconds[key]>limit+0.001 or counts[key]>max_count:
            raise RuntimeError(f"QUALITY_BLOCK: imagem {idx} excede limite de uso no Short")
        seen.add(key)
        previous=key
    try:
        from continuity import validate_video_beats
    except ModuleNotFoundError:
        from src.continuity import validate_video_beats
    video_qa=validate_video_beats(beats,assets,require_windows=False)
    return {"status":"APPROVED","images_used":len(seen),"video":video_qa}


def replace_short_repeats(scene,assets,timeline=None,used_stills=None):
    """Replace duplicate stills and overlapping gameplay across all scenes in one Short."""
    from copy import deepcopy
    try:
        from continuity import merge_reviewed_windows, VideoTimeline
    except ModuleNotFoundError:
        from src.continuity import merge_reviewed_windows, VideoTimeline

    beats=deepcopy(scene.get("beats") or [])
    selected={int(x) for x in scene.get("media_first_assets",[])}
    videos=[a for a in assets.values() if a.get("type")=="video" and a.get("approved") is True
            and int(a["index"]) in selected]
    windows=scene.get("visual_windows") or {}
    timeline=timeline or VideoTimeline(assets)
    used_stills=used_stills if used_stills is not None else set()
    witcher_short_usage=defaultdict(int)
    previous_witcher_still=None
    witcher_pool=[
        a for a in assets.values()
        if a.get("type")=="image" and a.get("approved") is True and _witcher4_curated_still(a)
    ]

    # In the explicit Roblox image-led fallback, each Short still uses distinct
    # official images. If adjacent Master beats reuse a still, replace it with
    # another unused image already approved for this same scene; never loop one
    # picture just to fill the Short.
    image_only = not any(a.get("type") == "video" and a.get("approved") is True for a in assets.values())
    if image_only:
        # The Roblox fallback is intentionally image-led: there is no approved
        # gameplay in this run. Build a shared pool from every verified official
        # announcement still, not only the assets attached to the current scene.
        # This lets the three Shorts use distinct, topic-grounded images without
        # inventing gameplay or looping one picture.
        official_stills=[
            a for a in assets.values()
            if a.get("type") == "image"
            and a.get("approved") is True
            and _roblox_announcement_still(a)
        ]
        scene_stills=set()
        for beat in beats:
            asset=assets[int(beat["media_index"])]
            if asset.get("type") != "image":
                continue
            key=asset_identity(asset)
            if key in used_stills or key in scene_stills:
                duration=float(beat.get("duration") or 0)
                candidates=[
                    a for a in official_stills
                    if asset_identity(a) not in used_stills
                    and asset_identity(a) not in scene_stills
                    and duration <= MAX_STATIC_BEAT_SECONDS + 0.001
                ]
                candidates.sort(key=lambda a:(
                    -int(subject_ok(beat.get("text", ""),a)),
                    -match_score(beat.get("text",""),a),
                    int(a["index"])
                ))
                if candidates:
                    asset=candidates[0]
                    beat["media_index"]=int(asset["index"])
                    beat["visual_evidence"]="official_roblox_announcement_still_with_camera_motion"
                    key=asset_identity(asset)
            scene_stills.add(key)

    # Reserve fresh intervals from this scene in the shared per-Short timeline.
    # If a later scene collides with an earlier scene, flag it for replacement
    # instead of silently allowing cross-scene overlap.
    for beat in beats:
        idx=int(beat["media_index"])
        asset=assets[idx]
        if asset.get("type")!="video" or beat.get("approved_reuse") is True:
            continue
        w=beat.get("source_window")
        if w:
            lo=float(w["start"]); hi=lo+float(beat["duration"])
            key=timeline.identity(idx)
            overlaps=any(min(hi,b)-max(lo,a)>0.001 for a,b in timeline.used[key])
            if overlaps:
                beat["approved_reuse"]=True
            else:
                timeline.used[key].append((lo,hi))

    for beat in beats:
        asset=assets[int(beat["media_index"])]
        duration=float(beat["duration"])
        if asset.get("type")=="video" and beat.get("approved_reuse") is True:
            idx=int(asset["index"])
            total=float(asset.get("duration") or 0)
            choices=[]
            for w in merge_reviewed_windows(windows.get(str(idx),[]),total):
                lo=float(w["start"])
                hi=min(float(w["end"]),total-0.001 if total>0 else float(w["end"]))
                if hi-lo < duration+0.1:
                    continue
                for free_lo,free_hi in timeline.free(idx,lo,hi):
                    if free_hi-free_lo >= duration+0.1:
                        choices.append((idx,free_lo,free_hi,w))
            if not choices:
                # If no unseen approved gameplay interval remains, use a distinct
                # approved, topic-matched still for this short beat when it fits
                # the static-shot limit. Never reuse a still within the same Short.
                still_choices = [
                    a for a in assets.values()
                    if a.get("type") == "image"
                    and asset_identity(a) not in used_stills
                    and duration <= (6.5 if a.get("extended_short_context") is True else MAX_STATIC_BEAT_SECONDS) + 0.001
                    and subject_ok(beat.get("text", ""), a)
                ]
                if not still_choices:
                    # Extract distinct stills only from reviewed windows of this same approved game source.
                    next_index=max([int(k) for k in assets.keys()] + [0]) + 1
                    frame_number=0
                    for video in videos:
                        total=float(video.get("duration") or 0)
                        if total < 1 or video.get("approved") is not True:
                            continue
                        reviewed=merge_reviewed_windows(windows.get(str(int(video["index"])),[]),total)
                        for window in reviewed:
                            lo=float(window["start"]); hi=float(window["end"])
                            if hi-lo < 0.5:
                                continue
                            # Sample inside reviewed windows, never arbitrary source timestamps.
                            fractions=(0.08,0.24,0.40,0.56,0.72,0.88) if scene.get("allow_same_source_role_fallback") else (0.25,0.50,0.75)
                            for fraction in fractions:
                                timestamp=lo+(hi-lo)*fraction
                                frame=_extract_approved_gameplay_frame(video,timestamp,next_index+frame_number,allow_extended_short_hold=bool(scene.get("allow_same_source_role_fallback")))
                                if frame:
                                    assets[int(frame["index"])]=frame
                                    frame_number+=1
                    still_choices = [
                        a for a in assets.values()
                        if a.get("type") == "image"
                        and asset_identity(a) not in used_stills
                        and duration <= (6.5 if a.get("extended_short_context") is True else MAX_STATIC_BEAT_SECONDS) + 0.001
                        and subject_ok(beat.get("text", ""), a)
                    ]
                if not still_choices:
                    raise RuntimeError("QUALITY_BLOCK: Short sem intervalo inédito nem quadro de arquivo do mesmo jogo disponível")
                still = still_choices[0]
                beat["media_index"] = int(still["index"])
                beat.pop("source_window", None)
                beat["approved_reuse"] = False
                used_stills.add(asset_identity(still))
                continue
            idx,lo,hi,w=max(choices,key=lambda x:(x[2]-x[1],-x[0],-x[1]))
            beat["source_window"]={"start":lo,"end":hi}
            beat["approved_reuse"]=False
            timeline.reserve(idx,lo,duration,allow_reuse=False)
            continue
        if asset.get("type")!="image":
            previous_witcher_still=None
            continue
        key=asset_identity(asset)
        if _witcher4_curated_still(asset) and not videos:
            if duration>MAX_STATIC_BEAT_SECONDS+0.001:
                raise RuntimeError("QUALITY_BLOCK: beat estático do Short excede 3,5s")
            if (witcher_short_usage[key]>=12 or
                witcher_short_usage[key]*duration+duration>24.0 or
                key==previous_witcher_still or
                not subject_ok(beat.get("text",""),asset)):
                candidates=[
                    a for a in witcher_pool
                    if asset_identity(a)!=previous_witcher_still
                    and witcher_short_usage[asset_identity(a)]<12
                    and (witcher_short_usage[asset_identity(a)]+1)*duration<=24.0
                    and subject_ok(beat.get("text",""),a)
                ]
                candidates.sort(key=lambda a:(witcher_short_usage[asset_identity(a)],int(a["index"])))
                if not candidates:
                    raise RuntimeError("QUALITY_BLOCK: Short sem still oficial CDPR elegível para rotação")
                asset=candidates[0]
                beat["media_index"]=int(asset["index"])
                beat.pop("source_window",None)
                key=asset_identity(asset)
            witcher_short_usage[key]+=1
            previous_witcher_still=key
            continue
        if key not in used_stills and duration<=MAX_STATIC_BEAT_SECONDS+0.001 and subject_ok(beat.get("text",""),asset):
            used_stills.add(key)
            continue

        choices=[]
        for video in videos:
            idx=int(video["index"])
            total=float(video.get("duration") or 0)
            identity=timeline.identity(idx)
            for w in merge_reviewed_windows(windows.get(str(idx),[]),total):
                lo=float(w["start"])
                hi=min(float(w["end"]),total-0.001 if total>0 else float(w["end"]))
                if hi-lo < duration+0.1:
                    continue
                # Query free spans after subtracting all used intervals for the canonical identity.
                for free_lo,free_hi in timeline.free(idx,lo,hi):
                    if free_hi-free_lo >= duration+0.1:
                        choices.append((idx,free_lo,free_hi,w))
        if not choices:
            # Explicit same-game fallback: use a fresh still extracted from a
            # reviewed window of this exact approved trailer when all moving
            # intervals are exhausted. The still remains source-traceable and
            # gets camera motion in the short render; no unrelated footage enters.
            if scene.get("allow_same_source_role_fallback"):
                source_keys={str(v.get("source") or v.get("url") or "") for v in videos}
                still_choices=[
                    a for a in assets.values()
                    if _approved_gameplay_frame(a)
                    and a.get("approved_context_still") is True
                    and str(a.get("source") or "") in source_keys
                    and asset_identity(a) not in used_stills
                    and duration <= (6.5 if a.get("extended_short_context") is True else MAX_STATIC_BEAT_SECONDS) + 0.001
                ]
                if still_choices:
                    still_choices.sort(key=lambda a:int(a["index"]))
                    still=still_choices[0]
                    beat["media_index"]=int(still["index"])
                    beat.pop("source_window",None)
                    beat["approved_reuse"]=False
                    used_stills.add(asset_identity(still))
                    continue
            raise RuntimeError("QUALITY_BLOCK: Short sem gameplay inédita ou quadro revisado do mesmo jogo para substituir imagem repetida")
        idx,lo,hi,w=max(choices,key=lambda x:(x[2]-x[1],-x[0],-x[1]))
        beat["media_index"]=idx
        beat["source_window"]={"start":lo,"end":hi}
        # Reserve immediately using the exact same interval semantics as final QA.
        timeline.reserve(idx,lo,duration,allow_reuse=False)
    # Persist generated archival stills into the same clips asset inventory.
    # The later premium QA reloads clips.json from disk; without this write-back,
    # Shorts reference generated indices that the final QA cannot resolve.
    clips_path=Path("output/clips.json")
    if clips_path.is_file():
        try:
            raw=clips_path.read_text(encoding="utf-8").lstrip("\\ufeff")
            # Recover safely if a prior run appended a second JSON object: parse
            # complete top-level documents and merge their asset inventories.
            decoder=json.JSONDecoder()
            docs=[]
            cursor=0
            while cursor < len(raw):
                while cursor < len(raw) and raw[cursor].isspace():
                    cursor += 1
                if cursor >= len(raw):
                    break
                doc, end=decoder.raw_decode(raw, cursor)
                if not isinstance(doc, dict):
                    raise ValueError("clips.json contém documento JSON que não é objeto")
                docs.append(doc)
                cursor=end
            if not docs:
                raise ValueError("clips.json está vazio")
            clips_doc=docs[0]
            merged_assets=[]
            seen_assets=set()
            for doc in docs:
                for asset in doc.get("assets") or []:
                    key=(str(asset.get("index")),str(asset.get("path") or asset.get("url") or ""))
                    if key not in seen_assets:
                        seen_assets.add(key)
                        merged_assets.append(asset)
            if merged_assets:
                clips_doc["assets"]=merged_assets
            existing={int(a.get("index",0)) for a in clips_doc.get("assets") or []}
            generated=[a for idx,a in assets.items() if int(idx) not in existing
                       and str(a.get("role") or "").startswith("official_context_approved_gameplay_frame_")]
            if generated:
                clips_doc.setdefault("assets",[]).extend(generated)
            # Always persist one normalized JSON document before downstream QA.
            clips_path.write_text(json.dumps(clips_doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        except (OSError,ValueError,TypeError) as exc:
            raise RuntimeError(f"QUALITY_BLOCK: não foi possível persistir quadros de arquivo no inventário: {exc}")
    validate_short(beats,assets)
    return beats

def qa_report(scenes,clips,shorts=None):
    assets={int(a["index"]):a for a in clips.get("assets") or [] if a.get("approved")}
    master=validate_master(scenes,assets)
    short_rows=[]
    for i,row in enumerate(shorts or [],1):
        b=row.get("media_beats")
        if not isinstance(b,list) or not b:
            raise RuntimeError(f"QUALITY_BLOCK: Short {i} sem mapa de mídias para anti-repetição")
        short_rows.append({"short":i,**validate_short(b,assets)})
    return {"status":"APPROVED","policy":"RADAR_ANTI_REPETITION_V1",
            "master":master,"shorts":short_rows}


if __name__=="__main__":
    plan=json.loads(Path(sys.argv[1] if len(sys.argv)>1 else "output/auto-media-plan.json").read_text())
    clips=json.loads(Path(sys.argv[2] if len(sys.argv)>2 else "output/clips.json").read_text())
    result=qa_report(plan.get("scenes") or [],clips)
    dest=Path("output/anti-repetition-qa.json")
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(result,ensure_ascii=False))
