"""Vidéo longue découpée en vidéos courtes, chacune avec son post (« séries »).

Tout se fait en arrière-plan : l'analyse et le choix des extraits ici (une série à la fois), la fabrication des vidéos
dans la file habituelle (video/runner.py), qui ajoute chaque vidéo à son post. Quand toutes les vidéos sont prêtes,
les posts sont programmés si l'utilisateur l'a demandé en créant la série.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import secrets
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from .. import ai, log, media as media_mod, slots as slots_mod
from ..video import clips, look as look_mod, music as music_mod, runner, scenario as sc, series as se
from ..video.look import Look
from .ai import _settings, _used_today
from .common import current_user, fetchall, fetchone, get_conn, project_or_404
from .posts import (PostIn, TikTokOptions, YouTubeOptions, _needs_review, _validate, _write, content_hash,
                    insert_post)
from .projects import MEDIA_COLS, MINE, check_look, media_out

MAX_LANGS = 4          # langues en plus de la principale, pour une série

router = APIRouter()
_log = log.get("api.series")
CHUNK = 8 * 1024 * 1024          # taille d'un morceau d'envoi
UPLOAD_DAYS = 2                  # un envoi pas terminé est effacé après ce délai
MAX_ACTIVE = 5                   # séries en attente ou en analyse, pour toute l'équipe
TICK_S = 3
COLS = ("id, project_id, media_id, media_ids, title, settings, status, progress, error, note, source, clips, schedule_note, "
        "created_at")


# --- Envoi par morceaux

def uploads_dir(data_dir: str) -> Path:
    d = Path(data_dir) / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


class UploadIn(BaseModel):
    filename: str = Field(default="", max_length=200)
    size: int = Field(gt=0)


def _upload_out(u: dict) -> dict:
    return {"id": u["id"], "filename": u["filename"], "size": u["size"], "received": u["received"], "chunk": CHUNK}


async def _upload(conn, upload_id: int) -> dict:
    u = await fetchone(conn, "SELECT * FROM uploads WHERE id=%s FOR UPDATE", (upload_id,))
    if not u:
        raise HTTPException(404, "envoi introuvable : recommencez-le")
    return u


@router.post("/projects/{project_id}/uploads", status_code=201)
async def start_upload(project_id: int, body: UploadIn, request: Request, user=Depends(current_user),
                       conn=Depends(get_conn)):
    """Prépare l'envoi d'une vidéo longue. Le fichier arrive ensuite par morceaux de 8 Mo (reprise possible)."""
    await project_or_404(conn, project_id)
    s = request.app.state.settings
    if body.size > s.long_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"vidéo trop volumineuse ({s.long_upload_mb} Mo au plus) : exportez-la en 1080p ou "
                                 "720p")
    folder = uploads_dir(s.data_dir)
    if shutil.disk_usage(folder).free < body.size * 2 + 1024 ** 3:      # le fichier, puis la vidéo finale
        raise HTTPException(507, "plus assez de place sur le disque de Tamtam : supprimez des vidéos de la médiathèque")
    token = secrets.token_urlsafe(16)
    (folder / f"{token}.part").touch()
    u = await fetchone(conn, "INSERT INTO uploads(project_id, token, filename, size, created_by) VALUES (%s,%s,%s,%s,%s) "
                             "RETURNING *", (project_id, token, body.filename.strip()[:200], body.size, user["id"]))
    await conn.commit()
    return _upload_out(u)


@router.get("/uploads/{upload_id}")
async def get_upload(upload_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    u = await fetchone(conn, "SELECT * FROM uploads WHERE id=%s", (upload_id,))
    if not u:
        raise HTTPException(404, "envoi introuvable : recommencez-le")
    return _upload_out(u)


@router.put("/uploads/{upload_id}/data")
async def put_chunk(upload_id: int, offset: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Un morceau, à la suite de ce qui est déjà reçu. 409 avec la position attendue sinon."""
    data = bytearray()
    async for part in request.stream():      # lu avant de verrouiller l'envoi : le réseau peut être lent
        data += part
        if len(data) > CHUNK:
            raise HTTPException(413, "morceau trop gros")
    u = await _upload(conn, upload_id)
    if offset != u["received"]:
        raise HTTPException(409, f"position attendue : {u['received']}")
    path = uploads_dir(request.app.state.settings.data_dir) / f"{u['token']}.part"
    if not data or u["received"] + len(data) > u["size"]:
        raise HTTPException(422, "morceau vide ou au-delà de la taille annoncée")

    def write() -> None:
        with open(path, "r+b" if path.exists() else "wb") as f:
            f.seek(offset)
            f.write(data)
            f.truncate()

    await asyncio.to_thread(write)
    u = await fetchone(conn, "UPDATE uploads SET received=%s WHERE id=%s RETURNING *", (offset + len(data), upload_id))
    await conn.commit()
    return _upload_out(u)


@router.post("/uploads/{upload_id}/finish", status_code=201)
async def finish_upload(upload_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Fichier complet : il devient une vidéo de la médiathèque."""
    u = await _upload(conn, upload_id)
    if u["received"] != u["size"]:
        raise HTTPException(409, f"envoi incomplet : {u['received']} octets reçus sur {u['size']}")
    data_dir = request.app.state.settings.data_dir
    path = uploads_dir(data_dir) / f"{u['token']}.part"
    with open(path, "rb") as f:
        if not media_mod._is_video(f.read(16)):
            raise HTTPException(422, "ce fichier n'est pas une vidéo MP4 ou MOV")
    try:
        await asyncio.to_thread(clips.probe, path)
        info = await asyncio.to_thread(media_mod.store, path, data_dir, True)
    except (clips.ClipError, media_mod.MediaError) as exc:
        raise HTTPException(422, str(exc)) from exc
    row = await fetchone(conn, f"INSERT INTO media(project_id, token, ext, filename, mime, kind, size, width, height, "
                               f"duration_s, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {MEDIA_COLS}",
                         (u["project_id"], info["token"], info["ext"], u["filename"], info["mime"], info["kind"],
                          info["size"], info["width"], info["height"], info.get("duration_s"), user["id"]))
    await conn.execute("DELETE FROM uploads WHERE id=%s", (upload_id,))
    await conn.commit()
    return media_out(row)


@router.delete("/uploads/{upload_id}")
async def cancel_upload(upload_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    u = await _upload(conn, upload_id)
    await conn.execute("DELETE FROM uploads WHERE id=%s", (upload_id,))
    await conn.commit()
    with contextlib.suppress(FileNotFoundError):
        (uploads_dir(request.app.state.settings.data_dir) / f"{u['token']}.part").unlink()
    return {"ok": True}


async def clean_uploads(pool, data_dir: str) -> None:
    """Au démarrage : efface les envois abandonnés depuis plus de UPLOAD_DAYS jours, et les fichiers orphelins."""
    async with pool.connection() as conn:
        await conn.execute("DELETE FROM uploads WHERE created_at < now() - make_interval(days => %s)", (UPLOAD_DAYS,))
        cur = await conn.execute("SELECT token FROM uploads")
        keep = {r["token"] for r in await cur.fetchall()}
        await conn.commit()
    for f in uploads_dir(data_dir).glob("*.part"):
        if f.stem not in keep:
            f.unlink(missing_ok=True)


# --- Séries

class ScheduleIn(BaseModel):
    enabled: bool = False                       # programmer les posts quand toutes les vidéos sont prêtes
    approve: bool = False                       # attendre que je valide les posts (un par un ou tous) avant
    start: date | None = None                   # premier jour (par défaut : demain)
    hour: str = Field(default="18:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    every_days: int = Field(default=1, ge=1, le=14)
    mode: str = Field(default="days", pattern="^(days|slots)$")   # slots : chaque post prend le créneau libre suivant


class SeriesIn(BaseModel):
    media_id: int | None = None                  # une seule vidéo (appli Android jusqu'à 0.10)
    media_ids: list[int] = Field(default_factory=list, max_length=se.MAX_VIDEOS)   # dans l'ordre
    mode: str = Field(default="claude", pattern="^(claude|auto)$")   # auto : passages repérés sans Claude
    count: int = Field(default=0, ge=0, le=se.MAX_CLIPS)             # 0 : Claude décide (3 à 8)
    min_s: int = Field(default=12, ge=se.MIN_CLIP, le=se.MAX_CLIP)
    max_s: int = Field(default=25, ge=se.MIN_CLIP, le=se.MAX_CLIP)
    review: bool = False                        # valider les extraits avant de fabriquer
    end_screen: bool = True                     # écran de fin avec l'appel à l'action
    music: bool = True                          # un morceau de la bibliothèque par extrait, comme les vidéos promo
    sound: bool = True                          # garder le son de la vidéo (la musique baisse alors)
    cta: str = Field(default="Téléchargez l'appli", max_length=60)
    fit: str = Field(default="auto", pattern="^(auto|remplir)$")      # remplir : recadrer une vidéo large
    instructions: str = Field(default="", max_length=2000)
    language: str = Field(default=ai.VIDEO_LANGUAGE, pattern=ai.LANGUAGE_PATTERN)   # langue du texte affiché
    # Langues en plus (avec Claude) : chaque extrait donne aussi une vidéo et un post dans chacune
    languages: list[str] = Field(default_factory=list, max_length=MAX_LANGS)
    tone: str = Field(default="", pattern="^(|enthousiaste|pro|decontracte|humour)$")   # comme les posts classiques
    theme: str = ""                              # vide : thème par défaut du projet ; « mien » : Mon thème
    format: str = Field(default="", pattern="^(|carre|paysage)$")
    logo_id: int | None = None
    account_ids: list[int] = Field(default_factory=list, max_length=20)
    tiktok: TikTokOptions = Field(default_factory=TikTokOptions)    # mêmes réglages pour chaque post
    youtube_privacy: str = Field(default="public", pattern="^(public|unlisted|private)$")
    schedule: ScheduleIn = Field(default_factory=ScheduleIn)


def extra_languages(st: dict) -> list[str]:
    """Langues en plus de la langue principale (vide pour les séries d'avant la 1.28 et sans Claude)."""
    if st.get("mode") != "claude":
        return []
    main = st.get("language", ai.VIDEO_LANGUAGE)
    return [x for x in dict.fromkeys(st.get("languages") or []) if x in ai.LANGUAGES and x != main][:MAX_LANGS]


def video_ids(s: dict) -> list[int]:
    return list(s.get("media_ids") or ([s["media_id"]] if s.get("media_id") else []))


def analyses(analysis: dict | None) -> list[dict]:
    """Mesures de chaque vidéo de la série (les séries 1.19 n'en ont qu'une, rangée telle quelle)."""
    if not analysis:
        return []
    return analysis["videos"] if "videos" in analysis else [analysis]


async def _videos(conn, s: dict, lock: bool = False) -> list[dict | None]:
    """Les vidéos longues de la série, dans l'ordre ; None pour une vidéo supprimée de la médiathèque."""
    ids = video_ids(s)
    rows = {m["id"]: m for m in await fetchall(conn, "SELECT * FROM media WHERE id = ANY(%s) AND project_id=%s"
                                               + (" FOR KEY SHARE" if lock else ""), (ids, s["project_id"]))}
    return [rows.get(i) for i in ids]


def _platforms(accounts: list[dict]) -> list[str]:
    return [p for p in ai.PLATFORMS if p in {a["platform"] for a in accounts}]


async def _series(conn, series_id: int, lock: bool = False) -> dict:
    s = await fetchone(conn, f"SELECT {COLS}, created_by FROM video_series WHERE id=%s" + (" FOR UPDATE" if lock else ""),
                       (series_id,))
    if not s:
        raise HTTPException(404, "série introuvable")
    return s


async def series_out(conn, s: dict) -> dict:
    videos = await fetchall(conn, "SELECT v.id, v.clip, v.status, v.progress, v.error, v.attach_note, v.post_id, v.music, v.language, "
                                  "v.scenario->>'title' AS title, m.token, m.ext, m.id AS result_id FROM videos v "
                                  "LEFT JOIN media m ON m.id=v.result_id WHERE v.series_id=%s ORDER BY v.clip, v.id",
                            (s["id"],))
    posts = {p["id"]: p for p in await fetchall(conn, "SELECT id, status, scheduled_at, body FROM posts WHERE series_id=%s",
                                                (s["id"],))}
    ids = video_ids(s)
    longs = {m["id"]: m for m in await fetchall(conn, f"SELECT {MEDIA_COLS} FROM media WHERE id = ANY(%s)", (ids,))}
    items = []
    for v in videos:
        p = posts.get(v["post_id"])
        items.append({"video_id": v["id"], "clip": v["clip"], "title": v["title"], "status": v["status"],
                      "progress": v["progress"], "error": v["error"], "attach_note": v["attach_note"],
                      "url": f"/m/{v['token']}{v['ext']}" if v["token"] else "", "result_id": v["result_id"],
                      "music": v["music"], "language": v["language"],
                      "post": {"id": p["id"], "status": p["status"], "scheduled_at": p["scheduled_at"],
                               "excerpt": p["body"][:160], "body": p["body"]} if p else None})
    out = {k: s[k] for k in COLS.split(", ")}
    if out["status"] == "producing" and not any(i["status"] in ("queued", "rendering") for i in items):
        out["status"] = "done"      # vidéos supprimées pendant la fabrication : plus rien n'attend
    videos = [media_out(longs[i]) if i in longs else None for i in ids]
    out["media_ids"] = ids
    return {**out, "video": videos[0] if videos else None, "videos": videos, "items": items}


async def _active(conn) -> int:
    return (await fetchone(conn, "SELECT count(*)::int AS n FROM video_series WHERE status IN ('queued','analysing')"))["n"]


@router.post("/projects/{project_id}/series", status_code=201)
async def create_series(project_id: int, body: SeriesIn, request: Request, user=Depends(current_user),
                        conn=Depends(get_conn)):
    """Met la série en file : l'analyse et le choix des extraits se font en arrière-plan."""
    state = request.app.state
    if reason := runner.unavailable():
        raise HTTPException(409, reason)
    project = await project_or_404(conn, project_id)
    if body.min_s > body.max_s:
        raise HTTPException(422, "la durée minimale d'un extrait dépasse la durée maximale")
    ids = list(dict.fromkeys(body.media_ids or ([body.media_id] if body.media_id else [])))
    if not ids:
        raise HTTPException(422, "choisissez au moins une vidéo de la médiathèque du projet")
    rows = {m["id"]: m for m in await fetchall(conn, "SELECT * FROM media WHERE id = ANY(%s) AND project_id=%s",
                                               (ids, project_id))}
    if any(i not in rows or rows[i]["kind"] != "video" for i in ids):
        raise HTTPException(422, "choisissez des vidéos de la médiathèque du projet")
    for i in ids:
        if rows[i]["duration_s"] and not se.MIN_LONG_S <= float(rows[i]["duration_s"]) <= se.MAX_LONG_S:
            raise HTTPException(422, f"« {rows[i]['filename']} » : chaque vidéo doit durer entre "
                                     f"{se.MIN_LONG_S // 60} et {se.MAX_LONG_S // 60} min")
    if sum(float(rows[i]["duration_s"] or 0) for i in ids) > se.MAX_TOTAL_S:
        raise HTTPException(422, f"les vidéos durent plus de {se.MAX_TOTAL_S // 60} min en tout : retirez-en une")
    m = rows[ids[0]]
    if body.logo_id and not await fetchone(conn, "SELECT 1 FROM media WHERE id=%s AND project_id=%s AND kind='image'",
                                           (body.logo_id, project_id)):
        raise HTTPException(422, "le logo doit être une image du projet")
    if body.theme and body.theme not in (MINE, *look_mod.THEMES):
        raise HTTPException(422, "thème inconnu")
    if (body.theme or project["video_theme"]) == MINE and not project["my_look"]:
        raise HTTPException(422, "ce projet n'a pas encore de « Mon thème »")
    accounts = []
    if body.account_ids:
        accounts = await fetchall(conn, "SELECT id, platform FROM social_accounts WHERE project_id=%s AND id = ANY(%s)",
                                  (project_id, body.account_ids))
        if len(accounts) != len(set(body.account_ids)):
            raise HTTPException(422, "un des comptes choisis n'appartient pas à ce projet")
    if body.schedule.enabled and not accounts:
        raise HTTPException(422, "choisissez les comptes où publier, ou décochez la programmation")
    if body.schedule.enabled and body.schedule.mode == "slots" and not project["slots"]:
        raise HTTPException(422, "ce projet n'a pas de créneaux de publication : ajoutez-en (Projets → Créneaux) ou "
                                 "choisissez « tous les N jours »")
    if any(x not in ai.LANGUAGES for x in body.languages):
        raise HTTPException(422, "langue non prise en charge")
    body.languages = [x for x in dict.fromkeys(body.languages) if x != body.language]
    if body.languages and body.mode != "claude":
        raise HTTPException(422, "les autres langues demandent Claude pour traduire : choisissez « Claude choisit »")
    if body.mode == "claude":
        s = await _settings(conn)
        if not s["api_key_enc"] and not state.settings.simulation:
            raise HTTPException(409, "Claude n'est pas configuré : un administrateur doit saisir la clé API dans "
                                     "Administration, ou choisissez le repérage automatique")
        if not project["description"].strip():
            raise HTTPException(422, "ajoutez d'abord une présentation au projet (page Projets) : Claude s'appuie "
                                     "dessus pour écrire les posts")
        if s["api_key_enc"] and await _used_today(conn) >= s["daily_limit"]:
            raise HTTPException(429, f"limite de {s['daily_limit']} rédactions par jour atteinte (réglable dans "
                                     "Administration)")
    await conn.execute("SELECT pg_advisory_xact_lock(hashtext('tamtam-series'))")
    if await _active(conn) >= MAX_ACTIVE:
        raise HTTPException(429, f"{MAX_ACTIVE} vidéos longues sont déjà en analyse : réessayez plus tard")
    settings = body.model_dump(mode="json")
    settings["media_id"], settings["media_ids"] = ids[0], ids
    title = (m["filename"] or "Vidéo longue")[:180] + (f" + {len(ids) - 1} autre(s)" if len(ids) > 1 else "")
    if not settings["schedule"]["start"] and settings["schedule"]["mode"] != "slots":
        settings["schedule"]["start"] = (date.today() + timedelta(days=1)).isoformat()
    s = await fetchone(conn, f"INSERT INTO video_series(project_id, media_id, media_ids, title, settings, created_by) "
                             f"VALUES (%s,%s,%s,%s,%s,%s) RETURNING {COLS}, created_by",
                       (project_id, ids[0], ids, title, Jsonb(settings), user["id"]))
    await conn.commit()
    return await series_out(conn, s)


@router.get("/projects/{project_id}/series")
async def list_series(project_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    await project_or_404(conn, project_id)
    rows = await fetchall(conn, f"SELECT {COLS}, created_by FROM video_series WHERE project_id=%s "
                                "ORDER BY created_at DESC, id DESC LIMIT 30", (project_id,))
    return [await series_out(conn, r) for r in rows]


@router.get("/series/{series_id}")
async def get_series(series_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    return await series_out(conn, await _series(conn, series_id))


class ScheduleNowIn(BaseModel):
    post_ids: list[int] = Field(default_factory=list, max_length=200)   # vide : tous les posts prêts


class ClipsIn(BaseModel):
    clips: list[se.Clip] = Field(min_length=1, max_length=se.MAX_CLIPS)


@router.put("/series/{series_id}/clips")
async def set_clips(series_id: int, body: ClipsIn, user=Depends(current_user), conn=Depends(get_conn)):
    """Extraits modifiés avant la fabrication (déplacés, supprimés, ajoutés, textes revus)."""
    s = await _series(conn, series_id, lock=True)
    if s["status"] != "review":
        raise HTTPException(409, "les extraits ne se modifient qu'avant la fabrication")
    ans = analyses((await fetchone(conn, "SELECT analysis FROM video_series WHERE id=%s", (series_id,)))["analysis"])
    if len(ans) > 1 and any(c.video is None for c in body.clips):
        # appli Android 0.10 : elle ne sait pas de quelle vidéo vient un extrait, elle effacerait ce choix
        raise HTTPException(409, "cette série part de plusieurs vidéos : modifiez ses extraits sur le site, ou mettez "
                                 "à jour l'appli")
    if any((c.video or 0) >= len(ans) for c in body.clips):
        raise HTTPException(422, "un extrait vient d'une vidéo absente de la série")
    # Appli Android sans le champ « place » : chaque extrait garde la position choisie avant (même vidéo, même début)
    before = {((c.get("video") or 0), c.get("start")): c.get("place") for c in s["clips"] or []}
    fixed = [c if "place" in c.model_fields_set or not before.get(((c.video or 0), c.start))
             else c.model_copy(update={"place": before[((c.video or 0), c.start)]}) for c in body.clips]
    got, notes = se.clean_clips(fixed, ans, s["settings"]["min_s"], s["settings"]["max_s"], 0)
    if not got:
        raise HTTPException(422, " ".join(notes) or "aucun extrait utilisable")
    s = await fetchone(conn, f"UPDATE video_series SET clips=%s WHERE id=%s RETURNING {COLS}, created_by",
                       (Jsonb([c.model_dump() for c in got]), series_id))
    await conn.commit()
    return {**await series_out(conn, s), "notes": notes}


@router.post("/series/{series_id}/produce", status_code=202)
async def produce_series(series_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Fabrique les vidéos des extraits validés, chacune avec son post brouillon."""
    s = await _series(conn, series_id, lock=True)
    if s["status"] != "review":
        raise HTTPException(409, "cette série n'attend pas de validation")
    try:
        trans = await translate_clips(request.app.state, conn, s)
        await produce(conn, s, trans)
    except ai.AIError as exc:
        raise HTTPException(502, f"traduction impossible : {exc}") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await conn.commit()
    return await series_out(conn, await _series(conn, series_id))


@router.post("/series/{series_id}/schedule")
async def schedule_now(series_id: int, request: Request, body: ScheduleNowIn | None = None,
                       user=Depends(current_user), conn=Depends(get_conn)):
    """Valide et programme les posts prêts de la série (tous, ou ceux de post_ids), aux dates prévues."""
    s = await _series(conn, series_id, lock=True)
    if not s["settings"]["account_ids"]:
        raise HTTPException(422, "cette série n'a pas de comptes où publier : programmez les posts un par un")
    only = set(body.post_ids) if body and body.post_ids else None
    if only and len(only) != (await fetchone(conn, "SELECT count(*)::int AS n FROM posts WHERE series_id=%s AND "
                                                   "id = ANY(%s)", (series_id, list(only))))["n"]:
        raise HTTPException(422, "un des posts choisis n'appartient pas à cette série")
    note = await schedule(conn, s, user, request.app.state.settings.timezone, only)
    await conn.commit()
    return {**await series_out(conn, await _series(conn, series_id)), "schedule_note": note}


@router.post("/series/{series_id}/retry", status_code=202)
async def retry_series(series_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    s = await _series(conn, series_id, lock=True)
    if s["status"] != "error":
        raise HTTPException(409, "seule une série en échec peut être relancée")
    await conn.execute("UPDATE video_series SET status='queued', error='', progress=0, queued_at=now() WHERE id=%s",
                       (series_id,))
    await conn.commit()
    return await series_out(conn, await _series(conn, series_id))


@router.delete("/series/{series_id}")
async def delete_series(series_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    """Retire la série. Ses vidéos et ses posts restent (modifiables et supprimables un par un)."""
    s = await _series(conn, series_id, lock=True)
    if s["status"] == "analysing":
        raise HTTPException(409, "analyse en cours : attendez la fin")
    await conn.execute("DELETE FROM video_series WHERE id=%s", (series_id,))
    await conn.commit()
    return {"ok": True}


# --- Fabrication et programmation

async def _look(conn, project: dict, st: dict) -> dict:
    theme = st["theme"] or project["video_theme"] or ""
    if theme == MINE and project["my_look"]:
        look = Look(**project["my_look"]).model_dump()
    else:
        look = Look(theme=theme if theme in look_mod.THEMES else "punch").model_dump()
    if st["format"]:
        look["format"] = st["format"]
    if st["logo_id"] and not look.get("badge"):
        look["badge"] = "droite"
    await check_look(conn, project["id"], look)
    return look


async def translate_clips(state, conn, s: dict) -> dict:
    """Textes de chaque extrait dans les langues en plus : {n: {langue: {hook, common, versions, cta}}}.
    Un appel à Claude par langue (par paquets de 40 textes), chacun compté comme une rédaction."""
    st = s["settings"]
    extras = extra_languages(st)
    if not extras:
        return {}
    project = await project_or_404(conn, s["project_id"])
    cs = [se.Clip(**c) for c in s["clips"]]
    platforms = _platforms(await fetchall(conn, "SELECT id, platform FROM social_accounts WHERE project_id=%s AND "
                                                "id = ANY(%s)", (s["project_id"], st["account_ids"])))
    cta = ai.cta_for(st["cta"], st.get("language", ai.VIDEO_LANGUAGE))
    custom = cta not in ai.DEFAULT_CTA.values()
    chunks = []
    for lang in extras:
        items = [{"key": "cta", "kind": "cta", "platforms": [], "language": lang, "text": cta}] if custom else []
        for n, c in enumerate(cs):
            if c.hook:
                items.append({"key": f"{n}.h", "kind": "hook", "platforms": [], "language": lang, "text": c.hook})
            if c.common:
                items.append({"key": f"{n}.c", "platforms": platforms, "language": lang, "text": c.common})
            items += [{"key": f"{n}.{p}", "platform": p, "language": lang, "text": t} for p, t in c.versions.items() if t]
        chunks += [(lang, items[i:i + 40]) for i in range(0, len(items), 40)]
    ai_s = await _settings(conn)
    got: dict[str, dict[str, str]] = {lang: {} for lang in extras}
    if ai_s["api_key_enc"]:
        if await _used_today(conn) + len(chunks) > ai_s["daily_limit"]:
            raise ValueError(f"limite de {ai_s['daily_limit']} rédactions par jour atteinte : la traduction de la "
                             "série n'est pas possible aujourd'hui (réglable dans Administration)")
        key = state.vault.open(ai_s["api_key_enc"])
        drafts = await asyncio.gather(*(ai.translate(key, ai_s["model"], project, items, False)
                                        for _, items in chunks), return_exceptions=True)
        for (lang, _), d in zip(chunks, drafts):
            ok = not isinstance(d, BaseException)
            await conn.execute("INSERT INTO ai_calls(user_id, project_id, model, input_tokens, output_tokens, ok) "
                               "VALUES (%s,%s,%s,%s,%s,%s)",
                               (s["created_by"], s["project_id"], d.model if ok else ai_s["model"],
                                d.input_tokens if ok else 0, d.output_tokens if ok else 0, ok))
            if not ok:
                raise d if isinstance(d, ai.AIError) else ai.AIError("Claude n'a pas répondu : relancez")
            got[lang].update(d.versions)
    elif state.settings.simulation:
        for lang, items in chunks:
            got[lang].update(ai.simulated_translate(items).versions)
    else:
        raise ValueError("Claude n'est pas configuré : les autres langues ne peuvent pas être traduites")
    out: dict = {}
    for n, c in enumerate(cs):
        for lang in extras:
            t = got[lang]
            out.setdefault(n, {})[lang] = {
                "hook": " ".join(t.get(f"{n}.h", c.hook).split())[:120], "common": t.get(f"{n}.c", c.common)[:5000],
                "versions": {p: t.get(f"{n}.{p}", v)[:5000] for p, v in c.versions.items()},
                "cta": t.get("cta", cta)[:60] if custom else ai.cta_for("", lang)}
    return out


async def produce(conn, s: dict, trans: dict | None = None) -> None:
    """Dans la transaction de l'appelant : une vidéo et un post brouillon par extrait et par langue, vidéos mises en
    file. Avec plusieurs langues, les posts d'un extrait sont reliés comme dans « Nouveau post » (un par langue) ;
    un compte réglé sur une langue en plus reçoit le post de cette langue, les autres celui de la langue principale."""
    st, project = s["settings"], await project_or_404(conn, s["project_id"])
    trans = trans or {}
    extras = [x for x in extra_languages(st) if all(x in trans.get(n, {}) for n in range(len(s["clips"])))]
    main = st.get("language", ai.VIDEO_LANGUAGE)
    longs = await _videos(conn, s, lock=True)
    ans = analyses((await fetchone(conn, "SELECT analysis FROM video_series WHERE id=%s", (s["id"],)))["analysis"])
    used = {se.Clip(**c).video or 0 for c in s["clips"]}
    if any(v >= len(longs) or v >= len(ans) or not longs[v] for v in used):
        raise ValueError("une des vidéos longues a été supprimée de la médiathèque" if len(longs) > 1 else
                         "la vidéo longue a été supprimée de la médiathèque")
    look = await _look(conn, project, st)
    accounts = await fetchall(conn, "SELECT id, platform, language FROM social_accounts WHERE project_id=%s AND "
                                    "id = ANY(%s)", (s["project_id"], st["account_ids"]))
    by_lang = {lang: [a for a in accounts if a["language"] == lang] for lang in extras}
    by_lang[main] = [a for a in accounts if a["language"] not in extras]
    tiktok = TikTokOptions(**st["tiktok"])
    songs = []
    if st.get("music"):      # séries créées avant la 1.22 : sans musique, comme avant
        songs = await fetchall(conn, "SELECT id, title, author, license, source_url, mood, duration_s, bpm FROM music "
                                     "ORDER BY created_at DESC, id DESC LIMIT 60")
    style = look_mod.BASE.get(look.get("theme") or "punch", look.get("theme") or "punch")
    k = 0
    for n, raw in enumerate(s["clips"]):
        base = se.Clip(**raw)
        m, an = longs[base.video or 0], ans[base.video or 0]
        key = f"m{m['id']}"
        media = {key: {"media_id": m["id"], "kind": "video", "name": m["filename"][:120],
                       **{k2: an[k2] for k2 in ("width", "height", "duration", "has_audio")}}}
        song = music_mod.pick(style, songs, n)
        group_id = (await fetchone(conn, "SELECT nextval('post_groups_seq') AS n"))["n"] if extras else None
        original = None
        for lang in [main, *extras]:
            t = trans[n][lang] if lang != main else None
            c = base.model_copy(update={"hook": t["hook"], "common": t["common"], "versions": t["versions"]}) if t else base
            cta = t["cta"] if t else ai.cta_for(st["cta"], main)
            accs = by_lang[lang]
            x, notes = sc.clean(se.scenario_for(c, key, an["has_audio"] and st.get("sound", True), st["end_screen"],
                                                cta, st["fit"]), media)
            body = PostIn(project_id=s["project_id"], body=c.common, account_ids=[a["id"] for a in accs],
                          overrides={str(a["id"]): c.versions[a["platform"]] for a in accs
                                     if c.versions.get(a["platform"]) and c.versions[a["platform"]] != c.common},
                          tiktok={str(a["id"]): tiktok for a in accs if a["platform"] == "tiktok"},
                          youtube={str(a["id"]): YouTubeOptions(title=((c.hook if t else c.title) or c.hook)[:100],
                                                                 privacy=st["youtube_privacy"])
                                   for a in accs if a["platform"] == "youtube"})
            post_id = await insert_post(conn, body, s["created_by"], "draft", None)
            await _write(conn, post_id, body, accs, [])
            await conn.execute("UPDATE posts SET series_id=%s WHERE id=%s", (s["id"], post_id))
            if group_id:
                mark = await content_hash(conn, original) if original else None
                await conn.execute("UPDATE posts SET language=%s, group_id=%s, source_hash=%s WHERE id=%s",
                                   (lang, group_id, mark, post_id))
                original = original or post_id
            await conn.execute(
                "INSERT INTO videos(project_id, scenario, media, logo_id, source, notes, created_by, look, series_id, clip, "
                "post_id, music, language, status, queued_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'queued', "
                "now() + make_interval(secs => %s))",
                (s["project_id"], Jsonb(x.model_dump()), Jsonb(media), st["logo_id"], s["source"] or "série", Jsonb(notes),
                 s["created_by"], Jsonb(look), s["id"], n, post_id, Jsonb(music_mod.choice(song)) if song else None,
                 lang, k / 1000))
            k += 1
    await conn.execute("UPDATE video_series SET status='producing', progress=0 WHERE id=%s", (s["id"],))


async def _post_in(conn, post: dict, when: datetime) -> PostIn:
    """Le post tel qu'il est enregistré, pour le contrôler comme un post programmé depuis l'écran de rédaction."""
    targets = await fetchall(conn, "SELECT social_account_id, platform, body_override, options FROM post_targets "
                                   "WHERE post_id=%s AND social_account_id IS NOT NULL", (post["id"],))
    media = await fetchall(conn, "SELECT media_id FROM post_media WHERE post_id=%s ORDER BY position", (post["id"],))
    return PostIn(project_id=post["project_id"], body=post["body"], account_ids=[t["social_account_id"] for t in targets],
                  overrides={str(t["social_account_id"]): t["body_override"] for t in targets if t["body_override"] is not None},
                  media_ids=[x["media_id"] for x in media], link_url=post["link_url"], campaign=post["campaign"],
                  tiktok={str(t["social_account_id"]): TikTokOptions(**(t["options"] or {})) for t in targets
                          if t["platform"] == "tiktok"},
                  youtube={str(t["social_account_id"]): YouTubeOptions(**(t["options"] or {})) for t in targets
                           if t["platform"] == "youtube"},
                  mode="at", scheduled_at=when)


async def _slot_times(conn, s: dict, st: dict, ready: list[dict], taken: list[dict], tz: str,
                      n: int) -> list[datetime]:
    """Créneaux libres du projet pour les posts prêts, comme une campagne : à partir de maintenant (ou du premier
    jour choisi), après le dernier post déjà programmé de la série, sans prendre une heure déjà occupée."""
    from zoneinfo import ZoneInfo

    project = await project_or_404(conn, s["project_id"])
    after = datetime.now(timezone.utc)
    if st.get("start"):
        after = max(after, datetime.combine(date.fromisoformat(st["start"]), datetime.min.time(),
                                            tzinfo=ZoneInfo(tz)).astimezone(timezone.utc) - timedelta(minutes=2))
    if taken:
        after = max(after, taken[0]["scheduled_at"].astimezone(timezone.utc))
    own = {p["scheduled_at"] for p in ready if p["scheduled_at"]}
    busy = await slots_mod.taken(conn, s["project_id"]) - own
    return slots_mod.upcoming(project["slots"], tz, busy, after, n)


async def schedule(conn, s: dict, user: dict, tz: str, only: set[int] | None = None) -> str:
    """Programme les brouillons de la série qui ont leur vidéo (seulement ceux de only s'il est donné).
    Renvoie ce qui n'a pas pu l'être (texte vide sinon)."""
    st = s["settings"]["schedule"]
    rows = await fetchall(conn, "SELECT p.*, v.clip AS clip_n FROM posts p JOIN videos v ON v.post_id=p.id AND "
                                "v.series_id=%s WHERE p.series_id=%s ORDER BY v.clip, v.id FOR UPDATE OF p",
                          (s["id"], s["id"]))
    ready = []
    problems = []
    # Extrait dont une version est déjà programmée : les autres langues validées après partent à la même heure.
    planned = {p["clip_n"]: p["scheduled_at"] for p in rows
               if p["status"] in ("scheduled", "review") and p["scheduled_at"]
               and p["scheduled_at"] > datetime.now(timezone.utc) + timedelta(minutes=5)}
    for p in rows:
        if p["status"] != "draft" or (only is not None and p["id"] not in only):
            continue
        has_video = await fetchone(conn, "SELECT 1 FROM post_media pm JOIN media m ON m.id=pm.media_id "
                                         "WHERE pm.post_id=%s AND m.kind='video'", (p["id"],))
        if not has_video:
            problems.append(f"Post {len(ready) + len(problems) + 1} : sa vidéo n'est pas prête ou pas ajoutée.")
            continue
        if p["group_id"] and not await fetchone(conn, "SELECT 1 FROM post_targets WHERE post_id=%s AND "
                                                      "social_account_id IS NOT NULL", (p["id"],)):
            # langue en plus sans compte réglé sur elle : le post attend qu'on lui choisisse des comptes
            name = ai.LANGUAGES.get(p["language"], p["language"])
            problems.append(f"Post en {name} resté en brouillon : aucun compte choisi n'est réglé sur cette langue.")
            continue
        ready.append(p)
    # Les versions d'un même extrait (une par langue) partent ensemble, sur le même créneau.
    clips_ready = list(dict.fromkeys(p["clip_n"] for p in ready if p["clip_n"] not in planned))
    taken = await fetchall(conn, "SELECT scheduled_at FROM posts WHERE series_id=%s AND status IN "
                                 "('scheduled','review','publishing','done') AND scheduled_at IS NOT NULL "
                                 "ORDER BY scheduled_at DESC LIMIT 1", (s["id"],))
    if st.get("mode") == "slots":
        times = await _slot_times(conn, s, st, ready, taken, tz, len(clips_ready))
        if len(times) < len(clips_ready):
            left = sum(1 for p in ready if p["clip_n"] in clips_ready[len(times):])
            problems.append(f"{left} post(s) sans créneau libre : ajoutez des créneaux au projet "
                            "puis relancez la programmation.")
    else:
        first = date.fromisoformat(st["start"]) if st.get("start") else date.today() + timedelta(days=1)
        if taken:      # programmation reprise : à la suite des posts déjà programmés de la série
            last = taken[0]["scheduled_at"].astimezone(timezone.utc)
            first = max(first, (last + timedelta(days=st["every_days"])).date())
        times = se.post_times(len(clips_ready), first, st["hour"], st["every_days"], tz)
    when_for = {**dict(zip(clips_ready, times)), **planned}
    done = 0
    for p in ready:
        if (when := when_for.get(p["clip_n"])) is None:
            continue
        body = await _post_in(conn, p, when)
        try:
            async with conn.transaction():
                await _validate(conn, body, tz, p["id"])
                status = "review" if await _needs_review(conn, user, body) else "scheduled"
                await conn.execute("UPDATE posts SET status=%s, scheduled_at=%s, updated_at=now() WHERE id=%s",
                                   (status, when, p["id"]))
                await conn.execute("DELETE FROM post_tasks WHERE post_id=%s", (p["id"],))
            done += 1
        except HTTPException as exc:
            problems.append(f"« {p['body'][:40].strip() or 'Post sans texte'} » : {exc.detail}")
    note = (f"{done} post(s) programmé(s). " if done else "") + " ".join(problems)
    await conn.execute("UPDATE video_series SET schedule_note=%s WHERE id=%s", (note.strip()[:2000], s["id"]))
    return note.strip()


async def after_render(app, series_id: int) -> None:
    """Appelée par la file des vidéos après chaque rendu d'une série : termine la série, programme si demandé."""
    async with app.state.pool.connection() as conn:
        s = await fetchone(conn, f"SELECT {COLS}, created_by FROM video_series WHERE id=%s FOR UPDATE", (series_id,))
        if not s or s["status"] != "producing":
            await conn.commit()
            return
        left = await fetchone(conn, "SELECT count(*) FILTER (WHERE status IN ('queued','rendering'))::int AS busy, "
                                    "count(*)::int AS n FROM videos WHERE series_id=%s", (series_id,))
        progress = round(100 * (left["n"] - left["busy"]) / max(1, left["n"]))
        if left["busy"]:
            await conn.execute("UPDATE video_series SET progress=%s WHERE id=%s", (progress, series_id))
            await conn.commit()
            return
        await conn.execute("UPDATE video_series SET status='done', progress=100 WHERE id=%s", (series_id,))
        sch = s["settings"]["schedule"]
        if sch["enabled"] and not sch.get("approve") and s["settings"]["account_ids"]:
            user = await fetchone(conn, "SELECT * FROM users WHERE id=%s", (s["created_by"],))
            if user:
                try:
                    await schedule(conn, s, user, app.state.settings.timezone)
                except Exception:  # noqa: BLE001 - la série reste prête, la programmation se refait à la main
                    _log.exception("série %s : programmation impossible", series_id)
                    await conn.execute("UPDATE video_series SET schedule_note=%s WHERE id=%s",
                                       ("Programmation automatique impossible : programmez la série depuis sa page.",
                                        series_id))
        await conn.commit()


# --- Analyse en arrière-plan

async def _set(app, series_id: int, **fields) -> None:
    async with app.state.pool.connection() as conn:
        sets = ", ".join(f"{k}=%s" for k in fields)
        await conn.execute(f"UPDATE video_series SET {sets} WHERE id=%s",
                           (*[Jsonb(v) if isinstance(v, (dict, list)) else v for v in fields.values()], series_id))
        await conn.commit()


async def reset_interrupted(pool) -> None:
    async with pool.connection() as conn:
        await conn.execute("UPDATE video_series SET status='error', error='analyse interrompue par un redémarrage : "
                           "relancez-la' WHERE status='analysing'")
        await conn.commit()


async def analyse_one(app, s: dict) -> None:
    state, st = app.state, s["settings"]
    async with state.pool.connection() as conn:
        project = await project_or_404(conn, s["project_id"])
        longs = await _videos(conn, s)
        accounts = await fetchall(conn, "SELECT id, platform FROM social_accounts WHERE project_id=%s AND id = ANY(%s)",
                                  (s["project_id"], st["account_ids"]))
        ai_settings = await _settings(conn)
        await conn.commit()
    if not longs or not all(longs):
        raise ValueError("une des vidéos longues a été supprimée de la médiathèque" if len(longs) > 1 else
                         "la vidéo longue a été supprimée de la médiathèque")
    paths = [media_mod.path_for(state.settings.data_dir, m["token"], m["ext"]) for m in longs]
    ans = []
    for k, (m, path) in enumerate(zip(longs, paths)):
        try:
            async with runner.heavy:      # ffmpeg lit toute la vidéo : jamais en même temps qu'un rendu
                ans.append(await asyncio.to_thread(se.analyse, path))
        except clips.ClipError as exc:
            raise clips.ClipError(f"« {m['filename']} » : {exc}" if len(longs) > 1 else str(exc)) from exc
        await _set(app, s["id"], progress=round(40 * (k + 1) / len(longs)))
    if sum(a["duration"] for a in ans) > se.MAX_TOTAL_S + 1:
        raise ValueError(f"les vidéos durent plus de {se.MAX_TOTAL_S // 60} min en tout : retirez-en une")
    await _set(app, s["id"], analysis={"videos": ans})
    platforms = _platforms(accounts) or ["instagram"]
    brief = {"name": ai.name_for(project, st.get("language", ai.VIDEO_LANGUAGE)), "description": project["description"], "count": st["count"],
             "min_s": st["min_s"], "max_s": st["max_s"], "instructions": st["instructions"], "platforms": platforms,
             "tone": st.get("tone", ""), "language": st.get("language", ai.VIDEO_LANGUAGE), "videos": len(ans),
             "post_language": st.get("language", ai.VIDEO_LANGUAGE) if extra_languages(st) else ""}
    real = st["mode"] == "claude" and bool(ai_settings["api_key_enc"])
    note, source = "", "repérage automatique"
    if real:
        source = "Claude"
        async with runner.heavy:
            content = await asyncio.to_thread(se.build_content, paths, ans, brief)
        await _set(app, s["id"], progress=60)
        try:
            got, note, used = await se.choose(state.vault.open(ai_settings["api_key_enc"]), ai_settings["model"],
                                              content, brief)
        except ai.AIError:
            async with state.pool.connection() as conn:
                await conn.execute("INSERT INTO ai_calls(user_id, project_id, model, ok) VALUES (%s,%s,%s,false)",
                                   (s["created_by"], s["project_id"], ai_settings["model"]))
                await conn.commit()
            raise
        async with state.pool.connection() as conn:
            await conn.execute("INSERT INTO ai_calls(user_id, project_id, model, input_tokens, output_tokens) "
                               "VALUES (%s,%s,%s,%s,%s)", (s["created_by"], s["project_id"], used["model"],
                                                             used["input"], used["output"]))
            await conn.commit()
        _log.info("série %s : extraits choisis par Claude, %s+%s jetons", s["id"], used["input"], used["output"])
    else:
        got = se.offline(ans, brief)
        if st["mode"] == "claude":
            source, note = "simulation", "Mode simulation : passages repérés automatiquement, Claude n'a pas été appelé."
    chosen, notes = se.clean_clips(got, ans, st["min_s"], st["max_s"], st["count"])
    if not chosen:
        raise ValueError(f"aucun extrait utilisable dans {'ces vidéos' if len(ans) > 1 else 'cette vidéo'} : relancez, "
                         "ou choisissez d'autres vidéos")
    note = " ".join([note, *notes]).strip()[:1000]
    async with state.pool.connection() as conn:
        cur = await conn.execute(f"UPDATE video_series SET clips=%s, note=%s, source=%s, progress=100, status='review' "
                                 f"WHERE id=%s AND status='analysing' RETURNING {COLS}, created_by",
                                 (Jsonb([c.model_dump() for c in chosen]), note, source, s["id"]))
        row = await cur.fetchone()
        if row and not st["review"]:
            await produce(conn, row, await translate_clips(state, conn, row))
        await conn.commit()


async def claim(pool) -> dict | None:
    async with pool.connection() as conn:
        cur = await conn.execute(
            f"UPDATE video_series SET status='analysing', progress=0, error='' WHERE id = (SELECT id FROM video_series "
            f"WHERE status='queued' ORDER BY queued_at LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING {COLS}, created_by")
        row = await cur.fetchone()
        await conn.commit()
        return row


async def run(app, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            s = await claim(app.state.pool)
            if s:
                try:
                    await analyse_one(app, s)
                except (clips.ClipError, ai.AIError, ValueError, ValidationError) as exc:
                    await _set(app, s["id"], status="error", error=str(exc)[:500])
                except Exception:  # noqa: BLE001 - une série ratée ne doit pas arrêter la file
                    _log.exception("analyse de la série %s impossible", s["id"])
                    await _set(app, s["id"], status="error",
                               error="analyse impossible : le détail est dans le journal de Tamtam")
                continue
        except Exception as exc:  # noqa: BLE001
            _log.warning("file des séries : %s", exc)
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stop.wait(), TICK_S)
