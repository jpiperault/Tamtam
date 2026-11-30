"""Ajoute une vidéo fabriquée au post pour lequel elle a été demandée. Seuls les brouillons sont modifiés."""
from __future__ import annotations

MAX_MEDIA = 35


def add_credit(text: str, credit: str) -> str:
    """Même calcul que `addCredit` dans web/src/versions.js."""
    if not credit or credit in text:
        return text
    return f"{text.rstrip()}\n\n{credit}" if text.strip() else credit


async def _all(conn, sql: str, params: tuple) -> list[dict]:
    return await (await conn.execute(sql, params)).fetchall()


async def lock_posts(conn, post_id: int) -> list[dict]:
    """Le post et ses autres langues, verrouillés dans l'ordre (comme api/post_groups.py)."""
    return await _all(conn, "SELECT * FROM posts WHERE id=%s OR group_id=(SELECT group_id FROM posts WHERE id=%s) "
                            "ORDER BY id FOR UPDATE", (post_id, post_id))


async def attach(conn, posts: list[dict], post_id: int, media_id: int, old_id: int | None, credit: str) -> str:
    """Renvoie la raison si la vidéo n'a pas été ajoutée, sinon un texte vide. `posts` vient de lock_posts."""
    from .api.posts import content_hash

    target = next((p for p in posts if p["id"] == post_id), None)
    if not target:
        return "Vidéo prête, dans la médiathèque : son post a été supprimé."
    if target["status"] != "draft":
        return "Vidéo prête, mais pas ajoutée : le post n'est plus un brouillon."
    files: dict[int, list[dict]] = {p["id"]: [] for p in posts}
    for m in await _all(conn, "SELECT pm.post_id, m.id, m.kind FROM post_media pm JOIN media m ON m.id=pm.media_id "
                              "WHERE pm.post_id = ANY(%s) ORDER BY pm.position", (list(files),)):
        files[m["post_id"]].append(m)
    ids = {k: [m["id"] for m in v] for k, v in files.items()}
    now = ids[post_id]
    if old_id not in now:
        old_id = None
        if any(m["kind"] == "video" for m in files[post_id]):
            return ("Vidéo prête, mais pas ajoutée : le post contient déjà une vidéo. Pour l'utiliser, retirez l'autre, "
                    "puis ajoutez celle-ci depuis « Créer une vidéo ».")
        if len(now) >= MAX_MEDIA:
            return f"Vidéo prête, mais pas ajoutée : le post contient déjà {MAX_MEDIA} médias."
    new = [media_id if i == old_id else i for i in now] if old_id else [*now, media_id]
    is_origin = target["source_hash"] is None
    # Les langues qui suivaient les médias de l'original reçoivent aussi la vidéo.
    changed = [target] + [p for p in posts if is_origin and p["id"] != post_id and p["status"] == "draft"
                          and ids[p["id"]] == now]
    fresh = []
    if is_origin:
        before = await content_hash(conn, post_id)
        fresh = [p["id"] for p in posts if p["source_hash"] == before]
    for p in changed:
        await conn.execute("DELETE FROM post_media WHERE post_id=%s", (p["id"],))
        for n, i in enumerate(new):
            await conn.execute("INSERT INTO post_media(post_id, media_id, position) VALUES (%s,%s,%s)", (p["id"], i, n))
        own = await _all(conn, "SELECT id, body_override FROM post_targets WHERE post_id=%s AND body_override IS NOT NULL",
                         (p["id"],))
        body = p["body"]
        # Une traduction encore vide le reste : sinon, elle semblerait déjà écrite.
        if p is target or body.strip() or any(t["body_override"].strip() for t in own):
            body = add_credit(body, credit)
            for t in own:
                await conn.execute("UPDATE post_targets SET body_override=%s WHERE id=%s",
                                   (add_credit(t["body_override"], credit), t["id"]))
        row = (await _all(conn, "UPDATE posts SET body=%s, updated_at=clock_timestamp() WHERE id=%s RETURNING updated_at",
                          (body, p["id"])))[0]
        await conn.execute("INSERT INTO post_attachments(post_id, media_id, replaced_id, main, credit, before_at, "
                           "after_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                           (p["id"], media_id, old_id, p is target, credit, p["updated_at"], row["updated_at"]))
    if fresh:      # le crédit ne rend pas les traductions « à revoir »
        await conn.execute("UPDATE posts SET source_hash=%s WHERE id = ANY(%s)",
                           (await content_hash(conn, post_id), fresh))
    return ""
