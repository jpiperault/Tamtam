import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { fmtDateTime } from "../rules.js";
import { langName } from "../versions.js";
import { Chip, Icon, Loading, Net, ORDER, useLoad, useRun } from "../ui.jsx";

// Posts préparés en parallèle : où en est chacun (texte de Claude, vidéo), pour passer librement de l'un à l'autre.

const running = (x) => ["queued", "running", "rendering"].includes(x.status);
export const isWorking = (p) => p.tasks.some(running) || p.videos.some(running);

export function usePreparation(projectId) {
  const load = useLoad(() => api.get(`/preparation?project_id=${projectId}`), [projectId]);
  const { data, reload } = load;
  const fast = (data || []).some(isWorking);
  useEffect(() => {
    const t = setInterval(() => { if (!document.hidden) reload(); }, fast ? 4000 : 20000);
    return () => clearInterval(t);
  }, [fast, reload]);
  return load;
}

// États d'un post : [ton, texte]
export function states(p) {
  const out = [];
  p.tasks.forEach((t) => out.push(t.status === "done" ? ["ok", "Texte de Claude à relire"]
    : t.status === "error" ? ["bad", "Claude : échec"] : ["info", t.status === "queued" ? "Claude : en attente" : "Claude rédige…"]));
  p.videos.forEach((v) => {
    if (v.status === "rendering") out.push(["info", `Vidéo : ${v.progress} %`]);
    else if (v.status === "queued") out.push(["info", v.ahead ? `Vidéo en attente (${v.ahead} avant)` : "Vidéo en attente"]);
    else if (v.status === "error") out.push(["bad", "Vidéo : échec"]);
    else if (v.status === "done") out.push(v.attach_note ? ["warn", "Vidéo prête, pas ajoutée"] : ["ok", "Vidéo prête"]);
  });
  return out;
}

const title = (p) => p.text.trim().split("\n")[0] || "Sans texte";

// Bandeau de l'écran de rédaction : les autres posts en préparation.
export function PrepStrip({ currentIds, onNew }) {
  const { projectId } = useApp();
  const { data } = usePreparation(projectId);
  const others = (data || []).filter((p) => !p.posts.some((x) => currentIds.includes(x.id)));
  return (
    <div className="prep-strip" id="prep-strip">
      <a className="label" href="#/preparation">En préparation{others.length ? ` (${others.length})` : ""}</a>
      {others.slice(0, 5).map((p) => {
        const [first] = states(p);
        return (
          <a key={p.id} className="prep-tab" href={`#/nouveau/${p.id}`} title={title(p)}>
            <span>{title(p)}</span>{first && <Chip tone={first[0]}>{first[1]}</Chip>}</a>
        );
      })}
      <button type="button" id="other-post" className="btn small" onClick={onNew}><Icon name="plus" size={14} />Autre post</button>
    </div>
  );
}

function Row({ p, onChange }) {
  const run = useRun();
  const [busy, setBusy] = useState(false);
  const drafts = p.posts.filter((x) => x.status === "draft");
  const platforms = ORDER.filter((n) => p.posts.some((x) => x.platforms.includes(n)));
  const list = states(p);
  const remove = async () => {
    if (!window.confirm(drafts.length > 1 ? `Supprimer ce brouillon dans ses ${drafts.length} langues ?` : "Supprimer ce brouillon ?")) return;
    setBusy(true);
    for (const d of drafts) {
      // eslint-disable-next-line no-await-in-loop
      if (!(await run(() => api.del(`/posts/${d.id}`)))) break;
    }
    setBusy(false);
    onChange();
  };
  return (
    <div className="post-row prep-row" data-post={p.id}>
      <div className="post-when">{fmtDateTime(p.updated_at)}</div>
      <div className="stack" style={{ gap: 8, minWidth: 0 }}>
        <div className="row" style={{ alignItems: "flex-start", flexWrap: "nowrap" }}>
          {p.media && (p.media.kind === "video" ? <video src={p.media.url} muted preload="metadata" className="prep-media" />
            : <img src={p.media.url} alt="" className="prep-media" />)}
          <div className="post-body grow">{p.text || <span className="muted">Sans texte pour l'instant</span>}</div>
        </div>
        <div className="row" style={{ gap: 6 }}>
          {list.length ? list.map(([tone, text], i) => <Chip key={i} tone={tone}>{text}</Chip>) : <Chip tone="neutral">À terminer</Chip>}
          {platforms.map((n) => <Net key={n} platform={n} size="s" />)}
          {p.posts.filter((x) => x.language).map((x) => <Chip key={x.id} tone="neutral">{langName(x.language)}</Chip>)}
          {p.author && <span className="small muted">par {p.author}</span>}
        </div>
        {p.videos.filter((v) => v.attach_note || v.status === "error").map((v) => <div key={v.id} className="small muted">{v.title || "Vidéo"} : {v.status === "error" ? v.error : v.attach_note}</div>)}
        {p.tasks.filter((t) => t.status === "error").map((t) => <div key={t.id} className="small muted">Claude : {t.error}</div>)}
      </div>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <a className="btn small primary" href={`#/nouveau/${p.id}`}><Icon name="edit" size={14} />Continuer</a>
        {drafts.length > 0 && <button type="button" className="btn small ghost" aria-label="Supprimer ce brouillon" disabled={busy} onClick={remove}><Icon name="trash" size={14} /></button>}
      </div>
    </div>
  );
}

export default function Preparation() {
  const { project, projectId } = useApp();
  const { data, error, reload } = usePreparation(projectId);
  return (
    <>
      <div className="page-head">
        <div><h1>En préparation</h1><p>{project.name} · vos brouillons, les textes demandés à Claude et les vidéos en cours. Rien ne part sans vous.</p></div>
        <a className="btn primary" href="#/nouveau"><Icon name="plus" size={16} />Nouveau post</a>
      </div>
      {!data ? <Loading error={error} /> : data.length === 0 ? (
        <div className="card empty">Aucun post en préparation. <a href="#/nouveau">En commencer un</a></div>
      ) : <div className="card flush">{data.map((p) => <Row key={p.id} p={p} onChange={reload} />)}</div>}
    </>
  );
}
