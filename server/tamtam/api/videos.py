"""Vidéos promo : scénarios (Claude ou modèles), modification, rendu. La vidéo finie va dans la médiathèque."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import ai, log, media as media_mod
from ..video import clips, director, runner, scenario as sc
from ..video.scenario import Scenario, ScenarioError
from .ai import _settings, _used_today
from .common import current_user, fetchall, fetchone, get_conn, project_or_404
from .projects import MEDIA_COLS, media_out

router = APIRouter()
_log = log.get("api.videos")
MAX_MEDIA = 12
MAX_QUEUED = 5
ACTIVE = ("queued", "rendering")
COLS = "id, project_id, scenario, media, logo_id, source, notes, status, progress, error, result_id, created_at"


def video_out(v: dict, result: dict | None = None) -> dict:
    return {**{k: v[k] for k in COLS.split(", ")}, "total": sc.total(Scenario(**v["scenario"])),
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
    return {"available": not reason, "reason": reason, "claude": bool(s["api_key_enc"]) or simulated,
            "simulated": simulated, "max_media": MAX_MEDIA, "min_s": sc.MIN_S, "max_s": sc.MAX_S}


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
    await conn.commit()      # pas de transaction ouverte pendant la lecture des vidéos et l'appel à Claude
    brief = {"name": project["name"], "description": project["description"], "cta": body.cta.strip(),
             "duration": body.duration, "instructions": body.instructions}
    data_dir = state.settings.data_dir
    note, source = "", "modèle"
    try:
        media = await asyncio.to_thread(_describe, [found[i] for i in ids], data_dir)
        if real:
            source = "Claude"
            shown = {k: {**m, "path": media_mod.path_for(data_dir, found[m["media_id"]]["token"],
                                                         found[m["media_id"]]["ext"])} for k, m in media.items()}
            content = await asyncio.to_thread(director.build_content, brief, shown)
    except (clips.ClipError, OSError) as exc:
        raise HTTPException(422, str(exc) if isinstance(exc, clips.ClipError) else
                            "un des médias choisis est illisible") from exc
    if real:
        try:
            scenarios, note, used = await director.direct(state.vault.open(s["api_key_enc"]), s["model"],
                                                          list(media), content)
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
        scenarios = sc.offline(brief, media)
        if body.mode == "claude":
            source, note = "simulation", "Mode simulation : scénarios types, Claude n'a pas été appelé."
    out, rejected = [], 0
    for x in scenarios:
        try:
            x, notes = sc.clean(x, media)
        except ScenarioError:
            rejected += 1
            continue
        v = await fetchone(conn, "INSERT INTO videos(project_id, scenario, media, logo_id, source, notes, created_by) "
                                 f"VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING {COLS}",
                           (project_id, Jsonb(x.model_dump()), Jsonb(media), body.logo_id, source, Jsonb(notes),
                            user["id"]))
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
    v = await fetchone(conn, f"UPDATE videos SET scenario=%s, notes=%s, status='draft', error='' WHERE id=%s "
                             f"RETURNING {COLS}", (Jsonb(s.model_dump()), Jsonb(notes), video_id))
    out = await _out(conn, v)
    await conn.commit()
    return out


@router.post("/videos/{video_id}/render", status_code=202)
async def start_render(video_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    if reason := runner.unavailable():
        raise HTTPException(409, reason)
    v = await _video(conn, video_id)
    if v["status"] in ACTIVE:
        raise HTTPException(409, "cette vidéo est déjà en cours de fabrication")
    n = await fetchone(conn, "SELECT count(*)::int AS n FROM videos WHERE status='queued'")
    if n["n"] >= MAX_QUEUED:
        raise HTTPException(429, f"{MAX_QUEUED} vidéos attendent déjà : réessayez quand l'une d'elles sera prête")
    try:      # un média a pu être supprimé depuis la dernière modification
        s, notes = sc.clean(Scenario(**v["scenario"]), await _still_there(conn, v))
    except ScenarioError as exc:
        raise HTTPException(422, str(exc)) from exc
    v = await fetchone(conn, "UPDATE videos SET scenario=%s, notes=%s, status='queued', error='', progress=0, "
                             f"queued_at=now() WHERE id=%s RETURNING {COLS}",
                       (Jsonb(s.model_dump()), Jsonb(notes or v["notes"]), video_id))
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
