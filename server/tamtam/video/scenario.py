"""Scénario d'une vidéo : une liste de scènes choisies parmi des modèles. Ce sont des données, jamais du code.

Le même contrôle (`clean`) s'applique aux scénarios de Claude et à ceux modifiés dans l'interface.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

SCENES = {
    "accroche": "grand texte d'ouverture ; média facultatif en fond, assombri",
    "telephone": "titre au-dessus du média présenté dans un cadre animé",
    "zoom": "le média, puis un zoom progressif sur le point indiqué",
    "plein": "média en plein écran avec un texte court ; idéal pour une vidéo in-game",
    "duo": "deux médias côte à côte (media et media2 obligatoires)",
    "texte": "grand texte seul, sur le fond du style",
    "fin": "logo ou initiale, nom de l'appli et appel à l'action (text = l'appel à l'action)",
}
NEEDS_MEDIA = ("telephone", "zoom", "plein", "duo")
STYLES = {"punch": "couleur vive, textes percutants", "clair": "fond clair, sobre et lumineux",
          "neon": "fond sombre, halo coloré, ambiance soirée ou jeu"}
MIN_S, MAX_S = 5, 60
TAIL = 0.35      # durée de la transition entre deux scènes


class Scene(BaseModel):
    type: Literal["accroche", "telephone", "zoom", "plein", "duo", "texte", "fin"]
    duration: float = Field(default=2.5, allow_inf_nan=False)
    text: str = Field(default="", max_length=300)
    sub: str = Field(default="", max_length=400)
    media: str = Field(default="", max_length=20)
    media2: str = Field(default="", max_length=20)
    start: float = Field(default=0, allow_inf_nan=False)      # début de l'extrait de `media` (vidéo), en secondes
    start2: float = Field(default=0, allow_inf_nan=False)
    fit: Literal["auto", "remplir", "entier"] = "auto"        # cadrage de la scène « plein »
    place: Literal["bas", "haut"] = "bas"                     # position du texte de la scène « plein »
    focus_x: float = Field(default=0.5, allow_inf_nan=False)  # point important : 0 = gauche / haut, 1 = droite / bas
    focus_y: float = Field(default=0.5, allow_inf_nan=False)
    zoom: float = Field(default=1.8, allow_inf_nan=False)
    sound: bool = False                                       # garder le son de l'extrait in-game


class Scenario(BaseModel):
    title: str = Field(default="", max_length=120)
    style: Literal["punch", "clair", "neon"] = "punch"
    scenes: list[Scene] = Field(min_length=1, max_length=12)


class ScenarioError(Exception):
    pass


def total(s: Scenario) -> float:
    return round(sum(x.duration for x in s.scenes), 2)


def _clamp(v: float, lo: float, hi: float) -> float:
    return round(max(lo, min(hi, v)), 2)


def clean(s: Scenario, media: dict[str, dict]) -> tuple[Scenario, list[str]]:
    """Scénario corrigé et remarques. `media` : identifiant → caractéristiques. ScenarioError si irrécupérable."""
    s = s.model_copy(deep=True)
    notes: list[str] = []
    for n, sc in enumerate(s.scenes, 1):
        sc.text, sc.sub = sc.text.strip()[:120], sc.sub.strip()[:160]
        sc.duration = _clamp(sc.duration, 1, 12)
        sc.focus_x, sc.focus_y = _clamp(sc.focus_x, 0, 1), _clamp(sc.focus_y, 0, 1)
        sc.zoom = _clamp(sc.zoom, 1, 3)
        for key in ("media", "media2"):
            if getattr(sc, key) and getattr(sc, key) not in media:
                setattr(sc, key, "")
                notes.append(f"Scène {n} : un média introuvable a été retiré.")
        if sc.type in ("texte", "fin"):
            sc.media = ""
        if sc.type != "duo":
            sc.media2 = ""
        if sc.type == "duo" and not (sc.media and sc.media2):
            sc.media, sc.media2 = sc.media or sc.media2, ""
            sc.type = "telephone"
            notes.append(f"Scène {n} : « duo » demande deux médias, remplacée par « téléphone ».")
        if sc.type in NEEDS_MEDIA and not sc.media:
            sc.type = "texte"
            notes.append(f"Scène {n} : aucun média, remplacée par un texte seul.")
        if sc.type in ("accroche", "texte") and not sc.text:
            raise ScenarioError(f"scène {n} : écrivez un texte ou choisissez un média")
        for mk, sk in (("media", "start"), ("media2", "start2")):
            m = media.get(getattr(sc, mk))
            if not m or m["kind"] != "video":
                setattr(sc, sk, 0)
                continue
            wanted = getattr(sc, sk)
            setattr(sc, sk, _clamp(wanted, 0, max(0, m["duration"] - sc.duration)))
            if wanted - getattr(sc, sk) > 0.05:
                notes.append(f"Scène {n} : l'extrait commençait trop tard, il a été avancé à {getattr(sc, sk)} s.")
            if m["duration"] < sc.duration - 0.1:
                notes.append(f"Scène {n} : la vidéo est plus courte que la scène, sa dernière image restera affichée.")
        m = media.get(sc.media)
        if not (m and m["kind"] == "video" and m["has_audio"]):
            sc.sound = False
    t = total(s)
    if not MIN_S <= t <= MAX_S:
        raise ScenarioError(f"la vidéo dure {t:g} s : elle doit durer entre {MIN_S} et {MAX_S} s")
    return s, notes


SHORT = {"accroche": 2.0, "texte": 2.0, "fin": 2.5}     # écrans qui ne montrent pas le jeu : jamais étirés


def scale_to(s: Scenario, target: float) -> None:
    """Approche la durée demandée en ajustant seulement les scènes qui montrent le jeu."""
    for sc in s.scenes:
        sc.duration = min(sc.duration, SHORT.get(sc.type, sc.duration))
    shown = [sc for sc in s.scenes if sc.type not in SHORT]
    left = target - sum(sc.duration for sc in s.scenes if sc.type in SHORT)
    k = left / max(0.1, sum(sc.duration for sc in shown))
    for sc in shown:
        sc.duration = round(max(1.2, min(12, sc.duration * k)), 1)


def offline(project: dict, media: dict[str, dict]) -> list[Scenario]:
    """Trois scénarios types, sans Claude. Ils n'utilisent que les textes fournis et ne regardent pas les médias."""
    name = project["name"]
    parts = [x.strip() for x in re.split(r"(?<=[.!?…])\s+|\n+", project.get("description", "")) if x.strip()]
    first = (parts[0] if parts else name)[:110]
    second = (parts[1] if len(parts) > 1 else "")[:110]
    cta = project.get("cta") or "Téléchargez l'appli"
    videos = [k for k, m in media.items() if m["kind"] == "video"]
    images = [k for k, m in media.items() if m["kind"] == "image"]
    ordered = videos + images

    def pick(i: int) -> str:
        return ordered[i % len(ordered)] if ordered else ""

    def at(mid: str, part: float) -> float:
        m = media.get(mid)
        return round(m["duration"] * part, 1) if m and m["kind"] == "video" else 0

    def shot(kind: str, mid: str, d: float, text: str = "", part: float = 0, **kw) -> Scene:
        m = media.get(mid)
        # Jeu en portrait : texte en haut, le centre et le bas servent souvent à jouer. En paysage, le bas est vide.
        place = "haut" if m and m["height"] > m["width"] else "bas"
        return Scene(type=kind, media=mid, duration=d, text=text, start=at(mid, part), sound=mid in videos,
                     place=place, **kw)

    def montage(d: float, text: str = "") -> Scene:
        if len(ordered) > 1:
            return shot("duo", pick(0), d, text, 0.5, media2=pick(1), start2=at(pick(1), 0.5))
        return shot("telephone", pick(0), d, text, 0.5)

    def end() -> Scene:      # une scène neuve à chaque fois : scale_to modifie les durées sur place
        return Scene(type="fin", text=cta, duration=2.5)

    out = [
        Scenario(title="Action d'abord", style="neon", scenes=[
            shot("plein", pick(0), 3.5, name), Scene(type="texte", text=first, duration=2.5),
            shot("plein", pick(1), 3.5, second, 0.5), montage(3), end()]),
        Scenario(title="Présentation", style="punch", scenes=[
            Scene(type="accroche", text=first, media=pick(0), duration=2.5, start=at(pick(0), 0.2)),
            shot("telephone", pick(0), 4, name, 0.3), shot("zoom", pick(1), 3.5, second, zoom=1.3), end()]),
        Scenario(title="Tour de l'appli", style="clair", scenes=[
            Scene(type="accroche", text=name, sub=first, duration=2.5), montage(4, second),
            shot("telephone", pick(2), 4, "", 0.6), end()]),
    ]
    target = project.get("duration", 15)
    for s in out:
        # Vidéo longue : des extraits en plus, pris à d'autres moments, plutôt que des scènes étirées.
        i = 0
        while total(s) < target * 0.85 and len(s.scenes) < 12:
            s.scenes.insert(-1, shot("plein", pick(i), 3.5, "", (0.15, 0.4, 0.65, 0.85)[i % 4]))
            i += 1
        scale_to(s, target)
    return out
