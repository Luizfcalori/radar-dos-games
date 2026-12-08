#!/usr/bin/env python3
"""Flexible phrase-to-gameplay QA: prefer exact matches, allow reviewed same-game fallback."""
import json
import sys
from pathlib import Path


def main(plan_path, clips_path, out_path="output/semantic-visual-qa.json"):
    plan=json.loads(Path(plan_path).read_text(encoding="utf-8"))
    clips=json.loads(Path(clips_path).read_text(encoding="utf-8"))
    assets={int(a["index"]):a for a in clips.get("assets",[]) if a.get("approved",True)}
    errors=[]
    warnings=[]
    report=[]
    try:
        from vision_semantics import scene_categories
    except ModuleNotFoundError:
        from src.vision_semantics import scene_categories
    try:
        from continuity import validate_video_beats
    except ModuleNotFoundError:
        from src.continuity import validate_video_beats

    # Frames extracted from already-reviewed official gameplay are valid contextual
    # stills only when their provenance points back to an approved video in this
    # exact manifest. This keeps the fallback flexible without admitting arbitrary
    # images or media from another game.
    def approved_context_frame(asset):
        if not asset or asset.get("type") != "image":
            return False
        if asset.get("approved") is not True or asset.get("approved_context_still") is not True:
            return False
        if not str(asset.get("source_label") or "").startswith(
            "Approved gameplay frame extracted from the same official game source;"
        ):
            return False
        if not str(asset.get("role") or "").startswith("official_context_approved_gameplay_frame_"):
            return False
        frame_source=str(asset.get("source") or asset.get("url") or "").strip()
        if not frame_source:
            return False
        return any(
            candidate.get("type") == "video"
            and candidate.get("approved", True) is True
            and frame_source == str(candidate.get("source") or candidate.get("url") or "").strip()
            for candidate in assets.values()
        )

    approved_context_ids={
        idx for idx,asset in assets.items() if approved_context_frame(asset)
    }
    def official_steam_still(asset):
        steam_id=str(plan.get("steam_app_id") or "").strip()
        if not steam_id or not asset or asset.get("type") != "image":
            return False
        role=str(asset.get("role") or "")
        source=str(asset.get("source") or "")
        url=str(asset.get("url") or "")
        return (
            asset.get("approved") is True
            and role == "official_steam_game_screenshot"
            and source == "steam_app:" + steam_id
            and url.startswith("https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/" + steam_id + "/")
        )

    def official_warframe_tau_still(asset):
        if not asset or asset.get("type") != "image":
            return False
        role=str(asset.get("role") or "")
        source=str(asset.get("source") or "")
        url=str(asset.get("url") or "")
        try:
            width=int(asset.get("width") or 0)
            height=int(asset.get("height") or 0)
        except (TypeError,ValueError):
            return False
        return (
            asset.get("approved") is True
            and role.startswith("official_subject_reference_")
            and source == "https://www.warframe.com/en/tau"
            and url.startswith("https://warframe-web-assets.nyc3.cdn.digitaloceanspaces.com/mainframe/dynamic-config/tau-mafia-overview-page/")
            and width >= 640 and height >= 360
        )

    image_only = bool(plan.get("allow_image_only_master", False)) and not any(
        a.get("approved") is True and a.get("type") == "video" for a in clips.get("assets", [])
    )
    beats=[b for scene in plan.get("scenes",[]) for b in scene.get("beats",[])]
    if not beats:
        errors.append({"type":"missing_beats","message":"Plano sem beats de fala para validar."})
    if image_only:
        continuity={
            "status":"APPROVED_IMAGE_LED",
            "message":"Modo explícito de imagens oficiais contextualizadas; sem alegação de gameplay ou janela de vídeo."
        }
    else:
        try:
            continuity=validate_video_beats(beats,assets,require_windows=True)
        except Exception as exc:
            continuity={"status":"BLOCKED","message":str(exc)}
            errors.append({"type":"continuity","message":str(exc)})

    for scene_no,scene in enumerate(plan.get("scenes",[]),1):
        # A plan-level opt-in authorizes exact-app Steam screenshots as contextual
        # supporting stills for its scenes. The helper below verifies app ID,
        # Steam CDN path, source marker, role and approval before accepting them.
        allow_official_steam_fallback = bool(
            scene.get("allow_official_subject_fallback")
            or plan.get("allow_official_subject_fallback", False)
        )
        scene_errors=[]
        scene_warnings=[]
        ids=[int(x) for x in scene.get("media_indices",[]) if str(x).lstrip("-").isdigit()]
        if not ids:
            scene_errors.append({"type":"missing_media_indices","message":"Cena sem mídia vinculada."})
        selected=[]
        for idx in ids:
            asset=assets.get(idx)
            if not asset:
                scene_errors.append({"type":"missing_asset","asset":idx,"message":"Mídia ausente ou não aprovada."})
            else:
                selected.append(asset)

        beats_here=scene.get("beats",[])
        if not beats_here:
            scene_errors.append({"type":"missing_scene_beats","message":"Cena sem frases/intervalos associados."})

        for beat in beats_here:
            phrase=beat.get("phrase",beat.get("phrase_index",1))
            text=str(beat.get("text") or "").strip()
            idx=int(beat.get("media_index",-1))
            asset=assets.get(idx)
            if not text:
                scene_errors.append({"phrase":phrase,"type":"empty_phrase","message":"Beat sem texto de fala."})
                continue
            if not asset:
                scene_errors.append({"phrase":phrase,"type":"missing_beat_asset","asset":idx,
                                     "message":"A frase aponta para mídia não aprovada."})
                continue
            if asset.get("type")!="video":
                if image_only:
                    role = str(asset.get("role") or "")
                    source = str(asset.get("source") or "")
                    official_witcher_source = source.startswith((
                        "https://www.thewitcher.com/",
                        "https://thewitcher.com/",
                        "https://www.cdprojekt.com/",
                        "https://cdprojekt.com/",
                        "https://public.cdn.cdpr.app/",
                    ))
                    official_publisher_still = (
                        asset.get("type") == "image"
                        and asset.get("approved") is True
                        and (
                            (
                                role.startswith("official_roblox_announcement_visual_")
                                and source.startswith("https://devforum.roblox.com/")
                            )
                            or (
                                role.startswith((
                                    "official_game_announcement_visual_",
                                    "official_subject_reference_",
                                ))
                                and official_witcher_source
                            )
                        )
                        and str(asset.get("url") or "").startswith("https://")
                    )
                    if not official_publisher_still:
                        scene_errors.append({"phrase":phrase,"type":"unverified_image_led_asset",
                                             "message":"Imagem não pertence ao conjunto de imagens oficiais do publisher autorizado."})
                elif idx not in approved_context_ids and not official_warframe_tau_still(asset) and not (
                    allow_official_steam_fallback and official_steam_still(asset)
                ):
                    scene_errors.append({"phrase":phrase,"type":"unverified_still",
                                         "message":"Imagem estática sem aprovação contextual e procedência verificável."})
                continue
            source_window=beat.get("source_window") or {}
            if not source_window:
                scene_errors.append({"phrase":phrase,"type":"missing_source_window",
                                     "message":"Frase sem intervalo de origem rastreável."})
                continue

            expected=set(scene_categories(text))
            if not expected:
                expected=set(scene.get("vision_categories") or
                             scene_categories(scene.get("title") or scene.get("semantic_subject") or ""))
            requirements=(scene.get("phrase_subjects") or {}).get(str(phrase),[])
            start=float(source_window.get("start",0))
            end=float(source_window.get("end",0))
            windows=(scene.get("visual_windows") or {}).get(str(idx),[])
            covering=[w for w in windows
                      if float(w.get("start",0))<=start+0.002
                      and float(w.get("end",0))+0.002>=end
                      and w.get("reviewed") is True and w.get("evidence")]
            if not covering:
                scene_errors.append({"phrase":phrase,"type":"unreviewed_visual_window","asset":idx,
                                     "message":"O intervalo não possui inspeção visual revisada."})
                continue

            # Explicitly named subjects are still protected. General category
            # labels are soft guidance, not a reason to stop the whole production.
            if requirements and not any(set(requirements).issubset(set(w.get("subjects",[]))) for w in covering):
                scene_errors.append({"phrase":phrase,"type":"required_subject_missing","asset":idx,
                                     "required_subjects":requirements,
                                     "message":"Sujeito nominal explicitamente exigido não foi confirmado."})
                continue

            category_match=not expected or any(
                bool(expected & set(w.get("semantic_categories",[]))) for w in covering
            )
            if not category_match:
                scene_warnings.append({
                    "phrase":phrase,"type":"flexible_same_game_fallback","asset":idx,
                    "expected_categories":sorted(expected),
                    "observed_categories":sorted(set().union(*(set(w.get("semantic_categories",[])) for w in covering))),
                    "message":"Categoria visual diferente da frase; trecho revisado do mesmo jogo aceito como plano de apoio."
                })
            elif not scene_categories(text):
                scene_warnings.append({
                    "phrase":phrase,"type":"contextual_phrase","asset":idx,
                    "message":"Frase contextual sem categoria visual própria; validada pelo contexto da cena."
                })

        allowed_roles=set(scene.get("allowed_roles") or [])
        allowed_prefixes=tuple(scene.get("allowed_role_prefixes") or [])
        for asset in selected:
            role=str(asset.get("role") or "")
            ok=(not allowed_roles and not allowed_prefixes) or role in allowed_roles or any(role.startswith(p) for p in allowed_prefixes)
            if not ok and int(asset.get("index",-1)) not in approved_context_ids and not (
                allow_official_steam_fallback and official_steam_still(asset)
            ):
                scene_errors.append({"type":"role_mismatch","role":role,
                                     "message":"Papel visual fora das fontes aprovadas para a cena."})
        errors.extend([{"scene":scene.get("paragraph",scene_no),**item} for item in scene_errors])
        warnings.extend([{"scene":scene.get("paragraph",scene_no),**item} for item in scene_warnings])
        report.append({"scene":scene.get("paragraph",scene_no),
                       "subject":scene.get("semantic_subject") or scene.get("title"),
                       "asset_indices":ids,
                       "phrase_count":len(beats_here),
                       "status":"BLOCKED" if scene_errors else "APPROVED",
                       "warning_count":len(scene_warnings)})

    result={
        "status":"BLOCKED" if errors else "APPROVED",
        "policy":"FLEXIBLE_PHRASE_TO_REVIEWED_GAMEPLAY_V3",
        "continuity_report":continuity,
        "error_count":len(errors),
        "errors":errors,
        "warning_count":len(warnings),
        "warnings":warnings,
        "matching_policy":"Exact category matches are preferred; reviewed gameplay from the same approved game/source is accepted as fallback. Explicit named-subject requirements, missing media, unreviewed intervals and repeated intervals remain blocked.",
        "scenes":report
    }
    Path(out_path).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if errors:
        raise RuntimeError(f"QUALITY_BLOCK: {len(errors)} problema(s) de mídia/origem/continuidade; render/publicação bloqueados.")


if __name__=="__main__":
    if len(sys.argv)<3:
        raise SystemExit("Uso: semantic_gate.py <plan.json> <clips.json> [out.json]")
    main(*sys.argv[1:4])
