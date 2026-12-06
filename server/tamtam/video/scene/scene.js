// Page de rendu : `init(spec)` construit les scènes, puis `seek(t)` affiche exactement l'instant t.
// Aucune animation ne dépend de l'horloge : la vidéo est identique à chaque rendu.
"use strict";
// Formats. Vertical : zones couvertes par l'interface des réseaux (haut, bas, bord droit). Carré et paysage : simples
// marges. k : taille des textes ; s : hauteur des décors ; cols : en paysage, le texte forme une colonne à gauche.
const FORMATS = {
  vertical: { W: 1080, H: 1920, k: 1, hk: 1, s: 1, side: 70, tw: 880, top: 215, bottom: 1640, midTop: 430, midH: 1050, low: 430,
    ax: 60, aw: 900, deco: 130, rule: 178, bar: 130, countY: 860, quoteTop: 330, quoteH: 1150, listBottom: 1500, poster: 1420, badge: 96 },
  carre: { W: 1080, H: 1080, k: 0.78, hk: 0.72, s: 0.5625, side: 70, tw: 880, top: 70, bottom: 1010, midTop: 80, midH: 920, low: 80,
    ax: 60, aw: 900, deco: 14, rule: 36, bar: 48, countY: 540, quoteTop: 80, quoteH: 920, listBottom: 1010, poster: 960, badge: 76 },
  paysage: { W: 1920, H: 1080, k: 0.82, hk: 0.72, s: 0.5625, side: 110, tw: 1640, top: 70, bottom: 1010, midTop: 80, midH: 920, low: 80,
    ax: 100, aw: 1660, deco: 14, rule: 36, bar: 48, countY: 540, quoteTop: 80, quoteH: 920, listBottom: 1010, poster: 960, badge: 76, cols: 850 },
};
let G = FORMATS.vertical, W = 1080, H = 1920;
let spec, scenes = [], total = 0, loads = [], problems = [];

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const out = (t) => 1 - Math.pow(1 - clamp(t), 3);
const inOut = (t) => { t = clamp(t); return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };
const back = (t) => { t = clamp(t); return 1 + 2.2 * Math.pow(t - 1, 3) + 1.2 * Math.pow(t - 1, 2); };

function el(cls, parent, tag = "div") {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (parent) parent.appendChild(e);
  return e;
}

// Couleurs dérivées de celle du projet
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const css = (c) => `rgb(${c.map(Math.round).join(",")})`;
const mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);
const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
// Textes en gros caractères : le blanc suffit dès un contraste de 3, et il a plus d'impact sur une couleur vive.
const ink = (c) => (1.05 / (lum(c) + 0.05) >= 3 ? [255, 255, 255] : [18, 24, 22]);

// --- Thèmes 2. Chaque thème choisit son décor, l'arrivée de ses mots et sa transition.
const hsl = ([r, g, b]) => {
  r /= 255; g /= 255; b /= 255;
  const hi = Math.max(r, g, b), lo = Math.min(r, g, b), l = (hi + lo) / 2, d = hi - lo;
  if (!d) return [0, 0, l];
  const h = hi === r ? ((g - b) / d + 6) % 6 : hi === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, d / (1 - Math.abs(2 * l - 1)), l];
};
const fromHsl = (h, s, l) => {
  const f = (n) => { const k = (n + (((h % 360) + 360) % 360) / 30) % 12; return 255 * (l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1))); };
  return [f(0), f(8), f(4)];
};
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
// Éclaircit ou assombrit une couleur jusqu'au contraste voulu.
function until(c, against, min, toward) {
  let k = 0, v = c;
  while (contrast(v, against) < min && k < 1) { k += 0.04; v = mix(c, toward, k); }
  return v;
}
function palette(c, chosen) {
  const white = [255, 255, 255], black = [0, 0, 0], [h, s, l] = hsl(c), grey = s < 0.12;
  const turned = (h + 155) % 360,
    second = chosen || (grey ? fromHsl(38, 0.75, 0.6) : turned > 38 && turned < 80 ? fromHsl(40, 0.92, 0.6) : fromHsl(turned, clamp(s, 0.45, 0.8), 0.62)),
    near = grey || chosen ? second : fromHsl(h - 45, clamp(s, 0.5, 0.85), 0.68);
  const deep = until(c, white, 4.6, black);                      // texte blanc dessus, ou couleur sur fond clair
  const dark = mix(c, [8, 8, 18], 0.84);
  return { second, light: until(chosen || [255, 233, 74], [17, 17, 17], 8, white), gold: until(until(chosen || [233, 201, 138], [6, 5, 7], 7, white), mix(c, [40, 24, 14], 0.72), 4.6, white), deep, dark, bright: until(mix(c, white, 0.12), dark, 5, white), shadow: mix(c, black, 0.55),
    pop: l > 0.8 ? mix(c, black, 0.25) : l < 0.25 ? mix(c, white, 0.2) : c, ray: mix(l > 0.8 ? mix(c, black, 0.25) : l < 0.25 ? mix(c, white, 0.2) : c, white, 0.25), night: mix(deep, [18, 14, 40], 0.72),
    warm: mix(c, [40, 24, 14], 0.72), p1: mix(c, white, 0.72), p2: mix(near, white, 0.62), soft: mix(near, white, 0.15),
    cut1: mix(c, white, 0.28), cut2: mix(second, white, 0.2), cut3: mix(c, [243, 233, 214], 0.65) };
}
const rnd = (n) => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x); };   // toujours le même tirage
const wave = (y, amp, seed) => {
  let d = `M-60 ${y}`;
  for (let i = 0; i <= Math.ceil(W / 200); i++) d += ` Q${i * 200 - 10} ${y + (rnd(seed + i) - 0.5) * amp * 2} ${i * 200 + 80} ${y + (rnd(seed + i + 9) - 0.5) * amp}`;
  return d;
};
const root0 = () => document.getElementById("stage");
const DECOR = {
  arcade(d, n) {
    const px = Array.from({ length: 26 }, (_, i) => {
      const e = el("px", d), s = [8, 12, 20][i % 3];
      Object.assign(e.style, { width: `${s}px`, height: `${s}px`, opacity: String(0.35 + 0.5 * rnd(i + n)) });
      return { e, x: Math.round(rnd(i * 3 + n) * (W - 20)), y: rnd(i * 7 + n) * H, v: s * 9 };
    });
    el("floor", d);
    return (t) => px.forEach((p) => { p.e.style.transform = `translate(${p.x}px, ${Math.round(((p.y + t * p.v) % H) / 8) * 8}px)`; });
  },
  bd(d) {
    const r = el("rays", d);
    const dots = el("dots", d), rows = Array.from({ length: 18 }, (_, i) => 1 + i * 0.75);
    dots.style.backgroundImage = rows.map((x) => `radial-gradient(circle, rgba(0,0,0,.2) ${x}px, transparent ${x + 1}px)`).join(",");
    dots.style.backgroundPosition = rows.map((_, i) => `${(i % 2) * 22}px ${i * 44}px`).join(",");
    return (t) => { r.style.transform = `rotate(${Math.floor(t * 10) / 2}deg)`; };      // par à-coups, comme un dessin animé
  },
  magazine(d, n) {
    el("band", d);
    const r = el("rule", d), f = el("folio", d);
    f.textContent = String(n + 1).padStart(2, "0");
    return (t, first) => { r.style.transform = `scaleX(${first ? 1 : out(t / 0.7)})`; };
  },
  minimal(d) {
    const e = el("disc", d);
    return (t, first) => { e.style.transform = `scale(${first ? 1 : out(t / 0.5)}) translateX(${t * 14}px)`; };
  },
  doux(d, n) {
    // Dégradés dessinés dans un tout petit canevas, agrandi ensuite : bien plus rapide qu'en plein écran.
    const cv = el("cloud", d, "canvas"), g = cv.getContext("2d"), st = getComputedStyle(root0());
    const cw = Math.round(W / 20), ch = Math.round(H / 20), fx = cw / 54, fy = ch / 96, rr = 30 * Math.max(cw, ch) / 96;
    cv.width = cw; cv.height = ch;
    const col = ["p1", "p2", "soft", "cut1"].map((v) => st.getPropertyValue(`--${v}`).trim());
    return (t) => {
      const bg = g.createLinearGradient(0, 0, 40 * fx, ch);
      bg.addColorStop(0, col[0]); bg.addColorStop(1, col[1]);
      g.globalAlpha = 1; g.fillStyle = bg; g.fillRect(0, 0, cw, ch);
      [col[2], col[0], col[3]].forEach((c, k) => {
        const x = ([2, 47, 20][(k + n) % 3] + 3.5 * Math.sin(t * 0.6 + k * 2)) * fx, y = ([15, 57, 85][(k + n) % 3] + 3 * Math.cos(t * 0.5 + k)) * fy;
        const r = g.createRadialGradient(x, y, 0, x, y, rr), clear = c.replace("rgb(", "rgba(").replace(")", ",0)");
        r.addColorStop(0, c); r.addColorStop(1, clear);
        g.globalAlpha = 0.75; g.fillStyle = r; g.fillRect(0, 0, cw, ch);
      });
    };
  },
  papier(d, n) {
    // Carré et paysage : vagues basses, sous le texte du bas.
    const flip = n % 2, s = G.s, low = H > W ? 1 : 0.17, y = (v) => H - (1920 - v) * s * low, cx = flip ? 110 : W - 110, r = 150 * Math.max(s, 0.7);
    d.innerHTML = `<svg viewBox="0 0 ${W} ${H}"><g fill="rgba(60,40,20,.16)"><path d="${wave(y(1535), 60 * s * low, n)} V${H + 80} H-60Z"/><path d="${wave(y(1725), 50 * s * low, n + 4)} V${H + 80} H-60Z"/></g>`
      + `<path class="a" fill="var(--cut3)" d="${wave(y(1525), 60 * s * low, n)} V${H + 80} H-60Z"/><path class="b" fill="var(--cut1)" d="${wave(y(1715), 50 * s * low, n + 4)} V${H + 80} H-60Z"/>`
      + `<circle cx="${cx}" cy="${36 - 150 + r}" r="${r}" fill="rgba(60,40,20,.14)"/><circle cx="${cx}" cy="${26 - 150 + r}" r="${r}" fill="var(--cut2)"/></svg>`;
    const [a, b] = [d.querySelector(".a"), d.querySelector(".b")];
    return (t) => { a.style.transform = `translateX(${Math.sin(t) * 14}px)`; b.style.transform = `translateX(${-Math.sin(t * 1.2) * 18}px)`; };
  },
  sport(d) {
    // Carré et paysage : bandes inclinées repoussées vers les coins, loin des titres.
    const s = G.s, e = H > W ? 0 : Math.round(Math.sin(9 * Math.PI / 180) * W / 2 + 10);
    const list = [[-110 * s - e, 1, 0.95], [40 * s - e, 0.3, 0.5], [H - 230 * s + e, 0.5, 0.5], [H - 110 * s + e, 1, 0.95]].map(([y, h, o], i) => {
      const e = el("stripe", d);
      Object.assign(e.style, { top: `${y}px`, height: `${130 * h * s}px`, opacity: String(o) });
      return { e, v: i % 2 ? -1 : 1 };
    });
    return (t, first) => list.forEach(({ e, v }) => { e.style.transform = `translateX(${v * ((first ? 0 : (1 - out(t / 0.5)) * 1600) - t * 30)}px) rotate(-9deg)`; });
  },
  cinema(d, n) {
    const a = el("leak", d), bars = [el("bar", d), el("bar", d)];
    bars[0].style.top = "0"; bars[1].style.bottom = "0";
    return (t) => { a.style.transform = `translate(${(n % 2 ? -700 : 100) + t * 60}px, ${-500 + t * 40}px)`; };
  },
};
// Arrivée des mots : k va de 0 à 1 pour chaque mot.
const REVEAL = {
  monte: (k) => [`translateY(${(1 - back(k)) * 46}px)`, clamp(k * 2)],
  direct: (k) => ["none", k < 0.5 ? 0 : 1],
  pop: (k, i) => [`scale(${0.2 + 0.8 * back(k)}) rotate(${(1 - k) * (i % 2 ? 16 : -16)}deg)`, clamp(k * 3)],
  glisse: (k) => [`translateX(${(1 - out(k)) * -70}px)`, out(k)],
  fondu: (k) => ["none", inOut(k)],
  zoom: (k) => [`scale(${0.86 + 0.14 * out(k)})`, inOut(k)],
  pose: (k, i) => [`translateY(${(1 - back(k)) * -70}px) rotate(${(1 - k) * (i % 2 ? 9 : -9)}deg)`, clamp(k * 3)],
  vitesse: (k) => [`translateX(${(1 - out(k)) * -420}px) skewX(${(1 - out(k)) * -24}deg)`, clamp(k * 3)],
  lent: (k) => [`scale(${1.12 - 0.12 * out(k)})`, inOut(k)],
};
// Arrivée d'une scène par-dessus la précédente. k : 0 → 1.
const TRANSITION = {
  pousse: (s, k) => { s.transform = `translateY(${(1 - k) * H}px)`; },
  zoom: (s, k) => { s.opacity = String(k); s.transform = `scale(${1 + (1 - k) * 0.12})`; },
  fondu: (s, k) => { s.opacity = String(k); },
  pixels: (s, k) => { const n = Math.ceil(k * 8) / 8; s.clipPath = `inset(${(1 - n) * 100}% 0 0 0)`; },
  oblique: (s, k) => { const x = -30 + k * 160; s.clipPath = `polygon(0 0, ${x + 30}% 0, ${x}% 100%, 0 100%)`; },
  cote: (s, k) => { s.transform = `translateX(${(1 - k) * W}px)`; },
  cercle: (s, k) => { s.clipPath = `circle(${k * 1150}px at 50% 50%)`; },
  papier: (s, k) => { s.transform = `translateX(${(1 - k) * -W * 1.15}px) rotate(${(1 - k) * -7}deg)`; },
  diagonale: (s, k) => { const x = 130 - k * 160; s.clipPath = `polygon(${x + 30}% 0, 100% 0, 100% 100%, ${x}% 100%)`; },
  noir: (s, k) => { s.filter = `brightness(${k})`; s.opacity = String(clamp(k * 2.5)); },
};
const THEME = {
  arcade: { anim: "direct", transition: "pixels", font: "jersey" }, bd: { anim: "pop", transition: "oblique", font: "bangers" },
  magazine: { anim: "glisse", transition: "cote", font: "playfair" }, minimal: { anim: "fondu", transition: "fondu", font: "outfit" },
  doux: { anim: "zoom", transition: "cercle", font: "nunito" }, papier: { anim: "pose", transition: "papier", font: "fredoka" },
  sport: { anim: "vitesse", transition: "diagonale", font: "anton" }, cinema: { anim: "lent", transition: "noir", font: "bebas" },
};
const FONT = {
  inter: ["Inter", 400, 700], jersey: ["Jersey 10", 400], bangers: ["Bangers", 400], playfair: ["Playfair Display", 800],
  outfit: ["Outfit", 400, 700], nunito: ["Nunito", 400, 800], fredoka: ["Fredoka", 400, 600], anton: ["Anton", 400], bebas: ["Bebas Neue", 400],
};
const PACE = { calme: 0.7, rapide: 1.5 };
// Réglage choisi pour la vidéo, sinon celui du thème. Les trois styles d'origine n'en ont pas : ils gardent leur code.
const opt = (name) => spec.look?.[name] || THEME[spec.style]?.[name];
const custom = () => Boolean(spec.look?.background);

// Fond choisi : il est corrigé si besoin pour que le texte reste lisible.
function backdrop(c, second) {
  const white = [255, 255, 255], night = [18, 24, 22], kind = spec.look.background;
  if (kind === "image") return { bg: "#0B0B10", ink: white, solid: night };
  const list = kind === "degrade" ? [c, second] : [c];
  const worst = (t) => Math.min(...list.map((x) => contrast(x, t)));
  const ink = worst(white) >= worst(night) || worst(white) >= 4 ? white : night;
  const [a, b = a] = list.map((x) => until(x, ink, 4.6, ink === white ? [0, 0, 0] : white));
  const dots = `radial-gradient(circle, ${css(mix(a, ink, 0.14))} 0 16px, transparent 17px) 0 0/90px 90px, ${css(a)}`;
  return { bg: kind === "motif" ? dots : `linear-gradient(160deg, ${css(a)}, ${css(b)})`, ink, solid: a };
}

// Taille des polices étroites, pose du téléphone et inclinaison des deux médias.
const SIZE = { jersey: 1.4, bangers: 1.22, anton: 1.22, bebas: 1.36 };
const POSE = { arcade: "none", magazine: "none", minimal: "none", cinema: "none", bd: "rotate(-3deg)", papier: "rotate(2.5deg)" };
const TILT = { arcade: 0, magazine: 0, minimal: 0, sport: 0, cinema: 0, bd: 1.3, papier: 1.6 };
const themed = () => DECOR[spec.style];
// Décor d'une scène : celui du thème, ou les ronds des trois styles d'origine.
function decor(root, legacy) {
  if (custom()) {
    if (spec.look.background === "image" && spec.look.bg) {
      const im = el("fill", root, "img");
      im.src = spec.look.bg;
      loads.push(im.decode());
      el("veil", root);
    }
    return () => {};
  }
  if (!themed()) { legacy?.(); return () => {}; }
  return DECOR[spec.style](el("deco", root), [...root.parentElement.children].indexOf(root));
}

function words(parent, text, size) {
  parent.style.fontSize = `${size}px`;
  const line = el("", parent);
  const list = text.split(/\s+/).filter(Boolean);
  return list.map((w, i) => {
    const s = el("", line, "span");
    s.textContent = w;
    if (i < list.length - 1) line.appendChild(document.createTextNode(" "));
    return s;
  });
}

// Police du thème pour les textes des nouvelles scènes (chiffres, listes, compte à rebours).
function display(e) {
  const [family, ...weights] = FONT[opt("font")] || ["Inter", 700];
  e.style.fontFamily = `"${family}", Inter, sans-serif`;
  e.style.fontWeight = String(Math.max(...weights, 400));
  e.classList.add("disp");
  return e;
}

function shrink(box, maxH, min = 36) {
  let size = parseFloat(box.style.fontSize);
  const tooBig = () => [...box.children].reduce((h, c) => h + c.offsetHeight, 0) > maxH || box.scrollWidth > box.clientWidth;
  while (size > min && tooBig()) { size -= 4; box.style.fontSize = `${size}px`; }
}

function textBlock(root, sc, cls, size, maxH) {
  if (!sc.text && !sc.sub) return { box: null, update() {} };
  const box = el(`txt ${cls}${themed() && cls.includes("over") && !cls.includes("mid") ? " panel" : ""}`, root);
  const ws = words(box, sc.text, Math.round(size * G.k * (SIZE[opt("font")] || 1)));
  let sub = null;
  if (sc.sub) { sub = el("sub", box); sub.textContent = sc.sub; }
  shrink(box, maxH * G.hk);
  // Sous-titres mot par mot : quelques mots à la fois, le mot dit est surligné.
  const groups = [];
  if (sc.words && ws.length > 1) {
    box.classList.add("said");
    for (let i = 0; i < ws.length; i += 3) groups.push(ws.slice(i, i + 3));
  }
  const mark = cls.includes("hl");
  return {
    box,
    update(t, first, d = sc.duration) {
      if (groups.length) {
        const span = Math.max(0.2, (d - 0.5) / ws.length), at = first ? 0 : Math.max(0, t - 0.15);
        const cur = Math.min(ws.length - 1, Math.floor(at / span)), g = Math.floor(cur / 3);
        ws.forEach((w, i) => {
          const mine = Math.floor(i / 3) === g;
          w.style.display = mine ? "" : "none";
          w.classList.toggle("now", i === cur);
          const k = clamp((at - Math.floor(i / 3) * 3 * span) / 0.18);
          w.style.opacity = mine ? String(first ? 1 : clamp(k * 2)) : "0";
          w.style.transform = mine && !first ? `translateY(${(1 - out(k)) * 24}px)` : "none";
        });
        if (sub) sub.style.opacity = String(first ? 0.92 : 0.92 * clamp((t - d * 0.6) / 0.35));
        return;
      }
      ws.forEach((w, i) => {
        // La toute première image sert souvent de miniature : son texte est visible dès le départ.
        const k = first ? 1 : clamp((t - 0.12 - i * 0.06) / 0.32);
        if (mark) w.style.backgroundSize = `${100 * out(k)}% 100%`;
        const reveal = REVEAL[opt("anim")];
        if (reveal) {
          const [move, alpha] = reveal(k, i);
          w.style.opacity = String(alpha);
          w.style.transform = first ? `scale(${1 + 0.06 * (1 - out(t / 0.5))})` : move;
          return;
        }
        w.style.opacity = String(clamp(k * 2));
        w.style.transform = first ? `scale(${1 + 0.06 * (1 - out(t / 0.5))})` : `translateY(${(1 - back(k)) * 46}px)`;
      });
      if (sub) sub.style.opacity = String(first ? 0.92 : 0.92 * clamp((t - 0.25 - ws.length * 0.06) / 0.35));
    },
  };
}

// Titre et zone du média. Vertical et carré : titre en haut, média dessous. Paysage : colonne de texte à gauche.
// `gap` : espace sous le titre ; `empty` : haut de la zone sans titre (en vertical).
function region(root, sc, size, maxH, gap = 55, empty = 230) {
  if (G.cols && (sc.text || sc.sub)) {
    const tx = textBlock(root, sc, "col", size, G.midH / G.hk);
    return { tx, area: { x: G.cols, y: G.top, w: W - G.cols - G.side, h: G.bottom - G.top } };
  }
  const tx = textBlock(root, sc, "top", size, maxH);
  const top = tx.box ? G.top + tx.box.offsetHeight + gap : G.top + empty - 215;
  return { tx, area: { x: G.ax, y: top, w: G.aw, h: G.bottom - top } };
}

// Média : image fixe, ou suite d'images extraites de la vidéo in-game
function media(m, imgs) {
  return {
    async update(t) {
      if (m.kind !== "video") return;
      const n = clamp(Math.floor(t * spec.fps + 1e-4) + 1, 1, m.frames);
      const url = `${m.base}${String(n).padStart(6, "0")}.jpg`;
      await Promise.all(imgs.map(async (im) => {
        if (im.getAttribute("src") !== url) { im.src = url; await im.decode(); }
      }));
    },
    async load() {
      if (m.kind === "video") return this.update(0);
      return Promise.all(imgs.map((im) => { im.src = m.url; return im.decode(); }));
    },
  };
}

function card(root, m, area) {
  const portrait = m.h > m.w;
  const c = el(`card ${portrait ? "phone" : "wide"}`, root);
  const edge = portrait ? 24 : 0;
  const k = Math.min((area.w - edge) / m.w, (area.h - edge) / m.h);
  const w = m.w * k + edge, h = m.h * k + edge;
  Object.assign(c.style, { width: `${w}px`, height: `${h}px`, left: `${area.x + (area.w - w) / 2}px`, top: `${area.y + (area.h - h) / 2}px` });
  const img = el("", c, "img");
  if (spec.style === "papier" && !spec.look?.frame || spec.look?.frame === "photo") el("tape", c);
  return { c, img };
}

const BUILD = {
  accroche(root, sc, medias) {
    if (sc.m1 && sc.layout === 1) {
      // Média net en plein écran, texte dans un bloc de couleur au centre.
      const im = el("fill", root, "img");
      medias.push(media(sc.m1, [im]));
      el("shade all", root);
      const tx = textBlock(root, sc, "mid boxed", 112, 900);
      return (t, d, first) => { im.style.transform = `scale(${1.04 + 0.06 * (t / d)})`; tx.update(t, first, d); };
    }
    if (sc.m1 && sc.layout === 2) return BUILD.telephone(root, { ...sc, layout: 0 }, medias, 128);
    if (sc.m1) {
      // Fond volontairement flou : le texte visible dans le jeu ne se mélange pas à l'accroche.
      const im = el("backdrop soft", root, "img");
      el("shade all", root);
      medias.push(media(sc.m1, [im]));
      const tx = textBlock(root, sc, "mid over", 128, 1000);
      return (t, d, first) => { im.style.transform = `scale(${6.8 + 0.4 * (t / d)}) translate(-10px, -18px)`; tx.update(t, first, d); };
    }
    return BUILD.texte(root, sc, medias);
  },
  texte(root, sc) {
    if (sc.layout === 1 || sc.layout === 2) {
      // 1 : mots surlignés un à un, alignés à gauche. 2 : affiche, très grand texte en haut et sous-texte en bas.
      const back0 = decor(root);
      const tx = sc.layout === 1 ? textBlock(root, { ...sc, words: false }, "mid left hl", 128, 1000)
        : textBlock(root, { ...sc, words: false }, "top poster", 170, 1080);
      let rule;
      if (sc.layout === 2) { rule = el("poster-rule", root); rule.style.top = `${G.poster}px`; }
      return (t, d, first) => {
        back0(t, first);
        if (rule) rule.style.transform = `scaleX(${first ? 1 : out((t - 0.1) / 0.5)})`;
        tx.update(t, first, d);
      };
    }
    let a, b;
    const back0 = decor(root, () => { a = el("blob", root); b = el("blob", root); });
    const tx = textBlock(root, sc, "mid", 132, 1000);
    return (t, d, first) => {
      back0(t, first);
      if (!a) { tx.update(t, first, d); return; }
      a.style.transform = `translate(${-380 + t * 40}px, ${-260 + t * 30}px)`;
      b.style.transform = `translate(${W - 480 - t * 40}px, ${H - 640 - t * 45}px)`;
      tx.update(t, first, d);
    };
  },
  telephone(root, sc, medias, size = 84) {
    // Texte en bas : le rond décoratif passe en haut, pour ne pas éclaircir le fond derrière les mots.
    const back0 = decor(root, () => { el("blob", root).style.transform = sc.layout === 1 ? `translate(${W - 660}px, ${-520 * G.s}px)` : `translate(${W - 660}px, ${900 * G.s}px)`; });
    if (sc.layout === 1) {
      // Texte sous le média, au-dessus de la zone des boutons des réseaux. En paysage : colonne de texte.
      let tx, area;
      if (G.cols) ({ tx, area } = region(root, sc, 84, 300));
      else {
        tx = textBlock(root, sc, "low", 84, 300);
        const bottom = tx.box ? H - G.low - tx.box.offsetHeight - 50 : G.bottom;
        area = { x: G.ax, y: G.top, w: G.aw, h: bottom - G.top };
      }
      const { c, img } = card(root, sc.m1, area);
      medias.push(media(sc.m1, [img]));
      return (t, d, first) => {
        back0(t, first);
        c.style.transform = `translateY(${(1 - (first ? 1 : back(t / 0.6))) * -420}px) scale(${0.97 + 0.03 * (t / d)})`;
        tx.update(t, first, d);
      };
    }
    if (sc.layout === 2) {
      // Cadre penché qui arrive par le côté.
      const { tx, area } = region(root, sc, 84, 270, 80, 250);
      const { c, img } = card(root, sc.m1, { x: area.x + 60, y: area.y, w: area.w - 60, h: area.h - 40 });
      medias.push(media(sc.m1, [img]));
      return (t, d, first) => {
        const k = first ? 1 : back(t / 0.6);
        back0(t, first);
        c.style.transform = `translateX(${(1 - k) * 900}px) rotate(${-5 + 2 * (t / d)}deg)`;
        tx.update(t, first, d);
      };
    }
    const { tx, area } = region(root, sc, size, 270);
    const { c, img } = card(root, sc.m1, area);
    medias.push(media(sc.m1, [img]));
    return (t, d, first) => {
      const k = first ? 1 : back(t / 0.6);
      back0(t, first);
      if (POSE[spec.style]) c.style.transform = `translateY(${(1 - k) * 420}px) ${POSE[spec.style] === "none" ? "" : POSE[spec.style]} scale(${0.97 + 0.03 * (t / d)})`;
      else c.style.transform = `perspective(2200px) translateY(${(1 - k) * 420}px) rotateY(${-9 + 11 * inOut(t / d)}deg) scale(${0.97 + 0.03 * (t / d)})`;
      tx.update(t, first, d);
    };
  },
  zoom(root, sc, medias) {
    const back0 = decor(root);
    const { tx, area } = region(root, sc, 84, 270);
    const { c, img } = card(root, sc.m1, area);
    medias.push(media(sc.m1, [img]));
    img.style.transformOrigin = `${sc.focus_x * 100}% ${sc.focus_y * 100}%`;
    return (t, d, first) => {
      back0(t, first);
      c.style.transform = `translateY(${(1 - (first ? 1 : out(t / 0.5))) * 300}px)`;
      img.style.transform = `scale(${1 + (sc.zoom - 1) * inOut((t - 0.5) / Math.max(0.6, d * 0.5))})`;
      tx.update(t, first, d);
    };
  },
  plein(root, sc, medias) {
    const ratio = sc.m1.w / sc.m1.h;
    // « bande » : le texte a sa propre bande en haut et la vidéo, réduite, passe dessous sans rien cacher.
    const band = sc.place === "bande" && !!(sc.text || sc.sub);
    const cover = !band && (sc.fit === "remplir" || (sc.fit === "auto" && ratio <= 0.8));
    const imgs = [];
    if (!cover) imgs.push(el("backdrop", root, "img"));
    const im = el(`fill ${cover ? "" : "contain"}`, root, "img");
    im.style.objectPosition = cover ? `${sc.focus_x * 100}% ${sc.focus_y * 100}%` : "50% 42%";
    imgs.push(im);
    medias.push(media(sc.m1, imgs));
    const high = sc.place !== "bas";
    if ((sc.text || sc.sub) && !band) el(`shade ${high ? "head" : "foot"}`, root);
    if (themed()) el("edge", root);
    const tx = textBlock(root, sc, `${high ? "top" : "low"} over`, high ? 84 : 92, high ? 290 : 330);
    if (band && tx.box) {
      const y = Math.min(Math.round(H * 0.45), tx.box.offsetTop + tx.box.offsetHeight + Math.round(40 * G.hk));
      Object.assign(im.style, { top: `${y}px`, height: `${H - y}px`, objectPosition: "50% 50%" });
    }
    const still = sc.m1.kind === "image";
    return (t, d, first) => {
      if (still) im.style.transform = `scale(${1 + 0.06 * (t / d)})`;   // une vidéo bouge déjà toute seule
      tx.update(t, first, d);
    };
  },
  duo(root, sc, medias) {
    const back0 = decor(root);
    const { tx, area } = region(root, sc, 84, 270, 60, 240), top = area.y;
    // Dès qu'un média est en paysage, les deux vont l'un sous l'autre : côte à côte, il serait minuscule.
    // Sauf si la zone est elle-même large (paysage sans titre).
    const land = [sc.m1, sc.m2].map((m) => m.w > m.h), wide = (land[0] || land[1]) && area.h > area.w * 0.75;
    const h = wide ? area.h : area.h - 80;
    const share = land[0] === land[1] ? 0.5 : land[0] ? 0.38 : 0.62, half = (area.w + 50) / 2;
    const areas = wide
      ? [{ x: area.x, y: top, w: area.w - 10, h: h * share - 25 }, { x: area.x, y: top + h * share + 25, w: area.w - 10, h: h * (1 - share) - 25 }]
      : [{ x: area.x - 10, y: top, w: half, h }, { x: area.x + half + 10, y: top + 70, w: half, h }];
    const cards = [sc.m1, sc.m2].map((m, i) => {
      const r = card(root, m, areas[i]);
      medias.push(media(m, [r.img]));
      return r.c;
    });
    return (t, d, first) => {
      back0(t, first);
      cards.forEach((c, i) => {
        const k = first ? 1 : back((t - i * 0.14) / 0.6), dir = i ? 1 : -1;
        c.style.transform = `translate(${dir * (1 - k) * 560}px, ${-dir * 14 * (t / d)}px) rotate(${dir * (wide ? 1 : 2.5) * (TILT[spec.style] ?? 1)}deg)`;
      });
      tx.update(t, first, d);
    };
  },
  fin(root, sc, medias) {
    const back0 = decor(root, () => { el("blob", root).style.transform = `translate(90px, ${500 * G.s}px)`; });
    const box = el(`end${sc.layout ? ` end${sc.layout}` : ""}`, root);
    let logo;
    if (spec.logo) {
      logo = el("logo", box, "img");
      medias.push(media({ kind: "image", url: spec.logo }, [logo]));
    } else {
      logo = el("logo letter", box);
      logo.textContent = (Array.from(spec.name)[0] || "?").toUpperCase();
    }
    const name = el("name", box), cta = el("cta", box);
    name.textContent = spec.name;
    cta.textContent = sc.text || "Téléchargez l'appli";
    if (themed() || sc.layout) {      // nom ou bouton très long : l'écran de fin reste dans la zone visible
      for (const [e, max] of [[name, 330], [cta, 200]]) {
        let size = parseFloat(getComputedStyle(e).fontSize);
        while (size > 40 && (e.offsetHeight > max || e.scrollWidth > e.clientWidth)) { size -= 4; e.style.fontSize = `${size}px`; }
      }
    }
    const parts = [logo, name, cta];
    if (sc.sub) { const s = el("", box); s.style.fontSize = "42px"; s.textContent = sc.sub; parts.push(s); }
    let ring;
    if (sc.layout === 2) {      // grand logo entouré d'un anneau qui tourne
      const halo = el("halo", null);
      box.prepend(halo);
      ring = el("ring", halo);
      halo.appendChild(logo);
      parts[0] = halo;
    }
    return (t, d, first) => { back0(t, first); if (ring) ring.style.transform = `rotate(${t * 40}deg) scale(${first ? 1 : out(t / 0.6)})`; parts.forEach((p, i) => {
      const k = first ? 1 : clamp((t - 0.1 - i * 0.13) / 0.45);
      const pulse = p === cta ? 1 + 0.025 * Math.sin(Math.max(0, t - 0.9) * 5) : 1;
      p.style.opacity = String(clamp(k * 2));
      p.style.transform = `scale(${(0.7 + 0.3 * back(k)) * pulse})`;
    }); };
  },

  // --- Étape 2 : nouvelles scènes
  defile(root, sc, medias) {
    const back0 = decor(root);
    const { tx, area } = region(root, sc, 84, 270), top = area.y;
    const m = sc.m1, fw = Math.min(760, area.w), fh = Math.min(area.h, 1400);
    const c = el("card phone scroll", root);
    Object.assign(c.style, { width: `${fw}px`, height: `${fh}px`, left: `${G.cols ? area.x + (area.w - fw) / 2 : (W - fw) / 2}px`, top: `${top}px` });
    const screen = el("screen", c), img = el("", screen, "img");
    medias.push(media(m, [img]));
    const ih = screen.clientWidth * m.h / m.w, travel = Math.max(0, ih - screen.clientHeight);
    if (spec.style === "papier" && !spec.look?.frame || spec.look?.frame === "photo") el("tape", c);
    return (t, d, first) => {
      back0(t, first);
      c.style.transform = `translateY(${(1 - (first ? 1 : back(t / 0.6))) * 420}px)`;
      // Pause au début et à la fin pour qu'on lise le haut et le bas de la capture.
      img.style.transform = travel ? `translateY(${-travel * inOut((t - 0.6) / Math.max(0.8, d - 1.2))}px)` : `scale(${1 + 0.05 * (t / d)})`;
      tx.update(t, first, d);
    };
  },
  mosaique(root, sc, medias) {
    const back0 = decor(root);
    const { tx, area } = region(root, sc, 84, 270), top = area.y;
    const list = [sc.m1, sc.m2, sc.m3, sc.m4].filter(Boolean), g = 24, x0 = area.x, w = G.cols ? area.w : area.w + 60, h = area.h;
    const half = (w - g) / 2, hh = (h - g) / 2;
    const cells = list.length === 2 ? [[x0, top, w, hh], [x0, top + hh + g, w, hh]]
      : list.length === 3 ? [[x0, top, w, hh], [x0, top + hh + g, half, hh], [x0 + half + g, top + hh + g, half, hh]]
      : [[x0, top, half, hh], [x0 + half + g, top, half, hh], [x0, top + hh + g, half, hh], [x0 + half + g, top + hh + g, half, hh]];
    const tiles = list.map((m, i) => {
      const c = el("card tile", root), [x, y, cw, ch] = cells[i];
      Object.assign(c.style, { left: `${x}px`, top: `${y}px`, width: `${cw}px`, height: `${ch}px` });
      const img = el("", c, "img");
      medias.push(media(m, [img]));
      return c;
    });
    const step = Math.min(0.35, (sc.duration - 0.8) / Math.max(1, tiles.length));
    return (t, d, first) => {
      back0(t, first);
      tiles.forEach((c, i) => {
        const k = first ? 1 : back((t - 0.1 - i * step) / 0.45);
        c.style.opacity = String(first ? 1 : clamp(k * 3));
        c.style.transform = `scale(${0.6 + 0.4 * k}) rotate(${(1 - k) * (i % 2 ? 6 : -6)}deg)`;
      });
      tx.update(t, first, d);
    };
  },
  avant_apres(root, sc, medias) {
    const back0 = decor(root);
    const { tx, area } = region(root, sc, 84, 270), m = sc.m1;
    const k0 = Math.min(area.w / m.w, area.h / m.h), w = m.w * k0, h = m.h * k0;
    const c = el("card wide compare", root);
    Object.assign(c.style, { width: `${w}px`, height: `${h}px`, left: `${area.x + (area.w - w) / 2}px`, top: `${area.y + (area.h - h) / 2}px` });
    const after = el("", c, "img"), before = el("before", c, "img"), line = el("split", c);
    medias.push(media(sc.m2, [after]), media(m, [before]));
    const tags = [[sc.label, "l"], [sc.label2, "r"]].filter(([x]) => x).map(([x, side]) => { const e = el(`tag ${side}`, c); e.textContent = x; return [e, side]; });
    return (t, d, first) => {
      back0(t, first);
      c.style.transform = `translateY(${(1 - (first ? 1 : out(t / 0.5))) * 300}px)`;
      // Le rideau découvre « après » de droite à gauche, au milieu de la scène.
      const k = inOut((t - d * 0.3) / Math.max(0.6, d * 0.45)), x = (1 - k) * 100;
      before.style.clipPath = `inset(0 ${100 - x}% 0 0)`;
      line.style.left = `${x}%`;
      line.style.opacity = k > 0 && k < 1 ? "1" : "0";
      tags.forEach(([e, side]) => { e.style.opacity = String(side === "l" ? clamp((x - 20) / 20) : clamp((80 - x) / 20)); });
      tx.update(t, first, d);
    };
  },
  liste(root, sc) {
    const back0 = decor(root, () => { el("blob", root).style.transform = `translate(${W - 580}px, ${1100 * G.s}px)`; });
    const { tx, area } = region(root, sc, 96, 300, 70, 260), top = area.y, bottom = G.cols && tx.box ? G.bottom : G.listBottom;
    const box = el("items", root);
    Object.assign(box.style, { top: `${top}px`, height: `${bottom - top}px` });
    if (G.cols) Object.assign(box.style, { left: `${area.x + 20}px`, width: `${area.w - 20}px` });
    const rows = sc.items.map((x, i) => {
      const r = el("item", box), b = display(el("bullet", r)), l = display(el("", r, "span"));
      b.textContent = sc.layout === 1 ? "✓" : String(i + 1);
      l.textContent = x;
      return r;
    });
    let size = 84 * G.k * (SIZE[opt("font")] || 1);
    box.style.fontSize = `${size}px`;
    const used = () => rows.reduce((h, r) => h + r.offsetHeight, 0) * 1.25;
    while (size > 36 && (used() > bottom - top || box.scrollWidth > box.clientWidth)) { size -= 4; box.style.fontSize = `${size}px`; }
    const step = Math.min(0.7, (sc.duration - 1) / Math.max(1, rows.length));
    return (t, d, first) => {
      back0(t, first);
      tx.update(t, first, d);
      rows.forEach((r, i) => {
        const k = first ? 1 : out((t - 0.4 - i * step) / 0.35);
        r.style.opacity = String(k);
        r.style.transform = `translateX(${(1 - k) * -120}px)`;
      });
    };
  },
  compte(root, sc, medias) {
    let im = null;
    if (sc.m1) {
      im = el("fill", root, "img");
      medias.push(media(sc.m1, [im]));
      el("shade all", root);
    }
    // Avec un média : le fond du thème le cache pendant le compte, puis s'efface.
    const cover = im ? el("cover", root) : null;
    const back0 = decor(cover || root);
    const ring = el("count-ring", root), num = display(el("count", root));
    const tx = textBlock(root, sc, im ? "mid boxed" : "mid", im ? 112 : 128, im ? 900 : 1000);
    const beat = Math.min(0.6, sc.duration * 0.2);
    return (t, d, first) => {
      back0(t, first);
      const n = Math.floor(t / beat), k = (t % beat) / beat, done = n >= 3;
      num.style.display = ring.style.display = done ? "none" : "";
      if (!done) {
        num.textContent = String(3 - n);
        num.style.transform = `scale(${0.6 + 0.5 * back(k / 0.6)})`;
        num.style.opacity = String(1 - clamp((k - 0.75) / 0.25));
        ring.style.background = `conic-gradient(var(--accent) ${k * 360}deg, transparent 0)`;
      }
      const r = done ? out((t - 3 * beat) / 0.35) : 0;
      if (cover) cover.style.opacity = String(1 - r);
      if (tx.box) tx.box.style.visibility = done ? "visible" : "hidden";
      if (im) im.style.transform = `scale(${1.15 - 0.15 * r})`;
      tx.update(Math.max(0, t - 3 * beat), false, d - 3 * beat);
    };
  },
  pointe(root, sc, medias) {
    const back0 = decor(root);
    const { tx, area } = region(root, sc, 84, 270);
    const { c, img } = card(root, sc.m1, area);
    medias.push(media(sc.m1, [img]));
    img.style.transformOrigin = `${sc.focus_x * 100}% ${sc.focus_y * 100}%`;
    const px = parseFloat(c.style.left) + parseFloat(c.style.width) * sc.focus_x,
      py = parseFloat(c.style.top) + parseFloat(c.style.height) * sc.focus_y;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "mark");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    root.appendChild(svg);
    if (sc.mark === "fleche") {
      // La flèche vient du côté le plus libre et s'arrête juste avant le point.
      const dx = px < W / 2 ? 1 : -1, dy = py < H / 2 ? 1 : -1;
      const sx = px + dx * 330, sy = py + dy * 360, ex = px + dx * 60, ey = py + dy * 60;
      const a = Math.atan2(ey - sy, ex - sx), h = 70;
      svg.innerHTML = `<path class="line" d="M${sx} ${sy} Q${sx} ${ey} ${ex} ${ey}"/>`
        + `<path class="head" d="M${ex} ${ey} l${-h * Math.cos(a - 0.5)} ${-h * Math.sin(a - 0.5)} M${ex} ${ey} l${-h * Math.cos(a + 0.5)} ${-h * Math.sin(a + 0.5)}"/>`;
    } else {
      svg.innerHTML = `<ellipse class="line" cx="${px}" cy="${py}" rx="130" ry="110" transform="rotate(-8 ${px} ${py})"/>`;
    }
    const path = svg.querySelector(".line");
    const head = svg.querySelector(".head"), len = path.getTotalLength();
    path.style.strokeDasharray = `${len}`;
    return (t, d, first) => {
      back0(t, first);
      const ready = first ? 1 : out(t / 0.5);
      c.style.transform = `translateY(${(1 - ready) * 300}px)`;
      svg.style.transform = `translateY(${(1 - ready) * 300}px)`;
      const k = first ? 1 : inOut((t - 0.5) / 0.6);
      path.style.strokeDashoffset = String(len * (1 - k));
      if (head) head.style.opacity = String(k > 0.95 ? 1 : 0);
      img.style.transform = `scale(${1 + 0.12 * inOut((t - 0.9) / Math.max(0.6, d - 1))})`;
      tx.update(t, first, d);
    };
  },
  avis(root, sc) {
    const back0 = decor(root, () => { el("blob", root).style.transform = `translate(-300px, ${1200 * G.s}px)`; });
    const box = el(`quote${sc.layout === 1 ? " q1" : ""}`, root), mark = display(el("qmark", box));
    mark.textContent = "“";
    const body = el("txt qtext", box);
    const ws = words(body, sc.text, Math.round(92 * G.k * (SIZE[opt("font")] || 1)));
    const stars = [];
    if (sc.stars) {
      const row = el("stars", box);
      for (let i = 0; i < 5; i++) {
        const st = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        st.setAttribute("viewBox", "0 0 24 24");
        st.innerHTML = `<path d="M12 2l2.9 6.6 7.1.6-5.4 4.7 1.6 7L12 17.3 5.8 21l1.6-7L2 9.2l7.1-.6z"/>`;
        st.classList.add(i < sc.stars ? "on" : "off");
        row.appendChild(st);
        stars.push(st);
      }
    }
    let who = null;
    if (sc.sub) { who = el("who", box); who.textContent = `— ${sc.sub}`; }
    shrink(body, 760 * G.hk);
    return (t, d, first) => {
      back0(t, first);
      mark.style.transform = `scale(${first ? 1 : back(t / 0.5)})`;
      ws.forEach((w, i) => { const k = first ? 1 : clamp((t - 0.2 - i * 0.05) / 0.3); w.style.opacity = String(k); });
      stars.forEach((s, i) => { s.style.transform = `scale(${first ? 1 : back((t - 0.5 - i * 0.1) / 0.35)})`; });
      if (who) who.style.opacity = String(first ? 1 : clamp((t - 0.8) / 0.4));
    };
  },
  chiffre(root, sc) {
    const back0 = decor(root, () => { el("blob", root).style.transform = `translate(${W - 780}px, ${300 * G.s}px)`; });
    const box = el(`figure${sc.layout === 1 ? " f1" : ""}`, root), num = display(el("big", box));
    let lab = null;
    if (sc.sub) { lab = el("label", box); lab.textContent = sc.sub; }
    num.textContent = sc.text;
    let size = 300 * G.k * (SIZE[opt("font")] || 1);
    num.style.fontSize = `${size}px`;
    while (size > 60 && num.scrollWidth > num.clientWidth) { size -= 10; num.style.fontSize = `${size}px`; }
    num.style.minWidth = `${num.offsetWidth}px`;
    // Le nombre compte jusqu'à sa valeur, puis le texte saisi s'affiche tel quel.
    const m = sc.text.match(/^(\D*?)(\d[\d\s  .,']*\d|\d)(.*)$/s);
    let count = null;
    if (m) {
      const raw = m[2], dec = raw.match(/[.,](\d{1,2})$/), body = dec ? raw.slice(0, -dec[0].length) : raw;
      const sep = (body.match(/[\s  .,']/) || [""])[0], places = dec ? dec[1].length : 0;
      const value = parseFloat(body.replace(/[^\d]/g, "") + (dec ? `.${dec[1]}` : ""));
      const fmt = (v) => {
        const [i, f] = v.toFixed(places).split(".");
        return m[1] + i.replace(/\B(?=(\d{3})+(?!\d))/g, sep) + (f ? dec[0][0] + f : "") + m[3];
      };
      if (Number.isFinite(value)) count = (k) => (k >= 1 ? sc.text : fmt(value * k));
    }
    return (t, d, first) => {
      back0(t, first);
      const k = first ? 1 : out((t - 0.15) / Math.min(1.4, d * 0.55));
      num.textContent = count ? count(k) : sc.text;
      num.style.transform = `scale(${first ? 1 : 0.8 + 0.2 * back(t / 0.5)})`;
      if (lab) lab.style.opacity = String(first ? 1 : clamp((t - 0.6) / 0.4));
    };
  },
};

// Police envoyée par l'utilisateur : chargée une fois par adresse. Si elle est illisible, Inter la remplace et le
// problème est signalé (le rendu s'arrête avec un message, l'aperçu l'affiche).
const ownFonts = {};
async function ownFont(url) {
  if (!(url in ownFonts)) {
    ownFonts[url] = (async () => {
      const name = `Perso${Object.keys(ownFonts).length}`;
      const f = new FontFace(name, `url("${url}")`, { weight: "100 900" });
      await f.load();
      document.fonts.add(f);
      return name;
    })().catch(() => "");
  }
  return ownFonts[url];
}

window.init = async (s) => {
  spec = s;
  scenes = []; total = 0; loads = []; problems = [];      // l'aperçu appelle init plusieurs fois
  await Promise.all([document.fonts.load("700 80px Inter"), document.fonts.load("400 40px Inter")]);
  G = { ...(FORMATS[s.look?.format] || FORMATS.vertical) };
  W = G.W; H = G.H;
  const c = rgb(s.color), st = document.getElementById("stage");
  st.replaceChildren();
  st.removeAttribute("style");
  Object.assign(document.body.style, { width: `${W}px`, height: `${H}px` });
  // Logo pendant la vidéo : il prend place au-dessus du contenu, qui descend d'autant.
  const badge = s.look?.badge && s.logo ? s.look.badge : "";
  if (badge) {
    const off = G.badge + (G.cols ? 24 : 30);
    if (G.midTop < G.top + off) { G.midH -= G.top + off - G.midTop; G.midTop = G.top + off; }
    if (G.quoteTop < G.top + off) { G.quoteH -= G.top + off - G.quoteTop; G.quoteTop = G.top + off; }
    G.badgeTop = G.top;
    G.top += off;
  }
  if (s.look?.font === "perso") {
    const family = s.look.font_url ? await ownFont(s.look.font_url) : "";
    if (!family) problems.push("votre police n'a pas pu être lue : envoyez-la à nouveau, ou choisissez-en une autre");
    FONT.perso = [family || "Inter", 400];
    st.style.setProperty("--perso", `"${family || "Inter"}"`);
  }
  st.className = [themed() ? "th" : "", s.style, custom() ? "custom" : "", s.look?.color2 ? "two" : "", s.look?.font ? `f-${s.look.font}` : "",
    s.look?.frame ? `fr-${s.look.frame}` : "", G.W === 1080 && G.H === 1920 ? "" : `fmt ${s.look.format}`].filter(Boolean).join(" ");
  const [family, ...weights] = FONT[opt("font")] || ["Inter", 700];
  const sample = `Aé${s.name}${s.scenes.map((x) => x.text + x.sub).join("")}`;      // charge aussi les lettres accentuées
  await Promise.all(weights.map((w) => document.fonts.load(`${w} 80px "${family}"`, sample)));
  const lite = lum(c) < 0.3 ? mix(c, [255, 255, 255], 0.5) : c;
  const vars = { c: css(c), c1: css(mix(c, [255, 255, 255], 0.08)), c2: css(mix(c, [0, 0, 0], 0.3)), on: css(ink(c)),
    lite: css(lite), glow: css(mix(c, [10, 10, 18], 0.3)),
    onaccent: css(s.style === "punch" ? (lum(ink(c)) > 0.5 ? mix(c, [0, 0, 0], lum(c) > 0.18 ? 0.35 : 0) : [255, 255, 255]) : ink(s.style === "neon" ? lite : c)) };
  const colors = palette(c, s.look?.color2 ? rgb(s.look.color2) : null);
  vars.extra = css(colors.second);
  if (themed() || custom()) { if (themed()) delete vars.onaccent; Object.entries(colors).forEach(([k, v]) => { vars[k] = css(v); }); }
  Object.entries(vars).forEach(([k, v]) => st.style.setProperty(`--${k}`, v));
  // Mesures du format pour la feuille de style (en vertical, ce sont les valeurs d'origine).
  for (const k of ["W", "H", "side", "tw", "top", "midTop", "midH", "low", "deco", "rule", "bar", "countY", "quoteTop", "quoteH", "badge"]) st.style.setProperty(`--${k}`, `${G[k]}px`);
  st.style.setProperty("--k", String(G.k));
  st.style.setProperty("--s", String(G.s));
  st.style.setProperty("--cw", `${(G.cols || 0) - G.side - 60}px`);
  if (custom()) {
    const { bg, ink: text, solid } = backdrop(c, colors.second);
    Object.entries({ bg, ink: css(text), accent: css(text), onaccent: css(solid) }).forEach(([k, v]) => st.style.setProperty(`--${k}`, v));
  }
  for (const sc of s.scenes) {
    const root = el("scene", st), medias = [];
    const draw = BUILD[sc.type](root, sc, medias);
    if (badge && sc.type !== "fin") {      // l'écran de fin montre déjà le logo
      const b = el(`badge ${badge}`, root, "img");
      b.style.top = `${G.badgeTop}px`;
      medias.push(media({ kind: "image", url: s.logo }, [b]));
    }
    for (const m of medias) await m.load();
    scenes.push({ root, medias, draw, start: total, d: sc.duration });
    total += sc.duration;
  }
  await Promise.all(loads);
  return total;
};
window.problems = () => problems;

// Le rythme accélère ou ralentit les mouvements, pas la durée des scènes. « Calme » laisse finir le texte des scènes courtes.
function draw(x, t, first) {
  const speed = spec.look?.pace === "calme" ? Math.max(PACE.calme, Math.min(1, 1.2 / x.d)) : PACE[spec.look?.pace] || 1;
  x.draw(t * speed, x.d * speed, first);
}

// Aperçu dans Tamtam : toutes les scènes côte à côte, chacune vers sa fin. Renvoie leur nombre.
window.sheet = async (s) => {
  await window.init(s);
  const st = document.getElementById("stage");
  st.style.width = document.body.style.width = `${scenes.length * W}px`;
  scenes.forEach((x, i) => {
    Object.assign(x.root.style, { left: `${i * W}px`, right: "auto", display: "block" });
    draw(x, x.d * 0.8, i === 0);
  });
  return scenes.length;
};

window.seek = async (t) => {
  for (let i = 0; i < scenes.length; i++) {
    const x = scenes[i], local = t - x.start, last = i === scenes.length - 1;
    // La scène qui se termine reste dessous pendant que la suivante arrive.
    const on = local >= -1e-6 && (last || local < x.d + spec.tail);
    x.root.style.display = on ? "block" : "none";
    if (!on) continue;
    for (const m of x.medias) await m.update(local);
    draw(x, Math.max(0, local), i === 0);
    const transition = TRANSITION[opt("transition")];
    const k = i === 0 ? 1 : out(local / (spec.tail * (spec.look?.pace === "rapide" ? 0.6 : 1)));
    if (transition) {
      Object.assign(x.root.style, { transform: "none", opacity: "1", clipPath: "none", filter: "none" });
      if (k < 1) transition(x.root.style, k);
    } else if (spec.style === "punch") x.root.style.transform = k < 1 ? `translateY(${(1 - k) * H}px)` : "none";
    else {
      x.root.style.opacity = String(k);
      x.root.style.transform = k < 1 ? `scale(${1 + (1 - k) * (spec.style === "neon" ? 0.12 : 0.04)})` : "none";
    }
  }
};
