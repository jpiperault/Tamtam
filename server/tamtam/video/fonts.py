"""Police envoyée dans un projet, pour ses vidéos promo. Une par projet ; le fichier est dans /data/fonts.

Le fichier est reconnu à ses premiers octets, puis lu par FreeType dans un processus à part, limité en mémoire et en
temps : un fichier piégé ne peut pas atteindre Tamtam. Chromium le contrôle encore (OTS) avant de l'utiliser.
"""
from __future__ import annotations

import json
import resource
import subprocess
import sys
from pathlib import Path

from . import clips

OWN = "perso"            # valeur de `font` dans l'apparence d'une vidéo
MAX_MB = 4
KINDS = {b"\x00\x01\x00\x00": ".ttf", b"true": ".ttf", b"OTTO": ".otf", b"wOFF": ".woff", b"wOF2": ".woff2"}
LICENSES = {"libre": "Licence libre (OFL, Apache…)", "paid": "Licence achetée, usage en vidéo compris",
            "own": "Ma création, ou accord de l'auteur"}
SAMPLE = "AaÉéèàçœ€0123456789!?"


class FontError(Exception):
    pass


def fonts_dir(data_dir: str) -> Path:
    d = Path(data_dir) / "fonts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def path_for(data_dir: str, token: str, ext: str) -> Path:
    return Path(data_dir) / "fonts" / f"{token}{ext}"


def kind(head: bytes) -> str | None:
    """Extension du fichier d'après ses 4 premiers octets, ou None si ce n'est pas une police."""
    return KINDS.get(head[:4])


def _limits() -> None:
    """Appelée par le processus à part lui-même, au démarrage (pas de preexec_fn : elle peut bloquer quand Tamtam
    a d'autres fils d'exécution)."""
    resource.setrlimit(resource.RLIMIT_AS, (400 << 20, 400 << 20))
    resource.setrlimit(resource.RLIMIT_CPU, (10, 10))


def check(path: Path) -> str:
    """Bloquant. Nom de la police ; FontError si FreeType ne sait pas la lire ou dessiner les lettres courantes."""
    try:
        r = subprocess.run([sys.executable, "-m", "tamtam.video.fonts", str(path)], capture_output=True, timeout=20,
                           cwd=path.parent,
                           env=clips.clean_env(PYTHONPATH=str(Path(__file__).parents[2])))
    except subprocess.TimeoutExpired as exc:
        raise FontError("cette police est trop longue à lire") from exc
    try:
        out = json.loads(r.stdout) if r.returncode == 0 else {}
    except ValueError:
        out = {}
    if not out.get("family"):
        raise FontError("ce fichier n'est pas une police lisible : envoyez un fichier TTF, OTF, WOFF ou WOFF2")
    if out.get("missing"):
        raise FontError(f"cette police ne contient pas ces lettres : {out['missing']}. Choisissez une police qui "
                        "couvre le français.")
    return " ".join(str(out["family"]).split())[:80]


def _read(path: str) -> dict:
    """Exécuté dans le processus à part."""
    from PIL import ImageFont
    font = ImageFont.truetype(path, 48)
    family, _style = font.getname()
    # Une lettre absente est remplacée par le même carré vide : on la repère à son dessin identique.
    blank = font.getmask("￿").getbbox(), bytes(font.getmask("￿"))
    missing = "".join(ch for ch in SAMPLE if (font.getmask(ch).getbbox(), bytes(font.getmask(ch))) == blank)
    return {"family": family or Path(path).stem, "missing": missing}


if __name__ == "__main__":
    _limits()
    print(json.dumps(_read(sys.argv[1])))
