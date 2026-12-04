"""Apparence d'une vidéo : thème et réglages. Une valeur vide garde celle du thème.

Les clés sont celles de scene/scene.js, qui dessine la vidéo et l'aperçu. Les couleurs peuvent y être éclaircies ou
assombries pour que les textes restent lisibles.
"""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

THEMES = {
    "bd": ("Bande dessinée", "rayons, trame de points et contours noirs épais ; drôle et énergique"),
    "magazine": ("Magazine", "papier clair et grands titres de presse ; élégant, culture, mode, lecture"),
    "arcade": ("Arcade pixel", "pixels et fond étoilé ; jeux rétro et défis"),
    "doux": ("Dégradé doux", "pastels et formes rondes ; bien-être, famille, quotidien"),
    "sport": ("Sport", "diagonales et titres condensés ; compétition, action, rythme"),
    "papier": ("Papier découpé", "papiers superposés et photos scotchées ; créatif, enfants, fait main"),
    "cinema": ("Cinéma", "fond noir, bandes et touches dorées ; mystère, histoire, suspense"),
    "minimal": ("Minimal", "beaucoup de blanc et une touche de couleur ; outils et productivité"),
    "neon": ("Néon", "fond sombre et halo coloré ; soirée ou jeu"),
    "punch": ("Punch", "couleur vive et textes percutants"),
    "clair": ("Clair", "fond clair, sobre et lumineux"),
}
# Style enregistré dans le scénario, le plus proche parmi les trois que l'appli Android connaît.
BASE = {"bd": "punch", "magazine": "clair", "arcade": "neon", "doux": "clair", "sport": "neon", "papier": "clair",
        "cinema": "neon", "minimal": "clair"}
OPTIONS = {
    "font": {"inter": "Inter", "jersey": "Jersey (pixels)", "bangers": "Bangers (BD)", "playfair": "Playfair (presse)",
             "outfit": "Outfit (géométrique)", "nunito": "Nunito (arrondie)", "fredoka": "Fredoka (ronde)",
             "anton": "Anton (condensée)", "bebas": "Bebas (affiche)"},
    "background": {"uni": "Couleur unie", "degrade": "Dégradé des deux couleurs", "motif": "Motif à pois",
                   "image": "Image"},
    "frame": {"telephone": "Téléphone", "fin": "Fin et arrondi", "rond": "Très arrondi", "pixels": "Pixels",
              "encre": "Contour noir", "decale": "Ombre décalée", "photo": "Photo", "dore": "Filet", "aucun": "Aucun"},
    "anim": {"monte": "Montent un par un", "direct": "D'un coup", "pop": "Rebondissent", "glisse": "Glissent",
             "fondu": "Fondu", "zoom": "Léger zoom", "pose": "Se posent", "vitesse": "Très vite", "lent": "Lentement"},
    "transition": {"pousse": "Vers le haut", "fondu": "Fondu", "zoom": "Zoom", "pixels": "Par paliers",
                   "oblique": "Oblique", "cote": "Par le côté", "cercle": "Cercle", "papier": "Feuille posée",
                   "diagonale": "Diagonale", "noir": "Depuis le noir"},
    "pace": {"calme": "Calme", "rapide": "Rapide"},
    # Étape 3
    "format": {"carre": "Carré (1080 × 1080)", "paysage": "Paysage (1920 × 1080)"},
    "badge": {"gauche": "En haut à gauche", "droite": "En haut à droite"},
}
OWN_FONT = "perso"       # police envoyée dans le projet (page Projets)
# « Surprends-moi » : réglages qui vont bien avec chaque thème.
PAIRS = {
    "bd": {"font": ["bangers", "anton", "fredoka"], "anim": ["pop", "pose"], "transition": ["oblique", "diagonale"], "frame": ["encre", "decale"]},
    "magazine": {"font": ["playfair", "outfit"], "anim": ["glisse", "fondu"], "transition": ["cote", "fondu"], "frame": ["decale", "dore", "aucun"]},
    "arcade": {"font": ["jersey"], "anim": ["direct", "pop"], "transition": ["pixels", "pousse"], "frame": ["pixels", "encre"]},
    "doux": {"font": ["nunito", "fredoka", "outfit"], "anim": ["zoom", "fondu"], "transition": ["cercle", "fondu"], "frame": ["rond", "fin"]},
    "sport": {"font": ["anton", "bebas"], "anim": ["vitesse", "monte"], "transition": ["diagonale", "pousse"], "frame": ["decale", "aucun"]},
    "papier": {"font": ["fredoka", "nunito"], "anim": ["pose", "pop"], "transition": ["papier", "cote"], "frame": ["photo", "rond"]},
    "cinema": {"font": ["bebas", "playfair"], "anim": ["lent", "fondu"], "transition": ["noir", "fondu"], "frame": ["dore", "aucun"]},
    "minimal": {"font": ["outfit", "inter", "playfair"], "anim": ["fondu", "glisse"], "transition": ["fondu", "cote"], "frame": ["fin", "telephone"]},
    "neon": {"font": ["inter", "outfit", "bebas"], "anim": ["monte", "zoom"], "transition": ["zoom", "fondu"], "frame": ["telephone", "fin"]},
    "punch": {"font": ["inter", "anton", "outfit"], "anim": ["monte", "pop"], "transition": ["pousse", "oblique"], "frame": ["telephone", "decale"]},
    "clair": {"font": ["inter", "outfit", "playfair"], "anim": ["monte", "fondu"], "transition": ["fondu", "cote"], "frame": ["telephone", "fin"]},
}
COLOR = r"^(|#[0-9A-Fa-f]{6})$"


class Look(BaseModel):
    theme: str = ""                                  # vide : style du scénario
    color: str = Field(default="", pattern=COLOR)    # vide : couleur du projet
    color2: str = Field(default="", pattern=COLOR)   # vide : choisie d'après la première
    font: str = ""
    background: str = ""
    bg_media: int | None = None                      # image de la médiathèque, si background = « image »
    frame: str = ""
    anim: str = ""
    transition: str = ""
    pace: str = ""                                   # vide : normal
    # Étape 3 : valeurs par défaut = vidéo d'avant (verticale, sans logo, scènes à leur durée).
    format: str = ""                                 # vide : vertical 1080 × 1920
    badge: str = ""                                  # logo affiché pendant la vidéo ; vide : seulement à la fin
    beat: bool = False                               # changements de scène calés sur le tempo de la musique

    @field_validator("theme", "font", "background", "frame", "anim", "transition", "pace", "format", "badge")
    @classmethod
    def known(cls, v: str, info) -> str:
        if info.field_name == "font" and v == OWN_FONT:
            return v
        if v and v not in (THEMES if info.field_name == "theme" else OPTIONS[info.field_name]):
            raise ValueError("réglage inconnu")
        return v


def vary(wanted: list[str], recent: list[str], imposed: str = "") -> list[str]:
    """Un thème par scénario, tous différents. `recent` : thèmes du projet, du plus récent au plus ancien."""
    if imposed:
        return [imposed] * len(wanted)
    used = list(dict.fromkeys(recent))
    # Les thèmes jamais utilisés d'abord, puis les plus anciens.
    spare = [t for t in THEMES if t not in used] + [t for t in reversed(used) if t in THEMES]
    kept = {t for t in wanted if t in THEMES}
    out: list[str] = []
    for t in wanted:
        if t not in THEMES or t in out:
            t = next(x for x in spare if x not in out and x not in kept)
        out.append(t)
    return out


def catalog() -> dict:
    return {"themes": {k: v[0] for k, v in THEMES.items()}, "options": OPTIONS, "pairs": PAIRS}
