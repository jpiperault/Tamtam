"""Versions linguistiques d'un post : un post par langue, reliés par group_id et enregistrés ensemble (tout ou rien)."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..ai import LANGUAGES
from .common import current_user, fetchall, fetchone, get_conn, project_or_404
from .posts import (EDITABLE, PostIn, check_base, _needs_review, _post_full, _review_alert, _sched, _validate, _write,
                    content_hash, insert_post, update_post_row)

router = APIRouter()
MAX_VERSIONS = len(LANGUAGES)


class VersionIn(PostIn):
    id: int | None = None                       # post déjà enregistré, sinon nouvelle version
    language: str = Field(max_length=5)
    original: bool = False                      # version dans laquelle le post a été écrit
    up_to_date: bool = True                     # traduction relue d'après les textes d'origine actuels
    mode: str = Field(default="draft", pattern="^(draft|now|at|queue|after)$")   # after : après l'original
    delay_hours: int | None = Field(default=None, ge=1, le=168)


class GroupIn(BaseModel):
    project_id: int
    group_id: int | None = None
    versions: list[VersionIn] = Field(default_factory=list, max_length=MAX_VERSIONS)   # versions à enregistrer
    remove: list[int] = Field(default_factory=list, max_length=MAX_VERSIONS)           # versions à supprimer
    auto: bool = False                          # enregistrement automatique : brouillons seulement


def _label(code: str) -> str:
    return LANGUAGES.get(code, code).capitalize()


def _check(body: GroupIn) -> None:
    if not body.versions and not body.remove:
        raise HTTPException(422, "aucune version à enregistrer")
    ids = [v.id for v in body.versions if v.id] + body.remove
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "une version est indiquée deux fois")
    if any(v.language not in LANGUAGES for v in body.versions):
        raise HTTPException(422, "langue non prise en charge")
    if any(v.project_id != body.project_id for v in body.versions):
        raise HTTPException(422, "toutes les versions doivent être dans le même projet")


async def _lock(conn, body: GroupIn) -> dict[int, dict]:
    """Posts du groupe et posts indiqués, verrouillés dans un ordre fixe."""
    ids = [v.id for v in body.versions if v.id] + body.remove
    rows = {p["id"]: p for p in await fetchall(
        conn, "SELECT * FROM posts WHERE group_id=%s OR id = ANY(%s) ORDER BY id FOR UPDATE", (body.group_id, ids))}
    if body.group_id and not any(p["group_id"] == body.group_id for p in rows.values()):
        raise HTTPException(404, "ce post n'existe plus : rechargez la page")
    if any(p["project_id"] != body.project_id for p in rows.values()):
        raise HTTPException(422, "toutes les versions doivent être dans le même projet")
    for i in ids:
        p = rows.get(i)
        if not p:
            raise HTTPException(404, "une version a été supprimée entre-temps : rechargez la page")
        # Un post sans groupe peut devenir l'original d'un nouveau groupe, jamais être pris à un autre groupe.
        if p["group_id"] != body.group_id and (p["group_id"] or i in body.remove):
            raise HTTPException(422, "une version appartient à un autre post")
        if p["status"] not in EDITABLE:
            raise HTTPException(409, f"{_label(p['language'])} : cette version est déjà en cours de publication ou "
                                     "publiée. Rechargez la page pour modifier les autres.")
    return rows


@router.post("/post-groups")
async def save_group(body: GroupIn, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Enregistre plusieurs versions d'un coup. Une erreur sur l'une annule tout. Les versions du groupe qui ne sont
    pas indiquées ne changent pas."""
    _check(body)
    project = await project_or_404(conn, body.project_id)
    rows = await _lock(conn, body)
    for v in body.versions:
        if body.auto:
            v.auto, v.mode = True, "draft"
        if v.id:
            check_base(rows[v.id], v)
    if body.auto and any(rows[i]["status"] != "draft" for i in body.remove):
        raise HTTPException(409, "une langue à retirer n'est plus un brouillon")
    if body.remove:
        await conn.execute("DELETE FROM posts WHERE id = ANY(%s)", (body.remove,))
    group_id = body.group_id or (await fetchone(conn, "SELECT nextval('post_groups_seq') AS n"))["n"]
    changed = {v.id for v in body.versions if v.id}
    kept = [p for p in rows.values() if p["id"] not in changed and p["id"] not in body.remove]
    langs = [v.language for v in body.versions] + [p["language"] for p in kept]
    if len(set(langs)) != len(langs):
        raise HTTPException(422, "il y a déjà une version dans cette langue")
    originals = [v for v in body.versions if v.original]
    kept_original = next((p["id"] for p in kept if p["source_hash"] is None), None)
    if len(originals) + bool(kept_original) > 1:
        raise HTTPException(422, "une seule version peut être celle d'origine")

    saved: list[int] = []
    alert = None
    original_id, base = kept_original, None
    if kept_original:
        base = rows[kept_original]["scheduled_at"]
    # L'original d'abord : les autres dépendent de son heure et de ses textes.
    for v in sorted(body.versions, key=lambda x: not x.original):
        asked_draft = v.mode == "draft"
        if v.delay_hours and v.mode in ("after", "draft"):
            v.scheduled_at = base + timedelta(hours=v.delay_hours) if base else None
        if v.mode == "after":
            if not v.scheduled_at:
                raise HTTPException(422, f"{_label(v.language)} : choisissez une heure, car celle de l'original "
                                         "n'est pas connue")
            v.mode = "at"
        try:
            accounts, media = await _validate(conn, v, request.app.state.settings.timezone, v.id)
        except HTTPException as exc:
            raise HTTPException(exc.status_code, f"{_label(v.language)} : {exc.detail}") from exc
        status, when = _sched(v)
        review = not asked_draft and await _needs_review(conn, user, v)
        if review:
            status = "review"
        if v.id:
            post_id, before = v.id, rows[v.id]["status"]
            await update_post_row(conn, post_id, v, status, when)
        else:
            before = ""
            post_id = await insert_post(conn, v, user["id"], status, when)
        await _write(conn, post_id, v, accounts, media)
        if v.original:
            original_id, base, mark = post_id, when, None
        else:
            old = (rows[v.id]["source_hash"] if v.id else None) or "à revoir"
            mark = await content_hash(conn, original_id) if v.up_to_date and original_id else old
        await conn.execute("UPDATE posts SET language=%s, group_id=%s, source_hash=%s WHERE id=%s",
                           (v.language, group_id, mark, post_id))
        if review and before != "review" and alert is None:
            alert = (post_id, v.body)
        saved.append(post_id)
    await conn.commit()
    if alert:      # une seule alerte, même si plusieurs langues sont à valider
        _review_alert(request, alert[0], user["name"] or user["email"], project["name"], alert[1])
    return {"group_id": group_id, "posts": [await _post_full(conn, i) for i in saved]}
