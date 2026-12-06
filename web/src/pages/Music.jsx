import React, { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { Chip, Dialog, Icon, Loading, useLoad, useRun } from "../ui.jsx";

// Bibliothèque de musiques des vidéos promo, commune à tous les projets.

const EMPTY = { title: "", author: "", license: "", source_url: "", mood: "", description: "", rights: false };
export const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function Track({ t, lib, onChange }) {
  const run = useRun();
  const [edit, setEdit] = useState(null);
  const save = async () => { if (await run(() => api.patch(`/music/${t.id}`, edit), "Morceau modifié")) { setEdit(null); onChange(); } };
  const remove = async () => {
    if (!window.confirm(`Supprimer « ${t.title} » ? Les vidéos déjà fabriquées gardent leur musique.`)) return;
    if (await run(() => api.del(`/music/${t.id}`), "Morceau supprimé")) onChange();
  };
  return (
    <div className="card stack music-track" style={{ gap: 8 }} data-music={t.id}>
      <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
        <span style={{ minWidth: 0, overflowWrap: "anywhere" }}><b>{t.title}</b>{t.author && ` · ${t.author}`} <span className="small muted">{mmss(t.duration_s)}</span></span>
        <span className="row" style={{ gap: 6 }}><Chip tone="info">{lib.moods[t.mood]}</Chip><Chip>{t.license_label}</Chip></span>
      </div>
      {t.description && !edit && <span className="small muted">{t.description}</span>}
      <audio controls preload="none" src={t.url} style={{ width: "100%" }} />
      {edit && <>
        <input className="input" aria-label="Titre" maxLength={120} value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} />
        <select className="select" aria-label="Ambiance" value={edit.mood} onChange={(e) => setEdit({ ...edit, mood: e.target.value })}>
          {Object.entries(lib.moods).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <input className="input" aria-label="Description" maxLength={300} value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} placeholder="Description pour Claude" />
      </>}
      <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
        {t.source_url && <a className="btn small ghost" href={t.source_url} target="_blank" rel="noreferrer"><Icon name="link" size={14} />Page du morceau</a>}
        {t.can_edit && (edit ? <>
          <button type="button" className="btn small" onClick={() => setEdit(null)}>Annuler</button>
          <button type="button" className="btn small primary" disabled={!edit.title.trim()} onClick={save}>Enregistrer</button>
        </> : <>
          <button type="button" className="btn small" onClick={() => setEdit({ title: t.title, mood: t.mood, description: t.description })}>Modifier</button>
          <button type="button" className="btn small ghost" aria-label={`Supprimer ${t.title}`} onClick={remove}><Icon name="trash" size={14} /></button>
        </>)}
      </div>
    </div>
  );
}

function Draft({ d, lib, onKept, onGone }) {
  const run = useRun();
  const [title, setTitle] = useState(d.title);
  const [busy, setBusy] = useState(false);
  const act = async (fn, msg, then) => {
    setBusy(true);
    const r = await run(fn, msg);
    if (r) then(); else setBusy(false);
  };
  return (
    <div className="card stack music-draft" style={{ gap: 8 }} data-draft={d.id}>
      <div className="row" style={{ gap: 8 }}>
        <input className="input" style={{ flex: "1 1 160px", minWidth: 0 }} aria-label="Titre de la proposition" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
        <Chip tone="info">{lib.moods[d.mood]}</Chip><span className="small muted">{mmss(d.duration_s)}</span>
      </div>
      {d.description && <span className="small muted">{d.description}</span>}
      <audio controls preload="none" src={d.url} style={{ width: "100%" }} />
      <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
        <button type="button" className="btn small ghost draft-drop" disabled={busy} onClick={() => act(() => api.del(`/music/drafts/${d.id}`), "Proposition supprimée", onGone)}><Icon name="trash" size={14} />Supprimer</button>
        <button type="button" className="btn small primary draft-keep" disabled={busy || !title.trim()} onClick={() => act(() => api.post(`/music/drafts/${d.id}/keep`, { title }), "Morceau ajouté à vos musiques", onKept)}>Garder</button>
      </div>
    </div>
  );
}

// Composition par Claude. Elle continue sur le serveur si la fenêtre est fermée : on demande où elle en est.
function Compose({ lib, onChange }) {
  const run = useRun();
  const [ai, setAi] = useState(null);
  const [state, setState] = useState(null);
  const [text, setText] = useState("");
  const [mood, setMood] = useState("");
  const [sending, setSending] = useState(false);
  const alive = useRef(true);
  const load = async () => {
    try { const r = await api.get("/music/drafts"); if (alive.current) setState(r); } catch { /* nouvel essai au prochain passage */ }
  };
  useEffect(() => {
    alive.current = true;
    load();
    api.get("/ai/status").then((r) => alive.current && setAi(r)).catch(() => {});
    return () => { alive.current = false; };
  }, []);
  const running = !!state?.job.running;
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [running]);
  const start = async () => {
    setSending(true);
    const job = await run(() => api.post("/music/compose", { request: text, mood }));
    if (job) setState((s) => ({ drafts: [], max: 12, ...s, job }));
    setSending(false);
  };
  const { job, drafts } = state || { job: {}, drafts: [] };
  return (
    <div className="card stack" style={{ background: "var(--sunk)", boxShadow: "none" }}>
      <span className="label">Composer avec Claude</span>
      <label className="field">La musique que vous voulez
        <textarea id="compo-text" className="textarea" style={{ minHeight: 56 }} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} placeholder="« rapide et joyeuse, pour un jeu de cartes entre amis »" /></label>
      <label className="field">Ambiance
        <select id="compo-mood" className="select" value={mood} onChange={(e) => setMood(e.target.value)}><option value="">Au choix de Claude</option>
          {Object.entries(lib.moods).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      <span className="small muted">{ai && !ai.enabled ? "Claude n'est pas configuré (Administration). "
        : "Claude écrit 3 morceaux instrumentaux, joués par le synthétiseur de Tamtam : ni voix, ni vrais instruments. Une demande compte comme une rédaction. "}
        Claude n'entend pas le résultat : écoutez-le avant de le garder. Décrivez une ambiance, pas une chanson ni un artiste.</span>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button type="button" id="compo-start" className="btn primary" disabled={!state || !ai?.enabled || running || sending || !text.trim()} onClick={start}><Icon name="sparkle" size={16} />{running ? "Composition…" : "Composer 3 morceaux"}</button></div>
      {running && <div id="compo-busy" className="notice info small">{job.done ? `${job.done} morceau${job.done > 1 ? "x" : ""} prêt${job.done > 1 ? "s" : ""}, la suite arrive…` : "Claude compose, puis Tamtam joue les morceaux. Cela prend quelques minutes, plus si une vidéo est en cours de fabrication."} Vous pouvez fermer cette fenêtre.</div>}
      {!running && job.error && <div className="notice warn small"><Icon name="alert" size={16} />{job.error}</div>}
      {!running && job.note && <div className="notice info small">{job.note}</div>}
      {drafts.length > 0 && <>
        <span className="label">Propositions à écouter ({drafts.length})</span>
        <span className="small muted">Visibles uniquement par vous. Gardez celles qui vous plaisent : tout le monde pourra alors s'en servir. Au-delà de {state.max}, les plus anciennes sont supprimées.</span>
        {drafts.map((d) => <Draft key={d.id} d={d} lib={lib} onGone={load} onKept={() => { load(); onChange(); }} />)}
      </>}
    </div>
  );
}

export function MusicDialog({ lib, onChange, onClose }) {
  return <Dialog title="Musiques" onClose={onClose}><MusicLibrary lib={lib} onChange={onChange} /></Dialog>;
}

// Page « Musiques » du menu : la même bibliothèque, en pleine page.
export default function MusicPage() {
  const { data, error, reload } = useLoad(() => api.get("/music"), []);
  return (
    <>
      <div className="page-head"><div><h1>Musiques</h1><p>Bibliothèque commune à tous les projets, pour les vidéos promo et les vidéos longues.</p></div></div>
      {!data ? <Loading error={error} /> : <div className="card" style={{ maxWidth: 860 }}><MusicLibrary lib={data} onChange={reload} /></div>}
    </>
  );
}

function MusicLibrary({ lib, onChange }) {
  const run = useRun();
  const [f, setF] = useState(EMPTY);
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef();
  const set = (p) => setF((cur) => ({ ...cur, ...p }));
  const source = lib.needs_source.includes(f.license);
  const ready = file && f.title.trim() && f.license && f.mood && f.rights && (!source || f.source_url.trim()) && (f.license !== "by" || f.author.trim());
  const add = async () => {
    setBusy(true);
    const r = await run(() => api.upload("/music", file, f), "Morceau ajouté");
    setBusy(false);
    if (r) { setF(EMPTY); setFile(null); fileRef.current.value = ""; onChange(); }
  };
  return (
      <div className="stack">
        <p className="small muted" style={{ margin: 0 }}>Ces morceaux servent pour les vidéos de tous les projets. Claude ne les entend pas : il choisit d'après l'ambiance et la description.</p>
        <Compose lib={lib} onChange={onChange} />
        <div className="card stack" style={{ background: "var(--sunk)", boxShadow: "none" }}>
          <span className="label">Ajouter un morceau</span>
          <label className="field">Fichier (MP3, M4A, WAV, OGG ou FLAC, {lib.max_mb} Mo au plus)
            <input ref={fileRef} id="mus-file" className="input" type="file" accept="audio/*,.mp3,.m4a,.wav,.ogg,.flac" onChange={(e) => {
              const x = e.target.files[0] || null;
              setFile(x);
              if (x && !f.title) set({ title: x.name.replace(/\.[^.]+$/, "").slice(0, 120) });
            }} /></label>
          <div className="vid-fields">
            <label className="field">Titre<input id="mus-title" className="input" maxLength={120} value={f.title} onChange={(e) => set({ title: e.target.value })} /></label>
            <label className="field">Ambiance
              <select id="mus-mood" className="select" value={f.mood} onChange={(e) => set({ mood: e.target.value })}><option value="" disabled>Choisir…</option>
                {Object.entries(lib.moods).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            <label className="field">Licence
              <select id="mus-license" className="select" value={f.license} onChange={(e) => set({ license: e.target.value })}><option value="" disabled>Choisir…</option>
                {Object.entries(lib.licenses).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
            <label className="field">Auteur{f.license === "by" ? "" : " (facultatif)"}<input id="mus-author" className="input" maxLength={120} value={f.author} onChange={(e) => set({ author: e.target.value })} /></label>
          </div>
          <label className="field">Page du morceau{source ? ", qui indique sa licence" : " ou preuve de la licence (facultatif)"}
            <input id="mus-source" className="input" type="url" maxLength={500} value={f.source_url} onChange={(e) => set({ source_url: e.target.value })} placeholder="https://" /></label>
          <label className="field">Description pour Claude (facultatif)
            <input id="mus-desc" className="input" maxLength={300} value={f.description} onChange={(e) => set({ description: e.target.value })} placeholder="« rythme rapide, synthé, monte en puissance »" /></label>
          <span className="small muted">Les licences avec « NC » (pas d'usage commercial), « ND » (pas de modification) ou « SA » (partage à l'identique) ne conviennent pas. « Libre de droits » ne suffit pas : lisez la licence du morceau.</span>
          <label className="check small"><input id="mus-rights" type="checkbox" checked={f.rights} onChange={(e) => set({ rights: e.target.checked })} />
            <span>J'ai vérifié que je peux utiliser ce morceau dans des vidéos qui font ma promotion sur les réseaux sociaux.</span></label>
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" id="mus-add" className="btn primary" disabled={busy || !ready} onClick={add}>{busy ? "Envoi et conversion…" : "Ajouter"}</button></div>
        </div>
        {lib.tracks.length === 0 ? <div className="empty small">Aucun morceau pour l'instant.</div>
          : lib.tracks.map((t) => <Track key={t.id} t={t} lib={lib} onChange={onChange} />)}
      </div>
  );
}

const VOLUMES = { 35: "Discret", 70: "Normal", 100: "Fort" };

// Musique d'une vidéo. Chaque changement est enregistré tout de suite, sans toucher au scénario.
export function MusicPicker({ v, lib, onChange }) {
  const run = useRun();
  const [busy, setBusy] = useState(false);
  const m = v.music;
  const track = m && lib.tracks.find((t) => t.id === m.id);
  const [start, setStart] = useState(m?.start ?? 0);
  const save = async (p) => {
    const next = { music_id: m?.id ?? null, volume: m?.volume ?? 70, start: m?.start ?? 0, ...p };
    setBusy(true);
    const r = await run(() => api.put(`/videos/${v.id}/music`, next));
    setBusy(false);
    if (r) { setStart(r.music?.start ?? 0); onChange(r); } else setStart(m?.start ?? 0);
  };
  return (
    <div className="stack vid-music" style={{ gap: 8 }}>
      <div className="vid-fields">
        <label className="field">Musique
          <select className="select vid-song" disabled={busy} value={m ? m.id : ""} onChange={(e) => save({ music_id: e.target.value ? Number(e.target.value) : null, start: 0 })}>
            <option value="">Aucune</option>
            {m && !track && <option value={m.id} disabled>{m.title} (supprimé)</option>}
            {lib.tracks.map((t) => <option key={t.id} value={t.id}>{t.title} · {lib.moods[t.mood]}</option>)}
          </select></label>
        {track && <label className="field">Volume
          <select className="select vid-volume" disabled={busy} value={m.volume} onChange={(e) => save({ volume: Number(e.target.value) })}>
            {!VOLUMES[m.volume] && <option value={m.volume}>{m.volume} %</option>}
            {Object.entries(VOLUMES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select></label>}
        {track && <label className="field">Commencer à (s, sur {Math.floor(track.duration_s)})
          <input className="input vid-start" type="number" min={0} max={Math.floor(track.duration_s)} step={0.5} disabled={busy} value={start}
            onChange={(e) => setStart(e.target.value)}
            onBlur={() => { const s = Math.max(0, Math.min(Number(start) || 0, track.duration_s)); if (s !== m.start) save({ start: s }); }} /></label>}
      </div>
      {m && !track && <div className="notice warn small"><Icon name="alert" size={16} />Ce morceau n'est plus dans la bibliothèque. Choisissez-en un autre, ou « Aucune », avant de refaire la vidéo.</div>}
      {track && <audio key={track.id} controls preload="none" src={track.url} style={{ width: "100%" }} />}
    </div>
  );
}
