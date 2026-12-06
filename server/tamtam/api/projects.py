"""Projets (apps, sites, produits) et médias."""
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

from psycopg.types.json import Jsonb

from .. import media as media_mod, slots as slots_mod
from ..ai import LANGUAGES, NAME_MAX
from ..video import fonts, look as look_mod, proofs
from ..video.look import Look
from .common import current_user, fetchall, fetchone, get_conn, project_or_404, update_row

router = APIRouter()


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(default="", max_length=500)
    description: str = Field(default="", max_length=3000)
    color: str = Field(default="#0E6E5C", pattern=r"^#[0-9A-Fa-f]{6}$")


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    url: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, max_length=3000)
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    archived: bool | None = None
    slots: list[dict] | None = Field(default=None, max_length=50)   # [{day: 0-6, time: "HH:MM"}]
    languages: list[str] | None = Field(default=None, max_length=10)   # la première : langue d'écriture
    reviews: str | None = Field(default=None, max_length=3000)        # avis saisis, un par ligne (vidéos)
    figures: str | None = Field(default=None, max_length=3000)        # chiffres saisis, un par ligne (vidéos)
    video_theme: str | None = Field(default=None, max_length=20)      # thème des nouvelles vidéos (voir MINE)
    names: dict[str, str] | None = Field(default=None, max_length=10)  # nom par langue : {"en": "Think You Know…?"}

MINE = "mien"       # video_theme : « Mon thème » du projet


def _clean_names(current: dict[str, str], names: dict[str, str]) -> dict[str, str]:
    """Nom par langue, fusionné avec l'existant : langue absente = inchangée, nom vide = langue retirée,
    80 caractères au plus."""
    out = dict(current)
    for code, value in names.items():
        if code not in LANGUAGES:
            raise HTTPException(422, "langue non prise en charge")
        value = " ".join((value or "").split())
        if len(value) > NAME_MAX:
            raise HTTPException(422, f"nom trop long ({NAME_MAX} caractères au plus)")
        if value:
            out[code] = value
        else:
            out.pop(code, None)
    return out


def _check_url(url: str | None) -> None:
    if url and not url.startswith(("https://", "http://")):
        raise HTTPException(422, "l'adresse doit commencer par https://")


@router.get("/projects")
async def list_projects(user=Depends(current_user), conn=Depends(get_conn)):
    return await fetchall(conn, """
        SELECT p.*, (SELECT count(*) FROM social_accounts a WHERE a.project_id=p.id) AS accounts,
               (SELECT count(*) FROM posts q WHERE q.project_id=p.id AND q.status IN ('scheduled','publishing')) AS upcoming
        FROM projects p ORDER BY p.archived, lower(p.name)""")


@router.post("/projects", status_code=201)
async def create_project(body: ProjectIn, user=Depends(current_user), conn=Depends(get_conn)):
    _check_url(body.url)
    if await fetchone(conn, "SELECT 1 FROM projects WHERE lower(name)=lower(%s)", (body.name.strip(),)):
        raise HTTPException(409, "un projet porte déjà ce nom")
    row = await fetchone(conn, "INSERT INTO projects(name, url, description, color) VALUES (%s,%s,%s,%s) RETURNING *",
                         (body.name.strip(), body.url.strip(), body.description.strip(), body.color))
    await conn.commit()
    return row


@router.patch("/projects/{project_id}")
async def patch_project(project_id: int, body: ProjectPatch, user=Depends(current_user), conn=Depends(get_conn)):
    current = await project_or_404(conn, project_id)
    data = body.model_dump(exclude_unset=True)
    _check_url(data.get("url"))
    if "name" in data:
        data["name"] = data["name"].strip()
        if await fetchone(conn, "SELECT 1 FROM projects WHERE lower(name)=lower(%s) AND id<>%s", (data["name"], project_id)):
            raise HTTPException(409, "un projet porte déjà ce nom")
    if "slots" in data:
        try:
            data["slots"] = Jsonb(slots_mod.clean(data["slots"] or []))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    if "languages" in data:
        langs = list(dict.fromkeys(data["languages"] or []))
        if any(code not in LANGUAGES for code in langs):
            raise HTTPException(422, "langue non prise en charge")
        data["languages"] = Jsonb(langs)
    if "names" in data:
        data["names"] = Jsonb(_clean_names(current.get("names") or {}, data["names"] or {}))
    for key in ("reviews", "figures"):
        if key in data:
            data[key] = "\n".join(proofs.lines(data[key] or ""))
    if "video_theme" in data:
        data["video_theme"] = data["video_theme"] or ""
        if data["video_theme"] not in ("", MINE, *look_mod.THEMES):
            raise HTTPException(422, "thème inconnu")
    await update_row(conn, "projects", project_id, data,
                     {"name", "url", "description", "color", "archived", "slots", "languages", "reviews", "figures",
                      "video_theme", "names"})
    await conn.commit()
    return await project_or_404(conn, project_id)


@router.get("/projects/{project_id}/slots/next")
async def next_slots(project_id: int, request: Request, count: int = 1, user=Depends(current_user),
                     conn=Depends(get_conn)):
    """Prochains créneaux libres du projet (pour l'écran de rédaction et les campagnes)."""
    from datetime import datetime, timezone

    project = await project_or_404(conn, project_id)
    found = slots_mod.upcoming(project["slots"], request.app.state.settings.timezone,
                               await slots_mod.taken(conn, project_id), datetime.now(timezone.utc),
                               max(1, min(count, 30)))
    return {"slots": project["slots"], "next": found}


# --- Médias

MEDIA_COLS = "id, project_id, token, ext, filename, mime, kind, size, width, height, duration_s, created_at, ai_music"


def media_out(m: dict) -> dict:
    return {**{k: m[k] for k in ("id", "project_id", "filename", "mime", "kind", "size", "width", "height",
                                 "duration_s", "created_at", "ai_music")}, "url": f"/m/{m['token']}{m['ext']}"}


@router.get("/projects/{project_id}/media")
async def list_media(project_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    rows = await fetchall(conn, f"SELECT {MEDIA_COLS} FROM media WHERE project_id=%s ORDER BY created_at DESC LIMIT 200",
                          (project_id,))
    return [media_out(m) for m in rows]


@router.post("/projects/{project_id}/media", status_code=201)
async def upload_media(project_id: int, request: Request, file: UploadFile = File(...), user=Depends(current_user),
                       conn=Depends(get_conn)):
    await project_or_404(conn, project_id)
    s = request.app.state.settings
    limit = s.max_upload_mb * 1024 * 1024
    fd, tmp = tempfile.mkstemp(prefix="tamtam-up-")
    try:
        size = 0
        with os.fdopen(fd, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"fichier trop volumineux ({s.max_upload_mb} Mo au plus)")
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, "fichier vide")
        try:
            info = await asyncio.to_thread(media_mod.store, Path(tmp), s.data_dir)
        except media_mod.MediaError as exc:
            raise HTTPException(422, str(exc)) from exc
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
    row = await fetchone(conn, f"INSERT INTO media(project_id, token, ext, filename, mime, kind, size, width, height, "
                               f"duration_s, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {MEDIA_COLS}",
                         (project_id, info["token"], info["ext"], (file.filename or "")[:200], info["mime"],
                          info["kind"], info["size"], info["width"], info["height"], info.get("duration_s"),
                          user["id"]))
    await conn.commit()
    return media_out(row)


@router.delete("/media/{media_id}")
async def delete_media(media_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    # Verrou : un post enregistré au même moment avec ce média est pris en compte (ou refusé) avant de supprimer.
    m = await fetchone(conn, "SELECT * FROM media WHERE id=%s FOR UPDATE", (media_id,))
    if not m:
        raise HTTPException(404, "média introuvable")
    # Tout post pas entièrement publié peut encore partir : à valider, ou en échec (même partiel) puis relancé.
    used = await fetchone(conn, "SELECT 1 FROM post_media pm JOIN posts p ON p.id=pm.post_id WHERE pm.media_id=%s "
                                "AND p.status <> 'done'", (media_id,))
    if used:
        raise HTTPException(409, "ce média est utilisé par un post pas entièrement publié (brouillon, à valider, "
                                 "programmé, en cours ou en échec) : retirez-le du post ou supprimez le post d'abord")
    busy = await fetchone(conn, "SELECT 1 FROM videos WHERE project_id=%s AND status IN ('queued','rendering') AND "
                                "(logo_id=%s OR media ? %s OR look->>'bg_media'=%s)",
                          (m["project_id"], media_id, f"m{media_id}", str(media_id)))
    if busy:
        raise HTTPException(409, "ce média sert à une vidéo en cours de fabrication")
    await conn.execute("DELETE FROM post_media WHERE media_id=%s", (media_id,))
    await conn.execute("DELETE FROM media WHERE id=%s", (media_id,))
    await conn.commit()
    media_mod.remove(request.app.state.settings.data_dir, m["token"], m["ext"])
    return {"ok": True}


# --- Identité des vidéos : « Mon thème » et police du projet

async def check_look(conn, project_id: int, look: dict) -> None:
    """L'image de fond et la police choisies existent bien dans le projet. Verrous : elles ne disparaissent pas avant
    la fin de la transaction."""
    if look.get("background") == "image" and not await fetchone(
            conn, "SELECT 1 FROM media WHERE id=%s AND project_id=%s AND kind='image' FOR KEY SHARE",
            (look.get("bg_media"), project_id)):
        raise HTTPException(422, "choisissez une image de la médiathèque pour le fond")
    if look.get("font") == fonts.OWN and not await fetchone(
            conn, "SELECT 1 FROM projects WHERE id=%s AND font_token IS NOT NULL FOR SHARE", (project_id,)):
        raise HTTPException(422, "ce projet n'a pas de police envoyée : ajoutez-la sur la page Projets")


@router.put("/projects/{project_id}/my-look")
async def save_my_look(project_id: int, body: Look, user=Depends(current_user), conn=Depends(get_conn)):
    """Enregistre l'apparence comme « Mon thème » du projet. Le thème de base, les couleurs et tous les réglages sont
    gardés ; le format aussi."""
    await project_or_404(conn, project_id)
    if body.background != "image":
        body.bg_media = None
    await check_look(conn, project_id, body.model_dump())
    await conn.execute("UPDATE projects SET my_look=%s WHERE id=%s", (Jsonb(body.model_dump()), project_id))
    await conn.commit()
    return await project_or_404(conn, project_id)


@router.delete("/projects/{project_id}/my-look")
async def delete_my_look(project_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    await project_or_404(conn, project_id)
    await conn.execute("UPDATE projects SET my_look=NULL, video_theme=CASE WHEN video_theme=%s THEN '' ELSE "
                       "video_theme END WHERE id=%s", (MINE, project_id))
    await conn.commit()
    return await project_or_404(conn, project_id)


FONT_TYPES = {".ttf": "font/ttf", ".otf": "font/otf", ".woff": "font/woff", ".woff2": "font/woff2"}


@router.post("/projects/{project_id}/font")
async def upload_font(project_id: int, request: Request, file: UploadFile = File(...), license: str = Form(),
                      rights: bool = Form(default=False), user=Depends(current_user), conn=Depends(get_conn)):
    """Police du projet, pour ses vidéos. Remplace la précédente."""
    await project_or_404(conn, project_id)
    if license not in fonts.LICENSES:
        raise HTTPException(422, "indiquez la licence de la police")
    if not rights:
        raise HTTPException(422, "confirmez que la licence de cette police permet de l'utiliser dans des vidéos publiées")
    await conn.commit()      # pas de transaction ouverte pendant l'envoi et le contrôle
    data_dir = request.app.state.settings.data_dir
    fd, tmp = tempfile.mkstemp(prefix="tamtam-font-")
    dst = None
    try:
        size, head = 0, b""
        with os.fdopen(fd, "wb") as out:
            while chunk := await file.read(256 * 1024):
                head = head or chunk[:4]
                size += len(chunk)
                if size > fonts.MAX_MB * 1024 * 1024:
                    raise HTTPException(413, f"fichier trop volumineux ({fonts.MAX_MB} Mo au plus)")
                out.write(chunk)
        ext = fonts.kind(head)
        if not ext:
            raise HTTPException(422, "ce fichier n'est pas une police : envoyez un fichier TTF, OTF, WOFF ou WOFF2")
        dst = fonts.fonts_dir(data_dir) / f"{secrets.token_urlsafe(16)}{ext}"
        shutil.move(tmp, dst)      # /tmp et /data peuvent être sur deux disques
        try:
            name = await asyncio.to_thread(fonts.check, dst)
        except fonts.FontError as exc:
            raise HTTPException(422, str(exc)) from exc
        old = await fetchone(conn, "SELECT font_token, font_ext FROM projects WHERE id=%s FOR UPDATE", (project_id,))
        if not old:
            raise HTTPException(404, "projet introuvable")
        await conn.execute("UPDATE projects SET font_token=%s, font_ext=%s, font_name=%s, font_license=%s WHERE id=%s",
                           (dst.stem, ext, name, license, project_id))
        await conn.commit()
        dst = None      # gardée
        if old["font_token"]:
            fonts.path_for(data_dir, old["font_token"], old["font_ext"]).unlink(missing_ok=True)
    finally:
        Path(tmp).unlink(missing_ok=True)
        if dst:
            dst.unlink(missing_ok=True)
    return await project_or_404(conn, project_id)


@router.delete("/projects/{project_id}/font")
async def delete_font(project_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    p = await fetchone(conn, "SELECT font_token, font_ext FROM projects WHERE id=%s FOR UPDATE", (project_id,))
    if not p:
        raise HTTPException(404, "projet introuvable")
    if await fetchone(conn, "SELECT 1 FROM videos WHERE project_id=%s AND status IN ('queued','rendering') AND "
                            "look->>'font'=%s", (project_id, fonts.OWN)):
        raise HTTPException(409, "cette police sert à une vidéo en cours de fabrication")
    # « Mon thème » reprend la police de son thème ; les vidéos qui l'utilisaient le signaleront à la fabrication.
    await conn.execute("UPDATE projects SET font_token=NULL, font_ext=NULL, font_name='', font_license='', "
                       "my_look = CASE WHEN my_look->>'font'=%s THEN jsonb_set(my_look, '{font}', '\"\"') ELSE my_look "
                       "END WHERE id=%s", (fonts.OWN, project_id))
    await conn.commit()
    if p["font_token"]:
        fonts.path_for(request.app.state.settings.data_dir, p["font_token"], p["font_ext"]).unlink(missing_ok=True)
    return await project_or_404(conn, project_id)


@router.get("/projects/{project_id}/font")
async def font_file(project_id: int, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Pour l'aperçu des vidéos dans le navigateur."""
    p = await fetchone(conn, "SELECT font_token, font_ext FROM projects WHERE id=%s", (project_id,))
    path = fonts.path_for(request.app.state.settings.data_dir, p["font_token"], p["font_ext"]) \
        if p and p["font_token"] else None
    if not path or not path.is_file():
        raise HTTPException(404, "police introuvable")
    return FileResponse(path, media_type=FONT_TYPES.get(p["font_ext"], "application/octet-stream"),
                        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})
