import React, { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { parseHash, useApp } from "../App.jsx";
import { fmtDateTime } from "../rules.js";
import { langName } from "../versions.js";
import { RescheduleDialog } from "./TimePicks.jsx";
import { Chip, Icon, Loading, NETWORKS, Net, ORDER, POST_STATUS, Seg, TARGET_STATUS, useLoad, useRun, useToast } from "../ui.jsx";

const PAGE = 50;
const FILTERS = [
  { value: "", label: "Tout" },
  { value: "upcoming", label: "À venir" },
  { value: "problems", label: "Échecs" },
  { value: "review", label: "À valider" },
  { value: "draft", label: "Brouillons" },
  { value: "done", label: "Publiés" },
];

export function PostRow({ post, onChange }) {
  const run = useRun();
  const { me } = useApp();
  const [confirm, setConfirm] = useState(false);
  const [rejecting, setRejecting] = useState(null);
  const [moving, setMoving] = useState(false);
  const closeMove = useCallback(() => setMoving(false), []);
  const approve = async () => { if (await run(() => api.post(`/posts/${post.id}/approve`), "Post validé : il partira à l'heure prévue")) onChange(); };
  const reject = async () => { if (await run(() => api.post(`/posts/${post.id}/reject`, { note: rejecting }), "Post refusé : il redevient un brouillon")) { setRejecting(null); onChange(); } };
  const [tone, label] = POST_STATUS[post.status] || ["neutral", post.status];
  const editable = post.status === "draft" || post.status === "scheduled" || post.status === "review";
  const others = (post.versions || []).filter((v) => v.id !== post.id);
  const retry = async () => {
    if (await run(() => api.post(`/posts/${post.id}/retry`), "Nouvel essai lancé")) onChange();
  };
  const live = post.targets.some((t) => t.platform === "bluesky" && t.status === "published");
  const toggleComments = async () => {
    const r = await run(() => api.post(`/posts/${post.id}/comments`, { enabled: !post.comments }),
      post.comments ? "Commentaires fermés sur Bluesky" : "Commentaires rouverts sur Bluesky");
    if (r) onChange();
  };
  const del = async () => {
    if (await run(() => api.del(`/posts/${post.id}`), "Post supprimé de Tamtam")) onChange();
  };
  return (
    <div className="post-row">
      <div className="post-when">
        {post.status === "draft" && !post.scheduled_at ? "Brouillon" : fmtDateTime(post.scheduled_at)}
        <div className="row" style={{ marginTop: 6, gap: 6 }}><Chip tone={tone}>{label}</Chip>{post.language && <Chip tone="info">{langName(post.language)}</Chip>}</div>
      </div>
      <div className="stack" style={{ gap: 8, minWidth: 0 }}>
        <div className="row" style={{ alignItems: "flex-start", flexWrap: "nowrap" }}>
          {post.media[0] && (post.media[0].kind === "video"
            ? <video src={post.media[0].url} muted preload="metadata" style={{ width: 56, height: 56, objectFit: "cover", borderRadius: 6, flex: "none" }} />
            : <img src={post.media[0].url} alt="" style={{ width: 56, height: 56, objectFit: "cover", borderRadius: 6, flex: "none" }} />)}
          <div className="post-body grow">{post.body || <span className="muted">(texte adapté par réseau)</span>}
            {post.campaign && <div className="small muted">Campagne : {post.campaign}</div>}
            {post.comments === false && <div className="small muted post-closed">Commentaires fermés</div>}</div>
        </div>
        <div className="row" style={{ gap: 14 }}>
          {post.targets.map((t) => {
            const [tt, tl] = TARGET_STATUS[t.status] || ["neutral", t.status];
            return (
              <span key={t.id} className="tgt">
                <Net platform={t.platform} size="s" />
                {t.external_url ? <a href={t.external_url} target="_blank" rel="noreferrer">{NETWORKS[t.platform].label}</a> : NETWORKS[t.platform].label}
                <Chip tone={tt}>{tl}</Chip>
                {t.link_code && <span className="small muted mono" title="Clics sur le lien suivi">{t.clicks} clic{t.clicks > 1 ? "s" : ""}</span>}
              </span>
            );
          })}
          {post.targets.length === 0 && <span className="small muted">Aucun compte choisi</span>}
        </div>
        {others.length > 0 && <div className="small muted">Autres langues : {others.map((v) => `${langName(v.language)} (${(POST_STATUS[v.status]?.[1] || v.status).toLowerCase()})`).join(", ")}</div>}
        {editable && post.translation_stale && <div className="notice warn small"><Icon name="alert" size={16} />Traduction à revoir : l'original a changé depuis.</div>}
        {post.status === "review" && <div className="small muted">Proposé par {post.author || "un membre"}, en attente de validation par un administrateur.</div>}
        {post.status === "draft" && post.auto_note && <div className="notice info small"><Icon name="sparkle" size={16} />{post.auto_note}</div>}
        {post.status === "draft" && post.review_note && <div className="notice warn small"><Icon name="alert" size={16} />Refusé : {post.review_note}</div>}
        {rejecting !== null && (
          <div className="stack" style={{ gap: 6 }}>
            <textarea className="textarea reject-note" style={{ minHeight: 60 }} maxLength={1000} placeholder="Ce qu'il faut corriger (visible par l'auteur)" value={rejecting} onChange={(e) => setRejecting(e.target.value)} />
            <div className="row"><button type="button" className="btn small danger" onClick={reject}>Refuser</button><button type="button" className="btn small" onClick={() => setRejecting(null)}>Annuler</button></div>
          </div>
        )}
        {post.targets.filter((t) => t.error).map((t) => (
          <div key={t.id} className="err">{NETWORKS[t.platform].label} : {t.error}{t.status === "pending" && t.not_before ? ` (nouvel essai vers ${fmtDateTime(t.not_before)})` : ""}</div>
        ))}
      </div>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        {post.status === "review" && me.is_admin && <>
          <button type="button" className="btn small primary" onClick={approve}><Icon name="check" size={14} />Valider</button>
          <button type="button" className="btn small" onClick={() => setRejecting("")}>Refuser</button>
        </>}
        {editable && <a className="btn small" href={`#/nouveau/${post.id}`}><Icon name="edit" size={14} />Modifier</a>}
        {editable && <button type="button" className="btn small post-move" onClick={() => setMoving(true)}><Icon name="calendar" size={14} />Changer la date</button>}
        {moving && <RescheduleDialog post={post} onClose={closeMove} onDone={onChange} />}
        {live && <button type="button" className="btn small post-comments" onClick={toggleComments}
          title="Bluesky permet de fermer ou rouvrir les réponses après la publication">
          <Icon name="chat" size={14} />{post.comments === false ? "Rouvrir les commentaires" : "Fermer les commentaires"}</button>}
        {(post.status === "failed" || post.status === "partial") && <button type="button" className="btn small" onClick={retry}><Icon name="refresh" size={14} />Réessayer</button>}
        {(post.status === "done" || post.status === "partial") && <a className="btn small" href={`#/nouveau?recycle=${post.id}`} title="Republier ce post dans une nouvelle version rédigée par Claude"><Icon name="sparkle" size={14} />Recycler</a>}
        <a className="btn small" href={`#/nouveau?copy=${post.id}`} title="Créer un nouveau post à partir de celui-ci"><Icon name="copy" size={14} />Dupliquer</a>
        {confirm ? (
          <>
            <button type="button" className="btn small danger" onClick={del}>{others.length ? `Supprimer ${langName(post.language)} seulement` : "Confirmer"}</button>
            <button type="button" className="btn small" onClick={() => setConfirm(false)}>Annuler</button>
          </>
        ) : (
          <button type="button" className="btn small ghost" aria-label="Supprimer" title={post.status === "done" || post.status === "partial" ? "Supprime de Tamtam seulement : le post reste en ligne sur les réseaux" : "Supprimer"}
            onClick={() => setConfirm(true)} disabled={post.status === "publishing"}><Icon name="trash" size={14} /></button>
        )}
      </div>
    </div>
  );
}

// Suppression différée : laisse 6 secondes pour « Annuler », et continue même si on change de page.
function deleteLater(ids, toast, onDone, onUndo) {
  let undone = false;
  const timer = setTimeout(async () => {
    if (undone) return;
    const res = await Promise.allSettled(ids.map((id) => api.del(`/posts/${id}`)));
    const bad = res.filter((r) => r.status === "rejected");
    if (bad.length) toast(`${bad.length} post${bad.length > 1 ? "s" : ""} non supprimé${bad.length > 1 ? "s" : ""} : ${bad[0].reason?.message || "erreur"}`, true);
    onDone();
  }, 6000);
  toast(`${ids.length} post${ids.length > 1 ? "s" : ""} supprimé${ids.length > 1 ? "s" : ""}`, false, () => { undone = true; clearTimeout(timer); onUndo(); });
}

export default function Posts() {
  const { projectId, project } = useApp();
  const toast = useToast();
  const run = useRun();
  const hp = parseHash(window.location.hash).params;
  const [filter, setFilter] = useState(hp.get("status") || "");
  const [q, setQ] = useState(hp.get("q") || "");
  const [term, setTerm] = useState(q);
  const [platform, setPlatform] = useState("");
  const [picked, setPicked] = useState(() => new Set());
  const [hidden, setHidden] = useState(() => new Set());
  const [pages, setPages] = useState(1);
  useEffect(() => { const t = setTimeout(() => setTerm(q.trim()), 250); return () => clearTimeout(t); }, [q]);
  const { data, error, reload } = useLoad(
    () => api.get(`/posts?project_id=${projectId}&limit=${PAGE * pages}${filter ? `&status=${filter}` : ""}${term ? `&q=${encodeURIComponent(term)}` : ""}${platform ? `&platform=${platform}` : ""}`),
    [projectId, filter, term, platform, pages]);
  useEffect(() => { setPicked(new Set()); setPages(1); }, [projectId, filter, term, platform]);
  const more = (data || []).length >= PAGE * pages;
  // Rafraîchit tant qu'une publication est en cours.
  const busy = (data || []).some((p) => p.status === "publishing" || (p.status === "scheduled" && new Date(p.scheduled_at) < new Date(Date.now() + 60e3)));
  useEffect(() => {
    if (!busy) return undefined;
    const t = setInterval(reload, 4000);
    return () => clearInterval(t);
  }, [busy, reload]);
  const rows = (data || []).filter((p) => !hidden.has(p.id));
  const nets = ORDER.filter((n) => (data || []).some((p) => p.targets.some((t) => t.platform === n)) || n === platform);
  const sel = rows.filter((p) => picked.has(p.id));
  const toggle = (id) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const allOn = rows.length > 0 && sel.length === rows.length;
  const del = () => {
    const ids = sel.filter((p) => p.status !== "publishing").map((p) => p.id);
    if (!ids.length) return;
    setHidden((h) => new Set([...h, ...ids]));
    setPicked(new Set());
    deleteLater(ids, toast, () => { reload(); }, () => setHidden((h) => { const n = new Set(h); ids.forEach((i) => n.delete(i)); return n; }));
  };
  const retry = async () => {
    const ids = sel.filter((p) => p.status === "failed" || p.status === "partial").map((p) => p.id);
    if (await run(() => Promise.all(ids.map((id) => api.post(`/posts/${id}/retry`))), `${ids.length} nouvel${ids.length > 1 ? "s" : ""} essai${ids.length > 1 ? "s" : ""} lancé${ids.length > 1 ? "s" : ""}`)) {
      setPicked(new Set()); reload();
    }
  };
  const failedSel = sel.filter((p) => p.status === "failed" || p.status === "partial").length;
  const searching = term || platform;
  return (
    <>
      <div className="page-head">
        <div><h1>Publications</h1><p>{project.name} · suivez chaque post réseau par réseau.</p></div>
        <a className="btn primary" href="#/nouveau"><Icon name="plus" size={16} />Nouveau post</a>
      </div>
      <div className="posts-tools">
        <Seg label="Filtre" value={filter} onChange={setFilter} options={FILTERS} />
        <label className="posts-search"><Icon name="search" size={16} /><span className="sr-only">Rechercher dans les posts</span>
          <input id="posts-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher dans les textes" /></label>
        {nets.length > 1 || platform ? (
          <div className="net-filter" role="group" aria-label="Réseau">
            {nets.map((n) => (
              <button key={n} type="button" aria-pressed={platform === n} title={NETWORKS[n].label} aria-label={`Seulement ${NETWORKS[n].label}`}
                onClick={() => setPlatform(platform === n ? "" : n)}><Net platform={n} size="s" /></button>
            ))}
          </div>
        ) : null}
      </div>
      {!data ? <Loading error={error} /> : rows.length === 0 ? (
        <div className="card empty stack" style={{ alignItems: "center", gap: 10 }}>
          <span className="empty-ico"><Icon name={searching ? "search" : "list"} size={22} /></span>
          {searching ? <><b>Aucun post ne correspond.</b><button type="button" className="btn small" onClick={() => { setQ(""); setPlatform(""); }}>Effacer la recherche</button></>
            : filter ? <><b>Rien dans ce filtre.</b><button type="button" className="btn small" onClick={() => setFilter("")}>Voir tous les posts</button></>
              : <><b>Pas encore de post.</b><a className="btn primary small" href="#/nouveau">Écrire un premier post</a></>}
        </div>
      ) : (
        <div className="card flush">
          <div className="posts-all"><label className="check"><input type="checkbox" id="posts-all" checked={allOn} onChange={() => setPicked(allOn ? new Set() : new Set(rows.map((p) => p.id)))} />
            <span className="small muted">{allOn ? "Tout désélectionner" : `Tout sélectionner (${rows.length})`}</span></label></div>
          {rows.map((p) => (
            <div key={p.id} className={`post-pick${picked.has(p.id) ? " on" : ""}`}>
              <input type="checkbox" className="pick" aria-label="Sélectionner ce post" checked={picked.has(p.id)} onChange={() => toggle(p.id)} />
              <PostRow post={p} onChange={reload} />
            </div>
          ))}
          {more && <div className="load-more"><button type="button" id="posts-more" className="btn" onClick={() => setPages((n) => n + 1)}>Afficher {PAGE} posts de plus</button></div>}
        </div>
      )}
      {sel.length > 0 && (
        <div className="bulk" role="region" aria-label="Actions sur la sélection">
          <b>{sel.length} sélectionné{sel.length > 1 ? "s" : ""}</b>
          {failedSel > 0 && <button type="button" className="btn small" onClick={retry}><Icon name="refresh" size={14} />Réessayer ({failedSel})</button>}
          <button type="button" className="btn small danger" id="bulk-delete" onClick={del}><Icon name="trash" size={14} />Supprimer</button>
          <button type="button" className="btn small ghost" onClick={() => setPicked(new Set())}>Annuler la sélection</button>
        </div>
      )}
    </>
  );
}
