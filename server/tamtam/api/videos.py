"""Vidéos promo : scénarios (Claude ou modèles), modification, rendu. La vidéo finie va dans la médiathèque."""
from __future__ import annotations

import asyncio

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import ai, log, media as media_mod
from ..video import clips, director, look as look_mod, music as music_mod, proofs, runner, scenario as sc
from ..video.look import Look
from ..video.scenario import Scenario, ScenarioError
from .ai import _settings, _used_today
from .common import current_user, fetchall, fetchone, get_conn, project_or_404
from .projects import MEDIA_COLS, MINE, check_look, media_out

router = APIRouter()
_log = log.get("api.videos")
MAX_MEDIA = 12
MAX_QUEUED = 20
ACTIVE = ("queued", "rendering")
MAX_SONGS = 60      # morceaux présentés à Claude
COLS = "id, project_id, scenario, media, logo_id, source, notes, status, progress, error, result_id, created_at, " \
       "music, post_id, attach_note, look, language"


def video_out(v: dict, result: dict | None = None) -> dict:
    credit = music_mod.credit(v["music"])
    out = {k: v[k] for k in COLS.split(", ")}
    if credit:      # dans les remarques aussi : l'appli Android les affiche, mais ne connaît pas `credit`
        out["notes"] = [*v["notes"], f"À ajouter au texte du post : {credit}"]
    if v["music"] and v["music"]["license"] == "ai":
        out["notes"] = [*out["notes"], "Musique composée par une IA : sur TikTok, Tamtam ajoute une mention à la fin du "
                                       "texte. Vous pouvez la modifier sur le site, dans les réglages TikTok du post."]
    return {**out, "credit": credit, "total": sc.total(Scenario(**v["scenario"])),
            "result": media_out(result) if result else None}


async def _out(conn, v: dict) -> dict:
    result = await fetchone(conn, f"SELECT {MEDIA_COLS} FROM media WHERE id=%s", (v["result_id"],))
    return video_out(v, result)


async def _video(conn, video_id: int) -> dict:
    v = await fetchone(conn, f"SELECT {COLS} FROM videos WHERE id=%s FOR UPDATE", (video_id,))
    if not v:
        raise HTTPException(404, "vidéo introuvable")
    return v


async def _still_there(conn, v: dict) -> dict[str, dict]:
    """Médias du scénario, sans ceux supprimés depuis."""
    rows = await fetchall(conn, "SELECT id FROM media WHERE project_id=%s AND id = ANY(%s)",
                          (v["project_id"], [m["media_id"] for m in v["media"].values()]))
    ids = {r["id"] for r in rows}
    return {k: m for k, m in v["media"].items() if m["media_id"] in ids}


@router.get("/videos/status")
async def status(request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    s = await _settings(conn)
    simulated = not s["api_key_enc"] and request.app.state.settings.simulation
    reason = runner.unavailable()
    return {"looks": look_mod.catalog(), "available": not reason, "reason": reason, "claude": bool(s["api_key_enc"]) or simulated,
            "simulated": simulated, "max_media": MAX_MEDIA, "min_s": sc.MIN_S, "max_s": sc.MAX_S,
            "long_upload_mb": request.app.state.settings.long_upload_mb}


@router.get("/projects/{project_id}/videos")
async def list_videos(project_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    await project_or_404(conn, project_id)
    rows = await fetchall(conn, f"SELECT {COLS} FROM videos WHERE project_id=%s ORDER BY created_at DESC, id DESC "
                                "LIMIT 30", (project_id,))
    media = {m["id"]: m for m in await fetchall(conn, f"SELECT {MEDIA_COLS} FROM media WHERE id = ANY(%s)",
                                                ([r["result_id"] for r in rows if r["result_id"]],))}
    return [video_out(r, media.get(r["result_id"])) for r in rows]


class ScenariosIn(BaseModel):
    mode: str = Field(pattern="^(claude|types)$")
    media_ids: list[int] = Field(min_length=1, max_length=MAX_MEDIA)
    logo_id: int | None = None
    cta: str = Field(default="Téléchargez l'appli", max_length=60)
    duration: int = Field(default=15, ge=8, le=45)
    instructions: str = Field(default="", max_length=2000)
    theme: str = ""         # vide : trois thèmes différents ; « mien » : Mon thème du projet
    remember: bool = False  # garder ce choix de thème pour les prochaines vidéos du projet
    music: bool = True      # choisir une musique dans la bibliothèque pour chaque scénario
    language: str = Field(default=ai.VIDEO_LANGUAGE, pattern=ai.LANGUAGE_PATTERN)   # langue des textes affichés


def _describe(rows: list[dict], data_dir: str) -> dict[str, dict]:
    out = {}
    for r in rows:
        path = media_mod.path_for(data_dir, r["token"], r["ext"])
        info = (clips.probe(path) if r["kind"] == "video" else
                {"width": r["width"], "height": r["height"], "duration": 0, "has_audio": False})
        out[f"m{r['id']}"] = {"media_id": r["id"], "kind": r["kind"], "name": r["filename"][:120], **info}
    return out


@router.post("/projects/{project_id}/videos", status_code=201)
async def make_scenarios(project_id: int, body: ScenariosIn, request: Request, user=Depends(current_user),
                         conn=Depends(get_conn)):
    """Crée 3 scénarios à relire. Aucun rendu n'est lancé."""
    state = request.app.state
    if reason := runner.unavailable():
        raise HTTPException(409, reason)
    project = await project_or_404(conn, project_id)
    if body.theme and body.theme not in (MINE, *look_mod.THEMES):
        raise HTTPException(422, "thème inconnu")
    mine = None
    if body.theme == MINE:
        if not project["my_look"]:
            raise HTTPException(422, "ce projet n'a pas encore de « Mon thème » : enregistrez-le depuis l'apparence d'une vidéo")
        mine = Look(**project["my_look"]).model_dump()
        await check_look(conn, project_id, mine)
    if body.remember and body.theme != project["video_theme"]:
        await conn.execute("UPDATE projects SET video_theme=%s WHERE id=%s", (body.theme, project_id))
    recent = [r["theme"] for r in await fetchall(
        conn, "SELECT COALESCE(NULLIF(look->>'theme', ''), scenario->>'style') AS theme FROM videos "
              "WHERE project_id=%s ORDER BY id DESC LIMIT 30", (project_id,))]
    ids = list(dict.fromkeys(body.media_ids))
    wanted = ids + ([body.logo_id] if body.logo_id else [])
    found = {r["id"]: r for r in await fetchall(conn, f"SELECT {MEDIA_COLS} FROM media WHERE project_id=%s AND "
                                                      "id = ANY(%s)", (project_id, wanted))}
    if any(i not in found for i in wanted):
        raise HTTPException(422, "un des médias choisis n'est plus dans la médiathèque du projet")
    if body.logo_id and found[body.logo_id]["kind"] != "image":
        raise HTTPException(422, "le logo doit être une image")
    s = await _settings(conn)
    real = body.mode == "claude" and bool(s["api_key_enc"])
    if body.mode == "claude":
        if not real and not state.settings.simulation:
            raise HTTPException(409, "Claude n'est pas configuré : un administrateur doit saisir la clé API dans "
                                     "Administration")
        if not project["description"].strip():
            raise HTTPException(422, "ajoutez d'abord une présentation au projet (page Projets) : Claude s'appuie "
                                     "dessus pour ne rien inventer")
    if real and await _used_today(conn) >= s["daily_limit"]:
        raise HTTPException(429, f"limite de {s['daily_limit']} rédactions par jour atteinte (réglable dans "
                                 "Administration)")
    tracks = {}
    if body.music:
        tracks = {f"t{t['id']}": t for t in await fetchall(
            conn, "SELECT id, title, author, license, source_url, mood, description, duration_s, bpm FROM music "
                  "ORDER BY created_at DESC, id DESC LIMIT %s", (MAX_SONGS,))}
    await conn.commit()      # pas de transaction ouverte pendant la lecture des vidéos et l'appel à Claude
    brief = {"name": ai.name_for(project, body.language), "description": project["description"], "cta": ai.cta_for(body.cta, body.language),
             "language": body.language,
             "duration": body.duration, "instructions": body.instructions,
             "recent": list(dict.fromkeys(recent)), "theme": body.theme,
             "reviews": proofs.lines(project.get("reviews", "")), "figures": proofs.lines(project.get("figures", ""))}
    data_dir = state.settings.data_dir
    note, source = "", "modèle"
    try:
        media = await asyncio.to_thread(_describe, [found[i] for i in ids], data_dir)
        if real:
            source = "Claude"
            shown = {k: {**m, "path": media_mod.path_for(data_dir, found[m["media_id"]]["token"],
                                                         found[m["media_id"]]["ext"])} for k, m in media.items()}
            content = await asyncio.to_thread(director.build_content, brief, shown,
                                              list(tracks.values()))
    except (clips.ClipError, OSError) as exc:
        raise HTTPException(422, str(exc) if isinstance(exc, clips.ClipError) else
                            "un des médias choisis est illisible") from exc
    if real:
        try:
            scenarios, note, used = await director.direct(state.vault.open(s["api_key_enc"]), s["model"],
                                                          list(media), content, list(tracks))
        except ai.AIError as exc:
            await conn.execute("INSERT INTO ai_calls(user_id, project_id, model, ok) VALUES (%s,%s,%s,false)",
                               (user["id"], project_id, s["model"]))
            await conn.commit()
            raise HTTPException(502, str(exc)) from exc
        await conn.execute("INSERT INTO ai_calls(user_id, project_id, model, input_tokens, output_tokens) "
                           "VALUES (%s,%s,%s,%s,%s)", (user["id"], project_id, used["model"], used["input"],
                                                         used["output"]))
        await conn.commit()
        _log.info("scénarios vidéo par Claude : projet %s, %s+%s jetons", project_id, used["input"], used["output"])
    else:
        songs = list(tracks.values())
        scenarios = []
        for n, x in enumerate(sc.offline(brief, media)):
            song = music_mod.pick(x.style, songs, n)
            scenarios.append((x, f"t{song['id']}" if song else "", ""))
        if body.mode == "claude":
            source, note = "simulation", "Mode simulation : scénarios types, Claude n'a pas été appelé."
    out, rejected = [], 0
    themes = look_mod.vary([t for *_, t in scenarios], recent, (mine["theme"] or "punch") if mine else body.theme)
    for (x, song, _), theme in zip(scenarios, themes):
        x.style = look_mod.BASE.get(theme, theme)
        checked = []
        if real:
            x, checked = proofs.check(x, brief["reviews"], brief["figures"])
        try:
            x, notes = sc.clean(x, media)
            notes = checked + notes
        except ScenarioError:
            rejected += 1
            continue
        v = await fetchone(conn, "INSERT INTO videos(project_id, scenario, media, logo_id, source, notes, created_by, "
                                 f"music, look, language) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {COLS}",
                           (project_id, Jsonb(x.model_dump()), Jsonb(media), body.logo_id, source, Jsonb(notes),
                            user["id"], Jsonb(music_mod.choice(tracks[song])) if song in tracks else None,
                            Jsonb(mine or Look(theme=theme).model_dump()), body.language))
        out.append(video_out(v))
    await conn.commit()
    if not out:
        raise HTTPException(502, "aucun scénario utilisable : relancez")
    if rejected:
        note = f"{note} {rejected} scénario(s) inutilisable(s) écarté(s).".strip()
    return {"videos": out, "note": note}


@router.put("/videos/{video_id}")
async def update_video(video_id: int, body: Scenario, user=Depends(current_user), conn=Depends(get_conn)):
    v = await _video(conn, video_id)
    if v["status"] in ACTIVE:
        raise HTTPException(409, "cette vidéo est en cours de fabrication")
    try:
        s, notes = sc.clean(body, await _still_there(conn, v))
    except ScenarioError as exc:
        raise HTTPException(422, str(exc)) from exc
    look = v["look"]
    if look and s.style != v["scenario"].get("style"):      # style changé dans l'appli Android : il remplace le thème
        look = {**look, "theme": ""}
    v = await fetchone(conn, f"UPDATE videos SET scenario=%s, notes=%s, look=%s, status='draft', error='' WHERE id=%s "
                             f"RETURNING {COLS}", (Jsonb(s.model_dump()), Jsonb(notes), Jsonb(look) if look else None,
                                                   video_id))
    out = await _out(conn, v)
    await conn.commit()
    return out


@router.put("/videos/{video_id}/look")
async def set_look(video_id: int, body: Look, user=Depends(current_user), conn=Depends(get_conn)):
    v = await _video(conn, video_id)
    if v["status"] in ACTIVE:
        raise HTTPException(409, "cette vidéo est en cours de fabrication")
    if body.background != "image":
        body.bg_media = None
    await check_look(conn, v["project_id"], body.model_dump())
    v = await fetchone(conn, f"UPDATE videos SET look=%s, status='draft', error='' WHERE id=%s RETURNING {COLS}",
                       (Jsonb(body.model_dump()), video_id))
    out = await _out(conn, v)
    await conn.commit()
    return out


_stills: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}      # une image extraite à la fois


@router.get("/videos/{video_id}/frames/{key}")
async def preview_frame(video_id: int, key: str, request: Request, at: float = 0, user=Depends(current_user),
                        conn=Depends(get_conn)):
    """Image d'un extrait vidéo, pour l'aperçu dessiné par le navigateur."""
    m = await fetchone(conn, "SELECT m.token, m.ext, v.media->%s->>'duration' AS duration FROM videos v JOIN media m "
                             "ON m.project_id=v.project_id AND m.id=(v.media->%s->>'media_id')::bigint "
                             "WHERE v.id=%s AND m.kind='video'", (key, key, video_id))
    if not m:
        raise HTTPException(404, "vidéo introuvable")
    await conn.commit()
    path = media_mod.path_for(request.app.state.settings.data_dir, m["token"], m["ext"])
    at = max(0.0, min(at, float(m["duration"] or 0) - 0.2)) if at == at else 0.0

    def extract() -> bytes:
        with tempfile.TemporaryDirectory(prefix="tamtam-apercu-") as tmp:
            out = Path(tmp) / "image.jpg"
            if not clips.still(path, max(0.0, at), out, 960):
                raise clips.ClipError("image introuvable dans cette vidéo")
            return out.read_bytes()

    try:
        async with _stills.setdefault(asyncio.get_running_loop(), asyncio.Semaphore(1)):
            data = await asyncio.to_thread(extract)
    except clips.ClipError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


class VideoMusicIn(BaseModel):
    music_id: int | None = None                      # None : pas de musique
    volume: int = Field(default=music_mod.VOLUME, ge=5, le=100)
    start: float = Field(default=0, ge=0, le=music_mod.MAX_S, allow_inf_nan=False)


@router.put("/videos/{video_id}/music")
async def set_music(video_id: int, body: VideoMusicIn, user=Depends(current_user), conn=Depends(get_conn)):
    v = await _video(conn, video_id)
    if v["status"] in ACTIVE:
        raise HTTPException(409, "cette vidéo est en cours de fabrication")
    music = None
    if body.music_id:
        t = await fetchone(conn, "SELECT * FROM music WHERE id=%s", (body.music_id,))
        if not t:
            raise HTTPException(422, "ce morceau n'est plus dans la bibliothèque")
        music = Jsonb(music_mod.choice(t, body.volume, body.start))
    v = await fetchone(conn, f"UPDATE videos SET music=%s, status='draft', error='' WHERE id=%s RETURNING {COLS}",
                       (music, video_id))
    out = await _out(conn, v)
    await conn.commit()
    return out


class RenderIn(BaseModel):
    post_id: int | None = None      # brouillon auquel ajouter la vidéo quand elle sera prête


@router.post("/videos/{video_id}/render", status_code=202)
async def start_render(video_id: int, body: RenderIn | None = None, user=Depends(current_user), conn=Depends(get_conn)):
    if reason := runner.unavailable():
        raise HTTPException(409, reason)
    post_id = body.post_id if body else None
    if post_id:      # verrou pris avant celui de la vidéo, comme quand on supprime un post
        post = await fetchone(conn, "SELECT project_id, status FROM posts WHERE id=%s FOR KEY SHARE", (post_id,))
        if not post or post["status"] != "draft":
            raise HTTPException(409, "ce post n'est plus un brouillon : la vidéo ne pourrait pas y être ajoutée")
    v = await _video(conn, video_id)
    if post_id and post["project_id"] != v["project_id"]:
        raise HTTPException(422, "ce post est dans un autre projet")
    if v["status"] in ACTIVE:
        raise HTTPException(409, "cette vidéo est déjà en cours de fabrication")
    # Verrou : le morceau ne peut pas être supprimé pendant la mise en file.
    if v["music"] and not await fetchone(conn, "SELECT 1 FROM music WHERE id=%s FOR SHARE", (v["music"]["id"],)):
        raise HTTPException(422, "le morceau choisi n'existe plus : choisissez-en un autre, ou aucun")
    if v["look"]:
        await check_look(conn, v["project_id"], v["look"])
    n = await fetchone(conn, "SELECT count(*)::int AS n FROM videos WHERE status='queued'")
    if n["n"] >= MAX_QUEUED:
        raise HTTPException(429, f"{MAX_QUEUED} vidéos attendent déjà : réessayez quand l'une d'elles sera prête")
    try:      # un média a pu être supprimé depuis la dernière modification
        s, notes = sc.clean(Scenario(**v["scenario"]), await _still_there(conn, v))
    except ScenarioError as exc:
        raise HTTPException(422, str(exc)) from exc
    v = await fetchone(conn, "UPDATE videos SET scenario=%s, notes=%s, status='queued', error='', progress=0, "
                             f"queued_at=now(), post_id=%s, attach_note='' WHERE id=%s RETURNING {COLS}",
                       (Jsonb(s.model_dump()), Jsonb(notes or v["notes"]), post_id, video_id))
    out = await _out(conn, v)
    await conn.commit()
    return out


@router.delete("/videos/{video_id}")
async def delete_video(video_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    """Supprime le scénario, ou le retire de la file. Une vidéo déjà fabriquée reste dans la médiathèque."""
    v = await _video(conn, video_id)
    if v["status"] == "rendering":
        raise HTTPException(409, "cette vidéo est en cours de fabrication : attendez la fin")
    await conn.execute("DELETE FROM videos WHERE id=%s", (video_id,))
    await conn.commit()
    return {"ok": True}
