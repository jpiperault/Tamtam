"""Joue une partition composée par Claude : `python -m tamtam.video.synth sortie.wav`, partition (JSON) sur l'entrée.

La partition est déjà contrôlée (compose.clean) : ce sont des notes et des réglages, jamais du code. Tous les sons sont
calculés ici, sans échantillon enregistré. La même partition donne toujours le même morceau.
Lancé par compose.render dans son propre processus, peu prioritaire, sans aucun secret.
"""
from __future__ import annotations

import json
import sys
import wave

import numpy as np

SR = 44100
TAIL = 1.6               # fin du dernier son et de l'écho (s)
TABLE = 2048
rng = np.random.default_rng(7)
_tables: dict[tuple, np.ndarray] = {}

# Une mesure = 16 doubles croches. x : frappe, o : frappe légère, . : silence.
DRUMS = {
    "house": {"kick": "x...x...x...x...", "clap": "....x.......x...", "hat": "..x...x...x...x.", "shaker": "o.oxo.oxo.oxo.ox"},
    "pop": {"kick": "x.....x.x.......", "snare": "....x.......x..o", "hat": "x.o.x.o.x.o.x.o."},
    "rock": {"kick": "x..x....x.x.....", "snare": "....x.......x...", "hat": "x.x.x.x.x.x.x.x."},
    "lofi": {"kick": "x.........x.....", "rim": "....x.......x...", "hat": "x.o.x.o.x.o.x.oo"},
    "chip": {"kick": "x.......x.x.....", "chipsnare": "....x.......x...", "chiphat": "x.o.x.o.x.o.x.o."},
    "epique": {"tom": "x..x..x.x..x..oo", "boom": "x...............", "snare": "............o.oo"},
    "aucune": {},
}
BASS = {          # (temps, demi-tons au-dessus de la fondamentale, durée)
    "octaves": [(k * .5, 12 * (k % 2), .4) for k in range(8)],
    "croches": [(k * .5, 0, .42) for k in range(8)],
    "marche": [(k * .5, (0, 0, 12, 0, 7, 7, 12, 7)[k], .42) for k in range(8)],
    "longue": [(0, 0, 2.3), (2.5, 7, 1.3)],
    "tenue": [(0, 0, 3.9)],
    "aucune": [],
}
GAIN = {"synthe": .20, "carre": .13, "piano": .27, "cloche": .17, "pince": .24, "cordes": .17, "flute": .21}
ECHO = {"synthe": .24, "carre": .14, "piano": .12, "cloche": .32, "pince": .28, "cordes": .05, "flute": .22}


def hz(m: float) -> float:
    return 440 * 2 ** ((m - 69) / 12)


def table(kind: str, harmonics: int) -> np.ndarray:
    """Une période du son, limitée à `harmonics` harmoniques pour ne pas grincer dans l'aigu."""
    key = (kind, harmonics)
    if key not in _tables:
        x = np.arange(TABLE + 1) / TABLE * 2 * np.pi
        out = np.zeros(TABLE + 1)
        for k in range(1, harmonics + 1):
            soft = np.sinc(k / (harmonics + 1))      # évite un son métallique
            if kind == "saw":
                out += np.sin(k * x) / k * soft
            else:      # impulsion étroite, comme les consoles 8 bits
                out += np.sin(k * np.pi * .25) * np.cos(k * x) / k * soft * 1.4
        _tables[key] = out
    return _tables[key]


def osc(kind: str, f: float, n: int, cutoff: float, vibrato: float = 0) -> np.ndarray:
    ph = f * np.arange(n) / SR + rng.random()
    if vibrato:
        t = np.arange(n) / SR
        ph += f * vibrato / (2 * np.pi * 5.2) * np.sin(2 * np.pi * 5.2 * t) * np.clip((t - .15) / .3, 0, 1)
    tab = table(kind, max(1, min(48, int(min(cutoff, 16000) / f))))
    pos = (ph % 1) * TABLE
    i = pos.astype(np.int32)
    return tab[i] + (tab[i + 1] - tab[i]) * (pos - i)


def env(n: int, a: float, d: float, s: float, r: float) -> np.ndarray:
    t = np.arange(n) / SR
    e = np.minimum(t / a, 1) * (s + (1 - s) * np.exp(-np.maximum(t - a, 0) / d))
    return e * np.clip((n / SR - t) / r, 0, 1)


def wide(f: float, n: int, cutoff: float, voices: int, detune: float, vibrato: float = 0) -> np.ndarray:
    """Plusieurs voix légèrement désaccordées, réparties entre la gauche et la droite."""
    out = np.zeros((2, n))
    for v in range(voices):
        p = v / (voices - 1) * 2 - 1
        w = osc("saw", f * (1 + detune * p), n, cutoff, vibrato)
        out[0] += w * (1 - .7 * p)
        out[1] += w * (1 + .7 * p)
    return out / voices


def note(kind: str, m: float, length: float) -> np.ndarray:
    """Une note en stéréo. `length` en secondes, sans la résonance propre à l'instrument."""
    f = hz(m)
    ring = {"piano": .5, "cloche": 1.2, "pince": .35, "cordes": .25, "flute": .12}.get(kind, .08)
    n = int((length + ring) * SR)
    t = np.arange(n) / SR
    if kind == "synthe":      # brillant à l'attaque, puis plus doux
        dark = wide(f, n, 2200, 5, .007)
        return (dark + (wide(f, n, 9000, 5, .007) - dark) * np.exp(-t * 5)) * env(n, .006, .25, .65, ring)
    if kind == "cordes":
        return wide(f, n, 2600, 5, .005, .004) * env(n, min(.14, length / 3), .6, .85, ring) * 1.3
    if kind == "carre":
        w = osc("pulse", f, n, 9000, .005) * env(n, .003, .12, .6, ring)
    elif kind == "piano":      # piano électrique
        tine = np.sin(2 * np.pi * f * 14 * t) * np.exp(-t * 22) * .10 if f * 14 < 15000 else 0
        body = np.sin(2 * np.pi * f * t + (1.3 * np.exp(-t * 4) + .15) * np.sin(2 * np.pi * f * t))
        trem = .12 * np.sin(2 * np.pi * 4.3 * t)
        w = (body + tine) * np.exp(-t * (1 + f / 700)) * env(n, .004, 1, 1, ring)
        return np.stack([w * (1 + trem), w * (1 - trem)])
    elif kind == "cloche":
        w = np.sin(2 * np.pi * f * t + 1.5 * np.exp(-t * 6) * np.sin(2 * np.pi * f * 3.5 * t))
        w = (w + .25 * np.sin(2 * np.pi * f * 2.003 * t) * np.exp(-t * 3)) * np.exp(-t * 2.6) * env(n, .003, 1, 1, .3)
    elif kind == "pince":
        dark = osc("saw", f, n, 1400)
        w = (dark + (osc("saw", f, n, 8000) - dark) * np.exp(-t * 18)) * np.exp(-t * 4.5) * env(n, .002, 1, 1, .1)
    else:      # flûte
        ph = 2 * np.pi * f * t + .012 * f / 5 * np.sin(2 * np.pi * 5 * t) * np.clip((t - .2) / .4, 0, 1)
        breath = np.convolve(rng.standard_normal(n), np.ones(6) / 6, "same") * (.03 + .12 * np.exp(-t * 25))
        w = (np.sin(ph) + .22 * np.sin(2 * ph) + .08 * np.sin(3 * ph) + breath) * env(n, .04, .3, .85, ring)
    return np.stack([w, w])


def noise(seconds: float, decay: float, low: float, high: float) -> np.ndarray:
    n = int(seconds * SR)
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    spec *= (f / low) ** 2 / (1 + (f / low) ** 2) / (1 + (f / high) ** 4)
    x = np.fft.irfft(spec, n)
    return x / (np.abs(x).max() + 1e-9) * np.exp(-np.arange(n) / SR * decay)


def thump(f0: float, f1: float, sweep: float, decay: float, seconds: float) -> np.ndarray:
    """Son de peau : la hauteur descend vite de f0 à f1."""
    t = np.arange(int(seconds * SR)) / SR
    x = np.sin(2 * np.pi * (f1 * t + (f0 - f1) * (1 - np.exp(-t * sweep)) / sweep)) * np.exp(-t * decay)
    return x * np.clip((seconds - t) / .02, 0, 1)


def drum_kit() -> dict[str, tuple[np.ndarray, float, float]]:
    """Son, volume et position (gauche/droite) de chaque élément."""
    kick = thump(170, 48, 38, 9, .42)
    click = noise(.012, 300, 1500, 8000) * .25
    kick[:len(click)] += click
    snare = noise(.24, 18, 900, 9000) * .75
    snare += thump(260, 185, 40, 24, .24)[:len(snare)] * .55
    clap = np.zeros(int(.26 * SR))
    for at, g in ((0, .7), (.011, .8), (.024, 1)):
        c = noise(.2, 24, 1000, 6000) * g
        i = int(at * SR)
        clap[i:i + len(c)] += c
    return {
        "kick": (np.tanh(kick * 1.6), .42, 0), "snare": (snare, .36, .05), "clap": (clap, .30, -.05),
        "rim": (noise(.09, 55, 1200, 5000) + thump(420, 380, 30, 60, .09), .20, .15),
        "hat": (noise(.07, 70, 6500, 14000), .15, .3), "open": (noise(.32, 11, 6000, 14000), .13, -.3),
        "shaker": (noise(.06, 50, 4500, 11000), .07, -.4), "crash": (noise(1.5, 3, 3500, 13000), .16, .2),
        "chipsnare": (np.repeat(noise(.13, 25, 400, 9000)[::4], 4), .22, 0),
        "chiphat": (np.repeat(noise(.03, 110, 2000, 12000)[::2], 2), .12, 0),
        "tom": (np.tanh(thump(150, 82, 22, 6, .6) * 1.5), .30, -.15),
        "boom": (np.tanh(thump(95, 41, 16, 3, 1.2) * 1.6), .34, 0),
    }


def add(buf: np.ndarray, at: float, sig: np.ndarray, gain: float, pan: float = 0.0) -> None:
    i = max(0, int(at * SR))
    n = min(sig.shape[-1], buf.shape[1] - i)
    if n <= 0:
        return
    left, right = (sig[0], sig[1]) if sig.ndim == 2 else (sig, sig)
    buf[0, i:i + n] += left[:n] * gain * min(1, 1 - pan)
    buf[1, i:i + n] += right[:n] * gain * min(1, 1 + pan)


def reverb(x: np.ndarray, seconds: float) -> np.ndarray:
    n = int(seconds * SR)
    size = 1 << int(np.ceil(np.log2(x.shape[1] + n)))
    f = np.fft.rfftfreq(n, 1 / SR)
    out = np.zeros_like(x)
    for c in range(2):      # une oreille après l'autre : moins de mémoire
        ir = rng.standard_normal(n) * np.exp(-np.arange(n) / SR * 6.5 / seconds)
        ir = np.fft.irfft(np.fft.rfft(ir) / (1 + (f / 5000) ** 2) * (f > 180), n)
        ir = np.concatenate([np.zeros(int(.018 * SR)), ir])[:n]
        ir /= np.sqrt((ir ** 2).sum())
        out[c] = np.fft.irfft(np.fft.rfft(x[c], size) * np.fft.rfft(ir, size), size)[:x.shape[1]]
    return out


def play(s: dict) -> np.ndarray:
    """Partition contrôlée → son stéréo (2 × échantillons), entre -1 et 1."""
    global rng
    rng = np.random.default_rng(7)
    beat = 60 / s["bpm"]
    total = 16 * len(s["form"]) * beat
    size = int((total + TAIL) * SR)
    low, lead, back, drums = (np.zeros((2, size), dtype=np.float32) for _ in range(4))
    kit = drum_kit()
    human = 0 if s["drums"] in ("house", "chip") else .004
    made: dict[tuple, np.ndarray] = {}

    def cached(kind: str, m: float, length: float) -> np.ndarray:
        key = (kind, m, round(length, 4))
        if key not in made:
            made[key] = note(kind, m, length)
        return made[key]

    def when(p: float) -> float:
        """Position en temps → secondes : les contretemps sont retardés (swing)."""
        late = s["swing"] if abs(p * 2 % 2 - 1) < .01 else s["swing"] / 2 if abs(p * 4 % 2 - 1) < .01 else 0
        return (p + late) * beat + (rng.random() - .5) * 2 * human

    for n, step in enumerate(s["form"]):
        part, energy, o = s[step[0]], int(step[1]), 16 * n
        prev = int(s["form"][n - 1][1]) if n else 0
        last = n == len(s["form"]) - 1
        for bar, chord in enumerate(part["chords"]):
            at = o + 4 * bar
            if s["pad"] != "aucune":
                for i, m in enumerate(chord):
                    pan = (-1) ** i * .35
                    if s["pad"] == "piano":
                        for p, d, g in ((0, 1.4, 1), (1.5, .4, .6), (2.5, 1.3, .8)):
                            add(back, when(at + p) + i * .006, cached("piano", m, d * beat), .085 * g, pan)
                    else:
                        add(back, at * beat, cached("cordes", m, 4 * beat), .085 if s["pad"] == "cordes" else .05, pan)
            if energy > 1:
                root = chord[0]
                while root > 47:
                    root -= 12
                for p, up, d in BASS[s["bass"]]:
                    length = int(d * beat * SR)
                    f = hz(root + up)
                    w = np.sin(2 * np.pi * f * np.arange(length) / SR) + .7 * osc("saw", f, length, 1500)
                    add(low, when(at + p), np.tanh(w * 1.3) * env(length, .006, .2, .75, .04), .15)
            if s["arp"] and energy > 1:
                tones = [m + 12 for m in chord] + [chord[0] + 24]
                kind = "carre" if s["drums"] == "chip" else "pince"
                for k in range(16):
                    m = tones[(0, 2, 1, 3, 2, 1)[k % 6] % len(tones)]
                    vol = (.045 if energy == 2 else .065) * (1 if k % 4 == 0 else .7)
                    add(lead, (at + k * .25) * beat, cached(kind, m, .2 * beat), vol, .5 * (-1) ** k)
            fill = bar == 3 and energy > 1 and not last
            for name, pattern in DRUMS[s["drums"]].items():
                if energy == 1 and name in ("kick", "snare", "clap", "chipsnare", "boom"):
                    continue
                for k, hit in enumerate(pattern):
                    if hit == "." or (fill and k >= 12 and name in ("snare", "clap", "chipsnare", "rim")):
                        continue
                    sig, gain, pan = kit[name]
                    vol = gain * (1 if hit == "x" else .5) * (.85 + .15 * rng.random())
                    add(drums, when(at + k * .25), sig, vol * (.7 if energy == 1 else 1), pan)
                    if name == "hat" and energy == 3 and k % 8 == 6:
                        sig, gain, pan = kit["open"]
                        add(drums, when(at + k * .25), sig, gain, pan)
            if fill and s["drums"] != "aucune":
                name = {"chip": "chipsnare", "epique": "tom", "lofi": "rim"}.get(s["drums"], "snare")
                for k in range(4):
                    sig, gain, pan = kit[name]
                    add(drums, (at + 3 + k * .25) * beat, sig, gain * (.4 + .18 * k), pan)
        if energy > prev > 0 and s["drums"] not in ("aucune", "chip", "lofi"):
            sig, gain, pan = kit["crash"]
            add(drums, o * beat, sig, gain, pan)
        for p, m, d in part["melody"]:
            strong = 1 if p % 1 < .01 else .86
            vol = GAIN[s["lead"]] * strong * (.8 if energy == 1 else 1)
            t = when(o + p)
            add(lead, t, cached(s["lead"], m, d * beat * .94), vol)
            if energy == 3 and m <= 84:      # doublée à l'octave, en retrait
                add(lead, t, cached("cloche" if s["lead"] in ("piano", "cloche") else s["lead"], m + 12, d * beat * .9),
                    vol * .28)
    made.clear()

    # Fin nette : un dernier accord qui résonne.
    final = s[s["form"][-1][0]]["chords"][0]
    for i, m in enumerate(final):
        add(back, total, cached("cloche" if s["pad"] == "aucune" else "piano", m, .6), .10, (-1) ** i * .35)

    if s["drums"] == "house":      # les nappes s'effacent à chaque grosse caisse, aux passages où elle joue
        t = np.arange(size) / SR / beat
        on = np.repeat([int(x[1]) > 1 for x in s["form"]] + [False], int(16 * beat * SR) + 1)[:size]
        on = np.pad(on, (0, size - len(on)))
        duck = np.where(on, .4 + .6 * np.clip((t % 1) / .5, 0, 1) ** 1.5, 1)
        # Sans cet adoucissement, la baisse brusque s'entendrait comme un clic.
        duck = np.convolve(duck, np.ones(220) / 220, "same").astype(np.float32)
        back *= duck
        low *= duck
        lead *= .5 + .5 * duck

    gap = int(.75 * beat * SR)      # écho qui passe d'un côté à l'autre
    dry, level = lead.copy(), ECHO[s["lead"]]
    for k in range(1, 4):
        if gap * k < size:
            side = k % 2
            lead[side, gap * k:] += dry.mean(axis=0)[:size - gap * k] * level * .6 ** (k - 1)
    del dry
    room = {"chip": .06, "epique": .34, "lofi": .20}.get(s["drums"], .20)
    if s["drums"] == "aucune":
        room = .32
    send = lead + back + drums * (.25 if s["drums"] == "epique" else .06)
    mix = lead + back + low + drums + reverb(send, 2.2 if room > .3 else 1.4) * room
    del send, lead, back, low, drums
    f = np.fft.rfftfreq(size, 1 / SR)
    tone = (f / 28) ** 2 / (1 + (f / 28) ** 2)      # retire les infrasons, inutiles et gourmands en volume
    # Moins de graves, plus de présence : beaucoup de gens écoutent sur le haut-parleur d'un téléphone.
    tone = tone * (.75 + .25 * (f / 130) ** 2 / (1 + (f / 130) ** 2)) * (1 + .9 * (f / 2500) ** 2 / (1 + (f / 2500) ** 2))
    if s["drums"] == "lofi":
        tone = tone / (1 + (f / 6500) ** 4)
    mix = np.stack([np.fft.irfft(np.fft.rfft(c) * tone, size) for c in mix])
    mix = np.tanh(mix / (np.percentile(np.abs(mix), 99.9) + 1e-9) * 1.05)      # arrondit les pics
    mix *= np.clip((size / SR - np.arange(size) / SR) / 1.2, 0, 1)
    return mix / (np.abs(mix).max() + 1e-9) * .89


def main() -> None:
    from .job import step_aside

    step_aside()
    x = play(json.loads(sys.stdin.read()))
    with wave.open(sys.argv[1], "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x.T * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    main()
