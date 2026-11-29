"""Lecture des médias du projet avec ffmpeg : caractéristiques, images fixes et extraits.

Les vidéos envoyées dans Tamtam sont gardées telles quelles (MP4 ou MOV) : la cadence, la rotation et la taille sont
corrigées ici, au moment de lire l'extrait. Le format « mov » est imposé à ffmpeg et seuls les fichiers locaux lui
sont permis : un fichier piégé ne peut pas lui faire ouvrir une adresse web.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

FPS = 30
SIDE = 1920
SAFE = ["-protocol_whitelist", "file", "-f", "mov"]


class ClipError(Exception):
    pass


def clean_env(**extra: str) -> dict[str, str]:
    """Variables transmises aux outils vidéo : aucune de celles qui contiennent des secrets."""
    keep = ("PATH", "LANG", "PYTHONPATH", "PLAYWRIGHT_BROWSERS_PATH", "LD_LIBRARY_PATH")
    return {**{k: os.environ[k] for k in keep if k in os.environ}, "HOME": "/tmp", **extra}


def _run(cmd: list[str], timeout: int) -> bytes:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, env=clean_env())
    except subprocess.TimeoutExpired as exc:
        raise ClipError("lecture d'une vidéo trop longue : choisissez une vidéo plus courte") from exc
    except FileNotFoundError as exc:
        raise ClipError("ffmpeg n'est pas installé sur ce serveur") from exc
    if r.returncode:
        raise ClipError("une des vidéos choisies est illisible")
    return r.stdout


def probe(path: Path) -> dict:
    """Taille affichée (rotation comprise), durée et présence de son."""
    out = _run(["ffprobe", "-v", "error", *SAFE, "-show_entries",
                "stream=codec_type,width,height,duration:stream_side_data=rotation:format=duration",
                "-of", "json", str(path)], 30)
    d = json.loads(out)
    streams = d.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not v or not v.get("width") or not v.get("height"):
        raise ClipError("un des fichiers choisis ne contient pas de vidéo")
    try:      # la piste vidéo peut s'arrêter avant le son
        duration = float(v.get("duration") or d["format"]["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ClipError("durée d'une vidéo inconnue : réenregistrez-la en MP4") from exc
    if duration < 0.5:
        raise ClipError("une des vidéos choisies est trop courte")
    w, h = int(v["width"]), int(v["height"])
    turn = next((float(s["rotation"]) for s in v.get("side_data_list", []) if "rotation" in s), 0)
    if round(abs(turn)) % 180 == 90:
        w, h = h, w
    return {"width": w, "height": h, "duration": round(duration, 2),
            "has_audio": any(s.get("codec_type") == "audio" for s in streams)}


def still(path: Path, at: float, out: Path, side: int) -> bool:
    """Image fixe de la vidéo à l'instant `at`."""
    _run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.3f}", *SAFE, "-i", str(path), "-frames:v", "1",
          "-vf", f"scale={side}:{side}:force_original_aspect_ratio=decrease", "-q:v", "3", str(out)], 60)
    return out.exists()


def extract_frames(path: Path, start: float, duration: float, folder: Path) -> int:
    """Extrait en images numérotées (000001.jpg…), affichées une à une par la page de rendu. Renvoie leur nombre."""
    folder.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", *SAFE, "-i", str(path),
          "-map", "0:v:0", "-vf", f"fps={FPS},scale='min({SIDE},iw)':'min({SIDE},ih)':"
                                  "force_original_aspect_ratio=decrease",
          "-threads", "2", "-q:v", "2", str(folder / "%06d.jpg")], 600)
    n = len(list(folder.glob("*.jpg")))
    if not n:
        raise ClipError("l'extrait choisi est vide : changez l'instant de départ")
    return n
