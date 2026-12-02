import React, { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { MusicDialog, MusicPicker } from "./Music.jsx";
import { LookEditor } from "./VideoLook.jsx";
import { Chip, Dialog, Icon, Loading, useRun } from "../ui.jsx";

// « Créer une vidéo » : choix des médias, 3 scénarios à relire, fabrication en arrière-plan, ajout au post.

const SCENES = { accroche: "Accroche", telephone: "Média dans un cadre", zoom: "Zoom", plein: "Plein écran", duo: "Deux médias", texte: "Texte seul", fin: "Fin" };
const STATUS = { draft: ["à relire", "neutral"], queued: ["en attente", "info"], rendering: ["en fabrication", "info"], done: ["prête", "ok"], error: ["échec", "bad"] };
const active = (v) => v.status === "queued" || v.status === "rendering";
const seconds = (s) => Math.round(s.scenes.reduce((n, x) => n + (Number(x.duration) || 0), 0) * 10) / 10;

function Pick({ value, onChange, options }) {
  return <select className="select" value={value} onChange={(e) => onChange(e.target.value)}>
    {Object.entries(options).map(([k, label]) => <option key={k} value={k}>{label}</option>)}</select>;
}

function Num({ value, onChange, ...rest }) {
  return <input className="input" type="number" value={value} onChange={(e) => onChange(e.target.value)} {...rest} />;
}

function SceneEditor({ sc, n, count, media, onChange, onMove, onRemove }) {
  const set = (p) => onChange({ ...sc, ...p });
  const names = { "": "Aucun", ...Object.fromEntries(Object.entries(media).map(([k, m]) => [k, `${m.kind === "video" ? "Vidéo" : "Image"} · ${m.name || k}`])) };
  const m = media[sc.media];
  const m2 = media[sc.media2];
  const shows = sc.type !== "texte" && sc.type !== "fin";
  return (
    <div className="vid-scene stack" style={{ gap: 8 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <b className="small">{n + 1}. {SCENES[sc.type]}</b>
        <span className="row" style={{ gap: 4 }}>
          <button type="button" className="btn small ghost" disabled={n === 0} aria-label="Monter la scène" onClick={() => onMove(-1)}>↑</button>
          <button type="button" className="btn small ghost" disabled={n === count - 1} aria-label="Descendre la scène" onClick={() => onMove(1)}>↓</button>
          <button type="button" className="btn small ghost" disabled={count < 2} aria-label="Supprimer la scène" onClick={onRemove}><Icon name="trash" size={14} /></button>
        </span>
      </div>
      <div className="vid-fields">
        <label className="field">Type<Pick value={sc.type} options={SCENES} onChange={(type) => set({ type })} /></label>
        <label className="field">Durée (s)<Num min={1} max={12} step={0.1} value={sc.duration} onChange={(duration) => set({ duration })} /></label>
        <label className="field">{sc.type === "fin" ? "Appel à l'action" : "Texte"}<input className="input vid-text" maxLength={120} value={sc.text} onChange={(e) => set({ text: e.target.value })} /></label>
        <label className="field">Sous-texte<input className="input" maxLength={160} value={sc.sub} onChange={(e) => set({ sub: e.target.value })} /></label>
        {shows && <label className="field">Média<Pick value={sc.media} options={names} onChange={(v) => set({ media: v, start: 0 })} /></label>}
        {shows && m?.kind === "video" && <label className="field">Début de l'extrait (sur {m.duration} s)<Num min={0} max={m.duration} step={0.1} value={sc.start} onChange={(start) => set({ start })} /></label>}
        {sc.type === "duo" && <label className="field">Second média<Pick value={sc.media2} options={names} onChange={(v) => set({ media2: v, start2: 0 })} /></label>}
        {sc.type === "duo" && m2?.kind === "video" && <label className="field">Début du second (sur {m2.duration} s)<Num min={0} max={m2.duration} step={0.1} value={sc.start2} onChange={(start2) => set({ start2 })} /></label>}
        {sc.type === "plein" && <label className="field">Cadrage<Pick value={sc.fit} options={{ auto: "Automatique", remplir: "Remplir l'écran", entier: "Média entier" }} onChange={(fit) => set({ fit })} /></label>}
        {sc.type === "plein" && <label className="field">Position du texte<Pick value={sc.place} options={{ bas: "En bas", haut: "En haut" }} onChange={(place) => set({ place })} /></label>}
        {(sc.type === "plein" || sc.type === "zoom") && <>
          <label className="field">Point important, de gauche (0) à droite (1)<Num min={0} max={1} step={0.05} value={sc.focus_x} onChange={(focus_x) => set({ focus_x })} /></label>
          <label className="field">Point important, de haut (0) en bas (1)<Num min={0} max={1} step={0.05} value={sc.focus_y} onChange={(focus_y) => set({ focus_y })} /></label>
        </>}
        {sc.type === "zoom" && <label className="field">Zoom (1 à 3)<Num min={1} max={3} step={0.1} value={sc.zoom} onChange={(zoom) => set({ zoom })} /></label>}
      </div>
      {shows && m?.has_audio && <label className="check small"><input type="checkbox" checked={sc.sound} onChange={(e) => set({ sound: e.target.checked })} /><span>Garder le son de l'extrait</span></label>}
    </div>
  );
}

const NUMBERS = ["duration", "start", "start2", "focus_x", "focus_y", "zoom"];
const toSend = (s) => ({ ...s, scenes: s.scenes.map((x) => ({ ...x, ...Object.fromEntries(NUMBERS.map((k) => [k, Number(x[k]) || 0])) })) });

function VideoCard({ v, lib, project, files, catalog, added, target, onQueued, onDirty, onChange, onRemoved, onUse }) {
  const run = useRun();
  const [edit, setEdit] = useState(null);      // scénario modifié, pas encore enregistré
  const [look, setLook] = useState(null);      // apparence modifiée, pas encore enregistrée
  const [open, setOpen] = useState(false);
  const [styled, setStyled] = useState(false);
  const [busy, setBusy] = useState(false);
  const changed = Boolean(edit || look);
  const s = edit || v.scenario;
  const change = (next) => { setEdit(next); onDirty(v.id, true); };
  const scenes = (list) => change({ ...s, scenes: list });
  const save = async () => {
    let r;
    if (edit) {
      r = await run(() => api.put(`/videos/${v.id}`, toSend(s)), look ? undefined : "Scénario enregistré");
      if (!r) return null;
      setEdit(null);
      onChange(r);
    }
    if (look) {
      r = await run(() => api.put(`/videos/${v.id}/look`, look), edit ? "Scénario et apparence enregistrés" : "Apparence enregistrée");
      if (!r) return null;
      setLook(null);
      onChange(r);
    }
    onDirty(v.id, false);
    return r;
  };
  const act = (fn) => async () => { setBusy(true); await fn(); setBusy(false); };
  const render = act(async () => {
    if (changed && !(await save())) return;
    const r = await run(async () => api.post(`/videos/${v.id}/render`, { post_id: target ? await target() : null }),
      target ? "Fabrication demandée : la vidéo s'ajoutera à ce post" : "Fabrication demandée");
    if (r) { setOpen(false); setStyled(false); onChange(r); onQueued(); }
  });
  const remove = act(async () => {
    if (!window.confirm("Supprimer ce scénario ? Une vidéo déjà fabriquée reste dans la médiathèque.")) return;
    if (await run(() => api.del(`/videos/${v.id}`))) { onDirty(v.id, false); onRemoved(v.id); }
  });
  const [label, tone] = STATUS[v.status];
  return (
    <div className="card stack vid-card" data-video={v.id}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span><b>{s.title || "Vidéo"}</b> <span className="small muted">{seconds(s)} s · {v.source}</span></span>
        <Chip tone={tone}>{label}</Chip>
      </div>
      {v.error && <div className="notice danger small"><Icon name="alert" size={16} />{v.error}</div>}
      {v.attach_note && v.status === "done" && !added && <div className="notice warn small"><Icon name="alert" size={16} />{v.attach_note}</div>}
      {v.status === "queued" && <span className="small muted">La vidéo sera fabriquée dès que les précédentes seront prêtes.</span>}
      {v.status === "rendering" && <div className="stack" style={{ gap: 4 }}><progress max={100} value={v.progress} style={{ width: "100%" }} /><span className="small muted">{v.progress} % · vous pouvez fermer cette fenêtre, la fabrication continue.</span></div>}
      {v.result && <video className="vid-result" src={v.result.url} controls playsInline preload="metadata" />}
      {v.result && v.status !== "done" && !active(v) && <span className="small muted">C'est la dernière version fabriquée : elle ne tient pas compte des changements faits depuis.</span>}
      {v.result && changed && <span className="small muted">Vos changements ne sont pas encore dans cette vidéo.</span>}
      {!active(v) && !open && <ol className="small vid-summary">{s.scenes.map((x, i) => <li key={i}>{SCENES[x.type]}{x.text ? ` : ${x.text}` : ""} <span className="muted">({x.duration} s)</span></li>)}</ol>}
      {!active(v) && lib && <MusicPicker v={v} lib={lib} onChange={onChange} />}
      {v.notes.map((n, i) => <span key={i} className="small muted">{n}</span>)}
      {!active(v) && styled && <LookEditor v={v} scenario={s} look={look || v.look} project={project} lib={files} catalog={catalog}
        onChange={(l) => { setLook(l); onDirty(v.id, true); }} />}
      {!active(v) && open && (
        <div className="stack">
          {s.scenes.map((x, i) => (
            <SceneEditor key={i} sc={x} n={i} count={s.scenes.length} media={v.media}
              onChange={(y) => scenes(s.scenes.map((z, j) => (j === i ? y : z)))}
              onRemove={() => scenes(s.scenes.filter((_, j) => j !== i))}
              onMove={(d) => { const l = [...s.scenes]; l.splice(i, 1); l.splice(i + d, 0, x); scenes(l); }} />
          ))}
          <div><button type="button" className="btn small" disabled={s.scenes.length >= 12}
            onClick={() => scenes([...s.scenes.slice(0, -1), { type: "texte", duration: 2, text: "Votre texte", sub: "", media: "", media2: "", start: 0, start2: 0, fit: "auto", place: "bas", focus_x: 0.5, focus_y: 0.5, zoom: 1.5, sound: false }, ...s.scenes.slice(-1)])}>
            <Icon name="plus" size={14} />Ajouter une scène</button></div>
        </div>
      )}
      <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
        {v.status !== "rendering" && <button type="button" className="btn small ghost" disabled={busy} onClick={remove}>{v.status === "queued" ? "Retirer de la file" : "Supprimer"}</button>}
        {!active(v) && <>
          <button type="button" className="btn small vid-look" aria-expanded={styled} onClick={() => setStyled(!styled)}><Icon name="image" size={14} />{styled ? "Masquer l'apparence" : "Aperçu et apparence"}</button>
          <button type="button" className="btn small vid-edit" onClick={() => setOpen(!open)}>{open ? "Replier" : "Modifier"}</button>
          {changed && <button type="button" className="btn small vid-save" disabled={busy} onClick={act(save)}>Enregistrer</button>}
          <button type="button" className={`btn small vid-render${v.status === "done" && !changed ? "" : " primary"}`} disabled={busy} onClick={render}>{v.result ? "Refaire la vidéo" : "Fabriquer la vidéo"}</button>
        </>}
        {v.result && v.status === "done" && <button type="button" className="btn small primary vid-use" disabled={changed || added} onClick={() => onUse(v.result, v.credit)}>{added ? "Dans le post" : "Ajouter au post"}</button>}
      </div>
    </div>
  );
}

export function VideoDialog({ project, media, target, onQueued, onUse, onClose }) {
  const [attach, setAttach] = useState(true);
  const run = useRun();
  const [status, setStatus] = useState(null);
  const [lib, setLib] = useState(null);
  const [files, setFiles] = useState([]);      // toute la médiathèque, pour l'aperçu
  const [videos, setVideos] = useState([]);
  const [f, setF] = useState({ media_ids: media.filter((m) => !m.filename?.startsWith("video-promo-")).slice(0, 12).map((m) => m.id), logo_id: null, cta: "Téléchargez l'appli", duration: 15, theme: "", instructions: "" });
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [music, setMusic] = useState(null);
  const [songs, setSongs] = useState(false);
  const [auto, setAuto] = useState(true);
  const dirty = useRef(new Set());
  const fileRef = useRef();
  const listRef = useRef();
  const alive = useRef(true);
  const set = (p) => setF((cur) => ({ ...cur, ...p }));

  const loadMusic = useCallback(() => api.get("/music").then(setMusic).catch(() => {}), []);
  const closeSongs = useCallback(() => setSongs(false), []);
  useEffect(() => {
    alive.current = true;
    loadMusic();
    api.get("/videos/status").then(setStatus).catch((e) => setStatus({ available: false, reason: e.message }));
    api.get(`/projects/${project.id}/media`).then((l) => { setFiles(l); setLib(l.filter((m) => !m.filename.startsWith("video-promo-"))); }).catch(() => setLib([]));
    api.get(`/projects/${project.id}/videos`).then(setVideos).catch(() => {});
    return () => { alive.current = false; };
  }, [project.id, loadMusic]);
  const waiting = videos.some(active);
  useEffect(() => {
    if (!waiting) return undefined;
    // Seules les vidéos en cours sont mises à jour : les modifications des autres scénarios ne sont pas perdues.
    const t = setInterval(() => api.get(`/projects/${project.id}/videos`)
      .then((l) => setVideos((cur) => cur.map((v) => (active(v) ? l.find((x) => x.id === v.id) || v : v)))).catch(() => {}), 3000);
    return () => clearInterval(t);
  }, [waiting, project.id]);

  const close = useCallback(() => {
    if (dirty.current.size && !window.confirm("Un scénario modifié n'est pas enregistré. Fermer quand même ?")) return;
    onClose();
  }, [onClose]);
  const onDirty = (id, yes) => { if (yes) dirty.current.add(id); else dirty.current.delete(id); };
  const use = (m, credit) => {
    if (dirty.current.size && !window.confirm("Un scénario modifié n'est pas enregistré. Continuer ?")) return;
    onUse(m, credit);
  };
  const replace = (v) => setVideos((l) => l.map((x) => (x.id === v.id ? v : x)));

  const upload = async (files) => {
    for (const file of files) {
      setBusy("upload");
      const m = await run(() => api.upload(`/projects/${project.id}/media`, file));
      if (m) {
        setLib((l) => [m, ...(l || [])]);
        setFiles((l) => [m, ...l]);
        setF((cur) => (cur.media_ids.length < status.max_media ? { ...cur, media_ids: [...cur.media_ids, m.id] } : cur));
      }
    }
    setBusy("");
  };
  const toggle = (id) => set({ media_ids: f.media_ids.includes(id) ? f.media_ids.filter((x) => x !== id) : [...f.media_ids, id] });
  const generate = async (mode) => {
    setBusy(mode); setNote("");
    const r = await run(() => api.post(`/projects/${project.id}/videos`, { ...f, mode, music: auto, duration: Number(f.duration) || 15, media_ids: f.media_ids.filter((id) => id !== f.logo_id) }), "3 scénarios à relire");
    if (!alive.current) return;
    setBusy("");
    if (r) {
      setVideos((l) => [...r.videos, ...l]);
      setNote(r.note);
      setTimeout(() => listRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
    }
  };
  const usable = f.media_ids.filter((id) => id !== f.logo_id).length;
  const off = !!busy || !usable || !status?.available;
  return (
    <Dialog title="Créer une vidéo" onClose={close} wide>
      {!status || !lib ? <Loading /> : (
        <div className="stack">
          {!status.available && <div id="vid-off" className="notice warn small"><Icon name="alert" size={16} />{status.reason}</div>}
          <div className="field"><span className="label">Captures et vidéos à montrer ({usable} choisie{usable > 1 ? "s" : ""}, {status.max_media || 12} au plus)</span>
            <div className="media-strip">
              {lib.slice(0, 60).map((m) => {
                const on = f.media_ids.includes(m.id);
                return (
                  <button key={m.id} type="button" className="thumb vid-media" aria-pressed={on} title={m.filename} disabled={!on && f.media_ids.length >= status.max_media}
                    style={{ padding: 0, outline: on ? "3px solid var(--accent)" : undefined }} onClick={() => toggle(m.id)}>
                    {m.kind === "video" ? <video src={m.url} muted preload="metadata" /> : <img src={m.url} alt={m.filename} />}
                    <span className="kind">{m.kind === "video" ? "vidéo" : "image"}</span>
                  </button>
                );
              })}
              <button type="button" className="drop" disabled={!!busy} onClick={() => fileRef.current.click()}>{busy === "upload" ? "Envoi…" : <span><Icon name="upload" /><br />Ajouter</span>}</button>
              <input ref={fileRef} id="vid-files" type="file" accept="image/*,video/mp4,video/quicktime" multiple hidden onChange={(e) => { upload([...e.target.files]); e.target.value = ""; }} />
            </div>
            <span className="small muted" style={{ fontWeight: 400 }}>Une vraie séquence du jeu ou de l'appli donne de meilleurs résultats qu'une capture.</span>
          </div>
          <div className="vid-fields">
            <label className="field">Logo, pour l'écran de fin
              <Pick value={f.logo_id ?? ""} onChange={(v) => set({ logo_id: v ? Number(v) : null })}
                options={{ "": "Aucun (première lettre du nom)", ...Object.fromEntries(lib.filter((m) => m.kind === "image").map((m) => [m.id, m.filename || `Image ${m.id}`])) }} /></label>
            <label className="field">Appel à l'action<input id="vid-cta" className="input" maxLength={60} value={f.cta} onChange={(e) => set({ cta: e.target.value })} /></label>
            <label className="field">Durée visée (8 à 45 s)<Num min={8} max={45} value={f.duration} onChange={(duration) => set({ duration })} /></label>
            <label className="field">Thème<select id="vid-theme" className="select" value={f.theme} onChange={(e) => set({ theme: e.target.value })}>
              <option value="">Trois thèmes différents</option>
              {Object.entries(status.looks.themes).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          </div>
          <label className="field">Consigne pour Claude (facultative)<textarea className="textarea" style={{ minHeight: 56 }} maxLength={2000} value={f.instructions} onChange={(e) => set({ instructions: e.target.value })} placeholder="« tutoie », « insiste sur les parties entre amis »…" /></label>
          {music && (
            <div className="field"><span className="label">Musique</span>
              <div className="row" style={{ gap: 12 }}>
                <button type="button" id="vid-songs" className="btn small" onClick={() => setSongs(true)}><Icon name="folder" size={14} />Mes musiques ({music.tracks.length})</button>
                {music.tracks.length > 0 && <label className="check small"><input id="vid-auto" type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /><span>Choisir une musique pour chaque scénario</span></label>}
              </div>
              <span className="small muted" style={{ fontWeight: 400 }}>{music.tracks.length === 0 ? "Sans morceau, seul le son de vos vidéos est gardé. Ajoutez des morceaux, ou demandez à Claude d'en composer."
                : "Vous pourrez changer ou enlever la musique de chaque scénario. Son volume baisse quand on entend le jeu."}</span>
            </div>
          )}
          <div className="row" style={{ gap: 8 }}>
            <button type="button" id="vid-claude" className="btn primary" disabled={off || !status.claude} onClick={() => generate("claude")}><Icon name="sparkle" size={16} />{busy === "claude" ? "Claude écrit…" : "3 scénarios avec Claude"}</button>
            <button type="button" id="vid-types" className="btn" disabled={off} onClick={() => generate("types")}>{busy === "types" ? "Préparation…" : "3 scénarios types, sans Claude"}</button>
          </div>
          <span className="small muted">{!status.claude ? "Claude n'est pas configuré (Administration). " : "Claude reçoit la présentation du projet, les captures et quelques images de chaque vidéo, jamais le son. "}
            Les scénarios types ne regardent pas vos médias. Rien n'est fabriqué avant que vous le demandiez.</span>
          {note && <div className="notice info small">{note}</div>}
          {target && <label className="check small"><input id="vid-attach" type="checkbox" checked={attach} onChange={(e) => setAttach(e.target.checked)} />
            <span>Ajouter la vidéo à ce post dès qu'elle est prête, même si je prépare un autre post. Si le post contient déjà une autre vidéo, la nouvelle n'est pas ajoutée.</span></label>}
          <div ref={listRef} className="stack" id="vid-list">
            {videos.map((v) => <VideoCard key={v.id} v={v} lib={music} project={project} files={files} catalog={status.looks} target={target && attach ? target : null} onQueued={onQueued} added={media.some((m) => m.id === v.result?.id)} onDirty={onDirty} onChange={replace}
              onRemoved={(id) => setVideos((l) => l.filter((x) => x.id !== id))} onUse={use} />)}
          </div>
          {songs && <MusicDialog lib={music} onChange={loadMusic} onClose={closeSongs} />}
        </div>
      )}
    </Dialog>
  );
}
