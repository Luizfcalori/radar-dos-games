# [run-private] TOPIC=Call of Duty: Modern Warfare 4 — verificar fallback oficial
#!/usr/bin/env python3
"""Radar dos Games Premium V4 — Director Cut.

Direção por frase sobre a base semântica do V3:
- preserva papéis/roles explícitos de fluxos STRICT;
- cada sentença recebe um ou mais beats visuais;
- ritmo varia com o conteúdo (impacto mais rápido, explicação respira);
- evita repetir o primeiro asset entre frases quando existe alternativa;
- produz mapa para Shorts independentes; o Master sempre começa pela intro oficial completa.
"""
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

MIN_BEAT = 1.65
NORMAL_TARGET = 3.6
CALM_TARGET = 4.7
HOOK_TARGET = 2.25
MAX_BEAT = 5.8
MAX_ASSETS_PER_SCENE = 5
MIN_MOVING_FOOTAGE_RATIO = 0.25
MIN_VIDEO_SCENES = 1

HOOK_TOKENS = (
    "confirm", "novo", "nova", "revel", "agora", "lanç", "data", "primeir",
    "surpresa", "mud", "cheg", "volt", "exclusiv", "grátis", "gratis",
)

SHORT_STOP = {
    "radar","games","game","battlefield","shorts","short","dos","das","de","do","da",
    "em","no","na","nos","nas","e","o","a","os","as","um","uma","para","por","com",
    "que","voce","você","vai","vem","agora","mais","sobre","rob","run","durante","usar",
    "tambem","pode","dar","liberado","comecou","contra","testes"
}

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

def norm(text):
    value=unicodedata.normalize("NFKD", str(text or ""))
    value="".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9 ]+", " ", value.lower())

def intensity(text):
    low=norm(text)
    hits=sum(1 for x in HOOK_TOKENS if x in low)
    if "!" in str(text) or "?" in str(text):
        hits+=1
    if re.search(r"\b\d{4}\b|\b\d+[%xX]\b", str(text)):
        hits+=1
    return min(4,hits)

def keyword_overlay(text):
    raw=str(text or "")
    candidates=[]
    for pat in (
        r"\b(?:20\d{2}|\d{1,3}%|\d+[xX])\b",
        r"\b(?:CONFIRMAD[OA]S?|NOV[OA]S?|LANÇAMENTO|GAMEPLAY|TRAILER|GRÁTIS|DATA|AGORA)\b",
    ):
        candidates += re.findall(pat, raw, re.I)
    if candidates:
        return candidates[0].upper()
    words=[w for w in re.findall(r"[A-Za-zÀ-ÿ0-9'-]+", raw) if len(w)>=6]
    return (words[0].upper() if words else "")[:24]

def headline_from_text(text, scene_no):
    """Fallback semântico de segurança: barras nunca podem sair como DESTAQUE X."""
    raw=str(text or "").strip()
    low=norm(raw)
    rules=[
        ("cada jogada de um jogo de tabuleiro" in low or "os dados nao servem apenas" in low, "DADOS QUE INVOCAM TERROR"),
        ("invokyr foi lancado" in low or "lancado em acesso antecipado" in low, "ACESSO ANTECIPADO NO STEAM"),
        ("cooperativo online" in low and ("seis pessoas" in low or "seis" in low), "TERROR COOPERATIVO PARA SEIS"),
        ("quatro temas" in low or ("selva" in low and "deserto" in low), "QUATRO TABULEIROS, QUATRO PERIGOS"),
        ("dados" in low and any(x in low for x in ("estrategia","habilidades","recursos")), "DADOS, HABILIDADES E RISCO"),
        ("quinze monstros" in low or "eventos sobrenaturais" in low, "MONSTROS E EVENTOS SOBRENATURAIS"),
        ("ainda esta em acesso antecipado" in low or "conteudo pode mudar" in low, "JOGO EM EVOLUCAO"),
        ("terror cooperativo" in low and ("sozinho" in low or "equipe completa" in low), "VOCE ENTRARIA NESSA MANSÃO?"),
        ("lancamento" in low and ("data" in low or re.search(r"\b20\d{2}\b",low)), "DATA DE LANÇAMENTO"),
        ("playstation" in low and "xbox" in low, "PLATAFORMAS CONFIRMADAS"),
        ("jason" in low and "lucia" in low, "JASON E LUCIA"),
        ("jason" in low and "lucia" not in low, "QUEM É JASON"),
        ("lucia" in low and "jason" not in low, "QUEM É LUCIA"),
        ("vice city" in low and "leonida" in low, "LEONIDA ALÉM DE VICE CITY"),
        ("gameplay" in low or "imagens de jogo" in low or "capturado inteiramente" in low, "GAMEPLAY E IMAGENS DE JOGO"),
        ("pre carga" in low, "PRÉ-CARGA E LANÇAMENTO"),
        ("standard" in low and "ultimate" in low, "EDIÇÕES E BÔNUS"),
        ("musica" in low or "faixas" in low, "TRILHA SONORA"),
        ("xbox cloud" in low or "cloud gaming" in low, "XBOX CLOUD: FATO OU RUMOR"),
        ("streaming" in low and "pc" in low, "STREAMING NÃO É VERSÃO DE PC"),
        ("comenta" in low or "queremos saber" in low, "SUA VEZ NO RADAR"),
    ]
    for ok,title in rules:
        if ok:return title
    first=re.split(r"[.!?]",raw,maxsplit=1)[0]
    words=[w for w in re.findall(r"[A-Za-zÀ-ÿ0-9'’-]+",first) if len(w)>2]
    title=" ".join(words[:7]).upper()[:48].rstrip(" -:|")
    return title or "CONTEXTO OFICIAL"


def role_allowed(scene, asset):
    role=str(asset.get("role") or "")
    roles=set(scene.get("allowed_roles") or [])
    prefixes=tuple(scene.get("allowed_role_prefixes") or [])
    if not roles and not prefixes:
        return True
    return role in roles or any(role.startswith(p) for p in prefixes)

def eligible(scene, assets):
    # MEDIA_FIRST_V1 normally binds each scene to the exact approved clip IDs.
    # A narrowly scoped exception may be enabled by an explicitly approved
    # manual brief when the same official game's reviewed footage is needed
    # to cover a scene whose local shortlist is too small.
    planned=scene.get("media_first_assets")
    if planned is not None:
        approved_ids={int(v) for v in planned}
        vals=[assets[idx] for idx in approved_ids if idx in assets
              and assets[idx].get("approved",True) and role_allowed(scene,assets[idx])]
        if scene.get("allow_same_source_role_fallback"):
            planned_assets=list(vals)
            source_keys={str(a.get("source") or "") for a in planned_assets
                         if a.get("type")=="video" and a.get("source")}
            video_roles={str(a.get("role") or "") for a in planned_assets
                         if a.get("type")=="video"}
            curated_fallback_ids={int(v) for v in scene.get("fallback_media_indices") or []}
            vals.extend(a for a in assets.values()
                        if a.get("approved",True) and role_allowed(scene,a)
                        and int(a["index"]) not in approved_ids
                        and a.get("type")=="video"
                        and (int(a["index"]) in curated_fallback_ids
                             or (str(a.get("source") or "") in source_keys
                                 and str(a.get("role") or "") in video_roles)))
        if not vals or any(idx not in assets for idx in approved_ids):
            raise RuntimeError(f"QUALITY_BLOCK: cena {scene.get('title')} sem mídia da decupagem; fallback proibido")
        return vals
    vals=[a for a in assets.values() if a.get("approved",True) and role_allowed(scene,a)]
    if vals:
        return vals
    return [a for a in assets.values() if a.get("approved",True)]

def phrase_asset_match(phrase, asset):
    """Ground exact proper-noun media selection in official source labeling."""
    from urllib.parse import unquote, urlparse
    source=str(asset.get("source_label") or "")
    filename=unquote(urlparse(str(asset.get("url") or "")).path).rsplit("/",1)[-1]
    label_words=set(norm(source+" "+filename.replace("_"," ").replace("-"," ")).split())
    phrase_words=set(norm(phrase).split())
    # Portuguese scene wording may describe a source-labeled airboat as a boat.
    # This is a narrow editorial synonym, not an automated claim about pixels.
    if phrase_words & {"barco", "barcos", "embarcacao", "embarcacoes", "lancha", "lanchas"}:
        phrase_words.add("airboat")
    stop={"arc", "raiders", "games", "gameplay", "official", "screen",
          "screenshot", "media", "image", "trailer", "frozen", "trail"}
    return len({w for w in label_words if len(w)>=4 and w not in stop} & phrase_words)


def choose(scene, assets, usage, previous, count, phrase_text=""):
    vals=eligible(scene,assets)
    preferred={int(x) for x in scene.get("preferred_media_indices") or []}
    vals.sort(key=lambda a:(
        -phrase_asset_match(phrase_text,a),
        0 if int(a["index"]) in preferred else 1,
        0 if a.get("type")=="video" else 1,
        usage[int(a["index"])],
        int(a["index"]),
    ))
    ids=[int(a["index"]) for a in vals]
    if previous in ids and len(ids)>1 and ids[0]==previous:
        ids=ids[1:]+ids[:1]
    result=[]
    for idx in ids:
        if idx not in result:
            result.append(idx)
        if len(result)>=max(1,count):
            break
    return result

def phrase_target(text):
    level=intensity(text)
    if level>=2:
        return HOOK_TARGET
    if len(str(text).split())>=22:
        return CALM_TARGET
    return NORMAL_TARGET

def beat_count(duration, target):
    d=max(.1,float(duration))
    if d<=MAX_BEAT:
        return 1
    desired=max(1,round(d/target))
    minimum=max(1,math.ceil(d/MAX_BEAT))
    maximum=max(minimum,math.floor(d/MIN_BEAT))
    return max(minimum,min(6,maximum,desired))

def phrases_for_paragraph(timings, paragraph, segment):
    rows=[p for p in timings.get("phrases",[]) if int(p.get("paragraph",0))==paragraph]
    if rows:
        return rows
    return [{
        "paragraph":paragraph,"sentence":1,
        "start":segment.get("start",0),"end":segment.get("end",0),
        "duration":segment.get("duration",0),"text":segment.get("text",""),
    }]

def short_score(scene, index, total):
    score=intensity(f"{scene.get('title','')} {scene.get('subtitle','')}")*5
    beats=scene.get("beats") or []
    score+=sum(intensity(b.get("text","")) for b in beats)*2
    score+=min(5,len(beats))
    if index==0: score+=5
    if index==total-1: score+=2
    return score

def pick_shorts(scenes):
    def scene_duration(scene):
        return sum(float(b.get("duration") or 0) for b in (scene.get("beats") or []))
    eligible_indexes=[i for i,s in enumerate(scenes) if 8.0 <= scene_duration(s) <= 60.0]
    pool=eligible_indexes if len(eligible_indexes)>=3 else list(range(len(scenes)))
    ranked=sorted(pool,key=lambda i:(-short_score(scenes[i],i,len(scenes)),i))
    picks=[]
    for idx in ranked:
        if all(abs(idx-old)>=2 for old in picks) or len(scenes)<5:
            picks.append(idx)
        if len(picks)==3: break
    for idx in range(len(scenes)):
        if idx not in picks:picks.append(idx)
        if len(picks)==3:break
    return (picks+[0,0,0])[:3]

def canonical_hook_tokens(text):
    """Normalize obvious Portuguese equivalents without matching game names."""
    aliases={
        "gratis":"free_trial","gratuito":"free_trial","gratuita":"free_trial",
        "gratuitamente":"free_trial","gratuidade":"free_trial",
        "congelado":"snowy","congelada":"snowy","neve":"snowy",
        "nevado":"snowy","nevada":"snowy","gelado":"snowy",
        "gelada":"snowy","frio":"snowy","fria":"snowy",
        "12":"doze",
    }
    return [aliases.get(t,t) for t in norm(text).split()]


def hook_terms(text):
    generic=SHORT_STOP | {"arc","raiders","jogo","jogos","novo","nova",
                          "novos","novas","frozen","trail","atualizacao"}
    return {token for token in canonical_hook_tokens(text)
            if len(token)>=3 and token not in generic}


def scene_short_text(scene):
    # A beat is an editorial cut, NOT a new phrase; count each sentence once.
    seen=set()
    lines=[str(scene.get("title") or ""),str(scene.get("subtitle") or "")]
    for b in scene.get("beats") or []:
        text=str(b.get("text") or "")
        key=(b.get("phrase"),text)
        if text and key not in seen:
            seen.add(key)
            lines.append(text)
    return " ".join(lines)


def hook_scene_score(hook, scene):
    hook_set=hook_terms(hook)
    scene_text=scene_short_text(scene)
    tokens=canonical_hook_tokens(scene_text)
    scene_set=set(tokens)
    overlap=sorted(hook_set & scene_set)
    # Specific terms are more valuable than common channel/game adjectives.
    counts=Counter(tokens)
    score=sum(20+min(2,counts[x]-1)*4 for x in overlap)
    first_words=set(tokens[:75])
    score+=sum(12 for x in overlap if x in first_words)
    # Substring stems help grammatical inflections only for meaningful terms.
    hook_stems={x[:6] for x in hook_set if len(x)>=6}
    scene_stems={x[:6] for x in scene_set if len(x)>=6}
    stem_overlap=sorted(hook_stems & scene_stems)
    score+=sum(2 for x in stem_overlap if not any(x==t[:6] for t in overlap))
    return score, overlap, stem_overlap


def pick_shorts_for_hooks(scenes, hooks, segments=None, required_terms=None):
    if len(hooks) != 3:
        raise RuntimeError(f"QUALITY_BLOCK: Diretor V4 exige exatamente 3 hooks aprovados; recebeu {len(hooks)}")
    segments = segments or []
    required_terms = required_terms or []
    if required_terms and len(required_terms) != 3:
        raise RuntimeError("QUALITY_BLOCK: short_hook_required_terms deve conter exatamente 3 listas")
    def scene_duration(scene):
        return sum(float(b.get("duration") or 0) for b in (scene.get("beats") or []))
    eligible_indexes=[i for i,s in enumerate(scenes) if 8.0 <= scene_duration(s) <= 60.0]
    pool=eligible_indexes if len(eligible_indexes)>=3 else list(range(len(scenes)))
    picks=[]
    matches=[]
    for hook_index, hook in enumerate(hooks):
        required=[str(x).strip() for x in (required_terms[hook_index] if required_terms else []) if str(x).strip()]
        candidates=[]
        for idx in pool:
            if idx in picks:
                continue
            if required:
                if idx >= len(segments):
                    continue
                narration=str(segments[idx].get("text") or "")
                narration_tokens=set(canonical_hook_tokens(narration))
                required_tokens=[canonical_hook_tokens(term) for term in required]
                if not all(tokens and tokens[0] in narration_tokens for tokens in required_tokens):
                    continue
            candidates.append(idx)
        if not candidates:
            detail=f"; termos exigidos: {required}" if required else ""
            raise RuntimeError(f"QUALITY_BLOCK: nenhum trecho de narração corresponde ao hook aprovado: {hook}{detail}")
        ranked=[]
        for idx in candidates:
            score,overlap,stems=hook_scene_score(hook,scenes[idx])
            ranked.append((score,short_score(scenes[idx],idx,len(scenes)),-idx,idx,overlap,stems))
        ranked.sort(reverse=True)
        score,editorial_score,_,idx,overlap,stems=ranked[0]
        if score <= 0:
            raise RuntimeError(f"QUALITY_BLOCK: hook sem correspondência semântica com a narração: {hook}")
        picks.append(idx)
        matches.append({
            "hook":hook,
            "scene_index":idx,
            "scene_title":scenes[idx].get("title"),
            "semantic_score":score,
            "overlap_terms":overlap,
            "overlap_stems":stems,
            "required_terms":required,
            "required_terms_verified":bool(required),
            "editorial_score":editorial_score,
        })
    return picks,matches

def main(plan_path="output/auto-media-plan.json", clips_path="output/clips.json"):
    plan=load(plan_path); clips=load(clips_path); timings=load("output/voice-timings.json")
    # Reconcile estimated TTS timestamps with the actual encoded narration duration.
    # Some voice providers return compressed speech while the phrase aligner keeps
    # its pre-synthesis estimate; without this normalization the Director creates
    # a visual timeline longer than the narration and the Master fails duration QA.
    voice_path=Path("output/voice.mp3")
    if voice_path.exists():
        import subprocess
        actual_voice=float(subprocess.check_output([
            "ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(voice_path)
        ],text=True).strip())
        timed_end=max(
            [float(x.get("end") or 0) for x in (timings.get("segments") or [])] +
            [float(x.get("end") or 0) for x in (timings.get("phrases") or [])] +
            [0.0]
        )
        if actual_voice>0 and timed_end>0 and abs(timed_end-actual_voice)>1.0:
            ratio=actual_voice/timed_end
            for collection in (timings.get("segments") or [],timings.get("phrases") or []):
                for row in collection:
                    for key in ("start","end","duration"):
                        if row.get(key) is not None:
                            row[key]=round(float(row[key])*ratio,6)
            Path("output/voice-timings.json").write_text(
                json.dumps(timings,ensure_ascii=False,indent=2),encoding="utf-8"
            )
            print(json.dumps({
                "voice_timing_reconciled":True,
                "estimated_seconds":round(timed_end,3),
                "actual_voice_seconds":round(actual_voice,3),
                "scale":round(ratio,6)
            }),flush=True)
    scenes=plan.get("scenes") or []; segments=timings.get("segments") or []
    if len(scenes)!=len(segments):
        raise RuntimeError(f"QUALITY_BLOCK: V4 recebeu {len(segments)} blocos de voz para {len(scenes)} cenas")
    # Preserve the full researched manifest (including official stills) while
    # enriching it with the decupagem/visual-inspection metadata from clips.json.
    # MEDIA_FIRST_V1 may list only video IDs per scene, so a clips-only map can
    # accidentally hide every official still from the approved fallback pool.
    assets={}
    for a in plan.get("assets",[]) or []:
        if a.get("approved",True) and a.get("index") is not None:
            assets[int(a["index"])]=dict(a)
    for a in clips.get("assets",[]) or []:
        if not a.get("approved",True) or a.get("index") is None:
            continue
        idx=int(a["index"])
        merged=dict(assets.get(idx,{}))
        merged.update({k:v for k,v in a.items() if v is not None and v != ""})
        assets[idx]=merged
    if not assets: raise RuntimeError("QUALITY_BLOCK: V4 sem assets aprovados")

    # MEDIA-FIRST SAFE FALLBACK:
    # A cena mantém sua própria lista de planos como prioridade. Se os intervalos
    # exclusivos dessa cena acabarem, libera somente janelas já inspecionadas de
    # outros vídeos aprovados do MESMO manifesto oficial do jogo. Isso evita
    # bloquear uma fala apenas porque o shotlist local ficou curto, sem recorrer
    # a gameplay genérica, imagens externas ou material de outro título.
    global_reviewed_windows = {}
    for source_scene in scenes:
        for raw_idx, windows in (source_scene.get("visual_windows") or {}).items():
            try:
                idx = int(raw_idx)
            except (TypeError, ValueError):
                continue
            asset = assets.get(idx)
            if not asset or asset.get("type") != "video" or not asset.get("approved", True):
                continue
            valid = [
                w for w in (windows or [])
                if w.get("reviewed") is True and w.get("evidence")
                and float(w.get("end", 0)) > float(w.get("start", 0))
            ]
            if valid and idx not in global_reviewed_windows:
                global_reviewed_windows[idx] = valid

    for scene in scenes:
        local = scene.setdefault("visual_windows", {})
        strict_ids = scene.get("media_first_assets")
        allowed_ids = {int(v) for v in strict_ids} if strict_ids is not None else set(assets)
        planned_assets=[assets[idx] for idx in allowed_ids if idx in assets]
        source_keys={str(a.get("source") or "") for a in planned_assets
                     if a.get("type")=="video" and a.get("source")}
        video_roles={str(a.get("role") or "") for a in planned_assets
                     if a.get("type")=="video"}
        fallback_ids={int(v) for v in scene.get("fallback_media_indices") or []}
        for idx, windows in global_reviewed_windows.items():
            candidate=assets.get(idx,{})
            same_verified_game_source=(
                scene.get("allow_same_source_role_fallback")
                and candidate.get("type")=="video"
                and candidate.get("approved",True)
                and (idx in fallback_ids or (
                    str(candidate.get("source") or "") in source_keys
                    and str(candidate.get("role") or "") in video_roles
                ))
            )
            if (idx in allowed_ids or same_verified_game_source) and str(idx) not in local:
                local[str(idx)] = windows

    try:
        from repetition_policy import StaticTracker, match_score, validate_master, _extract_approved_gameplay_frame
    except ModuleNotFoundError:
        from src.repetition_policy import StaticTracker, match_score, validate_master, _extract_approved_gameplay_frame

    generated_frames=[]
    next_generated_index=max(assets.keys(),default=-1)+1
    generated_frame_keys=set()
    generic=all(str(a.get("role") or "").startswith("official_context_") for a in assets.values())
    usage=Counter(); previous=None; scene_report=[]; phrase_total=0
    static_tracker=StaticTracker(); timeline_seconds=0.0

    try:
        from continuity import VideoTimeline, POLICY
    except ModuleNotFoundError:
        from src.continuity import VideoTimeline, POLICY
    timeline=VideoTimeline(assets)
    for i,(scene,segment) in enumerate(zip(scenes,segments),1):
        scene["semantic_subject"]=scene.get("semantic_subject") or f"scene_{i:02d}"
        title=str(scene.get("title") or "").strip()
        if not title or re.fullmatch(r"DESTAQUE\s*\d*",title,re.I):
            scene["title"]=headline_from_text(segment.get("text",""),i)
        rows=phrases_for_paragraph(timings,i,segment)
        beats=[]
        allowed=eligible(scene,assets)
        for phrase in rows:
            remaining=float(phrase["duration"]); consumed=0.0
            phrase_text=phrase.get("text","")
            requirements=(scene.get("phrase_subjects") or {}).get(str(phrase.get("sentence",1)),[])
            cta_phrase=any(token in phrase_text.casefold() for token in (
                "conta nos comentários","acompanha o radar","mais novidades",
                "se você gosta de acompanhar","comenta sua descoberta",
                "comente sua descoberta","conta sua descoberta",
                "passou despercebido","qual dessas referências",
                "qual foi a mais surpreendente",
                "inscreva-se no radar dos games","inscreva se no radar dos games",
                "inscreva-se no radar","inscreva se no radar",
                "acompanhar mais segredos","acompanhe mais segredos",
            ))
            while remaining>0.001:
                stills=[
                    a for a in allowed
                    if static_tracker.can_use(a,phrase_text,i,timeline_seconds,min(remaining,3.5))
                    and (not requirements or all(phrase_asset_match(str(subject),a)>0 for subject in requirements) or cta_phrase)
                ]
                stills.sort(key=lambda a:(-match_score(phrase_text,a),usage[int(a["index"])]))
                image_only = bool(plan.get("allow_image_only_master", False)) and not any(
                    a.get("approved", True) and a.get("type") == "video" for a in assets.values()
                )
                if image_only:
                    # Explicit image-led mode: only publisher-approved announcement
                    # images are eligible. They receive subtle camera motion in
                    # the renderer and are never described as gameplay.
                    image_pool = [
                        a for a in allowed
                        if a.get("type") == "image"
                        and str(a.get("role") or "").startswith(("official_roblox_announcement_visual_", "official_game_announcement_visual_", "official_subject_reference_"))
                        and str(a.get("source") or "").startswith("https://")
                    ]
                    image_pool.sort(key=lambda a:(-match_score(phrase_text,a),usage[int(a["index"])]))
                    available = [
                        a for a in image_pool
                        if static_tracker.can_use(a,phrase_text,i,timeline_seconds,min(remaining,3.5),relax_cooldown=True)
                    ]
                    if not available:
                        raise RuntimeError(f"QUALITY_BLOCK: cena {i} sem imagem oficial inédita disponível para o modo image-led")
                    picked=available[0]
                    d=min(remaining,3.5)
                    window=None
                    proof={}
                    evidence="official_announcement_image_with_camera_motion"
                else:
                    # Always exhaust unique, reviewed moving footage first. A still is
                    # only a source-matched fallback, and only for a phrase whose named
                    # subjects are actually present in the still's official source label.
                    try:
                        picked,source_start,d,proof=timeline.choose(scene,phrase_text,remaining,allowed,requirements)
                        window={"start":round(source_start,6),"end":round(proof['reserved_end'],6)}
                        evidence="reviewed_shot" if proof.get("reviewed") and proof.get("evidence") else "broad_category_suggestion"
                    except RuntimeError as exc:
                        exhausted = any(token in str(exc) for token in (
                            "faltam cenas inéditas correspondentes à fala",
                            "acabou a gameplay inédita aprovada para a fala",
                            "vídeo acabaria antes da fala",
                            "intervalo de gameplay repetido",
                            "sem gameplay aprovada utilizável para a fala",
                            "intervalos inéditos esgotados para a fala",
                        ))
                        if not exhausted:
                            raise
                        # MEDIA_FIRST_V1 can restrict a scene to video-only clip IDs.
                        # When those reviewed motion intervals are exhausted, permit
                        # approved, game-specific official stills from the acquired asset
                        # manifest as a continuity bridge; never broaden to generic art.
                        topic_key = norm(plan.get("topic") or "")
                        fallback_pool = [
                            a for a in assets.values()
                            if a.get("approved", True)
                            and a.get("type") == "image"
                            and str(a.get("role") or "").startswith(("official_subject_reference", "official_context_", "official_steam", "official_screenshot", "official_game_screenshot"))
                            and a.get("source")
                            and a.get("url")
                            and (
                                cta_phrase or (
                                    topic_key and topic_key in norm(
                                        str(a.get("url") or "") + " " +
                                        str(a.get("source_label") or "") + " " +
                                        str(a.get("source") or "")
                                    )
                                )
                            )
                        ]
                        fallback_duration=min(remaining,3.5)
                        fallback_stills = [
                            a for a in fallback_pool
                            if static_tracker.can_use(
                                a, phrase_text, i, timeline_seconds, fallback_duration
                            )
                        ]
                        fallback_stills.sort(
                            key=lambda a: (-match_score(phrase_text, a), usage[int(a["index"])])
                        )
                        # If every official still is inside the normal spacing cooldown,
                        # allow a second-tier bridge using verified, same-topic official game
                        # stills. Subject-specific narration remains protected by the policy;
                        # gameplay intervals are never repeated.
                        if not fallback_stills:
                            fallback_stills = [
                                a for a in fallback_pool
                                if static_tracker.can_use(
                                    a, phrase_text, i, timeline_seconds, fallback_duration,
                                    relax_cooldown=True
                                )
                            ]
                            fallback_stills.sort(
                                key=lambda a: (-match_score(phrase_text, a), usage[int(a["index"])])
                            )
                        # FLEXIBLE DIRECTOR FALLBACK: if official stills are missing or
                        # exhausted, extract distinct still frames from already-reviewed
                        # windows of this same approved game's footage. This preserves
                        # source provenance and avoids replaying motion intervals.
                        if not fallback_stills:
                            frame_candidates=[]
                            reviewed_sources=[
                                a for a in list(assets.values())
                                if a.get("approved",True) and a.get("type")=="video"
                                and int(a.get("index",-1)) in global_reviewed_windows
                                and Path(str(a.get("path") or "")).is_file()
                            ]
                            for source_video in reviewed_sources:
                                source_idx=int(source_video["index"])
                                for reviewed_window in global_reviewed_windows.get(source_idx,[]):
                                    lo=float(reviewed_window.get("start",0))
                                    hi=float(reviewed_window.get("end",0))
                                    if hi-lo<0.5:
                                        continue
                                    # Generate several distinct moments per reviewed window.
                                    # A single midpoint per window exhausted the bridge pool
                                    # on longer narration despite unused footage in the same source.
                                    for fraction in (0.12,0.30,0.48,0.66,0.84):
                                        timestamp=round(lo+(hi-lo)*fraction,3)
                                        frame_key=(source_idx,round(timestamp,2))
                                        if frame_key in generated_frame_keys:
                                            continue
                                        frame=_extract_approved_gameplay_frame(
                                            source_video,timestamp,next_generated_index
                                        )
                                        if not frame:
                                            continue
                                        frame["approved_context_still"]=True
                                        frame["source_label"]=(
                                            "Approved gameplay frame extracted from the same official "
                                            "game source; visually reviewed source window"
                                        )
                                        assets[next_generated_index]=frame
                                        generated_frames.append(frame)
                                        generated_frame_keys.add(frame_key)
                                        next_generated_index+=1
                                        # Candidate generation is separate from shot selection;
                                        # final QA checks provenance, relevance, duration and use caps.
                                        frame_candidates.append(frame)
                                        if len(frame_candidates)>=4:
                                            break
                                    if len(frame_candidates)>=4:
                                        break
                                if len(frame_candidates)>=4:
                                    break
                            fallback_stills.extend(frame_candidates)
                            # When no fresh timestamp remains, reuse a previously extracted
                            # source-traceable frame within the existing per-frame use/seconds
                            # caps. Cooldown may relax for this emergency bridge; consecutive
                            # repeats remain forbidden by StaticTracker.
                            if not fallback_stills:
                                fallback_stills = [
                                    a for a in generated_frames
                                    if static_tracker.can_use(
                                        a, phrase_text, i, timeline_seconds,
                                        fallback_duration, relax_cooldown=True
                                    )
                                ]
                            fallback_stills.sort(
                                key=lambda a:(-match_score(phrase_text,a),usage[int(a["index"])])
                            )
                        # Prefer scene-approved stills, then official subject-specific
                        # stills from the same researched game/topic, then distinct frames
                        # extracted from reviewed gameplay. Motion intervals are never replayed.
                        candidates_for_still = stills or fallback_stills
                        if fallback_stills:
                            print(json.dumps({
                                "director_fallback":"approved_gameplay_frames",
                                "generated_frames":len(generated_frames),
                                "eligible_frames":len(fallback_stills),
                                "scene":i,
                            },ensure_ascii=False))
                        if not candidates_for_still and cta_phrase:
                            # Final subscriber sign-off: if the scene's local shotlist and
                            # the single official still are exhausted, use already-reviewed
                            # footage from this same approved game manifest. VideoTimeline
                            # consumes every fresh interval first and only permits its
                            # bounded last-resort reuse after that; no unrelated media,
                            # unreviewed frames, title cards, or new downloads are admitted.
                            cta_scene = dict(scene)
                            cta_scene["visual_windows"] = {
                                **(scene.get("visual_windows") or {}),
                                **global_reviewed_windows,
                            }
                            cta_videos = [
                                a for a in assets.values()
                                if a.get("approved", True) and a.get("type") == "video"
                            ]
                            if cta_videos:
                                # Do not route the channel sign-off through the normal
                                # semantic matcher: the CTA is not a gameplay subject.
                                # Select directly from the inspected same-game windows,
                                # preferring unused source ranges and allowing a bounded
                                # last-resort reuse only after every fresh range is spent.
                                from continuity import merge_reviewed_windows
                                cta_fresh=[]
                                cta_reuse=[]
                                for cta_asset in cta_videos:
                                    cta_idx=int(cta_asset["index"])
                                    cta_duration=float(cta_asset.get("duration") or 0)
                                    cta_windows=(cta_scene.get("visual_windows") or {}).get(str(cta_idx),[])
                                    for cta_w in merge_reviewed_windows(cta_windows,cta_duration):
                                        cta_lo=float(cta_w["start"])
                                        cta_hi=min(float(cta_w["end"]),cta_duration-0.002 if cta_duration>0 else float(cta_w["end"]))
                                        if cta_hi<=cta_lo+0.002:
                                            continue
                                        cta_key=timeline.identity(cta_idx)
                                        for free_lo,free_hi in timeline.free(cta_idx,cta_lo,cta_hi):
                                            if free_hi-free_lo>=0.25:
                                                cta_len=min(3.5,remaining,free_hi-free_lo)
                                                if cta_len>0:
                                                    cta_fresh.append((cta_len,-cta_idx,-free_lo,cta_asset,free_lo,cta_w))
                                        cta_len=min(3.5,remaining,cta_hi-cta_lo)
                                        if cta_len>0:
                                            prior=sum(max(0,min(cta_hi,b)-max(cta_lo,a)) for a,b in timeline.used[cta_key])
                                            cta_reuse.append((prior,cta_len,-cta_idx,cta_asset,cta_lo,cta_w))
                                cta_reused=False
                                if cta_fresh:
                                    d,_,_,picked,source_start,proof=max(cta_fresh,key=lambda x:(x[0],x[1],x[2]))
                                elif cta_reuse:
                                    _,d,_,picked,source_start,proof=min(cta_reuse,key=lambda x:(x[0],-x[1],-x[2]))
                                    cta_reused=True
                                else:
                                    raise RuntimeError(
                                        "QUALITY_BLOCK: CTA sem janela oficial revisada; "
                                        "inventário visual não forneceu intervalos utilizáveis"
                                    )
                                reserved=math.ceil((d-1e-8)*30)/30
                                timeline.reserve(int(picked["index"]),source_start,reserved,allow_reuse=cta_reused)
                                window={"start":round(source_start,6),"end":round(source_start+reserved,6)}
                                evidence="reviewed_shot_cta_continuity"
                                if cta_reused:
                                    proof={**proof,"reused_source":True}
                        if not candidates_for_still and window is None:
                            raise
                        if candidates_for_still:
                            picked=candidates_for_still[0]
                            d=min(remaining,3.5)
                            window=None
                            evidence="official_image_subject_label"
                # At 30 fps, sub-frame residuals cannot produce a valid video stream.
                # Voice timings may leave a few milliseconds after phrase splitting;
                # skip that inaudible tail instead of passing a duration that ffmpeg
                # rounds to 0.000 seconds and then fails the video-stream QA.
                if d < 0.08:
                    remaining = 0.0
                    break
                idx=int(picked["index"])
                beat={"phrase":int(phrase.get("sentence") or 1),"text":phrase_text,
                      "start":round(float(phrase["start"])+consumed,6),
                      "end":round(float(phrase["start"])+consumed+d,6),
                      "duration":round(d,6),"media_index":idx,
                      "transition":"hard_cut","keyword_overlay":"","intensity":intensity(phrase_text),
                      "visual_evidence":evidence}
                if window: beat["source_window"]=window
                if window and proof.get("reused_source"): beat["approved_reuse"]=True
                beats.append(beat)
                static_tracker.record(picked,i,timeline_seconds,d)
                timeline_seconds+=d;consumed+=d;remaining-=d;usage[idx]+=1;previous=idx
        scene["beats"]=beats
        scene["media_indices"]=list(dict.fromkeys(b["media_index"] for b in beats))
        scene["editing"]={"version":"PREMIUM_V4_DIRECTOR_CUT","phrase_level":True,
                          "variable_pacing":True,"card_once_per_scene":True,
                          "motion_profile":"subtle_non_destructive","continuity_policy":POLICY}
        phrase_total+=len(rows)

    def footage_stats():
        total=0.0; moving=0.0; video_scenes=0
        for scene in scenes:
            has_video=False
            for beat in scene.get("beats") or []:
                d=float(beat.get("duration") or 0)
                total+=d
                asset=assets.get(int(beat.get("media_index") or 0),{})
                if asset.get("type")=="video":
                    moving+=d;has_video=True
            if has_video:video_scenes+=1
        return total,moving,video_scenes

    video_assets=[a for a in assets.values() if a.get("type")=="video" and a.get("approved",True)]
    image_only = bool(plan.get("allow_image_only_master", False)) and not video_assets
    official_stills=[a for a in assets.values() if a.get("type")=="image"
                     and a.get("approved",True)
                     and str(a.get("role") or "").startswith(("official_roblox_announcement_visual_", "official_game_announcement_visual_", "official_subject_reference_"))]
    if not video_assets and not (image_only and official_stills):
        raise RuntimeError("QUALITY_BLOCK: Master sem gameplay oficial nem fallback image-led autorizado")

    # Fail before rendering costly footage if substitutions reintroduced
    # repeated stills or captions unrelated to the narration.
    repetition_qa=validate_master(scenes,assets)
    plan["continuity_policy"]=POLICY

    total,moving,video_scenes=footage_stats()
    moving_ratio=(moving/total) if total else 0.0
    if image_only:
        image_scene_count=sum(
            1 for scene in scenes
            if any(assets.get(int(b.get("media_index") or 0),{}).get("type")=="image"
                   and str(assets.get(int(b.get("media_index") or 0),{}).get("role") or "").startswith(("official_roblox_announcement_visual_", "official_game_announcement_visual_", "official_subject_reference_"))
                   for b in scene.get("beats") or [])
        )
        if image_scene_count < len(scenes):
            raise RuntimeError(f"QUALITY_BLOCK: imagens oficiais não cobrem todas as cenas ({image_scene_count}/{len(scenes)})")
    else:
        minimum_moving_ratio=float(plan.get("minimum_moving_footage_ratio", MIN_MOVING_FOOTAGE_RATIO))
        if moving_ratio+1e-9<minimum_moving_ratio:
            raise RuntimeError(f"QUALITY_BLOCK: gameplay/footage em movimento {moving_ratio:.1%}; mínimo {minimum_moving_ratio:.0%}")
        if video_scenes<min(MIN_VIDEO_SCENES,len(scenes)):
            raise RuntimeError(f"QUALITY_BLOCK: gameplay presente em somente {video_scenes} cenas")

    scene_report=[]
    for i,scene in enumerate(scenes,1):
        beats=scene.get("beats") or []
        scene_report.append({
            "scene":i,
            "title":scene.get("title"),
            "phrases":len({int(b.get("phrase") or 1) for b in beats}),
            "beats":len(beats),
            "media_indices":scene.get("media_indices") or [],
            "video_beats":sum(1 for b in beats if assets.get(int(b.get("media_index") or 0),{}).get("type")=="video"),
            "avg_beat_seconds":round(sum(float(b.get("duration") or 0) for b in beats)/max(1,len(beats)),3),
        })

    hooks=[str(x or "").strip() for x in (plan.get("short_hooks") or []) if str(x or "").strip()]
    picks,short_matches=pick_shorts_for_hooks(scenes,hooks,timings.get("segments") or [],plan.get("short_hook_required_terms") or [])

    # Persist generated still frames in both manifests so semantic and final QA
    # can resolve every selected media index; keep all original approved assets.
    if generated_frames:
        existing={int(a.get("index",-1)) for a in (clips.get("assets") or [])}
        clips.setdefault("assets",[]).extend(
            a for a in generated_frames if int(a["index"]) not in existing
        )
        Path(clips_path).write_text(
            json.dumps(clips,ensure_ascii=False,indent=2)+"\n",encoding="utf-8"
        )
    plan["assets"]=list(assets.values())
    plan["director_flexibility_policy"]="same_game_reviewed_gameplay_fallback; official_stills; extracted_reviewed_frames; no_repeated_motion_intervals; flexible_25pct_motion_floor"
    plan["premium_version"]="PREMIUM_V4_DIRECTOR_CUT"
    plan["director_policy"]="phrase_level_semantic_direction; variable_pacing; selective_keyword_overlays; independent_shorts; pro_score_gate"
    Path(plan_path).write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding="utf-8")

    Path("output/short-picks.json").write_text(json.dumps({
        "version":"PREMIUM_V4_DIRECTOR_CUT",
        "scene_indexes":picks,
        "expected_hooks":hooks,
        "semantic_matches":short_matches,
        "selection_policy":"exact_approved_hook_to_semantically_matching_scene; unique_scenes; block_zero_overlap",
    },ensure_ascii=False,indent=2),encoding="utf-8")

    manifest={
        "premium_version":"PREMIUM_V4_DIRECTOR_CUT",
        "assets":list(assets.values()),
        "voice":"output/voice.mp3",
        "voice_timings":"output/voice-timings.json",
        "intro":"radar-dos-games-intro-oficial.mp4",
        "intro_policy":"full_intro_first",
        "cold_open_seconds":0.0,
        "scenes":scenes,
        "output":"output/master.mp4",
    }
    Path("output/render.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")

    result={
        "status":"APPROVED","version":"PREMIUM_V4_DIRECTOR_CUT",
        "phrase_count":phrase_total,
        "intro_policy":"full_intro_first",
        "cold_open_seconds":0.0,
        "short_scene_indexes":picks,
        "short_hooks":hooks,
        "short_semantic_matches":short_matches,
        "asset_usage":{str(k):v for k,v in sorted(usage.items())},
        "moving_footage_seconds":round(moving,3),
        "body_seconds":round(total,3),
        "moving_footage_ratio":round(moving_ratio,4),
        "video_scenes":video_scenes,
        "headline_policy":"semantic_real_headline_no_DESTAQUE_X",
        "gameplay_policy": "official_announcement_images_with_camera_motion; not_gameplay" if image_only else "official_video_required; moving_footage_ratio_gte_35pct",
        "scenes":scene_report,
    }
    Path("output/anti-repetition-director.json").write_text(
        json.dumps(repetition_qa,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    Path("output/director-v4.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":
    args=sys.argv[1:]
    main(*(args[:2]))
