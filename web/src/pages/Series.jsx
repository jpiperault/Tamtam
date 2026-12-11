import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { DEFAULT_CTA, VIDEO_LANGS, fmtDateTime, withLanguage } from "../rules.js";

const LANG_NAME = Object.fromEntries(VIDEO_LANGS);
const MAX_LANGS = 4;      // langues en plus de la principale
import { Chip, Icon, Loading, Net, POST_STATUS, useLoad, useRun } from "../ui.jsx";
import { MusicDialog, MusicPicker } from "./Music.jsx";

// Vidéo longue découpée en vidéos courtes, chacune avec son post : tout se fait en arrière-plan.

const STATUS = {
  queued: ["info", "Analyse en attente"], analysing: ["info", "Analyse…"], review: ["warn", "Extraits à valider"],
  producing: ["info", "Vidéos en fabrication"], done: ["ok", "Prête"], error: ["bad", "Échec"],
};
const VIDEO = { queued: ["info", "Vidéo en attente"], rendering: ["info", "Vidéo en fabrication"], done: ["ok", "Vidéo prête"], error: ["bad", "Vidéo : échec"], draft: ["neutral", "Vidéo à fabriquer"] };
const active = (s) => ["queued", "analysing", "producing"].includes(s.status);
const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const MIN_LONG = 60, MAX_VIDEOS = 5, MAX_TOTAL = 3600, MAX_CLIPS = 12;
const TIKTOK_PRIVACY = { PUBLIC_TO_EVERYONE: "Tout le monde", MUTUAL_FOLLOW_FRIENDS: "Amis", FOLLOWER_OF_CREATOR: "Abonnés", SELF_ONLY: "Moi seulement" };
const tomorrow = () => { const d = new Date(Date.now() + 864e5); return d.toISOString().slice(0, 10); };

// Envoi par morceaux de 8 Mo, repris là où il s'est arrêté (même fichier choisi à nouveau, ou coupure réseau).
async function sendLong(projectId, file, onProgress) {
  const key = `tamtam:upload:${projectId}:${file.name}:${file.size}`;
  let up = null;
  const saved = (() => { try { return localStorage.getItem(key); } catch { return null; } })();
  if (saved) up = await api.get(`/uploads/${saved}`).catch(() => null);
  if (!up) {
    up = await api.post(`/projects/${projectId}/uploads`, { filename: file.name, size: file.size });
    try { localStorage.setItem(key, String(up.id)); } catch { /* stockage indisponible : pas de reprise après rechargement */ }
  }
  let at = up.received, fails = 0;
  while (at < file.size) {
    onProgress(at / file.size);
    try {
      const res = await fetch(`/api/v1/uploads/${up.id}/data?offset=${at}`, { method: "PUT", credentials: "same-origin",
        headers: { "Content-Type": "application/octet-stream" }, body: file.slice(at, at + up.chunk) });
      const data = await res.json().catch(() => ({}));
      if (res.status === 409) { at = (await api.get(`/uploads/${up.id}`)).received; continue; }
      if (!res.ok) throw new Error(data.detail || `erreur ${res.status}`);
      at = data.received; fails = 0;
    } catch (e) {
      fails += 1;
      if (fails > 5) throw new Error(`envoi interrompu (${e.message}) : choisissez à nouveau le même fichier pour reprendre`);
      await new Promise((r) => setTimeout(r, 2000 * fails));
    }
  }
  onProgress(1);
  const media = await api.post(`/uploads/${up.id}/finish`);
  try { localStorage.removeItem(key); } catch { /* rien */ }
  return media;
}

function NewSeries({ project, onCreated }) {
  const run = useRun();
  const projectId = project.id;
  const lib = useLoad(() => api.get(`/projects/${projectId}/media`), [projectId]);
  const accs = useLoad(() => api.get(`/projects/${projectId}/accounts`).catch(() => []), [projectId]);
  const status = useLoad(() => api.get("/videos/status"), []);
  const songs = useLoad(() => api.get("/music").catch(() => null), []);
  const [library, setLibrary] = useState(false);
  const closeLibrary = useCallback(() => setLibrary(false), []);
  const fileRef = useRef(null);
  const [sending, setSending] = useState(null);
  const [f, setF] = useState({ media_ids: [], mode: "claude", tone: "", count: 0, min_s: 12, max_s: 25, review: false, end_screen: true, music: true, sound: true,
    cta: DEFAULT_CTA.en, language: "en", languages: (project.languages || []).filter((l) => l !== "en" && LANG_NAME[l]).slice(0, MAX_LANGS), fit: "auto", instructions: "", theme: "", format: "", logo_id: null, account_ids: [],
    tiktok: { privacy_level: "", allow_comment: true, allow_duet: false, allow_stitch: false }, youtube_privacy: "public",
    schedule: { enabled: true, approve: true, start: tomorrow(), hour: "18:00", every_days: 1, mode: project.slots?.length ? "slots" : "days" } });
  const set = (p) => setF((x) => ({ ...x, ...p }));
  const extras = f.mode === "claude" ? f.languages.filter((l) => l !== f.language) : [];
  const longs = (lib.data || []).filter((m) => m.kind === "video" && (m.duration_s || 0) >= MIN_LONG && !m.filename?.startsWith("video-promo-"));
  const images = (lib.data || []).filter((m) => m.kind === "image");
  const accounts = (accs.data || []).filter((a) => a.status !== "disabled");
  const chosen = accounts.filter((a) => f.account_ids.includes(a.id));
  const hasTikTok = chosen.some((a) => a.platform === "tiktok");
  const upload = async (file) => {
    setSending(0);
    const m = await run(() => sendLong(projectId, file, setSending), "Vidéo envoyée");
    setSending(null);
    if (m) { await lib.reload(); setF((x) => ({ ...x, media_ids: x.media_ids.length < MAX_VIDEOS ? [...new Set([...x.media_ids, m.id])] : x.media_ids })); }
  };
  const create = async () => {
    const body = { ...f, languages: extras, count: Number(f.count), min_s: Number(f.min_s), max_s: Number(f.max_s),
      schedule: { ...f.schedule, enabled: f.schedule.enabled && f.account_ids.length > 0, every_days: Number(f.schedule.every_days) } };
    const s = await run(() => api.post(`/projects/${projectId}/series`, body), "Analyse lancée : vous pouvez quitter cette page");
    if (s) onCreated(s);
  };
  const toggle = (id) => set({ account_ids: f.account_ids.includes(id) ? f.account_ids.filter((x) => x !== id) : [...f.account_ids, id] });
  const picked = f.media_ids.map((id) => (lib.data || []).find((m) => m.id === id)).filter(Boolean);
  const total = picked.reduce((t, m) => t + (m.duration_s || 0), 0);
  const [step, setStep] = useState(1);
  // Pourquoi on ne peut pas avancer (affiché sous le bouton plutôt qu'un bouton grisé sans explication).
  const videosWhy = !picked.length ? "Choisissez ou envoyez au moins une vidéo." : total > MAX_TOTAL ? `${MAX_TOTAL / 60} min au plus en tout : retirez une vidéo.` : "";
  const clipsWhy = Number(f.min_s) > Number(f.max_s) ? "La durée minimale dépasse la durée maximale." : "";
  const postsWhy = f.schedule.enabled && f.account_ids.length && hasTikTok && !f.tiktok.privacy_level ? "Choisissez qui peut voir les vidéos sur TikTok." : "";
  const why = videosWhy || clipsWhy || postsWhy;
  const ready = !why;
  const STEPS = [[1, "Vidéos"], [2, "Découpage et apparence"], [3, "Publication"]];
  const stepWhy = step === 1 ? videosWhy : step === 2 ? clipsWhy : why;
  const themeName = f.theme === "" ? "du projet" : f.theme === "mien" ? "personnel" : status.data?.looks?.themes?.[f.theme] || f.theme;
  return (
    <div className="series-wizard">
    <div className="card stack series-new" style={{ gap: 14 }}>
      <div className="row"><h2 style={{ margin: 0 }} className="grow">Nouvelle série</h2><span className="small muted">Étape {step} sur 3</span></div>
      <ol className="stepper" aria-label="Étapes">
        {STEPS.map(([n, l]) => (
          <li key={n} className={n === step ? "on" : n < step ? "done" : ""}>
            <button type="button" disabled={n > step && (n === 2 ? !!videosWhy : !!(videosWhy || clipsWhy))} aria-current={n === step ? "step" : undefined} onClick={() => setStep(n)}>
              <span className="stepper-n">{n < step ? <Icon name="check" size={13} /> : n}</span><span className="stepper-l">{l}</span></button>
          </li>
        ))}
      </ol>
      {step === 1 && <div className="field"><span className="label">Les vidéos longues (1 à 20 min chacune, {MAX_VIDEOS} au plus)</span>
        {picked.length > 0 && <div className="stack series-picked" style={{ gap: 6 }}>{picked.map((m, k) => (
          <div key={m.id} className="row series-pick" style={{ gap: 8 }}>
            <b>{k + 1}.</b><span className="grow" style={{ minWidth: 0, overflowWrap: "anywhere" }}>{m.filename || `Vidéo ${m.id}`} <span className="small muted">· {mmss(m.duration_s)}</span></span>
            <button type="button" className="btn small ghost" aria-label={`Retirer ${m.filename || "cette vidéo"}`} onClick={() => set({ media_ids: f.media_ids.filter((x) => x !== m.id) })}><Icon name="trash" size={14} /></button>
          </div>))}
          {picked.length > 1 && <span className={`small ${total > MAX_TOTAL ? "series-over" : "muted"}`}>{picked.length} vidéos · {mmss(total)} en tout{total > MAX_TOTAL ? ` : ${MAX_TOTAL / 60} min au plus, retirez-en une` : " : Claude choisit les meilleurs moments parmi toutes"}</span>}
        </div>}
        {f.media_ids.length < MAX_VIDEOS && <div className="row" style={{ gap: 8 }}>
          <select id="series-video" className="select grow" value="" onChange={(e) => e.target.value && set({ media_ids: [...f.media_ids, Number(e.target.value)] })}>
            <option value="">{longs.length ? (f.media_ids.length ? "Ajouter une autre vidéo de la médiathèque" : "Choisir une vidéo de la médiathèque") : "Aucune vidéo de plus d'une minute : envoyez-en une"}</option>
            {longs.filter((m) => !f.media_ids.includes(m.id)).map((m) => <option key={m.id} value={m.id}>{m.filename || `Vidéo ${m.id}`} · {mmss(m.duration_s)} · {Math.round(m.size / 1048576)} Mo</option>)}
          </select>
          <button type="button" id="series-upload" className="btn" disabled={sending !== null} onClick={() => fileRef.current.click()}><Icon name="upload" size={16} />{sending !== null ? `Envoi… ${Math.round(sending * 100)} %` : "Envoyer une vidéo"}</button>
          <input ref={fileRef} type="file" hidden accept="video/mp4,video/quicktime" onChange={(e) => { const x = e.target.files[0]; e.target.value = ""; if (x) upload(x); }} />
        </div>}
        {sending !== null && <div className="progress"><div style={{ width: `${Math.round(sending * 100)}%` }} /></div>}
        <span className="small muted">Jusqu'à {status.data?.long_upload_mb || 800} Mo, envoyée par morceaux : si la connexion coupe, choisissez à nouveau le même fichier et l'envoi reprend là où il s'était arrêté.</span>
      </div>}
      {step === 2 && <>
      <div className="field"><span className="label">Les extraits</span>
        <div className="vid-fields">
          <label className="field">Qui choisit<select id="series-mode" className="select" value={f.mode} onChange={(e) => set({ mode: e.target.value })}>
            <option value="claude">Claude (extraits, textes et posts)</option><option value="auto">Repérage automatique, sans texte</option></select></label>
          <label className="field">Nombre<select id="series-count" className="select" value={f.count} onChange={(e) => set({ count: e.target.value })}>
            <option value={0}>{picked.length > 1 ? "Selon les vidéos (3 à 12)" : "Selon la vidéo (3 à 8)"}</option>{[2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
          <label className="field">Durée min. (s)<input className="input" type="number" min={8} max={30} value={f.min_s} onChange={(e) => set({ min_s: e.target.value })} /></label>
          <label className="field">Durée max. (s)<input className="input" type="number" min={8} max={30} value={f.max_s} onChange={(e) => set({ max_s: e.target.value })} /></label>
        </div>
        <label className="field">{extras.length ? "Langue principale (vidéos et posts)" : "Langue du texte affiché sur les vidéos"}<select id="series-language" className="select" value={f.language} onChange={(e) => setF((x) => ({ ...withLanguage(x, e.target.value), languages: x.languages.filter((l) => l !== e.target.value) }))}>
          {VIDEO_LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        {f.mode === "claude" && <div className="field" id="series-languages"><span className="label">Publier aussi en (facultatif)</span>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>{VIDEO_LANGS.filter(([v]) => v !== f.language).map(([v, l]) => (
            <label key={v} className="check small series-lang"><input type="checkbox" value={v} checked={f.languages.includes(v)}
              disabled={!f.languages.includes(v) && f.languages.length >= MAX_LANGS}
              onChange={(e) => set({ languages: e.target.checked ? [...f.languages, v] : f.languages.filter((x) => x !== v) })} /><span>{l}</span></label>))}</div>
          {extras.length > 0 && <span className="small muted">Claude écrit tout en {LANG_NAME[f.language].toLowerCase()}, puis traduit le texte de chaque vidéo et chaque post : une vidéo et un post de plus par extrait et par langue ({extras.length} rédaction{extras.length > 1 ? "s" : ""} Claude de plus). Les comptes réglés sur une de ces langues (page Comptes) reçoivent ses posts ; les autres, ceux de la langue principale.</span>}
        </div>}
        {f.mode === "claude" && <label className="field">Ton des posts<select id="series-tone" className="select" value={f.tone} onChange={(e) => set({ tone: e.target.value })}>
          <option value="">Selon le projet</option><option value="enthousiaste">Enthousiaste</option><option value="pro">Pro</option>
          <option value="decontracte">Décontracté</option><option value="humour">Humour</option></select></label>}
        {f.mode === "claude" && <label className="field">Consigne pour Claude (facultatif)<textarea id="series-instructions" className="textarea" rows={2} maxLength={2000} value={f.instructions} onChange={(e) => set({ instructions: e.target.value })} placeholder="Ex. : privilégier les actions spectaculaires, parler du mode coop, en anglais…" /></label>}
        <label className="check small"><input type="checkbox" id="series-review" checked={f.review} onChange={(e) => set({ review: e.target.checked })} /><span>Me laisser valider les extraits avant de fabriquer les vidéos</span></label>
      </div>
      <div className="field"><span className="label">L'apparence</span>
        <div className="vid-fields">
          <label className="field">Thème<select className="select" value={f.theme} onChange={(e) => set({ theme: e.target.value })}>
            <option value="">Celui du projet</option>{project.my_look && <option value="mien">Mon thème</option>}
            {Object.entries(status.data?.looks?.themes || {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label className="field">Format<select className="select" value={f.format} onChange={(e) => set({ format: e.target.value })}>
            <option value="">Vertical (TikTok, Reels, Shorts)</option><option value="carre">Carré</option><option value="paysage">Paysage</option></select></label>
          <label className="field">Cadrage<select className="select" value={f.fit} onChange={(e) => set({ fit: e.target.value })}>
            <option value="auto">Image entière (fond flou si besoin)</option><option value="remplir">Remplir l'écran (recadré sur l'action)</option></select></label>
          <label className="field">Logo<select className="select" value={f.logo_id ?? ""} onChange={(e) => set({ logo_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">Aucun</option>{images.map((m) => <option key={m.id} value={m.id}>{m.filename || `Image ${m.id}`}</option>)}</select></label>
        </div>
        <label className="check small"><input type="checkbox" checked={f.end_screen} onChange={(e) => set({ end_screen: e.target.checked })} /><span>Écran de fin avec un appel à l'action</span></label>
        {f.end_screen && <label className="field">Appel à l'action<input className="input" maxLength={60} value={f.cta} onChange={(e) => set({ cta: e.target.value })} /></label>}
        <div className="row" style={{ gap: 8, marginTop: 6 }}><span className="label grow">Son</span>
          {songs.data && <button type="button" id="series-songs" className="btn small" onClick={() => setLibrary(true)}><Icon name="folder" size={14} />Mes musiques ({songs.data.tracks.length})</button>}</div>
        {songs.data?.tracks?.length > 0 && <label className="check small"><input id="series-music" type="checkbox" checked={f.music} onChange={(e) => set({ music: e.target.checked })} /><span>Ajouter une musique de ma bibliothèque à chaque vidéo</span></label>}
        <label className="check small"><input id="series-sound" type="checkbox" checked={f.sound} onChange={(e) => set({ sound: e.target.checked })} /><span>Garder le son des vidéos</span></label>
        <span className="small muted">{songs.data && !songs.data.tracks?.length && f.sound ? <>Votre bibliothèque n'a aucun morceau : seul le son des vidéos sera gardé. Ajoutez des morceaux, ou demandez à Claude d'en composer.</>
          : f.music && songs.data?.tracks?.length && f.sound ? "La musique baisse quand on entend le son de la vidéo. Vous pourrez la changer ou l'enlever pour chaque vidéo."
          : f.music && songs.data?.tracks?.length ? "Seule la musique sera entendue. Vous pourrez la changer ou l'enlever pour chaque vidéo." : !f.sound ? "Les vidéos seront muettes." : ""}</span>
      </div>
      </>}
      {library && <MusicDialog lib={songs.data} onChange={songs.reload} onClose={closeLibrary} />}
      {step === 3 && <div className="field"><span className="label">Les posts</span>
        {accounts.length === 0 ? <span className="small muted">Aucun compte connecté : les posts resteront des brouillons. <a href="#/comptes">Connecter un compte</a></span> : (
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>{accounts.map((a) => (
            <label key={a.id} className="check small series-account"><input type="checkbox" checked={f.account_ids.includes(a.id)} onChange={() => toggle(a.id)} /><Net platform={a.platform} size="s" /><span>{a.name}</span></label>))}</div>)}
        {hasTikTok && <div className="vid-fields">
          <label className="field">TikTok : qui peut voir<select id="series-tiktok" className="select" value={f.tiktok.privacy_level} onChange={(e) => set({ tiktok: { ...f.tiktok, privacy_level: e.target.value } })}>
            <option value="" disabled>À choisir</option>{Object.entries(TIKTOK_PRIVACY).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label className="check small"><input type="checkbox" checked={f.tiktok.allow_comment} onChange={(e) => set({ tiktok: { ...f.tiktok, allow_comment: e.target.checked } })} /><span>TikTok : autoriser les commentaires</span></label>
        </div>}
        {f.account_ids.length > 0 && <>
          <label className="check small"><input type="checkbox" id="series-schedule" checked={f.schedule.enabled} onChange={(e) => set({ schedule: { ...f.schedule, enabled: e.target.checked } })} />
            <span>Programmer les posts automatiquement quand toutes les vidéos sont prêtes</span></label>
          {f.schedule.enabled && <div className="vid-fields">
            <label className="field">Rythme<select id="series-rhythm" className="select" value={f.schedule.mode} onChange={(e) => set({ schedule: { ...f.schedule, mode: e.target.value } })}>
              <option value="slots" disabled={!project.slots?.length}>Créneaux du projet{project.slots?.length ? "" : " (aucun)"}</option>
              <option value="days">Tous les N jours</option></select></label>
            <label className="field">À partir du<input className="input" type="date" value={f.schedule.start} onChange={(e) => set({ schedule: { ...f.schedule, start: e.target.value } })} /></label>
            {f.schedule.mode !== "slots" && <>
            <label className="field">À<input className="input" type="time" value={f.schedule.hour} onChange={(e) => set({ schedule: { ...f.schedule, hour: e.target.value } })} /></label>
            <label className="field">Un post tous les<select className="select" value={f.schedule.every_days} onChange={(e) => set({ schedule: { ...f.schedule, every_days: e.target.value } })}>
              {[1, 2, 3, 7].map((n) => <option key={n} value={n}>{n === 1 ? "jours" : n === 7 ? "semaines" : `${n} jours`}</option>)}</select></label>
            </>}
          </div>}
          {f.schedule.enabled && <label className="check small"><input type="checkbox" id="series-approve" checked={f.schedule.approve} onChange={(e) => set({ schedule: { ...f.schedule, approve: e.target.checked } })} />
            <span>Me laisser valider les posts avant qu'ils partent (un par un ou tous d'un coup)</span></label>}
        </>}
        <span className="small muted">{f.schedule.enabled && f.account_ids.length
          ? (f.schedule.mode === "slots" ? "Chaque post prend le prochain créneau libre du projet (Projets → Créneaux), comme une campagne. " : "")
            + (f.schedule.approve ? "Quand les vidéos sont prêtes, vous relisez chaque post avec sa vidéo et vous le validez : il part alors à sa date. Rien ne part sans votre accord."
              : "Chaque post part tout seul à sa date, avec sa vidéo. Vous pouvez encore modifier ou supprimer chaque post avant.")
          : "Chaque extrait aura son post en brouillon, avec sa vidéo : vous le relisez et le programmez."}</span>
      </div>}
      <div className="wizard-foot">
        {stepWhy && <span className="small wizard-why" id="series-why"><Icon name="alert" size={14} />{stepWhy}</span>}
        <span className="grow" />
        {step > 1 && <button type="button" id="series-back" className="btn" onClick={() => setStep(step - 1)}><Icon name="left" size={16} />Retour</button>}
        {step < 3 ? <button type="button" id="series-next" className="btn primary" disabled={!!stepWhy} onClick={() => setStep(step + 1)}>Continuer<Icon name="right" size={16} /></button>
          : <button type="button" id="series-create" className="btn primary" disabled={!ready} onClick={create}><Icon name="sparkle" size={16} />{picked.length > 1 ? `Découper les ${picked.length} vidéos` : "Découper la vidéo"}</button>}
      </div>
    </div>
    <aside className="card stack series-summary" aria-label="Résumé" style={{ gap: 10 }}>
      <h3>Résumé</h3>
      <dl>
        <dt>Vidéos</dt><dd>{picked.length ? `${picked.length} · ${mmss(total)}` : "aucune"}</dd>
        <dt>Extraits</dt><dd>{Number(f.count) ? f.count : "selon la vidéo"}, {f.min_s} à {f.max_s} s · {f.mode === "claude" ? "choisis par Claude" : "repérage automatique"}</dd>
        <dt>{extras.length ? "Langues" : "Langue"}</dt><dd>{[f.language, ...extras].map((l) => LANG_NAME[l] || l).join(", ")}{extras.length ? ` · une vidéo et un post par langue` : ""}</dd>
        <dt>Apparence</dt><dd>Thème {themeName} · {f.format === "carre" ? "carré" : f.format === "paysage" ? "paysage" : "vertical"}</dd>
        <dt>Son</dt><dd>{[f.music && songs.data?.tracks?.length ? "musique" : "", f.sound ? "son des vidéos" : ""].filter(Boolean).join(" + ") || "muet"}</dd>
        <dt>Posts</dt><dd>{chosen.length ? <span className="row" style={{ gap: 3 }}>{chosen.map((a) => <Net key={a.id} platform={a.platform} size="s" />)}</span> : "brouillons sans compte"}</dd>
        <dt>Programmation</dt><dd>{f.schedule.enabled && chosen.length && f.schedule.mode === "slots" ? `sur les créneaux libres du projet, dès le ${new Date(`${f.schedule.start}T12:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}`
          : f.schedule.enabled && chosen.length ? `dès le ${new Date(`${f.schedule.start}T12:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long" })} à ${f.schedule.hour}, ${Number(f.schedule.every_days) === 1 ? "un par jour" : Number(f.schedule.every_days) === 7 ? "un par semaine" : `tous les ${f.schedule.every_days} jours`}` : "à faire vous-même"}{f.schedule.enabled && chosen.length && f.schedule.approve ? ", après votre validation" : ""}</dd>
      </dl>
      {f.review && <span className="small muted">Vous validerez les extraits avant la fabrication.</span>}
    </aside>
    </div>
  );
}

function Timeline({ duration, clips, cur, onPick }) {
  return (
    <div className="series-timeline" aria-label="Extraits sur la vidéo">
      {clips.map(([c, i]) => (
        <button key={i} type="button" className={`series-clip${cur === i ? " on" : ""}`} title={`${c.title || `Extrait ${i + 1}`} · ${mmss(c.start)} → ${mmss(c.end)}`}
          style={{ left: `${(c.start / duration) * 100}%`, width: `${Math.max(0.8, ((c.end - c.start) / duration) * 100)}%` }} onClick={() => onPick?.(i)}>{i + 1}</button>
      ))}
      <span className="small muted series-end">{mmss(duration)}</span>
    </div>
  );
}

// Les vidéos longues de la série (une frise par vidéo) et la durée de chacune.
function longVideos(s, clips) {
  const list = s.videos?.length ? s.videos : [s.video];
  return list.map((m, v) => ({ m, duration: m?.duration_s || Math.max(60, ...clips.filter((c) => (c.video || 0) === v).map((c) => c.end)) }));
}

function Timelines({ s, clips, cur, onPick }) {
  const videos = longVideos(s, clips);
  return videos.map(({ m, duration }, v) => (
    <div key={v} className="series-video" data-video={v}>
      {videos.length > 1 && <span className="small series-vlabel"><b>Vidéo {v + 1}</b> · {m ? m.filename || `Vidéo ${m.id}` : "supprimée"}</span>}
      <Timeline duration={duration} clips={clips.map((c, i) => [c, i]).filter(([c]) => (c.video || 0) === v)} cur={cur} onPick={onPick} />
    </div>
  ));
}

function ClipsEditor({ s, onSaved }) {
  const run = useRun();
  const [clips, setClips] = useState(s.clips);
  const [cur, setCur] = useState(0);
  const setClip = (i, p) => setClips((l) => l.map((c, k) => (k === i ? { ...c, ...p } : c)));
  const videos = longVideos(s, clips);
  const add = () => {
    const last = clips[clips.length - 1];
    const video = last?.video || 0;
    const start = Math.max(0, Math.min(videos[video].duration - s.settings.min_s, last ? last.end + 5 : 0));
    setClips([...clips, { start, end: start + s.settings.max_s, title: "", hook: "", place: "bande", focus_x: 0.5, common: clips[0]?.common || "", versions: {}, video }]);
    setCur(clips.length);
  };
  const save = async () => {
    const r = await run(() => api.put(`/series/${s.id}/clips`, { clips: clips.map((c) => ({ ...c, start: Number(c.start), end: Number(c.end), video: Number(c.video || 0) })) }), "Extraits enregistrés");
    if (r) { setClips(r.clips); onSaved(); }
    return r;
  };
  const produce = async () => {
    if (!(await save())) return;
    if (await run(() => api.post(`/series/${s.id}/produce`), "Fabrication lancée")) onSaved();
  };
  return (
    <div className="stack" style={{ gap: 10 }}>
      <Timelines s={s} clips={clips} cur={cur} onPick={setCur} />
      {clips.map((c, i) => (
        <div key={i} className={`card series-edit${cur === i ? " on" : ""}`} onFocus={() => setCur(i)}>
          <div className="row" style={{ justifyContent: "space-between" }}><b>Extrait {i + 1}{c.title ? ` · ${c.title}` : ""}</b>
            <button type="button" className="btn small ghost" aria-label="Retirer cet extrait" onClick={() => setClips(clips.filter((_, k) => k !== i))}><Icon name="trash" size={14} /></button></div>
          <div className="vid-fields">
            {videos.length > 1 && <label className="field">Vidéo<select className="select series-from" value={c.video || 0} onChange={(e) => setClip(i, { video: Number(e.target.value) })}>
              {videos.map(({ m }, v) => <option key={v} value={v} disabled={!m}>{v + 1}. {m ? m.filename || `Vidéo ${m.id}` : "supprimée"}</option>)}</select></label>}
            <label className="field">Début (s)<input className="input series-start" type="number" step={0.1} min={0} value={c.start} onChange={(e) => setClip(i, { start: e.target.value })} /></label>
            <label className="field">Fin (s)<input className="input series-endinput" type="number" step={0.1} min={0} value={c.end} onChange={(e) => setClip(i, { end: e.target.value })} /></label>
            <label className="field">Texte affiché<input className="input series-hook" maxLength={120} value={c.hook} onChange={(e) => setClip(i, { hook: e.target.value })} /></label>
            <label className="field">Position du texte<select className="select series-place" value={c.place || "haut"} onChange={(e) => setClip(i, { place: e.target.value })}>
              <option value="haut">Sur la vidéo, en haut</option>
              <option value="bas">Sur la vidéo, en bas</option>
              <option value="bande">Au-dessus de la vidéo (ne cache rien)</option></select></label>
          </div>
          <label className="field">Texte du post<textarea className="textarea series-post" rows={3} maxLength={5000} value={c.common} onChange={(e) => setClip(i, { common: e.target.value })} /></label>
          {Object.keys(c.versions || {}).length > 0 && <span className="small muted">Claude a aussi adapté le texte pour {Object.keys(c.versions).join(", ")} : vous pourrez le revoir dans chaque post.</span>}
        </div>
      ))}
      <div className="row" style={{ gap: 8, justifyContent: "flex-end" }}>
        {clips.length < MAX_CLIPS && <button type="button" className="btn" onClick={add}><Icon name="plus" size={16} />Ajouter un extrait</button>}
        <button type="button" className="btn" onClick={save}>Enregistrer</button>
        <button type="button" id="series-produce" className="btn primary" disabled={!clips.length} onClick={produce}><Icon name="play" size={16} />Fabriquer les {clips.length} vidéos</button>
      </div>
    </div>
  );
}

function Detail({ id, onBack }) {
  const run = useRun();
  const { data: s, error, reload } = useLoad(() => api.get(`/series/${id}`), [id]);
  const lib = useLoad(() => api.get("/music").catch(() => null), []).data;
  useEffect(() => {
    const busy = s && (active(s) || s.items.some((i) => ["queued", "rendering"].includes(i.status)));
    const t = setInterval(() => { if (!document.hidden && busy) reload(); }, 4000);
    return () => clearInterval(t);
  }, [s, reload]);
  if (!s) return <Loading error={error} />;
  const videos = longVideos(s, s.clips);
  const many = videos.length > 1;
  const length = videos.reduce((t, v) => t + v.duration, 0);
  const drafts = s.items.filter((i) => i.post?.status === "draft" && i.status === "done");
  const approve = !!s.settings.schedule?.approve, canPlan = s.settings.account_ids.length > 0;
  const validate = (ids) => act(() => api.post(`/series/${id}/schedule`, ids ? { post_ids: ids } : {}), ids ? "Post validé et programmé" : "Posts validés et programmés");
  const [tone, label] = STATUS[s.status] || ["neutral", s.status];
  const act = async (fn, msg) => { if (await run(fn, msg)) reload(); };
  const waiting = (i) => i.post?.status === "draft" && i.status === "done";
  return (
    <div className="stack" style={{ gap: 14 }} id="series-detail" data-status={s.status}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <button type="button" className="btn small ghost" onClick={onBack}><Icon name="left" size={14} />Toutes les séries</button>
        <div className="row" style={{ gap: 8 }}>
          {s.status === "error" && <button type="button" className="btn small" onClick={() => act(() => api.post(`/series/${id}/retry`), "Analyse relancée")}><Icon name="refresh" size={14} />Relancer</button>}
          {canPlan && drafts.length > 0 && <button type="button" id="series-schedule-now" className="btn small primary" onClick={() => validate(null)}><Icon name={approve ? "check" : "calendar"} size={14} />{approve ? (drafts.length > 1 ? `Tout valider (${drafts.length} posts)` : "Valider le post") : `Programmer les ${drafts.length} posts`}</button>}
          {s.status !== "analysing" && <button type="button" className="btn small ghost" aria-label="Supprimer la série" onClick={() => window.confirm("Retirer cette série ? Ses vidéos et ses posts restent, modifiables un par un.") && act(() => api.del(`/series/${id}`), "Série retirée").then(onBack)}><Icon name="trash" size={14} /></button>}
        </div>
      </div>
      <div className="card stack" style={{ gap: 8 }}>
        <div className="row" style={{ gap: 8 }}><h2 style={{ margin: 0 }} className="grow">{s.title}</h2><Chip tone={tone}>{label}{active(s) && s.progress ? ` · ${s.progress} %` : ""}</Chip></div>
        <span className="small muted">{videos.every((v) => v.m) ? `${many ? `${videos.length} vidéos · ` : ""}${mmss(length)} · ` : many ? "Une des vidéos longues a été supprimée · " : "Vidéo longue supprimée · "}{s.source ? `extraits choisis par ${s.source}` : "analyse à venir"} · créée le {fmtDateTime(s.created_at)}</span>
        {s.status === "analysing" && <span className="small">Tamtam regarde {many ? `les ${videos.length} vidéos, l'une après l'autre` : "la vidéo"} (changements de plan, moments forts du son){s.settings.mode === "claude" ? `, puis Claude choisit ${many ? "les meilleurs moments parmi toutes" : "les extraits"} et écrit les textes` : ""}. Comptez une à trois minutes pour 10 min de vidéo.</span>}
        {s.status === "producing" && <span className="small">Les vidéos se fabriquent l'une après l'autre (deux à cinq minutes chacune). Chacune est ajoutée à son post dès qu'elle est prête.</span>}
        {s.error && <div className="notice danger">{s.error}</div>}
        {s.note && <div className="notice">{s.note}</div>}
        {s.schedule_note && <div className="notice" id="series-schedule-note">{s.schedule_note}</div>}
        {approve && canPlan && drafts.length > 0 && !active(s) && <div className="notice warn" id="series-to-approve">{drafts.length} post{drafts.length > 1 ? "s" : ""} à valider : regardez chaque vidéo et relisez son texte, puis validez-les un par un ou tous d'un coup. Un post validé part à sa date ; les autres restent en brouillon.</div>}
        {s.clips.length > 0 && s.status !== "review" && <Timelines s={s} clips={s.clips} />}
      </div>
      {s.status === "review" && <ClipsEditor s={s} onSaved={reload} />}
      {s.items.length > 0 && <div className="card flush">{s.items.map((i) => {
        const [vt, vl] = VIDEO[i.status] || ["neutral", i.status];
        const ps = i.post ? POST_STATUS[i.post.status] || ["neutral", i.post.status] : null;
        const c = s.clips[i.clip], langs = s.settings.languages?.length > 0;
        return (
          <div key={i.video_id} className="post-row series-item" data-status={i.status}>
            <div className="post-when">{c ? `${many ? `Vidéo ${(c.video || 0) + 1} · ` : ""}${mmss(c.start)} → ${mmss(c.end)}` : ""}</div>
            <div className="stack" style={{ gap: 6, minWidth: 0 }}>
              <div className="row" style={{ alignItems: "flex-start", flexWrap: "nowrap", gap: 10 }}>
                {i.url ? <video src={i.url} controls preload="metadata" className="prep-media" /> : <div className="prep-media series-wait"><Icon name="clock" /></div>}
                <div className="stack grow" style={{ gap: 4, minWidth: 0 }}>
                  <b>{i.title || `Extrait ${i.clip + 1}`}{langs && i.language ? <span className="muted series-item-lang"> · {LANG_NAME[i.language] || i.language}</span> : ""}</b>
                  {c?.hook && (!langs || i.language === s.settings.language) && <span className="small">« {c.hook} »</span>}
                  {i.post && (waiting(i) ? <div className="small series-post-full">{i.post.body || <span className="muted">Post sans texte</span>}</div>
                    : <div className="post-body small">{i.post.excerpt || <span className="muted">Post sans texte</span>}</div>)}
                </div>
              </div>
              <div className="row" style={{ gap: 6 }}>
                <Chip tone={vt}>{vl}{i.status === "rendering" ? ` · ${i.progress} %` : ""}</Chip>
                {ps && <Chip tone={ps[0]}>{ps[1]}{i.post.scheduled_at && i.post.status !== "draft" ? ` · ${fmtDateTime(i.post.scheduled_at)}` : ""}</Chip>}
              </div>
              {(i.error || i.attach_note) && <span className="small muted">{i.error || i.attach_note}</span>}
              {lib && !active(s) && ["done", "error", "draft"].includes(i.status) && i.post?.status === "draft" && (
                <details className="series-music"><summary className="small">Musique{i.music ? ` : ${i.music.title}` : " : aucune"}</summary>
                  <div className="stack" style={{ gap: 8, marginTop: 8 }}>
                    <MusicPicker v={{ id: i.video_id, music: i.music }} lib={lib} onChange={reload} />
                    {i.status === "draft" && <button type="button" className="btn small primary" style={{ alignSelf: "flex-start" }}
                      onClick={() => act(() => api.post(`/videos/${i.video_id}/render`, { post_id: i.post.id }), "Vidéo remise en fabrication")}>
                      <Icon name="refresh" size={14} />Refaire la vidéo avec cette musique</button>}
                  </div></details>)}
            </div>
            <div className="stack" style={{ gap: 6, alignItems: "flex-end" }}>
              {canPlan && waiting(i) && <button type="button" className="btn small primary series-approve-one" onClick={() => validate([i.post.id])}><Icon name="check" size={14} />Valider</button>}
              {i.post && <a className="btn small" href={`#/nouveau/${i.post.id}`}><Icon name="edit" size={14} />{waiting(i) ? "Modifier" : "Le post"}</a>}</div>
          </div>
        );
      })}</div>}
    </div>
  );
}

export default function Series({ id }) {
  const { project, projectId } = useApp();
  const list = useLoad(() => api.get(`/projects/${projectId}/series`), [projectId]);
  const [creating, setCreating] = useState(false);
  const busy = useMemo(() => (list.data || []).some(active), [list.data]);
  useEffect(() => {
    const t = setInterval(() => { if (!document.hidden && busy) list.reload(); }, 5000);
    return () => clearInterval(t);
  }, [busy, list]);
  const open = (sid) => { window.location.hash = sid ? `#/series/${sid}` : "#/series"; };
  if (id) return <Detail key={id} id={id} onBack={() => { list.reload(); open(null); }} />;
  return (
    <>
      <div className="page-head">
        <div><h1>Vidéo longue</h1><p>{project.name} · une ou plusieurs vidéos de quelques minutes deviennent des vidéos courtes, chacune avec son post.</p></div>
        {!creating && <button type="button" id="series-new" className="btn primary" onClick={() => setCreating(true)}><Icon name="plus" size={16} />Nouvelle série</button>}
      </div>
      {creating && <NewSeries project={project} onCreated={(s) => { setCreating(false); open(s.id); }} />}
      {!list.data ? <Loading error={list.error} /> : list.data.length === 0 ? (!creating && <div className="card empty">Aucune série pour l'instant. <button type="button" className="btn small" onClick={() => setCreating(true)}>Découper une vidéo</button></div>) : (
        <div className="card flush" style={{ marginTop: 14 }}>{list.data.map((s) => {
          const [tone, label] = STATUS[s.status] || ["neutral", s.status];
          const planned = s.items.filter((i) => i.post && i.post.status !== "draft").length;
          const toApprove = s.settings.schedule?.approve ? s.items.filter((i) => i.post?.status === "draft" && i.status === "done").length : 0;
          return (
            <a key={s.id} href={`#/series/${s.id}`} className="post-row series-row" data-series={s.id}>
              <div className="post-when">{fmtDateTime(s.created_at)}</div>
              <div className="stack" style={{ gap: 4, minWidth: 0 }}><b>{s.title}</b>
                <span className="small muted">{s.clips.length ? `${s.clips.length} extrait(s)` : "Extraits à venir"}{s.items.length ? ` · ${s.items.filter((i) => i.status === "done").length}/${s.items.length} vidéos prêtes` : ""}{planned ? ` · ${planned} post(s) programmé(s)` : ""}{toApprove ? ` · ${toApprove} à valider` : ""}</span></div>
              <div className="row" style={{ justifyContent: "flex-end" }}><Chip tone={tone}>{label}{active(s) && s.progress ? ` · ${s.progress} %` : ""}</Chip></div>
            </a>
          );
        })}</div>
      )}
    </>
  );
}
