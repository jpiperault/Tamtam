import React, { useEffect, useMemo, useRef, useState } from "react";
import { Dialog, Icon } from "../ui.jsx";

// Apparence d'une vidéo : aperçu dessiné par le moteur vidéo dans un cadre, sans attendre la fabrication.

export const EMPTY = { theme: "", color: "", color2: "", font: "", background: "", bg_media: null, frame: "", anim: "", transition: "", pace: "" };
const FIELDS = [["font", "Police"], ["background", "Fond"], ["frame", "Cadre des médias"], ["anim", "Arrivée du texte"], ["transition", "Transition"], ["pace", "Rythme"]];
const NEEDS = ["telephone", "zoom", "plein", "duo", "defile", "mosaique", "avant_apres", "pointe"];
const PAIRS = ["duo", "avant_apres", "mosaique"];
const W = 1080;
const H = 1920;
const num = (x, d) => { const n = Number(x); return Number.isFinite(n) ? n : d; };

// Ce que le moteur attend (comme build_spec dans server/tamtam/video/render.py), avec une image à la place de chaque extrait.
export function previewSpec({ v, scenario, look, project, lib }) {
  const url = (id) => lib.find((m) => m.id === id && m.kind === "image")?.url;
  const shot = (key, start, duration) => {
    const m = v.media[key];
    if (!m) return null;
    const at = Math.min(num(start, 0) + duration * 0.8, Math.max(0, m.duration - 0.2)).toFixed(1);
    const src = m.kind === "video" ? `/api/v1/videos/${v.id}/frames/${key}?at=${at}` : url(m.media_id);
    return src ? { kind: "image", w: m.width, h: m.height, url: src } : null;
  };
  const scenes = scenario.scenes.map((s) => {
    const duration = Math.max(1, Math.min(12, num(s.duration, 2)));
    const x = { ...s, duration, zoom: num(s.zoom, 1.5), focus_x: num(s.focus_x, 0.5), focus_y: num(s.focus_y, 0.5),
      layout: Math.round(num(s.layout, 0)), stars: Math.round(num(s.stars, 0)), items: (s.items || []).map((i) => i.trim()).filter(Boolean).slice(0, 5) };
    const m1 = shot(s.media, s.start, duration);
    const m2 = shot(s.media2, s.start2, duration);
    if (m1 && !["texte", "fin", "liste", "avis", "chiffre"].includes(s.type)) x.m1 = m1;
    if (m2 && PAIRS.includes(s.type)) x.m2 = m2;
    if (s.type === "mosaique") {
      const more = [shot(s.media3, s.start3, duration), shot(s.media4, s.start4, duration)].filter(Boolean);
      const all = [x.m1, x.m2, ...more].filter(Boolean);
      [x.m1, x.m2, x.m3, x.m4] = all;
    }
    if (PAIRS.includes(s.type) && x.m1 && !x.m2) x.type = "telephone";
    if (NEEDS.includes(s.type) && !x.m1) x.type = "texte";
    return x;
  });
  const { theme, color, bg_media: bg, ...rest } = { ...EMPTY, ...look };
  return { name: project.name, color: color || project.color, style: theme || scenario.style, fps: 30, tail: 0.35,
    logo: url(v.logo_id) || "", scenes, look: { ...rest, bg: rest.background === "image" ? url(bg) || "" : "" } };
}

export function ScenePreview({ spec, height = 250, label }) {
  const frame = useRef();
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);
  const [drawn, setDrawn] = useState("");
  const job = useRef({ busy: false, next: null });
  const text = JSON.stringify(spec);
  const scale = height / H;
  const n = spec.scenes.length;
  useEffect(() => {
    if (!ready) return undefined;
    const t = setTimeout(async () => {
      job.current.next = text;
      if (job.current.busy) return;       // un dessin à la fois : seul le dernier changement est gardé
      job.current.busy = true;
      while (job.current.next) {
        const now = job.current.next;
        job.current.next = null;
        try {
          // eslint-disable-next-line no-await-in-loop
          await frame.current.contentWindow.sheet(JSON.parse(now));
          setError(false);
        } catch { setError(true); }
        setDrawn(now);
      }
      job.current.busy = false;
    }, 250);
    return () => clearTimeout(t);
  }, [text, ready]);
  return (
    <div className="look-strip" data-ready={drawn === text && !error}>
      <div style={{ width: n * W * scale, height }}>
        <iframe ref={frame} title={label || "Aperçu des scènes"} src="/scene/index.html" loading="lazy" tabIndex={-1} scrolling="no"
          onLoad={() => setReady(true)} style={{ width: n * W, height: H, transform: `scale(${scale})` }} />
      </div>
      {error && <span className="small muted">Aperçu impossible : un média a peut-être été supprimé.</span>}
    </div>
  );
}

const pick = (list) => list[Math.floor(Math.random() * list.length)];

// Autre thème, avec un ou deux réglages qui vont bien avec lui. Les couleurs et l'image de fond choisies sont gardées.
export function surprise(look, style, { pairs }) {
  const current = look.theme || style;
  const theme = pick(Object.keys(pairs).filter((t) => t !== current));
  const out = { ...EMPTY, color: look.color, color2: look.color2, theme, pace: pick(["", "", "calme", "rapide"]) };
  if (look.background === "image") Object.assign(out, { background: "image", bg_media: look.bg_media });
  Object.keys(pairs[theme]).sort(() => Math.random() - 0.5).slice(0, 1 + Math.floor(Math.random() * 2))
    .forEach((k) => { out[k] = pick(pairs[theme][k]); });
  return out;
}

// Thème tel qu'il est montré dans la comparaison : avec son décor, vos couleurs et votre rythme.
const plain = (look, theme) => ({ ...EMPTY, theme, color: look.color, color2: look.color2, pace: look.pace });

function Compare({ make, look, catalog, onPick, onClose }) {
  return (
    <Dialog title="Comparer les thèmes" onClose={onClose} wide>
      <p className="small muted" style={{ margin: "0 0 12px" }}>Chaque thème est montré avec ses propres réglages, vos couleurs et votre rythme. Si vous en choisissez un, ses réglages remplacent les vôtres (police, fond, cadre, arrivée du texte, transition).</p>
      <div className="look-grid">
        {Object.entries(catalog.themes).map(([k, name]) => {
          const spec = make(plain(look, k));
          const shown = spec.scenes.find((s) => NEEDS.includes(s.type)) || spec.scenes[0];
          const words = spec.scenes.find((s) => s.type === "texte" || s.type === "accroche") || { ...spec.scenes[0], type: "texte" };
          return (
            <button key={k} type="button" className="look-card" data-theme={k} onClick={() => onPick(k)}>
              <ScenePreview spec={{ ...spec, scenes: [words, shown] }} height={230} label={`Aperçu du thème ${name}`} />
              <b className="small">{name}</b>
            </button>
          );
        })}
      </div>
    </Dialog>
  );
}

function Color({ label, value, fallback, onChange, hint }) {
  return (
    <div className="field"><span className="label">{label}</span>
      <span className="row" style={{ gap: 8 }}>
        <input type="color" aria-label={label} value={value || fallback} onChange={(e) => onChange(e.target.value)} />
        {value ? <button type="button" className="btn small ghost" onClick={() => onChange("")}>Automatique</button> : <span className="small muted">{hint}</span>}
      </span></div>
  );
}

export function LookEditor({ v, scenario, look, project, lib, catalog, onChange }) {
  const [compare, setCompare] = useState(false);
  const cur = { ...EMPTY, ...look };
  const make = (l) => previewSpec({ v, scenario, look: l, project, lib });
  const spec = useMemo(() => make(cur), [v, scenario, look, project, lib]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (p) => onChange({ ...cur, ...p });
  const images = lib.filter((m) => m.kind === "image");
  return (
    <div className="stack look-editor" style={{ gap: 10 }}>
      <ScenePreview spec={spec} />
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="btn small look-compare" onClick={() => setCompare(true)}><Icon name="image" size={14} />Comparer les thèmes</button>
        <button type="button" className="btn small look-surprise" onClick={() => onChange(surprise(cur, scenario.style, catalog))}><Icon name="sparkle" size={14} />Surprends-moi</button>
        <button type="button" className="btn small ghost look-reset" onClick={() => onChange({ ...EMPTY, theme: cur.theme })}>Réglages du thème</button>
      </div>
      <div className="vid-fields">
        <label className="field">Thème
          <select className="select look-theme" value={cur.theme || scenario.style} onChange={(e) => set({ theme: e.target.value })}>
            {Object.entries(catalog.themes).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        {FIELDS.map(([k, label]) => (
          <label key={k} className="field">{label}
            <select className={`select look-${k}`} value={cur[k]} onChange={(e) => set({ [k]: e.target.value, ...(k === "background" ? { bg_media: e.target.value === "image" ? images[0]?.id ?? null : null } : {}) })}>
              <option value="">{k === "pace" ? "Normal" : "Selon le thème"}</option>
              {Object.entries(catalog.options[k]).filter(([o]) => o !== "image" || images.length || cur.background === "image").map(([o, l]) => <option key={o} value={o}>{l}</option>)}</select></label>
        ))}
        {cur.background === "image" && <label className="field">Image de fond
          <select className="select look-bg" value={cur.bg_media ?? ""} onChange={(e) => set({ bg_media: Number(e.target.value) })}>
            {!images.some((m) => m.id === cur.bg_media) && <option value="" disabled>À choisir</option>}
            {images.map((m) => <option key={m.id} value={m.id}>{m.filename || `Image ${m.id}`}</option>)}</select></label>}
        <Color label="Couleur principale" value={cur.color} fallback={project.color} hint="Celle du projet" onChange={(color) => set({ color })} />
        <Color label="Seconde couleur" value={cur.color2} fallback="#888888" hint="Selon le thème" onChange={(color2) => set({ color2 })} />
      </div>
      <span className="small muted">Chaque scène est montrée vers sa fin, sans ses mouvements. L'aperçu peut légèrement différer de la vidéo. Tamtam ajuste les couleurs si besoin, pour que les textes restent lisibles.</span>
      {compare && <Compare make={make} look={cur} catalog={catalog} onClose={() => setCompare(false)}
        onPick={(theme) => { onChange(plain(cur, theme)); setCompare(false); }} />}
    </div>
  );
}
