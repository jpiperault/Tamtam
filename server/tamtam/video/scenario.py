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
    "defile": "une capture haute (page, liste, boutique) qui défile de haut en bas dans un cadre",
    "mosaique": "2 à 4 médias en grille qui apparaissent l'un après l'autre (media, media2, media3, media4)",
    "avant_apres": "deux médias comparés par un rideau qui glisse : media = avant, media2 = après (label et label2 = les deux étiquettes)",
    "liste": "titre (text) puis 2 à 5 points courts (items) qui arrivent un par un",
    "compte": "compte à rebours 3, 2, 1 puis le texte ; média facultatif révélé à la fin",
    "pointe": "le média avec un cercle ou une flèche (mark) sur le point indiqué par focus_x et focus_y",
    "avis": "citation d'un avis (text) et son auteur (sub), étoiles facultatives (stars)",
    "chiffre": "un grand chiffre qui compte jusqu'à sa valeur (text, ex. « 50 000 ») et sa légende (sub)",
}
NEEDS_MEDIA = ("telephone", "zoom", "plein", "duo", "defile", "mosaique", "avant_apres", "pointe")
# Scènes qui affichent une preuve (avis, chiffre) : Claude ne peut reprendre que ce que l'utilisateur a saisi.
PROOF = ("avis", "chiffre")
TYPES = Literal["accroche", "telephone", "zoom", "plein", "duo", "texte", "fin",
                "defile", "mosaique", "avant_apres", "liste", "compte", "pointe", "avis", "chiffre"]
LAYOUTS = {"texte": 3, "accroche": 3, "telephone": 3, "fin": 3, "liste": 2, "avis": 2, "chiffre": 2}
STYLES = {"punch": "couleur vive, textes percutants", "clair": "fond clair, sobre et lumineux",
          "neon": "fond sombre, halo coloré, ambiance soirée ou jeu"}
MIN_S, MAX_S = 5, 60
TAIL = 0.35      # durée de la transition entre deux scènes
MAX_PLEIN = 30   # un extrait continu (vidéo longue découpée) : sans transition au milieu de l'action


class Scene(BaseModel):
    type: TYPES
    duration: float = Field(default=2.5, allow_inf_nan=False)
    text: str = Field(default="", max_length=300)
    sub: str = Field(default="", max_length=400)
    media: str = Field(default="", max_length=20)
    media2: str = Field(default="", max_length=20)
    start: float = Field(default=0, allow_inf_nan=False)      # début de l'extrait de `media` (vidéo), en secondes
    start2: float = Field(default=0, allow_inf_nan=False)
    fit: Literal["auto", "remplir", "entier"] = "auto"        # cadrage de la scène « plein »
    place: Literal["bas", "haut", "bande"] = "bas"            # texte de la scène « plein » : sur l'image ou au-dessus
    focus_x: float = Field(default=0.5, allow_inf_nan=False)  # point important : 0 = gauche / haut, 1 = droite / bas
    focus_y: float = Field(default=0.5, allow_inf_nan=False)
    zoom: float = Field(default=1.8, allow_inf_nan=False)
    sound: bool = False                                       # garder le son de l'extrait in-game
    # Ajouts de l'étape 2 : chaque champ a une valeur par défaut, les anciens scénarios ne changent pas.
    layout: int = 0                                           # variante de mise en page (0 = celle d'origine)
    words: bool = False                                       # sous-titres mot par mot au lieu du texte entier
    media3: str = Field(default="", max_length=20)
    media4: str = Field(default="", max_length=20)
    start3: float = Field(default=0, allow_inf_nan=False)
    start4: float = Field(default=0, allow_inf_nan=False)
    items: list[str] = Field(default_factory=list, max_length=8)
    label: str = Field(default="", max_length=60)
    label2: str = Field(default="", max_length=60)
    mark: Literal["cercle", "fleche"] = "cercle"
    stars: int = 0                                            # 0 = pas d'étoiles ; 1 à 5 sinon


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
        sc.text, sc.sub = sc.text.strip()[:200 if sc.type == "avis" else 120], sc.sub.strip()[:160]
        sc.duration = _clamp(sc.duration, 1, MAX_PLEIN if sc.type == "plein" else 12)
        sc.focus_x, sc.focus_y = _clamp(sc.focus_x, 0, 1), _clamp(sc.focus_y, 0, 1)
        sc.zoom = _clamp(sc.zoom, 1, 3)
        sc.layout = int(_clamp(sc.layout, 0, LAYOUTS.get(sc.type, 1) - 1))
        sc.stars = int(_clamp(sc.stars, 0, 5))
        sc.label, sc.label2 = sc.label.strip()[:30], sc.label2.strip()[:30]
        sc.items = [x.strip()[:60] for x in sc.items if x.strip()][:5] if sc.type == "liste" else []
        for key in ("media", "media2", "media3", "media4"):
            if getattr(sc, key) and getattr(sc, key) not in media:
                setattr(sc, key, "")
                notes.append(f"Scène {n} : un média introuvable a été retiré.")
        if sc.type in ("texte", "fin", "liste", "avis", "chiffre"):
            sc.media = ""
        if sc.type == "mosaique":       # les médias choisis remontent dans l'ordre, sans trou
            got = [x for x in (sc.media, sc.media2, sc.media3, sc.media4) if x]
            starts = [st for x, st in zip((sc.media, sc.media2, sc.media3, sc.media4), (sc.start, sc.start2, sc.start3, sc.start4)) if x]
            got, starts = got + [""] * (4 - len(got)), starts + [0] * (4 - len(starts))
            sc.media, sc.media2, sc.media3, sc.media4 = got
            sc.start, sc.start2, sc.start3, sc.start4 = starts
            if not sc.media2:
                sc.type = "telephone"
                notes.append(f"Scène {n} : « mosaïque » demande au moins deux médias, remplacée par « téléphone ».")
        if sc.type not in ("duo", "avant_apres", "mosaique"):
            sc.media2 = ""
        if sc.type != "mosaique":
            sc.media3 = sc.media4 = ""
        if sc.type == "avant_apres" and not (sc.media and sc.media2):
            sc.media, sc.media2 = sc.media or sc.media2, ""
            sc.type = "telephone"
            notes.append(f"Scène {n} : « avant/après » demande deux médias, remplacée par « téléphone ».")
        if sc.type == "defile" and sc.media and media[sc.media]["kind"] != "image":
            sc.type = "telephone"
            notes.append(f"Scène {n} : le défilement demande une capture, pas une vidéo : remplacé par « téléphone ».")
        if sc.type == "liste" and len(sc.items) < 2:
            raise ScenarioError(f"scène {n} : une liste demande au moins deux points")
        if sc.type == "compte" and not sc.text:
            raise ScenarioError(f"scène {n} : écrivez le texte révélé après le compte à rebours")
        if sc.type in ("avis", "chiffre") and not sc.text:
            raise ScenarioError(f"scène {n} : écrivez le texte de l'{'avis' if sc.type == 'avis' else 'chiffre'}")
        if sc.type == "duo" and not (sc.media and sc.media2):
            sc.media, sc.media2 = sc.media or sc.media2, ""
            sc.type = "telephone"
            notes.append(f"Scène {n} : « duo » demande deux médias, remplacée par « téléphone ».")
        if sc.type in NEEDS_MEDIA and not sc.media:
            sc.type = "texte"
            notes.append(f"Scène {n} : aucun média, remplacée par un texte seul.")
        if sc.type in ("accroche", "texte") and not sc.text:
            raise ScenarioError(f"scène {n} : écrivez un texte ou choisissez un média")
        for mk, sk in (("media", "start"), ("media2", "start2"), ("media3", "start3"), ("media4", "start4")):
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


SHORT = {"accroche": 2.0, "texte": 2.0, "fin": 2.5, "avis": 3.0, "chiffre": 2.5, "compte": 3.0, "liste": 4.0}     # écrans qui ne montrent pas le jeu : jamais étirés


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
    # Avis et chiffres : seulement ceux saisis dans le projet, recopiés tels quels.
    from .proofs import figure_parts, review_parts
    if project.get("figures"):
        number, legend = figure_parts(project["figures"][0])
        out[0].scenes.insert(-1, Scene(type="chiffre", text=number[:120], sub=legend[:160], duration=2.5))
    quotes = [review_parts(x) for x in project.get("reviews", [])]
    quotes = [q for q in quotes if len(q[0]) <= 200]      # jamais un avis coupé
    if quotes:
        quote, author = quotes[0]
        out[1].scenes.insert(-1, Scene(type="avis", text=quote, sub=author[:160], duration=3))
    if len(images) >= 3:
        out[2].scenes.insert(-1, Scene(type="mosaique", text="", media=images[0], media2=images[1], media3=images[2],
                                       media4=images[3] if len(images) > 3 else "", duration=3))
    target = project.get("duration", 15)
    for s in out:
        # Vidéo longue : des extraits en plus, pris à d'autres moments, plutôt que des scènes étirées.
        i = 0
        while total(s) < target * 0.85 and len(s.scenes) < 12:
            s.scenes.insert(-1, shot("plein", pick(i), 3.5, "", (0.15, 0.4, 0.65, 0.85)[i % 4]))
            i += 1
        scale_to(s, target)
    return out
