"""Posts en préparation : textes demandés à Claude en arrière-plan, vidéos attendues et vue d'ensemble."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg.types.json import Jsonb

from .. import log
from .ai import DraftIn, check_draft, run_draft
from .common import current_user, fetchall, fetchone, get_conn, project_or_404
from .posts import EDITABLE
from .projects import MEDIA_COLS, media_out

router = APIRouter()
_log = log.get("api.preparation")
MAX_POSTS = 100
MAX_ACTIVE = 20                  # demandes à Claude en attente ou en cours, pour toute l'équipe
PARALLEL = 2                     # appels à Claude en même temps (lire les vidéos prend de la mémoire)
tasks: set[asyncio.Task] = set()      # annulées à l'arrêt de Tamtam (main.py)
_slots: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}


def _slot() -> asyncio.Semaphore:
    return _slots.setdefault(asyncio.get_running_loop(), asyncio.Semaphore(PARALLEL))


async def reset_interrupted(pool) -> None:
    """Au démarrage : une demande coupée n'est pas relancée seule (elle compterait peut-être deux fois)."""
    async with pool.connection() as conn:
        await conn.execute("UPDATE post_tasks SET status='error', error='demande interrompue par un redémarrage : "
                           "relancez-la' WHERE status IN ('queued', 'running')")
        await conn.commit()


async def _set(app, task_id: int, status: str, result: dict | None = None, error: str = "") -> bool:
    """Faux si la demande a été annulée ou si son post a été supprimé."""
    async with app.state.pool.connection() as conn:
        cur = await conn.execute("UPDATE post_tasks SET status=%s, result=%s, error=%s WHERE id=%s",
                                 (status, Jsonb(result) if result else None, error[:500], task_id))
        await conn.commit()
        return cur.rowcount > 0


async def _write(app, task_id: int, user_id: int, body: DraftIn) -> None:
    try:
        async with _slot():
            if not await _set(app, task_id, "running"):
                return
            async with app.state.pool.connection() as conn:
                result = await run_draft(app, conn, user_id, body)
        await _set(app, task_id, "done", result)
    except HTTPException as exc:
        await _set(app, task_id, "error", error=str(exc.detail))
    except Exception:  # noqa: BLE001 - l'erreur est affichée avec le post
        _log.exception("demande à Claude %s impossible", task_id)
        await _set(app, task_id, "error", error="demande impossible : le détail est dans le journal de Tamtam")


TASK_COLS = "id, post_id, status, request, result, error, created_at"


@router.post("/posts/{post_id}/claude", status_code=202)
async def ask_claude(post_id: int, body: DraftIn, request: Request, user=Depends(current_user), conn=Depends(get_conn)):
    """Demande un texte en arrière-plan. Remplace la proposition précédente de ce post, pas une demande en cours."""
    post = await fetchone(conn, "SELECT project_id, status FROM posts WHERE id=%s FOR UPDATE", (post_id,))
    if not post:
        raise HTTPException(404, "post introuvable")
    if post["status"] not in EDITABLE or post["project_id"] != body.project_id:
        raise HTTPException(409, "ce post ne peut plus être modifié")
    old = await fetchone(conn, "SELECT status FROM post_tasks WHERE post_id=%s", (post_id,))
    if old and old["status"] in ("queued", "running"):
        raise HTTPException(409, "Claude rédige déjà un texte pour ce post")
    await conn.execute("SELECT pg_advisory_xact_lock(hashtext('tamtam-claude'))")      # limites exactes à plusieurs
    n = (await fetchone(conn, "SELECT count(*)::int AS n FROM post_tasks WHERE status IN ('queued', 'running')"))["n"]
    if n >= MAX_ACTIVE:
        raise HTTPException(429, f"{MAX_ACTIVE} demandes à Claude sont déjà en cours : réessayez dans quelques minutes")
    await check_draft(request.app, conn, body, waiting=n)
    await conn.execute("DELETE FROM post_tasks WHERE post_id=%s", (post_id,))
    task = await fetchone(conn, f"INSERT INTO post_tasks(post_id, request, created_by) VALUES (%s,%s,%s) "
                                f"RETURNING {TASK_COLS}", (post_id, Jsonb(body.model_dump()), user["id"]))
    await conn.commit()
    job = asyncio.create_task(_write(request.app, task["id"], user["id"], body))
    tasks.add(job)
    job.add_done_callback(tasks.discard)
    return task


@router.delete("/post-tasks/{task_id}")
async def close_task(task_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    """Proposition utilisée ou refusée, ou demande annulée. Un appel déjà envoyé à Claude reste compté."""
    await conn.execute("DELETE FROM post_tasks WHERE id=%s", (task_id,))
    await conn.commit()
    return {"ok": True}


async def _videos(conn, post_ids: list[int]) -> list[dict]:
    """Vidéos demandées pour ces posts. ahead : nombre de vidéos à fabriquer avant elle."""
    return await fetchall(conn, """
        SELECT v.id, v.post_id, v.scenario->>'title' AS title, v.status, v.progress, v.error, v.attach_note, v.result_id,
               CASE WHEN v.status='queued' THEN (SELECT count(*)::int FROM videos o WHERE o.status='rendering'
                    OR (o.status='queued' AND (o.queued_at, o.id) < (v.queued_at, v.id))) ELSE 0 END AS ahead
        FROM videos v WHERE v.post_id = ANY(%s) ORDER BY v.queued_at DESC NULLS LAST, v.id DESC""", (post_ids,))


@router.get("/posts/{post_id}/preparation")
async def post_preparation(post_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    """Pour l'écran de rédaction : ce qui est en cours pour ce post et ses autres langues."""
    posts = await fetchall(conn, "SELECT id, status, updated_at FROM posts WHERE id=%s OR "
                                 "group_id=(SELECT group_id FROM posts WHERE id=%s) ORDER BY id", (post_id, post_id))
    if not any(p["id"] == post_id for p in posts):
        raise HTTPException(404, "ce post a été supprimé")
    ids = [p["id"] for p in posts]
    added = await fetchall(conn, "SELECT id, post_id, media_id, replaced_id, main, credit, before_at, after_at FROM "
                                 "post_attachments WHERE post_id = ANY(%s) ORDER BY id DESC LIMIT 60", (ids,))
    media = {m["id"]: media_out(m) for m in await fetchall(
        conn, f"SELECT {MEDIA_COLS} FROM media WHERE id = ANY(%s)", ([a["media_id"] for a in added],))}
    return {"posts": posts, "videos": await _videos(conn, ids),
            "tasks": await fetchall(conn, f"SELECT {TASK_COLS} FROM post_tasks WHERE post_id = ANY(%s)", (ids,)),
            "attachments": [{**a, "media": media[a["media_id"]]} for a in reversed(added)]}


@router.get("/preparation")
async def preparation(project_id: int, user=Depends(current_user), conn=Depends(get_conn)):
    """Brouillons du projet (une ligne par post, toutes langues comprises) et posts pour lesquels Claude ou une vidéo
    est en cours. Le plus récemment modifié d'abord."""
    await project_or_404(conn, project_id)
    rows = await fetchall(conn, """
        WITH keys AS (
            SELECT COALESCE(-p.group_id, p.id) AS key, max(p.updated_at) AS at FROM posts p
            WHERE p.project_id=%s AND (p.status='draft'
                OR EXISTS (SELECT 1 FROM post_tasks t WHERE t.post_id=p.id)
                OR EXISTS (SELECT 1 FROM videos v WHERE v.post_id=p.id AND v.status IN ('queued', 'rendering')))
            GROUP BY 1 ORDER BY 2 DESC LIMIT %s)
        SELECT p.id, p.group_id, p.language, p.status, p.scheduled_at, p.updated_at, left(p.body, 200) AS body,
               p.source_hash IS NULL AS original, u.name AS author, k.key, k.at,
               (SELECT left(t.body_override, 200) FROM post_targets t WHERE t.post_id=p.id AND t.body_override <> ''
                ORDER BY t.id LIMIT 1) AS other_text,
               ARRAY(SELECT DISTINCT t.platform FROM post_targets t WHERE t.post_id=p.id) AS platforms
        FROM keys k JOIN posts p ON COALESCE(-p.group_id, p.id)=k.key LEFT JOIN users u ON u.id=p.created_by
        WHERE p.project_id=%s ORDER BY k.at DESC, k.key, (p.source_hash IS NULL) DESC, p.id""",
                          (project_id, MAX_POSTS, project_id))
    ids = [r["id"] for r in rows]
    media = {m["post_id"]: m for m in await fetchall(
        conn, "SELECT DISTINCT ON (pm.post_id) pm.post_id, m.kind, m.token, m.ext FROM post_media pm "
              "JOIN media m ON m.id=pm.media_id WHERE pm.post_id = ANY(%s) ORDER BY pm.post_id, pm.position", (ids,))}
    tasks_of = await fetchall(conn, "SELECT id, post_id, status, error FROM post_tasks WHERE post_id = ANY(%s)", (ids,))
    videos = await _videos(conn, ids)
    out: dict[int, dict] = {}
    for r in rows:
        e = out.get(r["key"])
        if e is None:      # la première ligne est l'original, s'il existe encore
            m = media.get(r["id"])
            e = out[r["key"]] = {
                "id": r["id"], "group_id": r["group_id"], "text": r["body"] or r["other_text"] or "",
                "author": r["author"], "updated_at": r["at"], "posts": [],
                "media": {"kind": m["kind"], "url": f"/m/{m['token']}{m['ext']}"} if m else None}
        e["posts"].append({k: r[k] for k in ("id", "language", "status", "scheduled_at", "platforms")})
    for e in out.values():
        mine = {p["id"] for p in e["posts"]}
        e["tasks"] = [t for t in tasks_of if t["post_id"] in mine]
        e["videos"] = [v for v in videos if v["post_id"] in mine]
    return list(out.values())
