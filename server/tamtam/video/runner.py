"""File d'attente des vidéos : un seul rendu à la fois, dans un processus séparé (job.py)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import signal
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from .. import attach, log, media as media_mod
from . import clips, fonts, music as music_mod

_log = log.get("video")
TICK_S = 3
TIMEOUT_S = 3600
MIN_RAM_MB = 1500      # limite du conteneur en dessous de laquelle on ne lance pas de rendu (voir DEPLOY.md)
heavy = asyncio.Lock()      # un rendu de vidéo ou une synthèse de musique à la fois : jamais leurs mémoires cumulées
NO_MEMORY = "mémoire insuffisante : raccourcissez la vidéo ou augmentez la RAM de Tamtam dans Hangar"


class JobError(Exception):
    pass


def ram_limit_mb() -> int | None:
    """Mémoire maximale du conteneur (None si elle n'est pas limitée)."""
    for f in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            v = Path(f).read_text().strip()
        except OSError:
            continue
        if v.isdigit() and int(v) < 2**50:
            return int(v) // 2**20
        return None
    return None


def oom_kills() -> int:
    """Nombre de processus du conteneur arrêtés par manque de mémoire (0 si le système ne le dit pas)."""
    try:
        lines = Path("/sys/fs/cgroup/memory.events").read_text().splitlines()
        return next((int(x.split()[1]) for x in lines if x.startswith("oom_kill ")), 0)
    except (OSError, ValueError):
        return 0


@lru_cache(maxsize=1)
def _missing_tool() -> str:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        return "ffmpeg n'est pas installé sur ce serveur"
    try:
        import playwright  # noqa: F401
    except ImportError:
        return "le moteur de rendu n'est pas installé sur ce serveur"
    return ""


def unavailable() -> str:
    """Raison pour laquelle aucun rendu n'est possible, ou texte vide."""
    ram = ram_limit_mb()
    if ram is not None and ram < MIN_RAM_MB:
        return (f"Tamtam dispose de {ram} Mo de RAM, trop peu pour fabriquer une vidéo. Dans Hangar, passez "
                "« RAM max » à la valeur indiquée dans DEPLOY.md, puis redéployez.")
    return _missing_tool()


async def run_job(job: dict, work: Path, on_progress) -> None:
    """Lance job.py et suit sa progression. Dans tous les cas, plus rien ne tourne au retour."""
    kills = oom_kills()
    with open(work / "job.log", "w+b") as err:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "tamtam.video.job", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=err, cwd=str(work), start_new_session=True, env=clips.clean_env(
                TMPDIR=str(work), PYTHONPATH=str(Path(__file__).parents[2]), PYTHONUNBUFFERED="1"))
        try:
            end = ""
            async with asyncio.timeout(TIMEOUT_S):
                with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                    proc.stdin.write(json.dumps(job).encode())
                    await proc.stdin.drain()
                proc.stdin.close()
                async for raw in proc.stdout:
                    line = raw.decode(errors="replace").strip()
                    if line.startswith("P ") and line[2:].isdigit():
                        await on_progress(min(99, int(line[2:])))
                    elif line:
                        end = line
                await proc.wait()
        except TimeoutError as exc:
            raise JobError("rendu trop long : raccourcissez la vidéo") from exc
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            await proc.wait()
        if end == "OK":
            return
        if proc.returncode == -signal.SIGKILL or oom_kills() > kills:
            raise JobError(NO_MEMORY)
        if end.startswith("E "):
            raise JobError(end[2:])
        err.seek(0)
        detail = err.read().decode(errors="replace").strip()[-600:]
        _log.warning("rendu arrêté (code %s) : %s", proc.returncode, detail)
        raise JobError("rendu impossible : le détail est dans le journal de Tamtam")


async def reset_interrupted(pool) -> None:
    """Au démarrage : un rendu coupé n'est pas relancé seul (s'il a manqué de mémoire, il recommencerait sans fin)."""
    async with pool.connection() as conn:
        await conn.execute("UPDATE videos SET status='error', error='rendu interrompu par un redémarrage : "
                           "relancez-le' WHERE status='rendering'")
        await conn.commit()
    for old in Path(tempfile.gettempdir()).glob("tamtam-video-*"):
        shutil.rmtree(old, ignore_errors=True)


async def claim(pool) -> dict | None:
    async with pool.connection() as conn:
        cur = await conn.execute(
            "UPDATE videos SET status='rendering', progress=0, error='' WHERE id = (SELECT id FROM videos "
            "WHERE status='queued' ORDER BY queued_at LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *")
        row = await cur.fetchone()
        await conn.commit()
        return row


def has_ai_music(v: dict, sources: set[int]) -> bool:
    """Musique composée par une IA : le morceau choisi, ou celui d'une vidéo source dont on garde le son."""
    if v["music"] and v["music"]["license"] == "ai":
        return True
    heard = {s["media"] for s in v["scenario"]["scenes"] if s.get("sound")}
    return any(m["media_id"] in sources for k, m in v["media"].items() if k in heard)


async def render_one(app, v: dict) -> None:
    pool, data_dir = app.state.pool, app.state.settings.data_dir
    work = Path(tempfile.mkdtemp(prefix="tamtam-video-"))
    info, error = None, ""
    try:
        async with pool.connection() as conn:
            cur = await conn.execute("SELECT p.name, p.names, p.color, p.font_token, p.font_ext, m.token, m.ext FROM projects p "
                                     "LEFT JOIN media m "
                                     "ON m.id=%s AND m.project_id=p.id WHERE p.id=%s", (v["logo_id"], v["project_id"]))
            p = await cur.fetchone()
            cur = await conn.execute("SELECT id, token, ext, ai_music FROM media WHERE project_id=%s AND id = ANY(%s)",
                                     (v["project_id"], [m["media_id"] for m in v["media"].values()]))
            rows = await cur.fetchall()
            files = {r["id"]: r["token"] + r["ext"] for r in rows}
            ai_music = has_ai_music(v, {r["id"] for r in rows if r["ai_music"]})
            music, scenario = v["music"], v["scenario"]
            if music:
                cur = await conn.execute("SELECT token, bpm FROM music WHERE id=%s", (music["id"],))
                track = await cur.fetchone()
                path = music_mod.path_for(data_dir, track["token"]) if track else None
                if not path or not path.is_file():
                    raise JobError("le morceau choisi n'existe plus : choisissez-en un autre, ou aucun")
                look0 = v["look"] or {}
                if look0.get("beat") and track["bpm"]:      # changements de scène sur les temps du morceau
                    scenario = {**scenario, "scenes": [
                        {**sc, "duration": d} for sc, d in zip(scenario["scenes"], music_mod.on_beat(
                            [sc["duration"] for sc in scenario["scenes"]], track["bpm"], music["start"],
                            hi=max(12, *(sc["duration"] for sc in scenario["scenes"]))))]}
                music = {"path": str(path), "volume": music["volume"], "start": music["start"]}
            look = dict(v["look"] or {})
            if look.get("font") == fonts.OWN:
                path = fonts.path_for(data_dir, p["font_token"], p["font_ext"]) if p and p["font_token"] else None
                if not path or not path.is_file():
                    raise JobError("la police du projet n'existe plus : envoyez-la à nouveau (page Projets) ou choisissez-en une autre")
                look.update(font_dir=str(path.parent), font_file=path.name)
            if look.get("background") == "image":
                cur = await conn.execute("SELECT token, ext FROM media WHERE id=%s AND project_id=%s AND kind='image'",
                                         (look.get("bg_media"), v["project_id"]))
                bg = await cur.fetchone()
                if not bg:
                    raise JobError("l'image de fond n'existe plus : choisissez-en une autre")
                look["bg_file"] = bg["token"] + bg["ext"]
        if not p:
            return
        media = {k: {**m, "file": files[m["media_id"]]} for k, m in v["media"].items() if m["media_id"] in files}
        project = {"name": (p["names"] or {}).get(v.get("language") or "") or p["name"], "color": p["color"], "logo_file": p["token"] + p["ext"] if p["token"] else ""}
        out = work / "video.mp4"

        async def progress(n: int) -> None:
            async with pool.connection() as conn:
                await conn.execute("UPDATE videos SET progress=%s WHERE id=%s", (n, v["id"]))
                await conn.commit()

        async with heavy:
            await run_job({"project": project, "scenario": scenario, "media": media,
                           "folder": str(media_mod.media_dir(data_dir)), "out": str(out),
                           "music": music, "look": look}, work, progress)
        info = await asyncio.to_thread(media_mod.store, out, data_dir)
        info["ai_music"] = ai_music
    except (JobError, media_mod.MediaError) as exc:
        error = str(exc)
    except Exception:  # noqa: BLE001 - un rendu raté ne doit pas arrêter la file
        _log.exception("rendu de la vidéo %s impossible", v["id"])
        error = "rendu impossible : le détail est dans le journal de Tamtam"
    finally:
        shutil.rmtree(work, ignore_errors=True)
    try:
        saved = await _finish(pool, v, info, error)
    except Exception:
        saved = False
        raise
    finally:
        if info and not saved:
            media_mod.remove(data_dir, info["token"], info["ext"])
    if v.get("series_id"):
        from ..api import series      # import tardif : l'API importe ce module
        try:
            await series.after_render(app, v["series_id"])
        except Exception:  # noqa: BLE001 - la vidéo est enregistrée ; la série se termine au prochain rendu
            _log.exception("série %s : suite après le rendu impossible", v["series_id"])


async def _finish(pool, v: dict, info: dict | None, error: str) -> bool:
    """Enregistre le résultat. Faux si la vidéo a été supprimée pendant le rendu (avec son projet)."""
    async with pool.connection() as conn:
        # Le post avant la vidéo : même ordre que la suppression d'un post.
        posts = await attach.lock_posts(conn, v["post_id"]) if info and v["post_id"] else []
        cur = await conn.execute("SELECT id FROM videos WHERE id=%s FOR UPDATE", (v["id"],))
        if not await cur.fetchone():
            return False
        if not info:
            await conn.execute("UPDATE videos SET status='error', error=%s WHERE id=%s",
                               (error or "rendu impossible", v["id"]))
        else:
            # L'ancien rendu reste dans la médiathèque : un post l'utilise peut-être.
            cur = await conn.execute(
                "INSERT INTO media(project_id, token, ext, filename, mime, kind, size, width, height, duration_s, "
                "created_by, ai_music) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (v["project_id"], info["token"], info["ext"], f"video-promo-{v['id']}.mp4", info["mime"],
                 info["kind"], info["size"], info["width"], info["height"], info["duration_s"], v["created_by"],
                 info["ai_music"]))
            rid = (await cur.fetchone())["id"]
            note = ""
            if v["post_id"]:
                try:
                    async with conn.transaction():
                        note = await attach.attach(conn, posts, v["post_id"], rid, v["result_id"],
                                                   music_mod.credit(v["music"]))
                except Exception:  # noqa: BLE001 - la vidéo fabriquée est gardée dans tous les cas
                    _log.exception("vidéo %s : ajout au post %s impossible", v["id"], v["post_id"])
                    note = "Vidéo prête, mais pas ajoutée : ajoutez-la depuis « Créer une vidéo »."
            await conn.execute("UPDATE videos SET status='done', error='', progress=100, result_id=%s, attach_note=%s "
                               "WHERE id=%s", (rid, note, v["id"]))
        await conn.commit()
        return True


async def run(app, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            v = await claim(app.state.pool)
            if v:
                await render_one(app, v)
                continue
        except Exception as exc:  # noqa: BLE001
            _log.warning("file des vidéos : %s", exc)
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stop.wait(), TICK_S)
