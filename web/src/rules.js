// Règles des réseaux côté interface (mêmes calculs que le serveur, pour prévenir avant d'envoyer).

export function textLength(rules, platform, text, hasLink) {
  const r = rules.rules[platform];
  const n = [...text].length;
  if (!hasLink) return n;
  if (platform === "x") return n + 1 + rules.x_url_length;
  if (r.link_in_text) return n + 1 + linkLength(rules);
  return n;
}

export function linkLength(rules) {
  return `${rules.public_url}/l/abcdefg`.length;
}

// Mention « musique IA » ajoutée au texte TikTok : celle choisie pour ce post (vide = aucune), sinon celle de la langue.
export function musicNote(rules, opts, languages) {
  return opts?.music_note ?? rules.music_notes[languages.find((l) => rules.music_notes[l]) || "fr"];
}

export function withMusicNote(text, note) {
  const n = note.trim();
  if (!n || text.includes(n)) return text;
  return text.trim() ? `${text.trimEnd()}\n\n${n}` : n;
}

export function problems(rules, platform, text, kinds, hasLink) {
  const r = rules.rules[platform];
  const label = rules.labels[platform];
  const out = [];
  const n = textLength(rules, platform, text, hasLink);
  if (n > r.text) out.push(`${label} : ${n - r.text} caractère(s) de trop.`);
  const images = kinds.filter((k) => k === "image").length;
  const videos = kinds.filter((k) => k === "video").length;
  if (r.media_required && !kinds.length) out.push(`${label} : une image ou une vidéo est obligatoire.`);
  if (images > r.max_images) out.push(`${label} : ${r.max_images} image(s) au plus.`);
  if (videos > r.max_videos) out.push(`${label} : une seule vidéo par post.`);
  if (images && videos && !r.mix) out.push(`${label} : impossible de mélanger images et vidéo.`);
  if (platform === "x" && !text.trim() && !kinds.length) out.push("X : le texte est vide.");
  return out;
}

export function warnings(platform, kinds, account, hasLink) {
  const out = [];
  if (platform === "tiktok" && kinds.length && !kinds.includes("video"))
    out.push("TikTok : les photos sont récupérées par TikTok à l'adresse publique de Tamtam, qui doit être vérifiée dans le portail développeur TikTok.");
  if (platform === "tiktok" && !account?.simulated)
    out.push("TikTok : tant que l'application n'a pas passé l'audit TikTok, le post n'est visible que par vous.");
  const v = kinds.includes("video");
  if (platform === "youtube" && v)
    out.push("YouTube : pour être publiée comme Short, la vidéo doit être verticale ou carrée (3 minutes au plus). Quota : 100 envois par jour.");
  if (platform === "bluesky" && v)
    out.push("Bluesky : vidéo MP4 seulement, 3 minutes au plus, et l'adresse e-mail du compte Bluesky doit être vérifiée.");
  if (hasLink && (platform === "instagram" || platform === "tiktok"))
    out.push(`${platform === "instagram" ? "Instagram" : "TikTok"} : les liens ne sont pas cliquables dans les posts. Mettez le lien dans la bio du compte.`);
  return out;
}

export function withUtm(url, platform, campaign) {
  try {
    const u = new URL(url);
    [...u.searchParams.keys()].filter((k) => k.startsWith("utm_")).forEach((k) => u.searchParams.delete(k));
    u.searchParams.set("utm_source", platform);
    u.searchParams.set("utm_medium", "social");
    u.searchParams.set("utm_campaign", campaign || "tamtam");
    u.searchParams.set("utm_content", "post-ID");
    return u.toString().replace("utm_source=RESEAU", "utm_source={réseau}").replace("post-ID", "post-{n°}");
  } catch {
    return "";
  }
}

export function fmtDateTime(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function toLocalInput(d) {
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

// Recadrage appliqué à la publication (même règle que server/tamtam/crop.py).
const CROP_TARGETS = { instagram: 4 / 5, tiktok: 9 / 16, x: 16 / 9 };
export function cropRatio(platform, w, h, auto) {
  if (!w || !h) return null;
  const r = w / h;
  if (auto && CROP_TARGETS[platform]) {
    const t = CROP_TARGETS[platform];
    return Math.abs(r - t) / t > 0.01 ? t : null;
  }
  if (platform === "instagram") {
    if (r < 0.8 * 0.99) return 0.8;
    if (r > 1.91 * 1.01) return 1.91;
  }
  return null;
}

export const DAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"];

// Langue des textes affichés dans une vidéo (anglais si rien n'est choisi) et appel à l'action proposé dans chacune.
export const VIDEO_LANGS = [["en", "Anglais"], ["fr", "Français"], ["es", "Espagnol"], ["de", "Allemand"], ["it", "Italien"],
  ["pt", "Portugais"], ["nl", "Néerlandais"], ["pl", "Polonais"], ["ja", "Japonais"], ["zh", "Chinois"]];
export const DEFAULT_CTA = { fr: "Téléchargez l'appli", en: "Download the app", es: "Descarga la app", de: "Lade die App herunter",
  it: "Scarica l'app", pt: "Baixe o app", nl: "Download de app", pl: "Pobierz aplikację", ja: "アプリをダウンロード", zh: "下载应用" };

// Changer de langue remplace l'appel à l'action proposé par défaut, jamais un texte saisi.
export function withLanguage(f, language) {
  const cta = !f.cta.trim() || Object.values(DEFAULT_CTA).includes(f.cta.trim()) ? DEFAULT_CTA[language] : f.cta;
  return { ...f, language, cta };
}

// Réseaux où Tamtam sait fermer les commentaires à la publication (TikTok : en plus de son propre réglage).
export const COMMENT_CONTROL = ["x", "threads", "bluesky", "tiktok"];
