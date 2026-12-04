"""Bibliothèque de musiques des vidéos promo, commune à tous les projets, et morceaux composés par Claude."""
from __future__ import annotations

import asyncio
import os
import secrets
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import ai, log
from ..video import clips, compose, music as music_mod, runner
from .ai import _settings, _used_today
from .common import current_user, fetchall, fetchone, get_conn, update_row

router = APIRouter()
_log = log.get("api.music")
MAX_DRAFTS = 12          # propositions gardées par personne : les plus anciennes sont supprimées
MAX_TRACKS = 200
COLS = "id, title, author, license, source_url, mood, description, duration_s, size, created_by, created_at, bpm"
_converting = asyncio.Semaphore(1)       # une conversion à la fois : la publication des posts reste prioritaire


def _out(t: dict, user: dict) -> dict:
    return {**t, "url": f"/api/v1/music/{t['id']}/file", "credit": music_mod.credit(t),
            "license_label": music_mod.LICENSES.get(t["license"], music_mod.GENERATED),
            "can_edit": user["is_admin"] or t["created_by"] == user["id"]}


async def _mine(conn, music_id: int, user: dict) -> dict:
    t = await fetchone(conn, f"SELECT {COLS}, token FROM music WHERE id=%s FOR UPDATE", (music_id,))
    if not t:
        raise HTTPException(404, "morceau introuvable")
    if not user["is_admin"] and t["created_by"] != user["id"]:
        raise HTTPException(403, "seul un administrateur ou la personne qui a ajouté ce morceau peut le modifier")
    return t


@router.get("/music")
async def list_music(user=Depends(current_user), conn=Depends(get_conn)):
    rows = await fetchall(conn, f"SELECT {COLS} FROM music ORDER BY lower(title), id")
    return {"tracks": [_out(t, user) for t in rows], "moods": music_mod.MOODS, "licenses": music_mod.LICENSES,
            "needs_source": music_mod.NEEDS_SOURCE, "max_mb": music_mod.MAX_MB}


@router.post("/music", status_code=201)
async def add_music(request: Request, file: UploadFile = File(...), title: str = Form(max_length=120),
                    author: str = Form(default="", max_length=120), license: str = Form(),
                    source_url: str = Form(default="", max_length=500), mood: str = Form(),
                    description: str = Form(default="", max_length=300), rights: bool = Form(default=False),
                    user=Depends(current_user), conn=Depends(get_conn)):
    title, author, source_url = title.strip(), author.strip(), source_url.strip()
    if not title:
        raise HTTPException(422, "donnez un titre au morceau")
    if license not in music_mod.LICENSES or mood not in music_mod.MOODS:
        raise HTTPException(422, "choisissez une licence et une ambiance")
    if not rights:
        raise HTTPException(422, "confirmez que vous pouvez utiliser ce morceau pour faire votre promotion")
    if source_url and not source_url.startswith(("https://", "http://")):
        raise HTTPException(422, "l'adresse de la page du morceau doit commencer par https://")
    if license in music_mod.NEEDS_SOURCE and not source_url:
        raise HTTPException(422, "indiquez la page du morceau : elle sert de preuve de la licence")
    if license == "by" and not author:
        raise HTTPException(422, "indiquez l'auteur : la licence CC BY oblige à le citer")
    n = await fetchone(conn, "SELECT count(*)::int AS n FROM music")
    if n["n"] >= MAX_TRACKS:
        raise HTTPException(422, f"{MAX_TRACKS} morceaux au plus")
    await conn.commit()      # pas de transaction ouverte pendant l'envoi et la conversion
    data_dir = request.app.state.settings.data_dir
    token = secrets.token_urlsafe(16)
    dst = music_mod.music_dir(data_dir) / f"{token}.m4a"
    fd, tmp = tempfile.mkstemp(prefix="tamtam-music-")
    saved = False
    try:
        size = 0
        with os.fdopen(fd, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > music_mod.MAX_MB * 1024 * 1024:
                    raise HTTPException(413, f"fichier trop volumineux ({music_mod.MAX_MB} Mo au plus)")
                out.write(chunk)
        try:
            async with _converting:
                duration = await asyncio.to_thread(music_mod.convert, Path(tmp), dst)
        except clips.ClipError as exc:
            raise HTTPException(422, str(exc)) from exc
        t = await fetchone(conn, "INSERT INTO music(token, title, author, license, source_url, mood, description, "
                                 "duration_s, size, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                                 f"RETURNING {COLS}",
                           (token, title, author, license, source_url, mood, description.strip(), duration,
                            dst.stat().st_size, user["id"]))
        await conn.commit()
        saved = True
    finally:
        Path(tmp).unlink(missing_ok=True)
        if not saved:
            dst.unlink(missing_ok=True)
    return _out(t, user)


class MusicPatch(BaseModel):
    """La licence, l'auteur et la source ne changent pas : ils servent de preuve. Sinon, renvoyer le morceau."""
    title: str | None = Field(default=None, min_length=1, max_length=120)
    mood: str | None = None
    description: str | None = Field(default=None, max_length=300)


@router.patch("/music/{music_id}")
async def patch_music(music_id: int, body: MusicPatch, user=Depends(current_user), conn=Depends(get_conn)):
    await _mine(conn, music_id, user)
    data = {k: v.strip() for k, v in body.model_dump(exclude_none=True).items()}
    if data.get("mood", "joyeux") not in music_mod.MOODS or data.get("title", "x") == "":
        raise HTTPException(422, "titre ou ambiance invalide")
    await update_row(conn, "music", music_id, data, {"title", "mood", "description"})
    t = await fetchone(conn, f"SELECT {COLS} FROM music WHERE id=%s", (music_id,))
    await conn.commit()
    return _out(t, user)


@router.delete("/music/{music_id}")
async def delete_music(music_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Les vidéos déjà fabriquées gardent leur musique et la trace de sa licence."""
    t = await _mine(conn, music_id, user)
    if await fetchone(conn, "SELECT 1 FROM videos WHERE status IN ('queued','rendering') AND music->>'id'=%s",
                      (str(music_id),)):
        raise HTTPException(409, "ce morceau sert à une vidéo en cours de fabrication")
    await conn.execute("DELETE FROM music WHERE id=%s", (music_id,))
    await conn.commit()
    music_mod.path_for(request.app.state.settings.data_dir, t["token"]).unlink(missing_ok=True)
    return {"ok": True}


@router.get("/music/{music_id}/file")
async def music_file(music_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Écoute dans Tamtam. Réservée aux utilisateurs connectés : le morceau n'est pas redistribué publiquement."""
    t = await fetchone(conn, "SELECT token FROM music WHERE id=%s", (music_id,))
    path = music_mod.path_for(request.app.state.settings.data_dir, t["token"]) if t else None
    if not path or not path.is_file():
        raise HTTPException(404, "morceau introuvable")
    return FileResponse(path, media_type="audio/mp4", headers={"Cache-Control": "private, max-age=3600"})


# --- Morceaux composés par Claude

DRAFT_COLS = "id, title, mood, description, duration_s, size, created_at, bpm"
_jobs: dict[int, dict] = {}              # par personne : {running, error, note, done}, perdu au redémarrage
tasks: set[asyncio.Task] = set()         # annulées à l'arrêt de Tamtam (main.py)


class ComposeIn(BaseModel):
    request: str = Field(min_length=1, max_length=1000)
    mood: str = ""


def _draft_out(d: dict) -> dict:
    return {**d, "url": f"/api/v1/music/drafts/{d['id']}/file"}


async def _draft(conn, draft_id: int, user: dict) -> dict:
    d = await fetchone(conn, f"SELECT {DRAFT_COLS}, token FROM music_drafts WHERE id=%s AND created_by=%s FOR UPDATE",
                       (draft_id, user["id"]))
    if not d:
        raise HTTPException(404, "proposition introuvable")
    return d


async def _save_draft(app, user_id: int, score: dict) -> None:
    """Joue la partition et enregistre la proposition. Aucun fichier ne reste dans /data en cas d'échec ou d'arrêt."""
    token = secrets.token_urlsafe(16)
    dst = music_mod.music_dir(app.state.settings.data_dir) / f"{token}.m4a"
    with tempfile.TemporaryDirectory(prefix="tamtam-compo-", ignore_cleanup_errors=True) as tmp:
        out = Path(tmp) / "morceau.m4a"
        async with runner.heavy:
            duration = await asyncio.to_thread(compose.render, score, out)
        saved = False
        try:
            shutil.move(out, dst)
            async with app.state.pool.connection() as conn:
                await conn.execute(
                    "INSERT INTO music_drafts(token, title, mood, description, duration_s, size, created_by, bpm) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (token, score["title"], score["mood"], score["description"], duration, dst.stat().st_size, user_id,
                     score["bpm"]))
                await conn.commit()
            saved = True
        finally:
            if not saved:
                dst.unlink(missing_ok=True)


async def _purge(app, user_id: int) -> None:
    """Supprime les propositions en trop et celles des comptes supprimés."""
    async with app.state.pool.connection() as conn:
        rows = await fetchall(conn, "DELETE FROM music_drafts WHERE created_by IS NULL OR id IN (SELECT id FROM "
                                    "music_drafts WHERE created_by=%s ORDER BY id DESC OFFSET %s) RETURNING token",
                              (user_id, MAX_DRAFTS))
        await conn.commit()
    for r in rows:
        music_mod.path_for(app.state.settings.data_dir, r["token"]).unlink(missing_ok=True)


async def _compose(app, user_id: int, body: ComposeIn, key: str | None, model: str, job: dict) -> None:
    try:
        if key is None:
            scores = compose.simulated()
            scores = sorted(scores, key=lambda s: s["mood"] != body.mood)[:compose.COUNT]
            note = "Mode simulation : morceaux types, Claude n'a pas été appelé."
        else:
            async with app.state.pool.connection() as conn:
                old = await fetchall(conn, "SELECT title FROM music_drafts WHERE created_by=%s UNION "
                                           "SELECT title FROM music WHERE license='ai'", (user_id,))
            used = {"model": model, "input": 0, "output": 0}
            ok = False
            try:
                scores, note, used = await compose.compose(key, model, body.request.strip(), body.mood,
                                                           [r["title"] for r in old][:60])
                ok = True
            finally:
                async with app.state.pool.connection() as conn:
                    await conn.execute("INSERT INTO ai_calls(user_id, model, input_tokens, output_tokens, ok) "
                                       "VALUES (%s,%s,%s,%s,%s)",
                                       (user_id, used["model"], used["input"], used["output"], ok))
                    await conn.commit()
            _log.info("musique composée par Claude : %s+%s jetons", used["input"], used["output"])
        failed = 0
        for score in scores:
            try:
                await _save_draft(app, user_id, score)
                job["done"] += 1
            except clips.ClipError:
                failed += 1
        if not job["done"]:
            raise ai.AIError("aucun morceau n'a pu être joué : relancez")
        if failed:
            note = f"{note} {failed} morceau(x) écarté(s) : impossible à jouer.".strip()
        job["note"] = note
        await _purge(app, user_id)
    except ai.AIError as exc:
        job["error"] = str(exc)
    except Exception:  # noqa: BLE001 - la cause technique va dans le journal, pas à l'écran
        _log.exception("composition impossible")
        job["error"] = "composition impossible : le détail est dans le journal de Tamtam"
    finally:
        job["running"] = False


@router.post("/music/compose", status_code=202)
async def start_compose(body: ComposeIn, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Lance la composition et répond tout de suite : le résultat arrive dans GET /music/drafts."""
    state = request.app.state
    if not body.request.strip():
        raise HTTPException(422, "décrivez la musique que vous voulez")
    if body.mood and body.mood not in music_mod.MOODS:
        raise HTTPException(422, "ambiance inconnue")
    if reason := compose.unavailable():
        raise HTTPException(409, reason)
    s = await _settings(conn)
    if not s["api_key_enc"] and not state.settings.simulation:
        raise HTTPException(409, "Claude n'est pas configuré : un administrateur doit saisir la clé API dans "
                                 "Administration")
    if s["api_key_enc"] and await _used_today(conn) >= s["daily_limit"]:
        raise HTTPException(429, f"limite de {s['daily_limit']} rédactions par jour atteinte (réglable dans "
                                 "Administration)")
    key = state.vault.open(s["api_key_enc"]) if s["api_key_enc"] else None
    await conn.commit()
    # Une composition à la fois (la synthèse occupe un processeur). Aucun `await` entre ce contrôle et l'inscription.
    if any(j["running"] for j in _jobs.values()):
        mine = _jobs.get(user["id"], {}).get("running")
        raise HTTPException(409, "une composition est déjà en cours" + ("" if mine else
                                                                         " pour une autre personne : réessayez dans "
                                                                         "quelques minutes"))
    job = _jobs[user["id"]] = {"running": True, "error": "", "note": "", "done": 0}
    task = asyncio.create_task(_compose(request.app, user["id"], body, key, s["model"], job))
    tasks.add(task)
    task.add_done_callback(tasks.discard)
    return job


@router.get("/music/drafts")
async def list_drafts(user=Depends(current_user), conn=Depends(get_conn)):
    # L'état est lu avant la liste : si c'est fini, toutes les propositions sont dans la liste.
    job = dict(_jobs.get(user["id"]) or {"running": False, "error": "", "note": "", "done": 0})
    rows = await fetchall(conn, f"SELECT {DRAFT_COLS} FROM music_drafts WHERE created_by=%s ORDER BY id DESC",
                          (user["id"],))
    return {"job": job, "drafts": [_draft_out(d) for d in rows], "max": MAX_DRAFTS}


@router.get("/music/drafts/{draft_id}/file")
async def draft_file(draft_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    d = await fetchone(conn, "SELECT token FROM music_drafts WHERE id=%s AND created_by=%s", (draft_id, user["id"]))
    path = music_mod.path_for(request.app.state.settings.data_dir, d["token"]) if d else None
    if not path or not path.is_file():
        raise HTTPException(404, "proposition introuvable")
    return FileResponse(path, media_type="audio/mp4", headers={"Cache-Control": "private, max-age=3600"})


class KeepIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@router.post("/music/drafts/{draft_id}/keep", status_code=201)
async def keep_draft(draft_id: int, body: KeepIn, user=Depends(current_user), conn=Depends(get_conn)):
    """La proposition devient un morceau de la bibliothèque, avec le même fichier."""
    title = body.title.strip()
    if not title:
        raise HTTPException(422, "donnez un titre au morceau")
    d = await _draft(conn, draft_id, user)
    n = await fetchone(conn, "SELECT count(*)::int AS n FROM music")
    if n["n"] >= MAX_TRACKS:
        raise HTTPException(422, f"{MAX_TRACKS} morceaux au plus")
    t = await fetchone(conn, "INSERT INTO music(token, title, license, mood, description, duration_s, size, "
                             f"created_by, bpm) VALUES (%s,%s,'ai',%s,%s,%s,%s,%s,%s) RETURNING {COLS}",
                       (d["token"], title, d["mood"], d["description"], d["duration_s"], d["size"], user["id"],
                        d["bpm"]))
    await conn.execute("DELETE FROM music_drafts WHERE id=%s", (draft_id,))
    await conn.commit()
    return _out(t, user)


@router.delete("/music/drafts/{draft_id}")
async def delete_draft(draft_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    d = await _draft(conn, draft_id, user)
    await conn.execute("DELETE FROM music_drafts WHERE id=%s", (draft_id,))
    await conn.commit()
    music_mod.path_for(request.app.state.settings.data_dir, d["token"]).unlink(missing_ok=True)
    return {"ok": True}
