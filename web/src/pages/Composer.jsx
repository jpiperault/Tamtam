import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { COMMENT_CONTROL, cropRatio, fmtDateTime, musicNote, problems, textLength, toLocalInput, warnings, withMusicNote, withUtm } from "../rules.js";
import { Chip, Dialog, Icon, Loading, NETWORKS, Net, ORDER, Seg, useRun, useToast } from "../ui.jsx";
import { LibraryDialog, TranslateBar, VisualDialog, appendSnippet } from "./ComposerTools.jsx";
import { VideoDialog } from "./VideoDialog.jsx";
import { PrepStrip } from "./Preparation.jsx";
import { TimePicks } from "./TimePicks.jsx";
import { settled, useAutosave, useLive } from "../useAutosave.js";
import { EDITABLE, FOLLOW, FOLLOW_LABELS, TT_EMPTY, addLanguage, applyTranslation, groupPayload, isEmpty, isGrouped, isStale, langName, newVersion,
  originOf, payload, snapshot, sourceText, timeOf, toTranslate, tooClose, translationItems, value, withCredit, ytFor } from "../versions.js";

const byNet = (a, b) => ORDER.indexOf(a.platform) - ORDER.indexOf(b.platform);

function MediaPicker({ projectId, chosen, onPick, onClose }) {
  const [list, setList] = useState(null);
  useEffect(() => {
    api.get(`/projects/${projectId}/media`).then(setList).catch(() => setList([]));
  }, [projectId]);
  return (
    <Dialog title="Médiathèque du projet" onClose={onClose}>
      {!list ? <Loading /> : list.length === 0 ? <div className="empty">Aucun média envoyé pour ce projet.</div> : (
        <div className="media-strip">
          {list.map((m) => (
            <button key={m.id} type="button" className="thumb" style={{ padding: 0, outline: chosen.some((c) => c.id === m.id) ? "3px solid var(--accent)" : undefined }}
              onClick={() => onPick(m)} title={m.filename}>
              {m.kind === "video" ? <video src={m.url} muted preload="metadata" /> : <img src={m.url} alt={m.filename} />}
              <span className="kind">{m.kind === "video" ? "vidéo" : "image"}</span>
            </button>
          ))}
        </div>
      )}
    </Dialog>
  );
}

function Preview({ account, text, media, link, project, autoCrop, yt }) {
  const name = account.name || project.name;
  const handle = account.handle || name;
  const first = media[0];
  const ratio = first?.kind === "image" ? cropRatio(account.platform, first.width, first.height, autoCrop) : null;
  const img = (cls) => first && (first.kind === "video"
    ? <video className={`media ${cls}`} src={first.url} muted preload="metadata" />
    : <img className={`media ${cls}`} src={first.url} alt="" style={ratio ? { aspectRatio: String(ratio), width: "100%", maxHeight: "none" } : undefined} />);
  const cut = (t, n) => (t.length > n ? <>{t.slice(0, n)}<span className="more">… plus</span></> : t);
  const av = account.avatar_url ? <img className="av" src={account.avatar_url} alt="" /> : <div className="av" />;
  switch (account.platform) {
    case "instagram":
      return (<div className="mock"><div className="who">{av}{handle}</div>{img("")}
        {media.length > 1 && <div className="small muted" style={{ padding: "4px 10px 0" }}>Carrousel de {media.length} médias</div>}
        <div className="txt"><b>{handle}</b> {cut(text, 125)}</div></div>);
    case "facebook":
      return (<div className="mock"><div className="who">{av}<div>{name}<br /><span>Page</span></div></div>
        <div className="txt">{text}{link && media.length ? `\n${link}` : ""}</div>{img("wide")}
        {link && !media.length && <div className="lnk"><b>{project.url.replace(/^https?:\/\//, "") || "votre site"}</b><br />{link}</div>}</div>);
    case "x":
    case "threads":
    case "bluesky":
      return (<div className="mock"><div className="who">{av}<div>{name} <span>@{handle}</span></div></div>
        <div className="txt">{text}{link ? `\n${link}` : ""}</div>{img("wide")}
        {account.platform !== "x" && media.length > 1 && <div className="small muted" style={{ padding: "4px 10px 8px" }}>{media.length} médias</div>}</div>);
    case "linkedin":
      return (<div className="mock"><div className="who">{av}<div>{name}<br /><span>{account.meta?.kind === "page" ? "Page" : "Profil"}</span></div></div>
        <div className="txt">{cut(`${text}${link ? `\n${link}` : ""}`, 210)}</div>{img("wide")}</div>);
    case "youtube": {
      const lines = text.trim().split("\n");
      const title = (yt?.title || "").trim() || lines[0] || "Sans titre";
      return (<div className="mock">{img("tall")}<div className="txt"><b>{title.slice(0, 100)}</b>
        <br /><span className="muted">{name} · Short{yt?.privacy && yt.privacy !== "public" ? ` · ${yt.privacy === "unlisted" ? "non répertorié" : "privé"}` : ""}</span></div></div>);
    }
    default:
      return (<div className="mock">{img("tall")}<div className="txt"><b>@{handle}</b> {cut(text, 150)}</div></div>);
  }
}
// Réglages TikTok à choisir à chaque post : écran imposé par les règles de partage de TikTok (audit).
const TT_PRIVACY = {
  PUBLIC_TO_EVERYONE: "Tout le monde", MUTUAL_FOLLOW_FRIENDS: "Amis (abonnés mutuels)",
  FOLLOWER_OF_CREATOR: "Abonnés", SELF_ONLY: "Moi uniquement",
};
const MUSIC_URL = "https://www.tiktok.com/legal/page/global/music-usage-confirmation/en";
const BC_URL = "https://www.tiktok.com/legal/page/global/bc-policy/en";

export function tiktokIssues(o, info, kinds, media) {
  const out = [];
  if (info && !info.can_post) out.push(`TikTok : ${info.message || "ce compte ne peut pas publier pour le moment, réessayez plus tard."}`);
  if (!o.privacy_level) out.push("TikTok : choisissez qui peut voir le post.");
  if (o.disclose && !o.brand_organic && !o.brand_content) out.push("TikTok : indiquez si le contenu fait votre promotion, celle d'un tiers, ou les deux.");
  if (o.disclose && o.brand_content && o.privacy_level === "SELF_ONLY") out.push("TikTok : un contenu de marque ne peut pas être privé.");
  const v = media.find((m) => m.kind === "video");
  if (info?.max_video_post_duration_sec && v?.duration_s && v.duration_s > info.max_video_post_duration_sec)
    out.push(`TikTok : la vidéo dure ${Math.round(v.duration_s)} s, ce compte accepte ${info.max_video_post_duration_sec} s au plus.`);
  return out;
}

function TikTokPanel({ account, value, onChange, info, isVideo, isPhoto, note }) {
  const o = value || TT_EMPTY;
  const set = (patch) => onChange({ ...o, ...patch });
  const label = isVideo ? "votre vidéo" : "vos photos";
  if (!info) return <div className="tt-panel"><Loading /></div>;
  return (
    <div className="tt-panel stack" id={`tt-${account.id}`}>
      <div className="row" style={{ gap: 8 }}>
        <Net platform="tiktok" />
        {info.creator_avatar_url && <img className="av" src={info.creator_avatar_url} alt="" style={{ width: 24, height: 24 }} />}
        <span>Publié sur le compte TikTok <b>{info.creator_nickname || account.name}</b></span>
      </div>
      {!info.can_post ? <div className="notice danger small"><Icon name="alert" size={16} />{info.message || "Ce compte ne peut pas publier pour le moment : réessayez plus tard."}</div> : <>
        <label className="field">Qui peut voir {label} ?
          <select className="select tt-privacy" value={o.privacy_level} onChange={(e) => set({ privacy_level: e.target.value })}>
            <option value="" disabled>Choisir…</option>
            {(info.privacy_level_options || []).map((k) => (
              <option key={k} value={k} disabled={k === "SELF_ONLY" && o.disclose && o.brand_content}
                title={k === "SELF_ONLY" && o.disclose && o.brand_content ? "Un contenu de marque ne peut pas être privé." : undefined}>{TT_PRIVACY[k] || k}</option>
            ))}
          </select>
        </label>
        <div className="field"><span className="label">Autoriser</span>
          <div className="row" style={{ gap: 16 }}>
            <label className={`check${info.comment_disabled ? " off" : ""}`}><input type="checkbox" className="tt-comment" disabled={info.comment_disabled} checked={o.allow_comment && !info.comment_disabled} onChange={(e) => set({ allow_comment: e.target.checked })} /><span>Commentaires</span></label>
            {isVideo && <label className={`check${info.duet_disabled ? " off" : ""}`}><input type="checkbox" disabled={info.duet_disabled} checked={o.allow_duet && !info.duet_disabled} onChange={(e) => set({ allow_duet: e.target.checked })} /><span>Duo</span></label>}
            {isVideo && <label className={`check${info.stitch_disabled ? " off" : ""}`}><input type="checkbox" disabled={info.stitch_disabled} checked={o.allow_stitch && !info.stitch_disabled} onChange={(e) => set({ allow_stitch: e.target.checked })} /><span>Collage</span></label>}
          </div>
        </div>
        <div className="field">
          <label className="check"><input type="checkbox" className="tt-disclose" checked={o.disclose} onChange={(e) => set({ disclose: e.target.checked, ...(e.target.checked ? {} : { brand_organic: false, brand_content: false }) })} />
            <span><b>Divulgation du contenu</b><br /><span className="small muted">Activez si ce contenu fait la promotion de vous-même, d'une marque, d'un produit ou d'un service.</span></span></label>
          {o.disclose && (
            <div className="stack" style={{ gap: 6, paddingLeft: 26, marginTop: 6 }}>
              <label className="check"><input type="checkbox" className="tt-brand-organic" checked={o.brand_organic} onChange={(e) => set({ brand_organic: e.target.checked })} />
                <span>Votre marque<br /><span className="small muted">Vous faites la promotion de vous-même ou de votre propre activité.</span></span></label>
              <label className="check" title={o.privacy_level === "SELF_ONLY" ? "La visibilité d'un contenu de marque ne peut pas être « Moi uniquement »." : undefined}>
                <input type="checkbox" className="tt-brand-content" disabled={o.privacy_level === "SELF_ONLY"} checked={o.brand_content} onChange={(e) => set({ brand_content: e.target.checked })} />
                <span>Contenu de marque<br /><span className="small muted">Vous faites la promotion d'une autre marque ou d'un tiers.{o.privacy_level === "SELF_ONLY" ? " Impossible avec la visibilité « Moi uniquement »." : ""}</span></span></label>
              {(o.brand_organic || o.brand_content) ? (
                <div className="notice small">Votre {isVideo ? "vidéo" : "publication photo"} sera étiquetée « {o.brand_content ? "Partenariat rémunéré" : "Contenu promotionnel"} ».</div>
              ) : <div className="small muted">Vous devez indiquer si votre contenu fait votre promotion, celle d'un tiers, ou les deux.</div>}
            </div>
          )}
        </div>
      </>}
      {isPhoto && <label className="check"><input type="checkbox" className="tt-auto-music" checked={o.auto_music} onChange={(e) => set({ auto_music: e.target.checked })} />
        <span>Laisser TikTok ajouter une musique<br /><span className="small muted">Déconseillé pour une promotion : vous ne choisissez pas le morceau, et il peut être interdit pour cet usage.</span></span></label>}
      {note !== null && <label className="field">Mention « musique IA »
        <input className="input tt-music-note" maxLength={150} value={note} onChange={(e) => set({ music_note: e.target.value })} placeholder="Vide : aucune mention" />
        <span className="small muted" style={{ fontWeight: 400 }}>La musique de cette vidéo est composée par une IA et TikTok demande de l'indiquer. Tamtam ajoute cette mention à la fin du texte, sauf si elle y est déjà.</span>
      </label>}
    </div>
  );
}

const YT_EMPTY = { title: "", privacy: "public", made_for_kids: false };

function YouTubePanel({ account, value, onChange, text }) {
  const o = value || YT_EMPTY;
  const set = (patch) => onChange({ ...o, ...patch });
  const first = text.trim().split("\n")[0] || "";
  return (
    <div className="tt-panel stack">
      <div className="row" style={{ gap: 8 }}><Net platform="youtube" /><span>Chaîne <b>{account.name}</b></span></div>
      <label className="field">Titre de la vidéo (100 caractères au plus)
        <input className="input yt-title" maxLength={100} value={o.title} onChange={(e) => set({ title: e.target.value })} placeholder={first ? `Vide : « ${first.slice(0, 60)} »` : "Titre"} />
        <span className="small muted" style={{ fontWeight: 400 }}>{o.title.trim() ? "Le texte du post devient la description." : "Vide : la première ligne du texte sert de titre, le reste de description."}</span>
      </label>
      <label className="field">Visibilité
        <select className="select yt-privacy" value={o.privacy} onChange={(e) => set({ privacy: e.target.value })}>
          <option value="public">Publique</option><option value="unlisted">Non répertoriée (visible avec le lien)</option><option value="private">Privée</option>
        </select>
      </label>
      <label className="check"><input type="checkbox" className="yt-kids" checked={o.made_for_kids} onChange={(e) => set({ made_for_kids: e.target.checked })} />
        <span>Vidéo conçue pour les enfants<br /><span className="small muted">Déclaration exigée par YouTube. Décochée : « Non, elle n'est pas conçue pour les enfants ».</span></span></label>
    </div>
  );
}

export function TikTokConsent({ options }) {
  const bc = options.some((o) => o?.disclose && o?.brand_content);
  return (
    <p className="small muted tt-consent" style={{ margin: 0 }}>
      En publiant, vous acceptez {bc ? <>la <a href={BC_URL} target="_blank" rel="noreferrer">Politique relative au contenu de marque</a> et </> : ""}la <a href={MUSIC_URL} target="_blank" rel="noreferrer">Confirmation d'utilisation de la musique</a> de TikTok.
    </p>
  );
}

const TONE_OPTIONS = [
  { value: "", label: "Selon le projet" }, { value: "enthousiaste", label: "Enthousiaste" },
  { value: "pro", label: "Pro" }, { value: "decontracte", label: "Décontracté" }, { value: "humour", label: "Humour" },
];

function ClaudeDialog({ projectId, project, platforms, currentText, kinds, mediaIds, hasLink, status, isAdmin, task, onAsk, onCancel, onApply, onClose, preset = "", language = "" }) {
  const [instructions, setInstructions] = useState(task?.request.instructions || preset);
  const [again, setAgain] = useState(false);       // nouvelle demande : la proposition reste jusqu'à ce qu'elle parte
  const [showMedia, setShowMedia] = useState(true);
  const [tone, setTone] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const running = task?.status === "queued" || task?.status === "running";
  const result = task?.status === "done" && !again ? task.result : null;
  const ask = async () => {
    setBusy(true); setError("");
    try {
      await onAsk({ project_id: projectId, instructions, current_text: currentText, tone,
        platforms, media_kinds: kinds, has_link: hasLink, media_ids: showMedia ? mediaIds : [], language });
      setAgain(false);
    } catch (e) {
      setError(e.message);
    }
    setBusy(false);
  };
  if (!status?.enabled) {
    return (
      <Dialog title="Rédiger avec Claude" onClose={onClose}>
        <p>Claude n'est pas encore configuré pour Tamtam : il faut une clé API Anthropic.</p>
        {isAdmin ? <a className="btn primary" href="#/admin" onClick={onClose}>Configurer dans Administration</a>
          : <p className="muted">Demandez à un administrateur de la saisir dans Administration.</p>}
      </Dialog>
    );
  }
  return (
    <Dialog title="Rédiger avec Claude" onClose={onClose}>
      {running ? (
        <div className="stack" id="ai-running">
          <p style={{ margin: 0 }}>{task.status === "queued" ? "Votre demande attend son tour." : "Claude rédige, jusqu'à une minute."}</p>
          <p className="small muted" style={{ margin: 0 }}>Vous pouvez fermer cette fenêtre et préparer un autre post. La proposition vous attendra ici et ne remplacera pas votre texte sans votre accord.</p>
          <div className="dialog-foot">
            <button type="button" className="btn" onClick={onCancel}>Annuler la demande</button>
            <button type="button" className="btn primary" onClick={onClose}>Fermer</button>
          </div>
        </div>
      ) : !result ? (
        <div className="stack">
          {task?.status === "error" && !error && <div className="notice danger"><Icon name="alert" size={16} />{task.error}</div>}
          <label className="field">Que voulez-vous annoncer ?
            <textarea id="ai-instructions" className="textarea" style={{ minHeight: 110 }} maxLength={4000} value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
              placeholder="Ex. : la version 2 sort aujourd'hui, avec le mode sombre et l'export PDF. Public : les étudiants." />
          </label>
          {currentText.trim() && <p className="small muted" style={{ margin: 0 }}>Votre texte actuel sera pris en compte : Claude l'améliore ou le réécrit selon la consigne.</p>}
          {!project.description?.trim() && <div className="notice warn small"><Icon name="alert" size={16} />Le projet n'a pas de présentation : Claude rédigera mieux si vous en ajoutez une (page Projets → Modifier).</div>}
          {mediaIds.length > 0 && (
            <label className="check small">
              <input id="ai-show-media" type="checkbox" checked={showMedia} onChange={(e) => setShowMedia(e.target.checked)} />
              <span>Montrer {mediaIds.length > 1 ? `les ${mediaIds.length} médias` : (kinds[0] === "video" ? "la vidéo" : "l'image")} à Claude pour que le texte colle à ce qu'on y voit{kinds.includes("video") ? " (quelques images extraites de la vidéo, sans le son)" : ""}.</span>
            </label>
          )}
          <div className="field"><span className="label">Ton</span><Seg label="Ton" value={tone} onChange={setTone} options={TONE_OPTIONS} /></div>
          <p className="small muted" style={{ margin: 0 }}>{language && <>Texte rédigé en : {langName(language).toLowerCase()}. </>}Réseaux : {platforms.map((p) => NETWORKS[p].label).join(", ")}.
            {status.simulated ? " Mode simulation : texte factice, sans appel à Claude." : ` ${status.used_today}/${status.daily_limit} rédactions aujourd'hui.`}</p>
          {error && <div className="notice danger"><Icon name="alert" size={16} />{error}</div>}
          <div className="dialog-foot">
            <button type="button" className="btn" onClick={onClose}>Annuler</button>
            <button type="button" className="btn primary" disabled={busy || (!instructions.trim() && !currentText.trim())} onClick={ask}>
              <Icon name="sparkle" size={16} />{busy ? "Envoi…" : "Proposer un texte"}</button>
          </div>
        </div>
      ) : (
        <div className="stack">
          {result.note && <div className="notice warn small"><Icon name="alert" size={16} />{result.note}</div>}
          <div className="ai-out"><span className="label">Texte commun</span><div className="ai-text">{result.common}</div></div>
          {ORDER.filter((p) => result.versions[p]).map((p) => (
            <div key={p} className="ai-out">
              <span className="label"><Net platform={p} size="s" /> {NETWORKS[p].label}
                {result.too_long.includes(p) && <Chip tone="bad">trop long</Chip>}</span>
              <div className="ai-text">{result.versions[p]}</div>
            </div>
          ))}
          <p className="small muted" style={{ margin: 0 }}>Relisez avant de publier : Claude peut se tromper. Vous pourrez tout modifier dans l'éditeur.</p>
          <div className="dialog-foot">
            <button type="button" className="btn" onClick={() => setAgain(true)}><Icon name="refresh" size={16} />Recommencer</button>
            <button type="button" className="btn" onClick={onCancel}>Ne pas l'utiliser</button>
            <button type="button" className="btn" onClick={() => onApply(result, false)}>Texte commun seulement</button>
            <button type="button" className="btn primary" onClick={() => onApply(result, true)}><Icon name="check" size={16} />Utiliser ces textes</button>
          </div>
        </div>
      )}
    </Dialog>
  );
}


const RECYCLE_INSTRUCTIONS = "Ce post a déjà été publié et a bien marché. Propose une nouvelle version : même message et mêmes faits, mais une autre accroche, une autre formulation et un autre angle, pour qu'il ne paraisse pas répété.";

// Version telle qu'enregistrée → version de l'écran de rédaction.
function fromPost(p, { keepTikTok }) {
  const ids = p.targets.map((t) => t.social_account_id).filter(Boolean);
  const per = (test, get) => Object.fromEntries(p.targets.filter((t) => t.social_account_id && test(t)).map((t) => [t.social_account_id, get(t)]));
  const original = p.source_hash == null;
  return newVersion({
    id: p.id, base: p.updated_at, language: p.language || "", original, status: p.status, scheduledAt: p.scheduled_at,
    locked: !EDITABLE.includes(p.status), selected: ids, body: p.body,
    overrides: per((t) => t.body_override != null, (t) => t.body_override),
    // Réglages TikTok repris seulement pour modifier le même post (TikTok interdit de les pré-remplir).
    ttOpts: keepTikTok ? per((t) => t.platform === "tiktok", (t) => ({ ...TT_EMPTY, ...(t.options || {}) })) : {},
    ytOpts: per((t) => t.platform === "youtube", (t) => ({ ...YT_EMPTY, ...(t.options || {}) })),
    mode: p.status === "draft" && !p.scheduled_at ? (original ? "draft" : "after") : "at",
    when: p.scheduled_at ? toLocalInput(new Date(p.scheduled_at)) : "",
    media: p.media, link: p.link_url, campaign: p.campaign, fbShort: Boolean(p.facebook_short_link), autoCrop: Boolean(p.auto_crop),
    comments: p.comments !== false,
  });
}

const sameField = (name, a, b) => (name === "media" ? a.map((m) => m.id).join() === b.map((m) => m.id).join() : a === b);

// Versions d'un même post. Un champ identique à celui de l'origine continue de le suivre.
function fromGroup(posts, accounts, projectId) {
  let list = posts.map((p) => fromPost(p, { keepTikTok: true }));
  const src = originOf(list);
  let delay = 0;
  list = list.map((v) => {
    if (v.key === src.key) return { ...v, original: true };
    delay += 2;        // brouillons sans date : langues décalées de 2 h en 2 h
    const stale = posts.find((p) => p.id === v.id).translation_stale;
    const same = Object.keys(FOLLOW).filter((k) => !v.locked && sameField(k, v[k], src[k]));
    return { ...v, original: false, delay, baseline: stale ? null : sourceText(src), ...Object.fromEntries(same.map((k) => [k, null])) };
  });
  const origin = originOf(list);
  return list.map((v) => ({ ...v, saved: JSON.stringify(groupPayload(v, origin, accounts, projectId, false)) }));
}

export default function Composer({ editId, copyId, recycleId, date, promo = false }) {
  const { project, projectId, rules, me } = useApp();
  const review = rules.approval_required && !me?.is_admin;
  const run = useRun();
  const toast = useToast();
  const [accounts, setAccounts] = useState(null);
  // Une version par langue (une seule, sans langue, pour un post simple). Les champs de l'écran sont ceux de `cur`.
  const [versions, setVersions, versionsRef] = useLive(() => {
    const d = new Date(Date.now() + 3600e3);
    d.setMinutes(0);
    return [newVersion({ original: true, mode: date ? "at" : "now", when: date ? (date.includes("T") ? date : `${date}T10:00`) : toLocalInput(d) })];
  });
  const [active, setActive] = useState(versions[0].key);
  const [groupId, setGroupId, groupRef] = useLive(null);
  const [removed, setRemoved, removedRef] = useLive([]);       // versions à supprimer au prochain enregistrement : { id, draft }
  const [translating, setTranslating] = useState([]);
  const [tab, setTab] = useState("all");
  const [claude, setClaude] = useState(false);
  const [ttInfo, setTtInfo] = useState({});
  const [aiStatus, setAiStatus] = useState(null);
  const [nextSlot, setNextSlot] = useState(undefined);
  const [presetAsk, setPresetAsk] = useState("");
  const [picker, setPicker] = useState(false);
  const [library, setLibrary] = useState(false);
  const [visual, setVisual] = useState(false);
  const [video, setVideo] = useState(promo);
  const closeVideo = useCallback(() => setVideo(false), []);
  const [languages, setLanguages] = useState([]);
  useEffect(() => { api.get("/ai/languages").then(setLanguages).catch(() => {}); }, []);
  const [uploading, setUploading] = useState(0);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [tried, setTried] = useState(false);       // les points à corriger s'affichent au premier clic sur Publier
  const [pv, setPv] = useState(null);              // compte montré dans l'aperçu
  const [loadedProject, setLoadedProject] = useState(projectId);
  const fileRef = useRef();

  const src = originOf(versions);
  const cur = versions.find((v) => v.key === active) || src;
  const { selected, body, overrides, ttOpts, ytOpts, mode, when } = cur;
  const [media, link, campaign, fbShort, autoCrop, comments] = ["media", "link", "campaign", "fbShort", "autoCrop", "comments"].map((k) => value(cur, src, k));
  // Modifie toujours la version affichée au moment de l'action, même si on change d'onglet pendant un envoi.
  const setter = (name) => (next) => setVersions((list) => {
    const origin = originOf(list);
    return list.map((v) => (v.key !== cur.key || v.locked ? v
      : { ...v, [name]: typeof next === "function" ? next(value(v, origin, name)) : next }));
  });
  const [setSelected, setOverrides, setTtOpts, setYtOpts, setMode, setWhen, setDelay] = ["selected", "overrides", "ttOpts", "ytOpts", "mode", "when", "delay"].map(setter);
  const [setMedia, setLink, setCampaign, setFbShort, setAutoCrop, setComments] = ["media", "link", "campaign", "fbShort", "autoCrop", "comments"].map(setter);
  const multi = versions.length > 1;
  const grouped = isGrouped(versions, groupId, removed);
  const defaults = project?.languages || [];
  const fallback = defaults[0] || "fr";

  useEffect(() => {
    let cancel = false;
    const withDefaults = (first, accs) => {
      if (defaults.length < 2) return [first];
      const base = { ...first, language: first.language || fallback };
      return defaults.filter((l) => l !== base.language).reduce((list, l) => addLanguage(list, l, accs, fallback), [base]);
    };
    // Point de départ de l'enregistrement automatique : ouvrir ou dupliquer un post ne crée rien.
    const start = (list, accs, project) => {
      const origin = originOf(list);
      setVersions(list.map((v) => ({ ...v, sent: snapshot(v, origin, accs, project) })));
    };
    (async () => {
      await settled();      // dernier enregistrement de l'écran précédent, peut-être sur ce même post
      const accs = await api.get(`/projects/${projectId}/accounts`).catch(() => []);
      if (cancel) return;
      accs.sort(byNet);
      const from = editId || copyId || recycleId;
      if (from) {
        const p = await api.get(`/posts/${from}`).catch((e) => { toast(e.message, true); return null; });
        if (!p || cancel) return;
        if (editId) {
          let posts = [p];
          if (p.group_id) {
            try {
              posts = await Promise.all(p.versions.map((v) => (v.id === p.id ? p : api.get(`/posts/${v.id}`))));
            } catch (e) { toast(e.message, true); return; }       // sans toutes les versions, rien n'est modifiable
            if (cancel) return;
          }
          const list = fromGroup(posts, accs, p.project_id);
          start(list, accs, p.project_id);
          setActive(list.find((v) => v.id === p.id).key);
          setGroupId(p.group_id || null);
        } else {
          // Copie ou recyclage : nouveau post à partir de cette langue seulement.
          const v = fromPost(p, { keepTikTok: false });
          const first = { ...v, id: null, base: null, original: true, status: "", locked: false, scheduledAt: null, mode: "now",
            when: versions[0].when, overrides: recycleId ? {} : v.overrides };
          const list = withDefaults(first, accs);
          start(list, accs, p.project_id);
          setActive(list[0].key);
        }
        setAccounts(accs);
        setLoadedProject(p.project_id);
        if (recycleId) {
          // Recyclage : nouvelle version d'un post publié. Claude propose une autre formulation.
          setPresetAsk(RECYCLE_INSTRUCTIONS);
          setAiStatus(await api.get("/ai/status").catch(() => ({ enabled: false })));
          if (!cancel) setClaude(true);
        }
      } else {
        const { mode: m, when: w } = originOf(versionsRef.current);
        start(withDefaults(newVersion({ key: "main", original: true, mode: m, when: w,
          selected: accs.filter((a) => a.status === "ok").map((a) => a.id) }), accs), accs, projectId);
        setActive("main");
        setAccounts(accs);
        setLoadedProject(projectId);
        setTab("all");
      }
    })();
    return () => { cancel = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, editId, copyId, recycleId, toast]);
  useEffect(() => {
    // Post créé dans un autre projet avant de changer de projet : l'adresse ne doit plus le désigner.
    if (!editId && /^#\/nouveau\/\d/.test(window.location.hash)) window.history.replaceState(null, "", "#/nouveau");
  }, [editId]);
  const auto = useAutosave({ ready: Boolean(accounts) && loadedProject === projectId, projectId, accounts, recycleId,
    versions, setVersions, versionsRef, setGroupId, groupRef, removed, setRemoved, removedRef });
  const task = auto.prep.tasks.find((t) => t.post_id === cur.id);
  const taskRunning = task?.status === "queued" || task?.status === "running";
  const slotCount = (project?.slots || []).length;
  useEffect(() => {
    if (!slotCount) { setNextSlot(null); return; }
    api.get(`/projects/${projectId}/slots/next?count=1`).then((r) => setNextSlot(r.next[0] || null)).catch(() => setNextSlot(null));
  }, [projectId, slotCount, editId]);

  const chosen = useMemo(() => (accounts || []).filter((a) => selected.includes(a.id)), [accounts, selected]);
  const kinds = media.map((m) => m.kind);
  const textFor = (id) => (overrides[id] ?? body);
  const hasLink = Boolean(link.trim());
  const shortLink = `${rules.public_url}/l/…`;
  const hasFacebook = chosen.some((a) => a.platform === "facebook");
  const linkFor = (platform) => {
    if (!hasLink || !rules.rules[platform].link_in_text) return "";
    if (platform === "facebook" && !fbShort) return withUtm(link.trim(), "facebook", campaign.trim()) || link.trim();
    return shortLink;
  };
  // Mention à ajouter sur ce compte TikTok (null : aucune musique IA dans les médias). Même ordre que le serveur.
  const noteFor = (v, a) => (a.platform === "tiktok" && value(v, src, "media").some((m) => m.ai_music)
    ? musicNote(rules, v.ttOpts[a.id], [a.language, v.language, defaults[0]]) : null);
  const sentText = (v, a) => withMusicNote(v.overrides[a.id] ?? v.body, noteFor(v, a) || "");
  const ttChosen = chosen.filter((a) => a.platform === "tiktok");
  const ttAll = (accounts || []).filter((a) => a.platform === "tiktok" && versions.some((v) => !v.locked && v.selected.includes(a.id)));
  const ttKey = ttAll.map((a) => a.id).join(",");
  useEffect(() => {
    // Infos du créateur TikTok lues à chaque ouverture de l'écran (exigence TikTok) : pseudo, visibilités permises…
    ttAll.forEach((a) => {
      api.get(`/accounts/${a.id}/tiktok-creator`).then((info) => setTtInfo((s) => ({ ...s, [a.id]: info })))
        .catch((e) => setTtInfo((s) => ({ ...s, [a.id]: { can_post: false, message: e.message } })));
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ttKey]);
  // Versions à envoyer : pas celles déjà parties, ni celles déjà programmées et inchangées.
  const sendable = (list) => list.filter((v) => !v.locked && (!grouped || !v.id || v.status === "draft"
    || JSON.stringify(groupPayload(v, originOf(list), accounts, projectId, false)) !== v.saved));
  const toSend = !accounts ? [] : sendable(versions);
  const issuesOf = (v) => {
    const out = [];
    const list = accounts.filter((a) => v.selected.includes(a.id));
    const files = value(v, src, "media");
    const vKinds = files.map((m) => m.kind);
    const vLink = Boolean(value(v, src, "link").trim());
    list.forEach((a) => out.push(...problems(rules, a.platform, sentText(v, a), vKinds, vLink)));
    list.filter((a) => a.platform === "tiktok").forEach((a) => out.push(...tiktokIssues(v.ttOpts[a.id] || TT_EMPTY, ttInfo[a.id], vKinds, files)));
    const long = files.find((m) => m.kind === "video" && m.duration_s > 180);
    if (long) list.filter((a) => a.platform === "youtube" || a.platform === "bluesky").forEach((a) => out.push(`${NETWORKS[a.platform].label} : la vidéo dure ${Math.round(long.duration_s)} s, 3 minutes au plus.`));
    if (multi) {
      if (toTranslate(v, src)) out.push("le texte n'est pas encore traduit.");
      if (!list.length) out.push("choisissez au moins un compte, ou retirez cette langue.");
      if (v.mode === "draft") out.push("choisissez quand publier.");
    }
    return out.map((t) => (multi ? `${langName(v.language)} · ${t}` : t));
  };
  const issues = [...new Set(toSend.flatMap(issuesOf))];
  const notes = useMemo(() => [...new Set(chosen.flatMap((a) => warnings(a.platform, kinds, a, hasLink)))], [chosen, media, link]); // eslint-disable-line

  if (!accounts) return <Loading />;
  if (loadedProject !== projectId) {
    return <div className="notice warn">Ce post appartient à un autre projet. Choisissez ce projet dans la barre latérale pour le modifier.</div>;
  }

  const toggle = (a) => {
    setSelected((s) => (s.includes(a.id) ? s.filter((x) => x !== a.id) : [...s, a.id]));
    if (tab === a.id) setTab("all");
  };
  const upload = async (files) => {
    if (cur.locked) return;
    for (const f of files) {
      setUploading((n) => n + 1);
      const m = await run(() => api.upload(`/projects/${projectId}/media`, f));
      setUploading((n) => n - 1);
      if (m) setMedia((cur) => [...cur, m]);
      if (m && !auto.isAlive()) auto.save();      // envoi terminé après avoir quitté l'écran
    }
  };
  const insertSnippet = (sn) => { editText(appendSnippet(tab === "all" ? body : textFor(tab), sn)); setLibrary(false); };
  const applyTranslations = (texts) => setOverrides((o) => ({ ...o, ...texts }));
  const editText = (text) => setVersions((list) => {
    const origin = originOf(list);
    return list.map((v) => {
      if (v.key !== cur.key || v.locked) return v;
      const next = tab === "all" ? { ...v, body: text } : { ...v, overrides: { ...v.overrides, [tab]: text } };
      // Première saisie à la main dans une traduction : elle part des textes d'origine actuels.
      return isEmpty(v) ? { ...next, baseline: sourceText(origin) } : next;
    });
  });
  // Musique CC BY : l'auteur doit être cité dans chaque texte publié avec la vidéo, dans toutes les langues qui l'utilisent.
  const addCredit = (credit) => {
    setVersions((list) => {
      const origin = originOf(list);
      return withCredit(list, (v) => v.key === cur.key || (cur.key === origin.key && v.media === null && !isEmpty(v)), credit);
    });
    toast("Crédit de la musique ajouté au texte : gardez-le, la licence l'exige. Vérifiez la longueur pour chaque réseau.");
  };
  const resetOverride = () => setOverrides((o) => {
    const n = { ...o };
    delete n[tab];
    return n;
  });

  // --- Langues
  const openVersion = (v) => { setActive(v.key); setTab("all"); };
  const free = languages.filter((l) => !versions.some((v) => v.language === l.code) && !(l.code === fallback && !src.language));
  const addLang = (code) => {
    const list = addLanguage(versions, code, accounts, fallback);
    setVersions(list);
    openVersion(list[list.length - 1]);
  };
  const removeLang = (v) => {
    const extra = !v.id ? "" : v.status === "draft" ? " Elle sera supprimée de Tamtam." : " Elle sera supprimée de Tamtam à l'enregistrement.";
    if ((v.id || !isEmpty(v)) && !window.confirm(`Retirer la version en ${langName(v.language).toLowerCase()} ?${extra}`)) return;
    if (v.id) setRemoved((l) => [...l, { id: v.id, draft: v.status === "draft" }]);
    setVersions((list) => list.filter((x) => x.key !== v.key));
    openVersion(src);
  };
  const translate = async (targets) => {
    const filled = targets.filter((v) => !isEmpty(v));
    if (filled.length && !window.confirm(`Remplacer les textes déjà écrits en ${filled.map((v) => langName(v.language).toLowerCase()).join(", ")} ?`)) return;
    const baseline = sourceText(src);
    setTranslating(targets.map((v) => v.key));
    for (const v of targets) {
      const items = translationItems(v, src, accounts);
      try {
        if (!items.length) throw new Error("Écrivez d'abord le texte d'origine.");
        // eslint-disable-next-line no-await-in-loop
        const r = await api.post("/ai/translate", { project_id: projectId, has_link: Boolean(value(v, src, "link").trim()), items });
        if (!applyTranslation(v, src, items, r.texts, baseline)) throw new Error("traduction incomplète, rien n'a été remplacé : relancez.");
        setVersions((list) => list.map((x) => (x.key === v.key ? applyTranslation(x, src, items, r.texts, baseline) : x)));
        toast([`${langName(v.language)} : traduction prête, relisez-la.`, r.note, r.too_long.length ? "Un texte est trop long : raccourcissez-le." : ""].filter(Boolean).join(" "));
      } catch (e) { toast(`${langName(v.language)} : ${e.message}`, true); }
      setTranslating((l) => l.filter((k) => k !== v.key));
      if (!auto.isAlive()) auto.save();      // traduction terminée après avoir quitté l'écran
    }
  };
  const todo = versions.filter((v) => toTranslate(v, src) || isStale(v, src));
  const own = Object.keys(FOLLOW).filter((k) => cur[k] !== null);
  const isOrigin = cur.key === src.key;
  const whenLabel = (v) => {
    if (v.locked) return "déjà publiée ou en cours d'envoi";
    if (v.mode === "now") return "maintenant";
    if (v.mode === "queue") return "prochain créneau libre";
    const t = timeOf(v, src);
    if (t !== null) return fmtDateTime(new Date(t).toISOString());
    return v.mode === "after" ? `${v.delay} h après l'original` : "à choisir";
  };

  // Enregistrement par un bouton. L'enregistrement automatique est arrêté, et relancé seulement en cas d'échec.
  const save = async (asDraft) => {
    if (grouped && !toSend.length && !removed.length) {
      if (asDraft) window.location.hash = "#/preparation"; else toast("Aucun changement à enregistrer");
      return;
    }
    setBusy(true);
    await auto.stop();
    const list = versionsRef.current;      // avec l'identifiant donné par le dernier enregistrement automatique
    const origin = originOf(list);
    const group = groupRef.current;
    const drop = removedRef.current;
    const extra = (v) => ({ base_updated_at: v.base || null, recycled_from: recycleId || null });
    let done;
    let m;
    try {
      if (isGrouped(list, group, drop)) {
        const out = sendable(list);
        const n = out.length;
        const anyNow = !asDraft && out.some((v) => v.mode === "now");
        m = asDraft || !n ? "draft" : "at";
        await api.post("/post-groups", { project_id: projectId, group_id: group, remove: drop.map((r) => r.id),
          versions: out.map((v) => ({ ...groupPayload(v, origin, accounts, projectId, asDraft), ...extra(v) })) });
        done = !n ? "Version supprimée" : asDraft ? (n > 1 ? `Brouillons enregistrés dans ${n} langues` : "Brouillon enregistré")
          : review ? "Envoyé pour validation : un administrateur doit accepter chaque langue avant qu'elle parte"
            : anyNow ? "Envoi lancé : suivez chaque langue dans Publications" : n > 1 ? `Post programmé dans ${n} langues` : "Post programmé";
      } else {
        const v = list[0];
        m = asDraft ? "draft" : v.mode;
        const data = { ...payload(v, origin, accounts, projectId, asDraft), ...extra(v) };
        await (v.id ? api.put(`/posts/${v.id}`, data) : api.post("/posts", data));
        done = m === "draft" ? "Brouillon enregistré" : review ? "Post envoyé pour validation : un administrateur doit l'accepter avant qu'il parte" : m === "queue" ? "Post ajouté à la file : il partira au prochain créneau libre" : m === "now" ? `Envoi lancé : suivez-le dans Publications${ttChosen.length ? ". TikTok peut mettre quelques minutes à traiter le post avant qu'il apparaisse sur votre profil" : ""}` : "Post programmé";
      }
    } catch (e) {
      setBusy(false);
      auto.resume();
      if (e.status === 409 && list.some((v) => v.id)) auto.conflict(e.message);
      toast(e.message, true);
      return;
    }
    setBusy(false);
    toast(done);
    window.location.hash = m === "draft" ? "#/preparation" : review ? "#/publications?status=review" : "#/publications";
  };
  const otherPost = async () => {
    if (!versions.some((v) => v.id) && !auto.dirty) { toast("Ce post est encore vide : vous pouvez l'utiliser"); return; }
    if (auto.dirty && !(await auto.save()) && !window.confirm("Vos derniers changements ne sont pas enregistrés. Continuer quand même ?")) return;
    window.location.hash = `#/nouveau?n=${Date.now()}`;
  };

  // --- Claude et vidéos, en arrière-plan
  const askClaude = async (body) => {
    const v = await auto.ensure(cur.key);
    await api.post(`/posts/${v.id}/claude`, body);
    await auto.refresh();
  };
  const closeTask = async () => {
    setClaude(false);
    if (task) await run(() => api.del(`/post-tasks/${task.id}`));
    await auto.refresh();
  };
  // Brouillon auquel ajouter la vidéo, ou null si ce post n'est pas un brouillon.
  const videoTarget = async () => (cur.locked || (cur.id && cur.status !== "draft") ? null : (await auto.ensure(cur.key)).id);

  const openClaude = async () => {
    setAiStatus(await api.get("/ai/status").catch(() => ({ enabled: false })));
    setClaude(true);
  };
  const applyClaude = (r, perNetwork) => {
    const ov = {};
    if (perNetwork) chosen.forEach((a) => { const v = r.versions[a.platform]; if (v && v !== r.common) ov[a.id] = v; });
    setVersions((list) => {
      const origin = originOf(list);
      return list.map((v) => (v.key !== cur.key || v.locked ? v : { ...v, body: r.common, overrides: ov,
        baseline: v.key === origin.key ? v.baseline : sourceText(origin) }));
    });
    setTab("all");
    closeTask();
    toast(perNetwork ? "Textes de Claude appliqués : relisez chaque onglet" : "Texte de Claude appliqué");
  };

  const twins = (a) => chosen.filter((b) => b.platform === a.platform).length > 1;
  const tabName = (a) => `${NETWORKS[a.platform].label}${twins(a) ? ` ${a.handle ? `@${a.handle}` : a.name}` : ""}${a.language && a.language !== cur.language ? ` (${a.language.toUpperCase()})` : ""}`;
  const tabs = [["all", "Texte commun"], ...chosen.map((a) => [a.id, `${tabName(a)}${overrides[a.id] != null ? " •" : ""}`])];
  const tabAccount = chosen.find((a) => a.id === tab);
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{editId ? "Modifier le post" : recycleId ? "Recycler un post" : "Nouveau post"}</h1>
          <p>{project.name} · un message, chaque réseau dans son format.</p>
        </div>
        <span id="autosave" className="small muted" role="status" data-state={auto.state.status === "conflict" || auto.state.status === "error" ? auto.state.status : auto.dirty ? "dirty" : auto.state.status}>
          {auto.state.status === "conflict" ? "Enregistrement arrêté" : auto.state.status === "error" ? `Pas enregistré : ${auto.state.message}`
            : auto.dirty || auto.state.status === "saving" ? "Enregistrement…" : auto.state.status === "saved" ? "Brouillon enregistré"
              : versions.some((v) => v.id && v.status !== "draft") ? "Post déjà programmé ou envoyé : enregistrez avec le bouton" : "Enregistrement automatique"}</span>
      </div>
      <PrepStrip currentIds={versions.map((v) => v.id).filter(Boolean)} onNew={otherPost} />
      {auto.state.status === "conflict" && (
        <div className="notice danger" id="conflict" style={{ marginBottom: 16 }}><Icon name="alert" size={16} />
          <div className="stack" style={{ gap: 8 }}><span>{auto.state.message[0].toUpperCase() + auto.state.message.slice(1)}. Vos changements restent à l'écran, mais ne sont plus enregistrés.</span>
            <div className="row" style={{ gap: 8 }}>
              <button type="button" id="conflict-reload" className="btn small" onClick={auto.reload}>Abandonner mes changements et recharger</button>
              <button type="button" id="conflict-keep" className="btn small" onClick={auto.keepMine}>Garder ma version</button></div></div></div>
      )}
      {accounts.length === 0 && (
        <div className="notice warn" style={{ marginBottom: 16 }}>
          Aucun compte connecté pour ce projet. <a href="#/comptes">Connecter un compte</a>
        </div>
      )}
      <div className="compose">
        <div className="card stack">
          <div className="field" id="langs">
            <span className="label">{grouped ? "Langues : un post par langue" : "Langues"}</span>
            <div className="langs">
              {grouped && versions.map((v) => {
                const [tone, text] = v.locked ? ["neutral", "publiée"] : translating.includes(v.key) ? ["info", "traduction…"]
                  : toTranslate(v, src) ? ["warn", "à traduire"] : isStale(v, src) ? ["warn", "à revoir"] : v.key === src.key ? ["neutral", "original"] : isEmpty(v) ? ["neutral", "vide"] : ["ok", "prête"];
                return (
                  <button key={v.key} type="button" className="lang" data-lang={v.language} aria-pressed={v.key === cur.key} onClick={() => openVersion(v)}>
                    {langName(v.language)} <Chip tone={tone}>{text}</Chip></button>
                );
              })}
              {free.length > 0 && (
                <select id="add-lang" className="select small" style={{ width: "auto" }} aria-label="Ajouter une langue" value="" disabled={translating.length > 0}
                  onChange={(e) => e.target.value && addLang(e.target.value)}>
                  <option value="">+ Ajouter une langue</option>
                  {free.map((l) => <option key={l.code} value={l.code}>{langName(l.code)}</option>)}
                </select>
              )}
            </div>
            {!grouped && <span className="small muted" style={{ fontWeight: 400 }}>Facultatif. Votre texte est considéré en {langName(fallback).toLowerCase()} ; vous pourrez changer sa langue après en avoir ajouté une.</span>}
            {grouped && isOrigin && !cur.locked && (
              <div className="row" style={{ gap: 8 }}>
                <label className="small row" style={{ gap: 6 }}>Langue de ce texte
                  <select id="source-lang" className="select small" style={{ width: "auto" }} value={cur.language} disabled={translating.length > 0}
                    onChange={(e) => setter("language")(e.target.value)}>
                    {!cur.language && <option value="">À choisir</option>}
                    {languages.filter((l) => l.code === cur.language || !versions.some((v) => v.language === l.code)).map((l) => <option key={l.code} value={l.code}>{langName(l.code)}</option>)}
                  </select></label>
                {todo.length > 0 && !isEmpty(src) && <button type="button" id="translate-all" className="btn small" disabled={translating.length > 0} onClick={() => translate(todo)}>
                  <Icon name="sparkle" size={14} />{translating.length ? "Traduction…" : `Traduire avec Claude (${todo.length} langue${todo.length > 1 ? "s" : ""})`}</button>}
              </div>
            )}
            {grouped && !isOrigin && !cur.locked && (
              <div className="row" style={{ gap: 8 }}>
                <button type="button" id="translate-one" className="btn small" disabled={translating.length > 0 || isEmpty(src)} onClick={() => translate([cur])}>
                  <Icon name="sparkle" size={14} />{translating.includes(cur.key) ? "Traduction…" : `${isEmpty(cur) ? "Traduire" : "Retraduire"} depuis l'original avec Claude`}</button>
                {isStale(cur, src) && <button type="button" id="mark-ok" className="btn small" onClick={() => setter("baseline")(sourceText(src))}>
                  <Icon name="check" size={14} />C'est à jour</button>}
                <button type="button" id="remove-lang" className="btn small ghost" disabled={translating.length > 0} onClick={() => removeLang(cur)}><Icon name="trash" size={14} />Retirer cette langue</button>
              </div>
            )}
            {isStale(cur, src) && <div className="notice warn small"><Icon name="alert" size={16} />L'original a changé depuis cette traduction. Corrigez-la ou retraduisez-la, puis relisez. Rien n'est remplacé sans votre accord.</div>}
            {grouped && cur.locked && <div className="notice info small"><Icon name="alert" size={16} />Cette version est publiée ou en cours d'envoi : elle ne se modifie plus. Vous pouvez encore modifier les autres langues ou en ajouter.</div>}
            {multi && !isOrigin && !cur.locked && <span className="small muted" style={{ fontWeight: 400 }}>
              {own.length === 0 ? "Les médias, le lien et les autres options suivent l'original. Si vous les modifiez ici, ils changent seulement pour cette langue."
                : <>Propre à cette langue : {own.map((k) => FOLLOW_LABELS[k]).join(", ")}. <button type="button" id="follow-origin" className="btn ghost small"
                  onClick={() => setVersions((list) => list.map((v) => (v.key === cur.key ? { ...v, ...Object.fromEntries(own.map((k) => [k, null])) } : v)))}>Reprendre ceux de l'original</button></>}
            </span>}
          </div>

          <fieldset className="plain" disabled={cur.locked || translating.includes(cur.key)}>
          <div className="field">
            <span className="label">Publier sur</span>
            <div className="targets">
              {accounts.map((a) => (
                <button key={a.id} type="button" className="target" aria-pressed={selected.includes(a.id)} onClick={() => toggle(a)}
                  title={a.status !== "ok" ? "Ce compte doit être reconnecté" : undefined}>
                  <Net platform={a.platform} />
                  <span>{NETWORKS[a.platform].label} <span className="sub">{a.handle ? `@${a.handle}` : a.name}</span></span>
                  {a.status !== "ok" && <Chip tone="bad">à reconnecter</Chip>}
                </button>
              ))}
              <a className="target" href="#/comptes" style={{ textDecoration: "none", color: "var(--muted)", paddingLeft: 12 }}>
                <Icon name="plus" size={16} /> Ajouter
              </a>
            </div>
          </div>

          <div className="field">
            <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
              <span className="label">Texte</span>
              <button type="button" id="btn-claude" className="btn small" disabled={chosen.length === 0}
                title={chosen.length === 0 ? "Choisissez d'abord un compte" : "Proposer un texte avec Claude"} onClick={openClaude}>
                <Icon name="sparkle" size={14} />Rédiger avec Claude</button>
            </div>
            <div className="tabs" role="tablist">
              {tabs.map(([k, l]) => (
                <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>
              ))}
            </div>
            <textarea id="post-text" className="textarea" aria-label="Texte du post" value={tab === "all" ? body : textFor(tab)}
              onChange={(e) => editText(e.target.value)} placeholder="Qu'avez-vous à annoncer ?" />
            {task && (
              <div id="claude-task" data-status={task.status} className={`notice small ${task.status === "error" ? "danger" : "info"}`} style={{ alignItems: "center" }}>
                <Icon name="sparkle" size={16} />
                <span className="grow">{taskRunning ? "Claude prépare un texte. Vous pouvez continuer ici ou préparer un autre post."
                  : task.status === "done" ? "La proposition de Claude est prête. Votre texte n'a pas changé." : `Claude : ${task.error}`}</span>
                {!taskRunning && <button type="button" id="claude-open" className="btn small" onClick={openClaude}>{task.status === "done" ? "Voir" : "Réessayer"}</button>}
                {task.status === "error" && <button type="button" className="btn small ghost" aria-label="Fermer ce message" onClick={closeTask}><Icon name="close" size={14} /></button>}
              </div>
            )}
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div className="meters">
                {chosen.map((a) => {
                  const n = textLength(rules, a.platform, sentText(cur, a), hasLink);
                  const lim = rules.rules[a.platform].text;
                  return (
                    <span key={a.id} className={`meter${n > lim ? " over" : ""}`} title={NETWORKS[a.platform].label}>
                      <Net platform={a.platform} size="s" /><i><b style={{ width: `${Math.min(100, (n / Math.min(lim, 2200)) * 100)}%` }} /></i>
                      <span className="mono">{n}/{lim > 9999 ? "∞" : lim}</span>
                    </span>
                  );
                })}
              </div>
              <span className="small muted" style={{ fontWeight: 400 }}>
                {tab === "all" ? "Ouvrez l'onglet d'un réseau pour adapter le texte à ce réseau seulement."
                  : overrides[tab] != null ? <>Texte adapté pour {NETWORKS[tabAccount?.platform]?.label}. <button type="button" className="btn ghost small" onClick={resetOverride}>Revenir au texte commun</button></>
                    : "Utilise le texte commun. Tapez pour l'adapter."}
              </span>
            </div>
          </div>

          <div className="row" style={{ gap: 8, marginTop: -6 }}>
            <button type="button" id="btn-library" className="btn small" onClick={() => setLibrary(true)}><Icon name="folder" size={14} />Bibliothèque : hashtags, signatures…</button>
          </div>
          <TranslateBar projectId={projectId} accounts={chosen.filter((a) => a.language !== cur.language)} body={body} hasLink={hasLink} languages={languages} onApply={applyTranslations} />

          <div className="field">
            <span className="label">Médias</span>
            <div className="media-strip"
              onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); upload([...e.dataTransfer.files]); }}>
              {media.map((m) => (
                <div key={m.id} className="thumb">
                  {m.kind === "video" ? <video src={m.url} muted preload="metadata" /> : <img src={m.url} alt={m.filename || ""} />}
                  <span className="kind">{m.kind === "video" ? "vidéo" : "image"}</span>
                  <button type="button" className="x" aria-label="Retirer ce média" onClick={() => setMedia((c) => c.filter((x) => x.id !== m.id))}>
                    <Icon name="close" size={12} stroke={3} />
                  </button>
                </div>
              ))}
              <button type="button" className={`drop${over ? " over" : ""}`} onClick={() => fileRef.current.click()}>
                {uploading ? "Envoi…" : <span><Icon name="upload" /><br />Ajouter ou déposer</span>}
              </button>
              <button type="button" className="drop" onClick={() => setPicker(true)}><span><Icon name="image" /><br />Médiathèque</span></button>
              <button type="button" id="btn-visual" className="drop" onClick={() => setVisual(true)}><span><Icon name="sparkle" /><br />Créer un visuel</span></button>
              <button type="button" id="btn-video" className="drop" onClick={() => setVideo(true)}><span><Icon name="play" /><br />Créer une vidéo</span></button>
              {auto.prep.videos.filter((v) => v.post_id === cur.id && (v.status === "queued" || v.status === "rendering")).map((v) => (
                <div key={v.id} className="drop vid-wait"><span>{v.status === "rendering" ? `Vidéo : ${v.progress} %` : v.ahead ? `${v.ahead} vidéo${v.ahead > 1 ? "s" : ""} avant la vôtre` : "Vidéo en attente"}</span></div>))}
              <input ref={fileRef} type="file" accept="image/*,video/mp4,video/quicktime" multiple hidden
                onChange={(e) => { upload([...e.target.files]); e.target.value = ""; }} />
            </div>
            <span className="small muted" style={{ fontWeight: 400 }}>Images converties en JPEG (2048 px au plus) ; vidéos MP4 ou MOV. Instagram et TikTok exigent un média.</span>
            {kinds.includes("image") && (
              <label className="check small">
                <input id="post-autocrop" type="checkbox" checked={autoCrop} onChange={(e) => setAutoCrop(e.target.checked)} />
                <span>Adapter le cadrage des images à chaque réseau : Instagram 4:5, TikTok 9:16, X 16:9 (recadrage au centre, Facebook garde l'original). Voir l'aperçu à droite.
                  {!autoCrop && " Sinon, seule une image refusée par Instagram (trop haute ou trop large) est recadrée."}</span>
              </label>
            )}
          </div>

          <div className="grid2">
            <label className="field">Lien à promouvoir (facultatif)
              <input id="post-link" className="input" type="url" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://" />
              {!link.trim() && project.url && (
                <button type="button" className="btn ghost small" style={{ alignSelf: "flex-start" }} onClick={() => setLink(project.url)}>
                  <Icon name="link" size={14} />Ajouter l'adresse du projet</button>
              )}
            </label>
            <label className="field">Campagne (pour les statistiques)
              <input id="post-campaign" className="input" value={campaign} onChange={(e) => setCampaign(e.target.value)} placeholder="lancement-v2" />
            </label>
          </div>
          {hasLink && (
            <div className="utm">
              Lien court ajouté au post sur X{fbShort ? " et Facebook" : ""} : <span className="mono">{shortLink}</span>, un par réseau, pour compter les clics.
              <br />Il redirige vers : <span className="mono">{withUtm(link.trim(), "RESEAU", campaign.trim()) || "adresse invalide"}</span>
              {hasFacebook && (
                <label className="check" style={{ marginTop: 8 }}>
                  <input id="post-fb-short" type="checkbox" checked={fbShort} onChange={(e) => setFbShort(e.target.checked)} />
                  <span>Facebook : utiliser aussi le lien court suivi (compte les clics). Sinon, le lien direct vers votre page est publié.</span>
                </label>
              )}
            </div>
          )}

          {chosen.length > 0 && (() => {
            const open = [...new Set(chosen.filter((a) => !COMMENT_CONTROL.includes(a.platform)).map((a) => NETWORKS[a.platform]?.label || a.platform))];
            return (
              <label className="check small" id="post-comments-wrap">
                <input id="post-comments" type="checkbox" checked={comments} onChange={(e) => setComments(e.target.checked)} />
                <span>Autoriser les commentaires.
                  {!comments && open.length > 0 && ` ${open.join(", ")} : le réseau ne permet pas de les fermer depuis Tamtam, ils resteront ouverts.`}
                  {!comments && chosen.some((a) => a.platform === "bluesky") && " Bluesky : vous pourrez les rouvrir après la publication."}</span>
              </label>
            );
          })()}

          <div className="field">
            <span className="label">Quand</span>
            <div className="row">
              <Seg label="Moment de publication" value={mode} onChange={setMode}
                options={[...(multi && !isOrigin ? [{ value: "after", label: "Après l'original" }] : []), { value: "now", label: "Maintenant" }, { value: "at", label: "Programmer" }, { value: "queue", label: "Prochain créneau" }]} />
              {mode === "after" && multi && !isOrigin && (
                <select id="post-delay" className="select" style={{ width: "auto" }} aria-label="Délai après l'original" value={cur.delay} onChange={(e) => setDelay(Number(e.target.value))}>
                  {[...new Set([1, 2, 4, 6, 12, 24, 48, cur.delay])].sort((x, y) => x - y).map((h) => <option key={h} value={h}>{h} h après</option>)}
                </select>
              )}
              {mode === "at" && <input id="post-when" className="input" type="datetime-local" style={{ width: "auto" }} value={when} onChange={(e) => setWhen(e.target.value)} />}
              {mode === "at" && <TimePicks value={when} onPick={setWhen} />}
              {mode === "queue" && (slotCount === 0
                ? <span className="small muted">Ce projet n'a pas de créneaux. <a href="#/projets">Les définir dans Projets</a></span>
                : multi ? <span className="small" id="next-slot">Chaque langue prend un créneau libre différent.</span> : <span className="small" id="next-slot">{nextSlot ? <>Prochain créneau libre : <b>{fmtDateTime(nextSlot)}</b></> : nextSlot === null ? "Aucun créneau libre" : "…"}</span>)}
            </div>
          </div>

          {ttChosen.length > 0 && (
            <div className="field">
              <span className="label">Réglages TikTok</span>
              {ttChosen.map((a) => <TikTokPanel key={a.id} account={a} info={ttInfo[a.id]} isVideo={kinds.includes("video")}
                isPhoto={kinds.includes("image") && !kinds.includes("video")} note={noteFor(cur, a)}
                value={ttOpts[a.id]} onChange={(v) => setTtOpts((s) => ({ ...s, [a.id]: v }))} />)}
            </div>
          )}

          {chosen.some((a) => a.platform === "youtube") && (
            <div className="field">
              <span className="label">Réglages YouTube</span>
              {chosen.filter((a) => a.platform === "youtube").map((a) => <YouTubePanel key={a.id} account={a} text={textFor(a.id)}
                value={ytFor(cur, src, a.id)} onChange={(v) => setYtOpts((s) => ({ ...s, [a.id]: v }))} />)}
            </div>
          )}

          </fieldset>

          {multi && (
            <div className="field" id="plan"><span className="label">Récapitulatif</span>
              {versions.map((v) => <span key={v.key} className="small" style={{ fontWeight: 400 }}><b>{langName(v.language)}</b> : {whenLabel(v)} · {v.selected.length} compte{v.selected.length > 1 ? "s" : ""}
                {!v.locked && !toSend.includes(v) && <span className="muted"> · déjà enregistrée, inchangée</span>}</span>)}
              {tooClose(versions, src).map((t) => <div key={t} className="notice warn small"><Icon name="alert" size={16} />{t}</div>)}
            </div>
          )}

          {tried && issues.length > 0 && <div className="stack" id="issues" style={{ gap: 6 }}>{issues.map((t) => <div key={t} className="notice danger"><Icon name="alert" size={16} />{t}</div>)}</div>}
          {notes.length > 0 && <div className="stack" style={{ gap: 6 }}>{notes.map((t) => <div key={t} className="notice warn"><Icon name="alert" size={16} />{t}</div>)}</div>}

          {review && multi && <p className="small muted" style={{ margin: 0 }}>Validation à deux : un administrateur doit accepter chaque langue avant qu'elle parte.</p>}
          {review && !multi && <p className="small muted" style={{ margin: 0 }}>Validation à deux : un administrateur doit accepter ce post avant qu'il parte {mode === "now" ? "(il partira dès la validation)" : "(à l'heure choisie, ou dès la validation si elle est passée)"}.</p>}
          {ttAll.length > 0 && <TikTokConsent options={versions.filter((v) => !v.locked).flatMap((v) => ttAll.filter((a) => v.selected.includes(a.id)).map((a) => v.ttOpts[a.id]))} />}
          <div className="actions sticky-actions">
            <span className="small muted grow actions-when">{multi ? `${toSend.length} langue${toSend.length > 1 ? "s" : ""} à envoyer` : chosen.length ? `${chosen.length} compte${chosen.length > 1 ? "s" : ""} · ${whenLabel(cur)}` : "Aucun compte choisi"}
              {!tried && issues.length > 0 && <span className="actions-todo"> · {issues.length} point{issues.length > 1 ? "s" : ""} à corriger</span>}</span>
            <button type="button" id="save-draft" className="btn" disabled={busy || translating.length > 0} onClick={() => save(true)}>{toSend.length > 1 ? "Enregistrer les brouillons" : "Enregistrer le brouillon"}</button>
            <button type="button" id="save-post" className="btn primary" disabled={busy || translating.length > 0 || uploading > 0 || (multi ? !toSend.length && !removed.length : chosen.length === 0)}
              title={uploading > 0 ? "Attendez la fin de l'envoi des médias" : chosen.length === 0 && !multi ? "Choisissez au moins un compte" : undefined}
              onClick={() => {
                if (issues.length) {
                  setTried(true);
                  toast(issues.length > 1 ? `${issues.length} points à corriger avant d'envoyer` : "Un point à corriger avant d'envoyer", true);
                  setTimeout(() => document.getElementById("issues")?.scrollIntoView({ behavior: "smooth", block: "center" }), 50);
                  return;
                }
                save(false);
              }}>{multi ? (!toSend.length ? "Enregistrer" : review ? "Envoyer pour validation" : `${toSend.some((v) => v.mode === "now") ? "Publier et programmer" : "Programmer"} (${toSend.length} langue${toSend.length > 1 ? "s" : ""})`)
                : review ? "Envoyer pour validation" : mode === "now" ? `Publier sur ${chosen.length} compte${chosen.length > 1 ? "s" : ""}` : mode === "queue" ? "Ajouter à la file" : "Programmer"}</button>
          </div>
        </div>

        <div className="previews">
          {chosen.length === 0 ? <div className="card empty">Choisissez au moins un compte pour voir l'aperçu.</div> : (() => {
            const a = chosen.find((x) => x.id === pv) || chosen[0];
            const t = sentText(cur, a);
            const bad = problems(rules, a.platform, t, kinds, hasLink).length > 0;
            return (
              <div className="card" style={{ padding: 14 }}>
                {chosen.length > 1 && (
                  <div className="pv-tabs" role="tablist" aria-label="Aperçu par compte">
                    {chosen.map((x) => {
                      const xbad = problems(rules, x.platform, sentText(cur, x), kinds, hasLink).length > 0;
                      return (
                        <button key={x.id} type="button" role="tab" aria-selected={x.id === a.id} title={tabName(x)} onClick={() => setPv(x.id)}>
                          <Net platform={x.platform} size="s" /><span className="pv-tab-name">{tabName(x)}</span>{xbad && <span className="pv-bad" aria-label="à corriger" />}
                        </button>
                      );
                    })}
                  </div>
                )}
                <div className="pv-head"><Net platform={a.platform} />{tabName(a)}{multi && <Chip>{langName(cur.language)}</Chip>}
                  {bad ? <Chip tone="bad">À corriger</Chip> : <Chip tone="ok">Prêt</Chip>}</div>
                <Preview account={a} text={t} media={media} project={project} autoCrop={autoCrop} yt={ytFor(cur, src, a.id)}
                  link={linkFor(a.platform)} />
              </div>
            );
          })()}
        </div>
      </div>
      {claude && <ClaudeDialog key={`${cur.key}:${task?.id || ""}`} task={task} onAsk={askClaude} onCancel={closeTask} projectId={projectId} project={project} platforms={[...new Set(chosen.map((a) => a.platform))]}
        currentText={body} language={cur.language} kinds={kinds} preset={presetAsk} mediaIds={media.map((m) => m.id)} hasLink={hasLink} status={aiStatus} isAdmin={me?.is_admin}
        onApply={(r, per) => { setPresetAsk(""); applyClaude(r, per); }} onClose={() => { setPresetAsk(""); setClaude(false); }} />}
      {picker && (
        <MediaPicker projectId={projectId} chosen={media} onClose={() => setPicker(false)}
          onPick={(m) => setMedia((c) => (c.some((x) => x.id === m.id) ? c.filter((x) => x.id !== m.id) : [...c, m]))} />
      )}
      {library && <LibraryDialog projectId={projectId} onInsert={insertSnippet} onClose={() => setLibrary(false)} />}
      {visual && <VisualDialog project={project} images={media.filter((m) => m.kind === "image")} onClose={() => setVisual(false)}
        onCreated={(m) => { setMedia((c) => [...c, m]); setVisual(false); }} />}
      {video && <VideoDialog project={project} media={media} onClose={closeVideo} target={cur.locked || (cur.id && cur.status !== "draft") ? null : videoTarget} onQueued={auto.refresh}
        onUse={(m, credit) => { setMedia((c) => (c.some((x) => x.id === m.id) ? c : [...c, m])); if (credit) addCredit(credit); setVideo(false); }} />}
    </>
  );
}
