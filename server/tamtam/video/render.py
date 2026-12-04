"""Rendu (exécuté par job.py, dans un processus à part) : Chromium dessine chaque image de la page de scènes, ffmpeg les assemble et ajoute le son du jeu."""
from __future__ import annotations

import asyncio
import mimetypes
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import clips, music as music_mod
from .clips import FPS, SAFE
from .scenario import TAIL, Scenario, total

SCENE_DIR = Path(__file__).parent / "scene"
FONT_DIR = Path(__file__).parents[1] / "fonts"
W, H = 1080, 1920
SIZES = {"": (1080, 1920), "carre": (1080, 1080), "paysage": (1920, 1080)}


def size_of(look: dict | None) -> tuple[int, int]:
    return SIZES.get((look or {}).get("format") or "", (W, H))


class RenderError(Exception):
    pass


def resolve(url: str, roots: dict[str, Path]) -> Path | None:
    """Fichier demandé par la page de rendu, seulement dans les dossiers prévus."""
    u = urlsplit(url)
    if u.hostname != "render.local":
        return None
    prefix, _, rest = unquote(u.path).lstrip("/").partition("/")
    root = roots.get(prefix)
    if root is None or not rest:
        return None
    path = (root / rest).resolve()
    return path if path.is_relative_to(root.resolve()) and path.is_file() else None


def build_spec(project: dict, scenario: Scenario, media: dict[str, dict], folder: Path, frames: Path,
               look: dict | None = None) -> dict:
    look = look or {}
    scenes = []
    for i, sc in enumerate(scenario.scenes):
        d = sc.model_dump()
        for slot, (mid, start) in {"m1": (sc.media, sc.start), "m2": (sc.media2, sc.start2),
                                    "m3": (sc.media3, sc.start3), "m4": (sc.media4, sc.start4)}.items():
            m = media.get(mid)
            if not m:
                continue
            d[slot] = {"kind": m["kind"], "w": m["width"], "h": m["height"], "url": f"/media/{m['file']}"}
            if m["kind"] == "video":
                n = clips.extract_frames(folder / m["file"], start, sc.duration + TAIL, frames / f"{i}-{slot}")
                d[slot].update(frames=n, base=f"/frames/{i}-{slot}/")
        scenes.append(d)
    logo = project.get("logo_file")
    chosen = {k: look[k] for k in ("color2", "font", "background", "frame", "anim", "transition", "pace", "format", "badge")
              if look.get(k)}
    if look.get("bg_file"):
        chosen["bg"] = f"/media/{look['bg_file']}"
    if look.get("font") == "perso":
        chosen["font_url"] = f"/pfont/{look['font_file']}" if look.get("font_file") else ""
    return {"name": project["name"], "color": look.get("color") or project["color"],
            "style": look.get("theme") or scenario.style, "look": chosen, "fps": FPS, "tail": TAIL,
            "logo": f"/media/{logo}" if logo else "", "scenes": scenes}


def ffmpeg_cmd(scenario: Scenario, media: dict[str, dict], folder: Path, out: Path,
               music: dict | None = None) -> list[str]:
    t = total(scenario)
    cmd = ["ffmpeg", "-v", "error", "-y", "-filter_complex_threads", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "pipe:0",
           "-f", "lavfi", "-t", f"{t:.3f}", "-i", "anullsrc=r=44100:cl=stereo"]
    filters, labels, at, n = [], ["[1:a]"], 0.0, 2
    loud: list[tuple[float, float]] = []      # passages où l'on entend le jeu
    for sc in scenario.scenes:
        m = media.get(sc.media)
        if sc.sound and m and m["has_audio"]:
            cmd += ["-ss", f"{sc.start:.3f}", "-t", f"{sc.duration:.3f}", *SAFE, "-i", str(folder / m["file"])]
            length = min(sc.duration, m["duration"] - sc.start)
            fade = min(0.15, length / 4)
            filters.append(f"[{n}:a]afade=t=in:d={fade:.3f},afade=t=out:st={length - fade:.3f}:d={fade:.3f},"
                           f"adelay={round(at * 1000)}:all=1[a{n}]")
            labels.append(f"[a{n}]")
            loud.append((at, at + length))
            n += 1
        at += sc.duration
    if music:
        start = music["start"]
        # Reprise en boucle si le morceau est plus court que la vidéo ; début et fin en douceur.
        cmd += ["-stream_loop", "-1", "-t", f"{start + t:.3f}", *SAFE, "-i", music["path"]]
        fade = min(1.5, t / 4)
        filters.append(f"[{n}:a]atrim=start={start:.3f},asetpts=PTS-STARTPTS,"
                       f"{music_mod.volume_filter(music['volume'] / 100, loud)},"
                       f"afade=t=in:d=0.3,afade=t=out:st={t - fade:.3f}:d={fade:.3f}[a{n}]")
        labels.append(f"[a{n}]")
    # La piste silencieuse garantit une piste son de la bonne durée (certains réseaux refusent une vidéo sans son).
    filters.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,alimiter=limit=0.95[aout]")
    filters.append("[0:v]scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p[vout]")
    return cmd + ["-filter_complex", ";".join(filters), "-map", "[vout]", "-map", "[aout]",
                  "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "19", "-r", str(FPS),
                  "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                  "-c:a", "aac", "-b:a", "192k", "-t", f"{t:.3f}", "-movflags", "+faststart", "-f", "mp4", str(out)]


async def render(project: dict, scenario: Scenario, media: dict[str, dict], folder: Path, out: Path,
                 progress=lambda p: None, music: dict | None = None, look: dict | None = None) -> None:
    from playwright.async_api import async_playwright

    tmp_out = out.with_suffix(".part")
    proc = None
    with tempfile.TemporaryDirectory(prefix="render-") as work:
        frames = Path(work) / "frames"
        frames.mkdir()
        spec = await asyncio.to_thread(build_spec, project, scenario, media, folder, frames, look)
        roots = {"scene": SCENE_DIR, "fonts": FONT_DIR, "media": folder, "frames": frames}
        if look and look.get("font_dir"):
            roots["pfont"] = Path(look["font_dir"])
        width, height = size_of(look)
        errors: list[str] = []

        async def serve(route):
            path = resolve(route.request.url, roots)
            if not path:
                return await route.abort()       # la page n'a aucun accès au réseau
            await route.fulfill(body=path.read_bytes(),
                                content_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")

        with open(Path(work) / "ffmpeg.log", "w+b") as log:
            try:
                async with async_playwright() as p:
                    browser = await p.chromium.launch(args=["--disable-dev-shm-usage"])
                    try:
                        page = await browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        await page.route("**/*", serve)
                        await page.goto("http://render.local/scene/index.html")
                        await page.evaluate("s => window.init(s)", spec)
                        if problem := await page.evaluate("window.problems()"):
                            raise RenderError(problem[0])
                        proc = await asyncio.create_subprocess_exec(
                            *ffmpeg_cmd(scenario, media, folder, tmp_out, music), stdin=asyncio.subprocess.PIPE,
                            stdout=asyncio.subprocess.DEVNULL, stderr=log)
                        count = round(total(scenario) * FPS)
                        for i in range(count):
                            await page.evaluate("t => window.seek(t)", i / FPS)
                            proc.stdin.write(await page.screenshot(type="jpeg", quality=92))
                            await proc.stdin.drain()
                            if i % 10 == 0:
                                progress(round(i / count * 100))
                    finally:
                        await browser.close()
                proc.stdin.close()
                if await asyncio.wait_for(proc.wait(), 300):
                    raise RenderError("assemblage impossible")
                if errors:
                    raise RenderError(errors[0][:300])
                tmp_out.replace(out)
            except (BrokenPipeError, ConnectionResetError, RenderError) as exc:
                log.seek(0)
                detail = log.read().decode(errors="replace").strip()[-300:]
                raise RenderError(detail or str(exc) or "ffmpeg s'est arrêté") from exc
            finally:
                if proc and proc.returncode is None:
                    proc.kill()
                    await proc.wait()
                tmp_out.unlink(missing_ok=True)
