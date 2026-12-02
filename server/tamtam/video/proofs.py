"""Avis et chiffres des vidéos : seulement ceux que l'utilisateur a saisis dans le projet, jamais inventés.

Une ligne par avis (« texte — auteur ») ou par chiffre (« 50 000 joueurs chaque semaine »). Les scènes « avis » et
« chiffre » proposées par Claude sont comparées à ces lignes ; celles qui ne s'y trouvent pas sont retirées.
"""
from __future__ import annotations

import re
import unicodedata

from .scenario import Scenario, Scene

MAX_LINES, MAX_LEN = 10, 200
_DASH = re.compile(r"\s+[—–-]\s+")
_NUM = re.compile(r"^(\D{0,3}?\d(?:[\d\s  .,']*\d)?\s?(?:%|\+|k|K|M|Md|€|\$|/\s?\d+)?)\s+(\S.*)$")


def lines(text: str) -> list[str]:
    out = [x.strip()[:MAX_LEN] for x in (text or "").splitlines() if x.strip()]
    return out[:MAX_LINES]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("’", "'").replace("‘", "'").replace("«", '"').replace("»", '"')
    s = s.replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip(" \"'").casefold()


def review_parts(line: str) -> tuple[str, str]:
    """(avis, auteur) : l'auteur suit le dernier tiret entouré d'espaces."""
    parts = _DASH.split(line)
    if len(parts) > 1 and len(parts[-1]) <= 60:
        return " — ".join(parts[:-1]).strip(" \"«»“”"), parts[-1].strip()
    return line.strip(" \"«»“”"), ""


def figure_parts(line: str) -> tuple[str, str]:
    """(nombre, légende) ; sans nombre en tête, toute la ligne est le chiffre."""
    m = _NUM.match(line.strip())
    return (m.group(1).strip(), m.group(2).strip()) if m else (line.strip(), "")


def backed(sc: Scene, reviews: list[str], figures: list[str]) -> bool:
    text, sub = norm(sc.text), norm(sc.sub)
    if not text:
        return False
    if sc.type == "avis":
        for line in reviews:
            quote, author = (norm(x) for x in review_parts(line))
            if text in quote and len(text) >= min(len(quote), 12) and (not sub or sub in (author, norm(line))):
                return True
        return False
    for line in figures:
        whole = norm(line)
        number, legend = (norm(x) for x in figure_parts(line))
        if (text == number or text == whole) and (not sub or sub in whole):
            return True
    return False


def check(s: Scenario, reviews: list[str], figures: list[str]) -> tuple[Scenario, list[str]]:
    """Retire d'un scénario de Claude les avis et chiffres absents des lignes saisies, et ses étoiles."""
    s = s.model_copy(deep=True)
    keep, notes = [], []
    for n, sc in enumerate(s.scenes, 1):
        if sc.type in ("avis", "chiffre"):
            sc.stars = 0          # une note n'est jamais déduite d'un avis : l'utilisateur l'ajoute lui-même
            if not backed(sc, reviews, figures):
                notes.append(f"Scène {n} : {'un avis' if sc.type == 'avis' else 'un chiffre'} absent de ceux saisis "
                             "dans le projet a été retiré.")
                continue
        keep.append(sc)
    s.scenes = keep        # plus aucune scène : clean() écartera ce scénario
    return s, notes
