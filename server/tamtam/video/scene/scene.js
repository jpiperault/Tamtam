// Page de rendu : `init(spec)` construit les scènes, puis `seek(t)` affiche exactement l'instant t.
// Aucune animation ne dépend de l'horloge : la vidéo est identique à chaque rendu.
"use strict";
const W = 1080, H = 1920;
let spec, scenes = [], total = 0;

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

function shrink(box, maxH, min = 36) {
  let size = parseFloat(box.style.fontSize);
  const tooBig = () => [...box.children].reduce((h, c) => h + c.offsetHeight, 0) > maxH || box.scrollWidth > box.clientWidth;
  while (size > min && tooBig()) { size -= 4; box.style.fontSize = `${size}px`; }
}

function textBlock(root, sc, cls, size, maxH) {
  if (!sc.text && !sc.sub) return { box: null, update() {} };
  const box = el(`txt ${cls}`, root);
  const ws = words(box, sc.text, size);
  let sub = null;
  if (sc.sub) { sub = el("sub", box); sub.textContent = sc.sub; }
  shrink(box, maxH);
  return {
    box,
    update(t, first) {
      ws.forEach((w, i) => {
        // La toute première image sert souvent de miniature : son texte est visible dès le départ.
        const k = first ? 1 : clamp((t - 0.12 - i * 0.06) / 0.32);
        w.style.opacity = String(clamp(k * 2));
        w.style.transform = first ? `scale(${1 + 0.06 * (1 - out(t / 0.5))})` : `translateY(${(1 - back(k)) * 46}px)`;
      });
      if (sub) sub.style.opacity = String(first ? 0.92 : 0.92 * clamp((t - 0.25 - ws.length * 0.06) / 0.35));
    },
  };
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
  return { c, img: el("", c, "img") };
}

const BUILD = {
  accroche(root, sc, medias) {
    if (sc.m1) {
      // Fond volontairement flou : le texte visible dans le jeu ne se mélange pas à l'accroche.
      const im = el("backdrop soft", root, "img");
      el("shade all", root);
      medias.push(media(sc.m1, [im]));
      const tx = textBlock(root, sc, "mid over", 128, 1000);
      return (t, d, first) => { im.style.transform = `scale(${6.8 + 0.4 * (t / d)}) translate(-10px, -18px)`; tx.update(t, first); };
    }
    return BUILD.texte(root, sc, medias);
  },
  texte(root, sc) {
    const a = el("blob", root), b = el("blob", root);
    const tx = textBlock(root, sc, "mid", 132, 1000);
    return (t, d, first) => {
      a.style.transform = `translate(${-380 + t * 40}px, ${-260 + t * 30}px)`;
      b.style.transform = `translate(${600 - t * 40}px, ${1280 - t * 45}px)`;
      tx.update(t, first);
    };
  },
  telephone(root, sc, medias) {
    el("blob", root).style.transform = "translate(420px, 900px)";
    const tx = textBlock(root, sc, "top", 84, 270);
    const top = tx.box ? 215 + tx.box.offsetHeight + 55 : 230;
    const { c, img } = card(root, sc.m1, { x: 60, y: top, w: 900, h: 1640 - top });
    medias.push(media(sc.m1, [img]));
    return (t, d, first) => {
      const k = first ? 1 : back(t / 0.6);
      c.style.transform = `perspective(2200px) translateY(${(1 - k) * 420}px) rotateY(${-9 + 11 * inOut(t / d)}deg) scale(${0.97 + 0.03 * (t / d)})`;
      tx.update(t, first);
    };
  },
  zoom(root, sc, medias) {
    const tx = textBlock(root, sc, "top", 84, 270);
    const top = tx.box ? 215 + tx.box.offsetHeight + 55 : 230;
    const { c, img } = card(root, sc.m1, { x: 60, y: top, w: 900, h: 1640 - top });
    medias.push(media(sc.m1, [img]));
    img.style.transformOrigin = `${sc.focus_x * 100}% ${sc.focus_y * 100}%`;
    return (t, d, first) => {
      c.style.transform = `translateY(${(1 - (first ? 1 : out(t / 0.5))) * 300}px)`;
      img.style.transform = `scale(${1 + (sc.zoom - 1) * inOut((t - 0.5) / Math.max(0.6, d * 0.5))})`;
      tx.update(t, first);
    };
  },
  plein(root, sc, medias) {
    const ratio = sc.m1.w / sc.m1.h;
    const cover = sc.fit === "remplir" || (sc.fit === "auto" && ratio <= 0.8);
    const imgs = [];
    if (!cover) imgs.push(el("backdrop", root, "img"));
    const im = el(`fill ${cover ? "" : "contain"}`, root, "img");
    im.style.objectPosition = cover ? `${sc.focus_x * 100}% ${sc.focus_y * 100}%` : "50% 42%";
    imgs.push(im);
    medias.push(media(sc.m1, imgs));
    const high = sc.place === "haut";
    if (sc.text || sc.sub) el(`shade ${high ? "head" : "foot"}`, root);
    const tx = textBlock(root, sc, `${high ? "top" : "low"} over`, high ? 84 : 92, high ? 290 : 330);
    const still = sc.m1.kind === "image";
    return (t, d, first) => {
      if (still) im.style.transform = `scale(${1 + 0.06 * (t / d)})`;   // une vidéo bouge déjà toute seule
      tx.update(t, first);
    };
  },
  duo(root, sc, medias) {
    const tx = textBlock(root, sc, "top", 84, 270);
    const top = tx.box ? 215 + tx.box.offsetHeight + 60 : 240;
    // Dès qu'un média est en paysage, les deux vont l'un sous l'autre : côte à côte, il serait minuscule.
    const land = [sc.m1, sc.m2].map((m) => m.w > m.h), wide = land[0] || land[1];
    const h = (wide ? 1640 : 1560) - top;
    const share = land[0] === land[1] ? 0.5 : land[0] ? 0.38 : 0.62;
    const areas = wide
      ? [{ x: 60, y: top, w: 890, h: h * share - 25 }, { x: 60, y: top + h * share + 25, w: 890, h: h * (1 - share) - 25 }]
      : [{ x: 50, y: top, w: 475, h }, { x: 545, y: top + 70, w: 475, h }];
    const cards = [sc.m1, sc.m2].map((m, i) => {
      const r = card(root, m, areas[i]);
      medias.push(media(m, [r.img]));
      return r.c;
    });
    return (t, d, first) => {
      cards.forEach((c, i) => {
        const k = first ? 1 : back((t - i * 0.14) / 0.6), dir = i ? 1 : -1;
        c.style.transform = `translate(${dir * (1 - k) * 560}px, ${-dir * 14 * (t / d)}px) rotate(${dir * (wide ? 1 : 2.5)}deg)`;
      });
      tx.update(t, first);
    };
  },
  fin(root, sc, medias) {
    el("blob", root).style.transform = "translate(90px, 500px)";
    const box = el("end", root);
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
    const parts = [logo, name, cta];
    if (sc.sub) { const s = el("", box); s.style.fontSize = "42px"; s.textContent = sc.sub; parts.push(s); }
    return (t, d, first) => parts.forEach((p, i) => {
      const k = first ? 1 : clamp((t - 0.1 - i * 0.13) / 0.45);
      const pulse = p === cta ? 1 + 0.025 * Math.sin(Math.max(0, t - 0.9) * 5) : 1;
      p.style.opacity = String(clamp(k * 2));
      p.style.transform = `scale(${(0.7 + 0.3 * back(k)) * pulse})`;
    });
  },
};

window.init = async (s) => {
  spec = s;
  await Promise.all([document.fonts.load("700 80px Inter"), document.fonts.load("400 40px Inter")]);
  const c = rgb(s.color), st = document.getElementById("stage");
  st.className = s.style;
  const lite = lum(c) < 0.3 ? mix(c, [255, 255, 255], 0.5) : c;
  const vars = { c: css(c), c1: css(mix(c, [255, 255, 255], 0.08)), c2: css(mix(c, [0, 0, 0], 0.3)), on: css(ink(c)),
    lite: css(lite), glow: css(mix(c, [10, 10, 18], 0.3)),
    onaccent: css(s.style === "punch" ? (lum(ink(c)) > 0.5 ? mix(c, [0, 0, 0], lum(c) > 0.18 ? 0.35 : 0) : [255, 255, 255]) : ink(s.style === "neon" ? lite : c)) };
  Object.entries(vars).forEach(([k, v]) => st.style.setProperty(`--${k}`, v));
  for (const sc of s.scenes) {
    const root = el("scene", st), medias = [];
    const draw = BUILD[sc.type](root, sc, medias);
    for (const m of medias) await m.load();
    scenes.push({ root, medias, draw, start: total, d: sc.duration });
    total += sc.duration;
  }
  return total;
};

window.seek = async (t) => {
  for (let i = 0; i < scenes.length; i++) {
    const x = scenes[i], local = t - x.start, last = i === scenes.length - 1;
    // La scène qui se termine reste dessous pendant que la suivante arrive.
    const on = local >= -1e-6 && (last || local < x.d + spec.tail);
    x.root.style.display = on ? "block" : "none";
    if (!on) continue;
    for (const m of x.medias) await m.update(local);
    x.draw(Math.max(0, local), x.d, i === 0);
    const k = i === 0 ? 1 : out(local / spec.tail);
    if (spec.style === "punch") x.root.style.transform = k < 1 ? `translateY(${(1 - k) * H}px)` : "none";
    else {
      x.root.style.opacity = String(k);
      x.root.style.transform = k < 1 ? `scale(${1 + (1 - k) * (spec.style === "neon" ? 0.12 : 0.04)})` : "none";
    }
  }
};
