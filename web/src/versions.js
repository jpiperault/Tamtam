// Versions linguistiques d'un post : un post par langue. La version d'origine sert de modèle aux autres.

export const EDITABLE = ["draft", "scheduled", "review"];
export const TT_EMPTY = { privacy_level: "", allow_comment: false, allow_duet: false, allow_stitch: false, disclose: false, brand_organic: false, brand_content: false,
  auto_music: false, music_note: null };
const YT_EMPTY = { title: "", privacy: "public", made_for_kids: false };

// Champs qui suivent la version d'origine tant qu'on ne les change pas dans une autre langue (null = suit l'origine).
export const FOLLOW = { media: [], link: "", campaign: "", fbShort: false, autoCrop: false, comments: true };
export const FOLLOW_LABELS = { media: "médias", link: "lien", campaign: "campagne", fbShort: "lien court Facebook", autoCrop: "recadrage",
  comments: "commentaires" };

const names = new Intl.DisplayNames(["fr"], { type: "language" });
export function langName(code) {
  if (!code) return "Post";
  const n = names.of(code) || code;
  return n[0].toUpperCase() + n.slice(1);
}

let counter = 0;
export function newVersion(fields = {}) {
  counter += 1;
  return { key: `v${counter}`, id: null, language: "", original: false, status: "", locked: false, scheduledAt: null,
    selected: [], body: "", overrides: {}, ttOpts: {}, ytOpts: {}, mode: "now", when: "", delay: 2,
    baseline: null,     // textes d'origine au moment de la traduction (null : à revoir)
    base: null,         // updated_at du post enregistré : le serveur refuse d'écraser un changement plus récent
    sent: null,         // contenu déjà enregistré comme brouillon
    saved: null,        // contenu enregistré, pour ne pas renvoyer une version inchangée
    media: null, link: null, campaign: null, fbShort: null, autoCrop: null, comments: null, ...fields };
}

export const originOf = (versions) => versions.find((v) => v.original) || versions[0];
export const value = (v, src, name) => v[name] ?? (v.key === src.key ? null : src[name]) ?? FOLLOW[name];

export function ytFor(v, src, id) {
  if (v.ytOpts[id]) return v.ytOpts[id];
  if (v.key === src.key) return YT_EMPTY;
  // Même visibilité et même déclaration « pour enfants » que l'origine : une vidéo privée ne devient pas publique.
  const o = src.ytOpts[id] || Object.entries(src.ytOpts).find(([k]) => src.selected.includes(Number(k)))?.[1];
  return { ...YT_EMPTY, ...o, title: "" };
}

// Textes d'origine, pour savoir si une traduction est à revoir.
export function sourceText(src) {
  const pick = (o, get) => Object.entries(o).filter(([k, x]) => src.selected.includes(Number(k)) && get(x))
    .map(([k, x]) => [k, get(x)]).sort((a, b) => Number(a[0]) - Number(b[0]));
  return JSON.stringify([src.body, pick(src.overrides, (x) => x), pick(src.ytOpts, (x) => x.title)]);
}

export function isEmpty(v) {
  return !v.body.trim() && !v.selected.some((id) => (v.overrides[id] || "").trim());
}
export const toTranslate = (v, src) => v.key !== src.key && !v.locked && isEmpty(v) && !isEmpty(src);
export const isStale = (v, src) => v.key !== src.key && !v.locked && !isEmpty(v) && v.baseline !== sourceText(src);

// Comptes d'une nouvelle langue : ceux réglés dans cette langue ; sinon, sur le même réseau, ceux de l'origine.
export function accountsFor(lang, src, accounts) {
  const own = accounts.filter((a) => a.language === lang && (a.status === "ok" || src.selected.includes(a.id)));
  const covered = new Set(own.map((a) => a.platform));
  const shared = accounts.filter((a) => src.selected.includes(a.id) && !a.language && !covered.has(a.platform));
  return [...own, ...shared].map((a) => a.id);
}

// Ajoute une langue. Les comptes réglés dans cette langue quittent la version d'origine, avec leur texte adapté.
export function addLanguage(versions, lang, accounts, fallback) {
  const src = originOf(versions);
  const selected = accountsFor(lang, src, accounts);
  const moved = src.locked ? [] : accounts.filter((a) => a.language === lang && src.selected.includes(a.id)).map((a) => a.id);
  const overrides = Object.fromEntries(moved.filter((id) => src.overrides[id] != null).map((id) => [id, src.overrides[id]]));
  const rest = Object.fromEntries(Object.entries(src.overrides).filter(([k]) => !moved.includes(Number(k))));
  const last = Math.max(0, ...versions.filter((v) => v.key !== src.key && v.mode === "after").map((v) => v.delay));
  const added = newVersion({ language: lang, selected, overrides, mode: "after", delay: Math.min(168, last + 2) });
  return [...versions.map((v) => (v.key !== src.key ? v : { ...v, original: true, language: v.language || fallback,
    selected: v.selected.filter((id) => !moved.includes(id)), overrides: rest })), added];
}

// Textes à traduire pour une version, depuis la version d'origine.
export function translationItems(v, src, accounts) {
  const from = accounts.filter((a) => src.selected.includes(a.id) && (!a.language || a.language === src.language));
  const find = (a, get) => {
    const list = [...from.filter((b) => b.id === a.id), ...(from.some((b) => b.id === a.id) ? [] : from.filter((b) => b.platform === a.platform))];
    return list.map((b) => get(b.id)).find((x) => (x || "").trim());
  };
  const items = [];
  const common = new Set();
  accounts.filter((a) => v.selected.includes(a.id)).forEach((a) => {
    const text = find(a, (id) => src.overrides[id]);
    if (text) items.push({ key: `o:${a.id}`, platform: a.platform, language: v.language, text });
    else common.add(a.platform);
    const title = a.platform === "youtube" && find(a, (id) => src.ytOpts[id]?.title);
    if (title) items.push({ key: `t:${a.id}`, platform: "youtube", kind: "title", language: v.language, text: title });
  });
  if (src.body.trim()) items.unshift({ key: "body", platforms: [...common], language: v.language, text: src.body });
  return items;
}

// Textes traduits placés dans la version. `null` s'il manque une traduction : rien n'est remplacé à moitié.
export function applyTranslation(v, src, items, texts, baseline) {
  if (items.some((i) => !texts[i.key])) return null;
  const overrides = {};
  const ytOpts = { ...v.ytOpts };
  items.forEach((i) => {
    const id = i.key.slice(2);
    if (i.key.startsWith("o:")) overrides[id] = texts[i.key];
    if (i.key.startsWith("t:")) ytOpts[id] = { ...ytFor(v, src, id), title: texts[i.key].replace(/\s+/g, " ").slice(0, 100) };
  });
  return { ...v, body: texts.body || "", overrides, ytOpts, baseline };
}

export function payload(v, src, accounts, projectId, asDraft) {
  const mode = asDraft ? "draft" : v.mode;
  const chosen = accounts.filter((a) => v.selected.includes(a.id));
  const per = (platform, get) => Object.fromEntries(chosen.filter((a) => a.platform === platform).map((a) => [String(a.id), get(a.id)]));
  return {
    project_id: projectId, body: v.body, account_ids: v.selected, media_ids: value(v, src, "media").map((m) => m.id),
    overrides: Object.fromEntries(Object.entries(v.overrides).filter(([k]) => v.selected.includes(Number(k)))),
    link_url: value(v, src, "link").trim(), campaign: value(v, src, "campaign").trim(),
    facebook_short_link: value(v, src, "fbShort"), auto_crop: value(v, src, "autoCrop"), comments: value(v, src, "comments"), mode,
    tiktok: per("tiktok", (id) => ({ ...TT_EMPTY, ...(v.ttOpts[id] || {}) })),
    youtube: per("youtube", (id) => ({ ...YT_EMPTY, ...ytFor(v, src, id) })),
    scheduled_at: v.mode === "at" && v.when && (mode === "at" || mode === "draft") ? new Date(v.when).toISOString() : null,
  };
}

export function groupPayload(v, src, accounts, projectId, asDraft) {
  return { ...payload(v, src, accounts, projectId, asDraft), id: v.id, language: v.language,
    original: v.key === src.key, up_to_date: v.key === src.key || !isStale(v, src),
    delay_hours: v.mode === "after" ? v.delay : null };
}

// Heure prévue (ms), ou null si elle n'est pas encore connue.
export function timeOf(v, src) {
  if (v.locked) return v.scheduledAt ? new Date(v.scheduledAt).getTime() : null;
  if (v.mode === "now") return Date.now();
  if (v.mode === "at") return v.when ? new Date(v.when).getTime() : null;
  if (v.mode === "after" && v.key !== src.key) {
    const t = timeOf(src, src);
    return t === null ? null : t + v.delay * 3600e3;
  }
  return null;
}

// Deux langues publiées presque en même temps sur un même compte.
export function tooClose(versions, src) {
  const out = [];
  versions.forEach((a, i) => versions.slice(i + 1).forEach((b) => {
    const [ta, tb] = [timeOf(a, src), timeOf(b, src)];
    if (ta !== null && tb !== null && Math.abs(ta - tb) < 30 * 60e3 && a.selected.some((id) => b.selected.includes(id)))
      out.push(`${langName(a.language)} et ${langName(b.language)} partent presque en même temps sur un même compte : décalez l'une des deux.`);
  }));
  return out;
}

// --- Enregistrement automatique

export const isGrouped = (versions, groupId, removed) => versions.length > 1 || Boolean(groupId) || Boolean(versions[0].language) || removed.length > 0;
export const autosavable = (v) => !v.locked && (!v.id || v.status === "draft");
export const hasContent = (versions) => versions.some((v) => !isEmpty(v) || (v.media || []).length || (v.link || "").trim());
export const snapshot = (v, src, accounts, projectId) => JSON.stringify({ ...groupPayload(v, src, accounts, projectId, true), id: null });

// Musique CC BY : l'auteur doit être cité. Même calcul que `add_credit` dans server/tamtam/attach.py.
const addCredit = (text, credit) => (text.includes(credit) ? text : `${text.trimEnd()}${text.trim() ? "\n\n" : ""}${credit}`);

// Ajoute le crédit aux versions choisies. Il ne rend pas les traductions « à revoir ».
export function withCredit(versions, uses, credit) {
  if (!credit) return versions;
  const origin = originOf(versions);
  const next = versions.map((v) => (v.locked || !uses(v) ? v : { ...v, body: addCredit(v.body, credit),
    overrides: Object.fromEntries(Object.entries(v.overrides).map(([k, t]) => [k, addCredit(t, credit)])) }));
  const baseline = sourceText(originOf(next));
  return next.map((v, i) => (v.key === origin.key || isEmpty(versions[i]) || isStale(versions[i], origin) ? v : { ...v, baseline }));
}

// Reprend les vidéos ajoutées par le serveur, sans toucher au reste de l'écran. Un ajout n'est repris que s'il suit
// exactement l'état connu du post (base). Renvoie la même liste si rien ne change.
export function applyAttachments(versions, attachments) {
  let out = versions;
  attachments.forEach((a) => {
    const v = out.find((x) => x.id === a.post_id && x.base === a.before_at);
    if (!v) return;
    const files = value(v, originOf(out), "media");
    const media = files.some((m) => m.id === a.media_id) ? files
      : files.some((m) => m.id === a.replaced_id) ? files.map((m) => (m.id === a.replaced_id ? a.media : m)) : [...files, a.media];
    out = out.map((x) => (x.key !== v.key ? x : { ...x, base: a.after_at, ...(a.main ? { media } : {}) }));
    if (a.main && a.credit) {
      const same = attachments.filter((b) => b.media_id === a.media_id).map((b) => b.post_id);
      out = withCredit(out, (x) => x.key === v.key || (same.includes(x.id) && !isEmpty(x)), a.credit);
    }
  });
  return out;
}
