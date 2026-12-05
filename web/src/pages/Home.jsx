import React from "react";
import { api } from "../api.js";
import { CREATE, useApp } from "../App.jsx";
import { Chip, Icon, Loading, Net, POST_STATUS, useLoad } from "../ui.jsx";

// Accueil : ce qui demande une action, ce qui part bientôt, la semaine en chiffres.
const DAYS = 3;
const SHOWN = ["scheduled", "review", "publishing"];

function dayKey(d) {
  return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
}

function dayName(d) {
  const today = new Date();
  const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  if (dayKey(d) === dayKey(today)) return "Aujourd'hui";
  if (dayKey(d) === dayKey(tomorrow)) return "Demain";
  const s = d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  return s[0].toUpperCase() + s.slice(1);
}

function Attention({ href, tone, icon, n, text, id }) {
  return (
    <a id={id} className={`attn-card${n ? "" : " calm"}`} href={href}>
      <span className={`attn-ico ${n ? tone : "neutral"}`}><Icon name={icon} /></span>
      <span className="grow"><b className="attn-num">{n}</b><span className="small muted">{text}</span></span>
      <Icon name="right" size={15} />
    </a>
  );
}

function Upcoming({ projectId }) {
  const now = new Date();
  const end = new Date(now.getFullYear(), now.getMonth(), now.getDate() + DAYS);
  const { data, error } = useLoad(
    () => api.get(`/posts?project_id=${projectId}&start=${now.toISOString()}&end=${end.toISOString()}&limit=100`),
    [projectId],
  );
  if (!data) return <Loading error={error} />;
  const posts = data.filter((p) => SHOWN.includes(p.status) && p.scheduled_at)
    .sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at));
  if (!posts.length) {
    return <p className="muted home-empty">Rien de programmé d'ici {DAYS} jours. <a href="#/nouveau">Écrire un post</a> ou <a href="#/calendrier">ouvrir le calendrier</a>.</p>;
  }
  const days = [];
  for (const p of posts) {
    const d = new Date(p.scheduled_at);
    const last = days[days.length - 1];
    if (last && last.key === dayKey(d)) last.posts.push(p);
    else days.push({ key: dayKey(d), date: d, posts: [p] });
  }
  return (
    <div className="tl">
      {days.map((d) => (
        <React.Fragment key={d.key}>
          <div className="tl-day">{dayName(d.date)}</div>
          {d.posts.map((p) => {
            const [tone, label] = POST_STATUS[p.status] || ["neutral", p.status];
            const m = p.media[0];
            return (
              <a key={p.id} className="tl-row" href={p.status === "publishing" ? "#/publications" : `#/nouveau/${p.id}`}>
                <span className="mono tl-time">{new Date(p.scheduled_at).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}</span>
                {m ? (m.kind === "video" ? <video className="tl-thumb" src={m.url} muted preload="metadata" /> : <img className="tl-thumb" src={m.url} alt="" />)
                  : <span className="tl-thumb empty"><Icon name="edit" size={16} /></span>}
                <span className="tl-text">
                  <span className="clip2">{p.body || "(texte adapté par réseau)"}</span>
                  <span className="row" style={{ gap: 3, marginTop: 4 }}>{p.targets.map((t) => <Net key={t.id} platform={t.platform} size="s" />)}</span>
                </span>
                <Chip tone={tone}>{label}</Chip>
              </a>
            );
          })}
        </React.Fragment>
      ))}
    </div>
  );
}

function Week({ projectId }) {
  const { data, error } = useLoad(() => api.get(`/stats?project_id=${projectId}&days=7`), [projectId]);
  if (!data) return <Loading error={error} />;
  const clicks = data.by_platform.reduce((a, r) => a + r.clicks, 0);
  const kpi = (n, label) => <div className="home-kpi"><b>{n}</b><span className="small muted">{label}</span></div>;
  return (
    <div className="home-kpis">
      {kpi(data.counts.published, "publications réussies")}
      {kpi(data.counts.upcoming, "à venir")}
      {kpi(clicks, "clics sur vos liens")}
      {kpi(data.counts.failed, "échecs")}
    </div>
  );
}

export default function Home() {
  const { me, project, projectId, problems, toReview, inboxNew } = useApp();
  const first = (me.name || "").trim().split(/\s+/)[0];
  const today = new Date().toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  return (
    <>
      <div className="page-head">
        <div><h1>Bonjour{first ? ` ${first}` : ""}</h1><p>{today[0].toUpperCase() + today.slice(1)} · {project.name}</p></div>
      </div>
      <div className="attn">
        <Attention id="home-failed" href="#/publications?status=problems" tone="bad" icon="alert" n={problems}
          text={problems > 1 ? "publications en échec à corriger" : "publication en échec à corriger"} />
        {me.is_admin && <Attention id="home-review" href="#/publications?status=review" tone="warn" icon="check" n={toReview}
          text={toReview > 1 ? "posts à valider" : "post à valider"} />}
        <Attention id="home-inbox" href="#/boite" tone="info" icon="chat" n={inboxNew}
          text={inboxNew > 1 ? "commentaires à traiter" : "commentaire à traiter"} />
      </div>
      <div className="home">
        <section className="card flush" aria-labelledby="home-next">
          <div className="home-head"><h2 id="home-next" className="grow">À venir</h2>
            <a className="btn small ghost" href="#/calendrier"><Icon name="calendar" size={15} />Calendrier</a></div>
          <Upcoming projectId={projectId} />
        </section>
        <div className="stack">
          <section className="card stack" aria-labelledby="home-week" style={{ gap: 12 }}>
            <div className="row"><h2 id="home-week" className="grow">7 derniers jours</h2><a className="small" href="#/stats">Statistiques</a></div>
            <Week projectId={projectId} />
          </section>
          <section className="card stack" aria-labelledby="home-create" style={{ gap: 12 }}>
            <h2 id="home-create">Créer</h2>
            <div className="quick">
              {CREATE.map((c) => (
                <a key={c.href} href={c.href}><span className="quick-ico"><Icon name={c.icon} /></span><b>{c.label}</b><span className="small muted">{c.hint}</span></a>
              ))}
            </div>
          </section>
        </div>
      </div>
    </>
  );
}
