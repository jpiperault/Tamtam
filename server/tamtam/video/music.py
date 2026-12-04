"""Musiques des vidéos promo : contrôle et conversion des fichiers envoyés, crédit, choix sans Claude.

Le fichier envoyé est toujours converti (AAC, volume égalisé, sans image ni métadonnées). Son format est reconnu à ses
premiers octets puis imposé à ffmpeg, qui ne peut lire que des fichiers locaux.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import clips

MAX_MB = 30
MIN_S, MAX_S = 5, 900
MOODS = {"energique": "Énergique", "joyeux": "Joyeux", "detendu": "Détendu", "epique": "Épique", "retro": "Rétro",
         "mysterieux": "Mystérieux"}
LICENSES = {"cc0": "CC0 / domaine public", "by": "CC BY (auteur à citer)", "paid": "Licence achetée",
            "own": "Ma création, ou accord de l'auteur"}
GENERATED = "Composé par Claude"         # licence « ai » : réservée aux morceaux composés dans Tamtam
NEEDS_SOURCE = ("cc0", "by")
VOLUME = 70                              # en %, pour un choix automatique
DUCK = 0.3                               # part du volume gardée quand on entend le jeu
RAMP = 0.3                               # durée du changement de volume (s)
BY_STYLE = {"neon": ("energique", "retro"), "punch": ("joyeux", "energique"), "clair": ("detendu", "joyeux")}


def music_dir(data_dir: str) -> Path:
    d = Path(data_dir) / "music"
    d.mkdir(parents=True, exist_ok=True)
    return d


def path_for(data_dir: str, token: str) -> Path:
    return Path(data_dir) / "music" / f"{token}.m4a"


def audio_format(head: bytes) -> str | None:
    """Format ffmpeg du fichier, d'après ses premiers octets."""
    if head[:3] == b"ID3":
        return "mp3"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[4:8] == b"ftyp":
        return "mov"
    if len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:
        return "aac" if head[1] & 0xF6 == 0xF0 else "mp3"
    return None


def convert(src: Path, dst: Path) -> float:
    """Bloquant (ffmpeg). Convertit le morceau et renvoie sa durée en secondes. ClipError s'il est inutilisable."""
    with open(src, "rb") as f:
        fmt = audio_format(f.read(16))
    if not fmt:
        raise clips.ClipError("format non reconnu : envoyez un fichier MP3, M4A, WAV, OGG ou FLAC")
    try:
        # Une seconde de plus que la limite, pour reconnaître un morceau trop long sans le convertir en entier.
        clips._run(["nice", "-n", "10", "ffmpeg", "-v", "error", "-y", "-protocol_whitelist", "file", "-f", fmt,
                    "-i", str(src), "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1",
                    "-t", str(MAX_S + 1), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100", "-ac", "2",
                    "-threads", "1", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-f", "mp4", str(dst)], 300)
        out = clips._run(["ffprobe", "-v", "error", *clips.SAFE, "-show_entries", "format=duration", "-of", "json",
                          str(dst)], 30)
        duration = float(json.loads(out)["format"]["duration"])
    except (clips.ClipError, KeyError, TypeError, ValueError) as exc:
        dst.unlink(missing_ok=True)
        raise clips.ClipError("ce fichier ne contient pas de son lisible") from exc
    if not MIN_S <= duration <= MAX_S + 0.5:
        dst.unlink(missing_ok=True)
        raise clips.ClipError(f"le morceau doit durer entre {MIN_S} s et {MAX_S // 60} min")
    return round(duration, 2)


def choice(track: dict, volume: int = VOLUME, start: float = 0) -> dict:
    """Choix enregistré avec la vidéo. La licence est recopiée : la preuve reste si le morceau est supprimé."""
    return {**{k: track[k] for k in ("id", "title", "author", "license", "source_url")}, "volume": volume,
            "start": round(max(0.0, min(start, track["duration_s"] - 1)), 1), "bpm": track.get("bpm")}


def credit(m: dict | None) -> str:
    """Texte à publier avec la vidéo, si la licence l'exige."""
    if not m or m["license"] != "by":
        return ""
    return f"Musique : « {m['title']} » de {m['author']}, licence CC BY, {m['source_url']}"


def pick(style: str, tracks: list[dict], n: int) -> dict | None:
    """Morceau pour un scénario type : selon le style si possible, en variant d'un scénario à l'autre."""
    fit = [t for mood in BY_STYLE.get(style, ()) for t in tracks if t["mood"] == mood] or tracks
    return fit[n % len(fit)] if fit else None


def volume_filter(volume: float, loud: list[tuple[float, float]]) -> str:
    """Filtre ffmpeg : volume de la musique, baissé en douceur pendant les passages où l'on entend le jeu."""
    merged: list[list[float]] = []
    for a, b in sorted(loud):
        if merged and a - merged[-1][1] < 2 * RAMP:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])
    if not merged:
        return f"volume={volume:.3f}"
    parts = "+".join(f"clip(min((t-{a:.3f})/{RAMP}+1,({b:.3f}-t)/{RAMP}+1),0,1)" for a, b in merged)
    return f"volume='{volume:.3f}*(1-{1 - DUCK:.2f}*min(1,{parts}))':eval=frame"


MIN_BEAT = 0.45          # en dessous, un temps sur deux : des changements trop rapprochés fatiguent


def on_beat(durations: list[float], bpm: float, start: float, lo: float = 1, hi: float = 12) -> list[float]:
    """Durées des scènes ajustées pour que chaque changement de scène et la fin tombent sur un temps du morceau.

    `start` : instant du morceau où commence la vidéo. Chaque fin de scène va au temps le plus proche (au plus un
    demi-temps d'écart), sans qu'une scène dure moins de `lo` ou plus de `hi` secondes.
    """
    if not bpm or bpm <= 0 or not durations:
        return durations
    p = 60 / bpm
    while p < MIN_BEAT:
        p *= 2
    phase = (-start) % p                 # premier temps, en secondes depuis le début de la vidéo
    out, at, prev = [], 0.0, 0.0
    for d in durations:
        at += d
        b = phase + round((at - phase) / p) * p
        while b - prev < lo:
            b += p
        while b - prev > hi and b - p - prev >= lo:
            b -= p
        out.append(round(b - prev, 3))
        prev, at = b, b                  # la suite part de la fin réelle : les écarts ne s'additionnent pas
    return out
