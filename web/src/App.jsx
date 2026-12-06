import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import { Icon, ToastProvider, useRun, useToast } from "./ui.jsx";
import Login from "./pages/Login.jsx";
import Composer from "./pages/Composer.jsx";
import Preparation from "./pages/Preparation.jsx";
import Series from "./pages/Series.jsx";
import Campaign from "./pages/Campaign.jsx";
import Inbox from "./pages/Inbox.jsx";
import Bio from "./pages/Bio.jsx";
import Releases from "./pages/Releases.jsx";
import Health from "./pages/Health.jsx";
import Posts from "./pages/Posts.jsx";
import Calendar from "./pages/Calendar.jsx";
import Accounts from "./pages/Accounts.jsx";
import Stats from "./pages/Stats.jsx";
import Projects from "./pages/Projects.jsx";
import Admin from "./pages/Admin.jsx";
import Profile from "./pages/Profile.jsx";
import Help from "./pages/Help.jsx";
import Home from "./pages/Home.jsx";
import MusicPage from "./pages/Music.jsx";

// Données partagées : utilisateur, projets, projet actif, règles des réseaux.
const AppCtx = createContext(null);
export const useApp = () => useContext(AppCtx);

function readStored() {
  try {
    return Number(localStorage.getItem("tamtam:project")) || null;
  } catch {
    return null;
  }
}

function useHash() {
  // n change à chaque navigation, même vers la même adresse : l'écran de rédaction remplace la sienne sans naviguer.
  const [state, setState] = useState({ hash: window.location.hash || "#/", n: 0 });
  useEffect(() => {
    const on = () => {
      setState((s) => ({ hash: window.location.hash || "#/", n: s.n + 1 }));
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return state;
}

export function parseHash(hash) {
  const raw = hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");
  const parts = path.split("/");
  return { section: parts[0], id: parts[1], params: new URLSearchParams(query) };
}

// Menu groupé par usage : créer, planifier, échanger, analyser, régler.
export const NAV = [
  { group: null, items: [{ key: "", label: "Accueil", icon: "home" }] },
  { group: "Créer", items: [
    { key: "nouveau", label: "Nouveau post", icon: "edit" },
    { key: "promo", label: "Vidéo promo", icon: "film" },
    { key: "series", label: "Vidéo longue", icon: "scissors" },
    { key: "campagne", label: "Campagne", icon: "sparkle" },
  ] },
  { group: "Planifier", items: [
    { key: "calendrier", label: "Calendrier", icon: "calendar" },
    { key: "publications", label: "Publications", icon: "list" },
    { key: "preparation", label: "En préparation", icon: "copy" },
  ] },
  { group: "Échanger", items: [{ key: "boite", label: "Boîte de réception", icon: "chat" }] },
  { group: "Analyser", items: [{ key: "stats", label: "Statistiques", icon: "chart" }] },
  { group: "Réglages", items: [
    { key: "comptes", label: "Comptes", icon: "user" },
    { key: "projets", label: "Projets", icon: "folder" },
    { key: "bio", label: "Lien en bio", icon: "link" },
    { key: "musiques", label: "Musiques", icon: "music" },
    { key: "versions", label: "Nouvelles versions", icon: "download" },
  ] },
];
export const CREATE = [
  { href: "#/nouveau", label: "Post", hint: "Texte, images, vidéo", icon: "edit" },
  { href: "#/promo", label: "Vidéo promo", hint: "Claude écrit le scénario", icon: "film" },
  { href: "#/series", label: "Vidéo longue", hint: "Découpée en vidéos courtes", icon: "scissors" },
  { href: "#/campagne", label: "Campagne", hint: "Une série de posts", icon: "sparkle" },
];
const MAIN_TABS = ["", "calendrier", "boite"];

function Mark() {
  return (
    <span className="brand-mark">
      <svg viewBox="0 0 24 24" fill="none" stroke="var(--accent-ink)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <ellipse cx="8.5" cy="8" rx="5.5" ry="2.4" /><path d="M3 8v8a5.5 2.4 0 0 0 11 0V8M17 9.5a4 4 0 0 1 0 5M20 7a8 8 0 0 1 0 10" />
      </svg>
    </span>
  );
}

// Initiales d'un projet pour sa pastille : « Belote Express » → BE.
export function initials(name) {
  const w = (name || "?").trim().split(/\s+/);
  return ((w[0]?.[0] || "") + (w[1]?.[0] || w[0]?.[1] || "")).toUpperCase();
}

// Menu déroulant : se ferme sur Échap, sur un clic ailleurs ou en suivant un lien.
function Menu({ id, label, button, className = "", align = "left", children }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const out = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const key = (e) => { if (e.key === "Escape") { setOpen(false); ref.current?.querySelector("button")?.focus(); } };
    const nav = () => setOpen(false);
    document.addEventListener("mousedown", out);
    document.addEventListener("keydown", key);
    window.addEventListener("hashchange", nav);
    return () => { document.removeEventListener("mousedown", out); document.removeEventListener("keydown", key); window.removeEventListener("hashchange", nav); };
  }, [open]);
  return (
    <div className="menu-wrap" ref={ref}>
      <button type="button" id={id} className={className} aria-haspopup="menu" aria-expanded={open} aria-label={label} onClick={() => setOpen((o) => !o)}>{button}</button>
      {open && <div className={`pop ${align}`} role="menu" onClick={(e) => { if (e.target.closest("a, button")) setOpen(false); }}>{children}</div>}
    </div>
  );
}

function readTheme() {
  return document.documentElement.dataset.theme || "system";
}
export function setTheme(t) {
  if (t === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
  try {
    if (t === "system") localStorage.removeItem("tamtam:theme");
    else localStorage.setItem("tamtam:theme", t);
  } catch {
    /* stockage indisponible : le choix vaut pour cette page seulement */
  }
}
function isDark() {
  const t = readTheme();
  return t === "dark" || (t === "system" && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
}

function ThemeSeg() {
  const [t, setT] = useState(readTheme);
  const pick = (v) => { setTheme(v); setT(v); };
  return (
    <div className="seg theme-seg" role="group" aria-label="Thème">
      {[["light", "Clair"], ["dark", "Sombre"], ["system", "Système"]].map(([v, l]) => (
        <button key={v} type="button" aria-pressed={t === v} onClick={(e) => { e.stopPropagation(); pick(v); }}>{l}</button>
      ))}
    </div>
  );
}

// Recherche rapide (Ctrl K) : pages, actions, projets et posts.
function Palette({ onClose }) {
  const { me, projects, setProjectId, projectId } = useApp();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const [found, setFound] = useState([]);
  const input = useRef(null);
  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => {
    const term = q.trim();
    if (term.length < 2 || !projectId) { setFound([]); return undefined; }
    const t = setTimeout(() => api.get(`/posts?project_id=${projectId}&q=${encodeURIComponent(term)}&limit=6`)
      .then(setFound).catch(() => setFound([])), 200);
    return () => clearTimeout(t);
  }, [q, projectId]);
  const pages = [
    ...NAV.flatMap((g) => g.items.map((n) => ({ label: n.label, icon: n.icon, kind: "Aller à", href: `#/${n.key}` }))),
    ...(me.is_admin ? [{ label: "État des connexions", icon: "check", kind: "Aller à", href: "#/etat" },
      { label: "Administration", icon: "settings", kind: "Aller à", href: "#/admin" }] : []),
    { label: "Aide", icon: "file", kind: "Aller à", href: "#/aide" },
    { label: "Mon profil", icon: "user", kind: "Aller à", href: "#/profil" },
  ];
  const actions = [
    { label: isDark() ? "Passer en mode clair" : "Passer en mode sombre", icon: "eye", kind: "Action",
      run: () => { const d = !isDark(); setTheme(d ? "dark" : "light"); toast(d ? "Mode sombre activé" : "Mode clair activé"); } },
    ...projects.filter((p) => !p.archived && p.id !== projectId).map((p) => ({ label: `Projet ${p.name}`, icon: "folder", kind: "Changer de projet", run: () => setProjectId(p.id) })),
  ];
  const norm = (x) => x.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const term = norm(q.trim());
  const items = [
    ...[...pages, ...actions].filter((x) => !term || norm(x.label).includes(term)).slice(0, 8),
    ...found.map((p) => ({ label: p.body || "(texte adapté par réseau)", icon: "list", kind: "Post",
      href: ["draft", "scheduled", "review"].includes(p.status) ? `#/nouveau/${p.id}` : `#/publications?q=${encodeURIComponent(q.trim())}` })),
  ];
  const cur = Math.min(sel, Math.max(0, items.length - 1));
  const go = (x) => {
    onClose();
    if (!x) return;
    if (x.run) x.run();
    else window.location.hash = x.href;
  };
  const key = (e) => {
    if (e.key === "ArrowDown") { setSel(Math.min(cur + 1, items.length - 1)); e.preventDefault(); }
    else if (e.key === "ArrowUp") { setSel(Math.max(cur - 1, 0)); e.preventDefault(); }
    else if (e.key === "Enter") { go(items[cur]); e.preventDefault(); }
    else if (e.key === "Escape") onClose();
  };
  return (
    <div className="overlay palette-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="palette" role="dialog" aria-label="Recherche rapide">
        <div className="palette-q"><Icon name="search" />
          <input ref={input} id="palette-input" value={q} onChange={(e) => { setQ(e.target.value); setSel(0); }} onKeyDown={key}
            placeholder="Rechercher une page, un post, une action…" autoComplete="off" role="combobox" aria-expanded="true" aria-controls="palette-list" />
          <kbd>Échap</kbd></div>
        <div className="palette-res" id="palette-list" role="listbox">
          {items.length === 0 && <p className="small muted" style={{ margin: 0, padding: 14 }}>Rien ne correspond.</p>}
          {items.map((x, i) => (
            <button key={`${x.kind}${x.label}${i}`} type="button" role="option" aria-selected={i === cur} className="pop-item"
              onMouseEnter={() => setSel(i)} onClick={() => go(x)}>
              <Icon name={x.icon} /><span className="grow palette-label">{x.label}</span><span className="small muted">{x.kind}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

function NavCount({ k }) {
  const { problems, toReview, inboxNew } = useApp();
  return <>
    {k === "publications" && problems > 0 && <span className="nav-count" aria-label={`${problems} posts en échec`}>{problems}</span>}
    {k === "publications" && toReview > 0 && <span className="nav-count review" aria-label={`${toReview} posts à valider`} title="Posts à valider">{toReview}</span>}
    {k === "boite" && inboxNew > 0 && <span className="nav-count info" aria-label={`${inboxNew} commentaires à traiter`}>{inboxNew}</span>}
  </>;
}

function NavLinks({ section, skip = [] }) {
  return NAV.map((g) => {
    const items = g.items.filter((n) => !skip.includes(n.key));
    if (!items.length) return null;
    return (
      <React.Fragment key={g.group || "top"}>
        {g.group && <div className="nav-group">{g.group}</div>}
        {items.map((n) => (
          <a key={n.key} href={`#/${n.key}`} className={`nav-link${section === n.key ? " active" : ""}`}
            aria-current={section === n.key ? "page" : undefined}>
            <Icon name={n.icon} />{n.label}<NavCount k={n.key} />
          </a>
        ))}
      </React.Fragment>
    );
  });
}

function AdminLinks({ section }) {
  const { me } = useApp();
  return <>
    {me.is_admin && <a href="#/etat" className={`nav-link${section === "etat" ? " active" : ""}`}><Icon name="check" />État des connexions</a>}
    {me.is_admin && <a href="#/admin" className={`nav-link${section === "admin" ? " active" : ""}`}><Icon name="settings" />Administration</a>}
    <a href="#/aide" className={`nav-link${section === "aide" ? " active" : ""}`}><Icon name="file" />Aide</a>
  </>;
}

function TopBar() {
  const { me, projects, project, setProjectId, simulation, problems, toReview, inboxNew } = useApp();
  const run = useRun();
  const logout = async () => {
    await run(() => api.post("/auth/logout"));
    window.dispatchEvent(new Event("tamtam:logout"));
  };
  const active = projects.filter((p) => !p.archived);
  const alerts = problems + toReview + inboxNew;
  const [palette, setPalette] = useState(false);
  useEffect(() => {
    const on = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((o) => !o); }
    };
    document.addEventListener("keydown", on);
    return () => document.removeEventListener("keydown", on);
  }, []);
  return (
    <header className="topbar">
      {palette && <Palette onClose={() => setPalette(false)} />}
      <a className="mob-brand" href="#/" aria-label="Accueil"><Mark /></a>
      <Menu id="project-menu" className="proj" label={`Projet actif : ${project?.name || "aucun"}. Changer de projet`}
        button={<><span className="proj-av" aria-hidden="true">{initials(project?.name)}</span><span className="proj-name">{project?.name || "Aucun projet"}</span><Icon name="down" size={15} /></>}>
        <div className="pop-title">Projets</div>
        {active.map((p) => (
          <button key={p.id} type="button" className="pop-item" role="menuitemradio" aria-checked={p.id === project?.id} onClick={() => setProjectId(p.id)}>
            <span className="proj-av" aria-hidden="true">{initials(p.name)}</span><span className="grow">{p.name}</span>
            {p.id === project?.id && <Icon name="check" size={15} />}
          </button>
        ))}
        <div className="pop-sep" />
        <a className="pop-item" href="#/projets"><Icon name="plus" size={15} />Gérer les projets</a>
      </Menu>
      <button type="button" id="search-open" className="search" aria-label="Rechercher (Ctrl K)" onClick={() => setPalette(true)}>
        <Icon name="search" size={16} /><span className="search-lbl">Rechercher ou aller à…</span><kbd>Ctrl K</kbd></button>
      <span className="grow" />
      {simulation && <span className="chip warn sim-chip" title="Mode simulation : rien n'est publié pour de vrai.">Simulation</span>}
      <Menu id="create-menu" className="btn primary create-top" label="Créer" align="right" button={<><Icon name="plus" size={16} />Créer</>}>
        <div className="pop-title">Créer</div>
        {CREATE.map((c) => <a key={c.href} className="pop-item" href={c.href}><Icon name={c.icon} /><span><b>{c.label}</b><br /><span className="small muted">{c.hint}</span></span></a>)}
      </Menu>
      <Menu id="bell" className="icon-btn" label={alerts ? `Notifications : ${alerts} à traiter` : "Notifications"} align="right"
        button={<><Icon name="bell" />{alerts > 0 && <span className="dot" aria-hidden="true" />}</>}>
        <div className="pop-title">À traiter</div>
        {problems > 0 && <a className="pop-item" href="#/publications?status=problems"><Icon name="alert" /><span><b>{problems} en échec</b><br /><span className="small muted">Publications à corriger ou relancer</span></span></a>}
        {toReview > 0 && <a className="pop-item" href="#/publications?status=review"><Icon name="check" /><span><b>{toReview} à valider</b><br /><span className="small muted">Posts proposés par l'équipe</span></span></a>}
        {inboxNew > 0 && <a className="pop-item" href="#/boite"><Icon name="chat" /><span><b>{inboxNew} à traiter</b><br /><span className="small muted">Commentaires dans la boîte de réception</span></span></a>}
        {!alerts && <p className="small muted" style={{ margin: 0, padding: "6px 10px 10px" }}>Rien à traiter pour ce projet.</p>}
      </Menu>
      <Menu id="me-menu" className="me" label="Mon compte" align="right" button={(me.name || me.email || "?")[0].toUpperCase()}>
        <div className="pop-title" style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{me.name || me.email}</div>
        <div className="pop-title">Thème</div>
        <ThemeSeg />
        <div className="pop-sep" />
        <a className="pop-item" href="#/profil"><Icon name="user" />Mon profil</a>
        {me.is_admin && <a className="pop-item" href="#/etat"><Icon name="check" />État des connexions</a>}
        {me.is_admin && <a className="pop-item" href="#/admin"><Icon name="settings" />Administration</a>}
        <a className="pop-item" href="#/aide"><Icon name="file" />Aide</a>
        <div className="pop-sep" />
        <button type="button" className="pop-item" onClick={logout}><Icon name="logout" />Se déconnecter</button>
      </Menu>
    </header>
  );
}

// Téléphone : barre d'onglets en bas, « Créer » et « Plus » ouvrent une feuille.
function TabBar({ section }) {
  const { inboxNew } = useApp();
  const [sheet, setSheet] = useState(null);
  useEffect(() => {
    if (!sheet) return undefined;
    const close = () => setSheet(null);
    const key = (e) => { if (e.key === "Escape") close(); };
    window.addEventListener("hashchange", close);
    document.addEventListener("keydown", key);
    return () => { window.removeEventListener("hashchange", close); document.removeEventListener("keydown", key); };
  }, [sheet]);
  const tab = (k, label, icon, badge) => (
    <a href={`#/${k}`} className={section === k ? "on" : ""} aria-current={section === k ? "page" : undefined}>
      <Icon name={icon} />{label}{badge > 0 && <span className="badge">{badge}</span>}
    </a>
  );
  return <>
    <nav className="tabbar" aria-label="Navigation principale (téléphone)">
      {tab("", "Accueil", "home")}
      {tab("calendrier", "Calendrier", "calendar")}
      <button type="button" className="plus" aria-label="Créer" onClick={() => setSheet("create")}><span><Icon name="plus" /></span>Créer</button>
      {tab("boite", "Boîte", "chat", inboxNew)}
      <button type="button" className={MAIN_TABS.includes(section) ? "" : "on"} onClick={() => setSheet("more")}><Icon name="menu" />Plus</button>
    </nav>
    {sheet && (
      <div className="sheet-scrim" onClick={(e) => { if (e.target === e.currentTarget) setSheet(null); }}>
        <div className="sheet" role="dialog" aria-label={sheet === "create" ? "Créer" : "Menu"}>
          <div className="grab" />
          {sheet === "create"
            ? <><div className="nav-group">Créer</div>{CREATE.map((c) => <a key={c.href} className="nav-link" href={c.href}><Icon name={c.icon} /><span><b>{c.label}</b><br /><span className="small muted" style={{ fontWeight: 500 }}>{c.hint}</span></span></a>)}</>
            : <><NavLinks section={section} skip={MAIN_TABS} /><div className="nav-group">Compte</div><AdminLinks section={section} />
              <a href="#/profil" className={`nav-link${section === "profil" ? " active" : ""}`}><Icon name="user" />Mon profil</a></>}
        </div>
      </div>
    )}
  </>;
}

function Shell({ section, children }) {
  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Navigation principale">
        <a className="brand" href="#/"><Mark /><b>Tamtam</b></a>
        <NavLinks section={section} />
        <div className="nav-foot"><AdminLinks section={section} /></div>
      </nav>
      <div className="main-col">
        <TopBar />
        <main className="main">{children}</main>
      </div>
      <TabBar section={section} />
    </div>
  );
}

function Router({ route, n }) {
  const { projectId } = useApp();
  const { section, id, params } = route;
  switch (section) {
    case "nouveau":
      return <Composer key={`${n}:${projectId}`} editId={id ? Number(id) : null}
        copyId={params.get("copy") ? Number(params.get("copy")) : null}
        recycleId={params.get("recycle") ? Number(params.get("recycle")) : null} date={params.get("date")} />;
    case "promo":
      // Nouveau post qui s'ouvre sur la fabrication d'une vidéo promo : la vidéo finie arrive dans le post.
      return <Composer key={`${n}:${projectId}`} promo />;
    case "musiques":
      return <MusicPage />;
    case "preparation":
      return <Preparation />;
    case "series":
      return <Series id={id ? Number(id) : null} />;
    case "campagne":
      return <Campaign />;
    case "boite":
      return <Inbox />;
    case "bio":
      return <Bio />;
    case "versions":
      return <Releases />;
    case "etat":
      return <Health />;
    case "calendrier":
      return <Calendar />;
    case "comptes":
      return <Accounts params={params} />;
    case "stats":
      return <Stats />;
    case "projets":
      return <Projects />;
    case "admin":
      return <Admin />;
    case "profil":
      return <Profile />;
    case "aide":
      return <Help />;
    case "publications":
      return <Posts key={n} />;
    default:
      // Anciennes adresses « #/?status=… » (courriels déjà envoyés) : la liste des publications.
      return params.get("status") ? <Posts key={n} /> : <Home />;
  }
}

function Authed({ me, setMe }) {
  const { hash, n } = useHash();
  const route = parseHash(hash);
  const [projects, setProjects] = useState(null);
  const [projectId, setProjectIdRaw] = useState(readStored);
  const [rules, setRules] = useState(null);
  const [simulation, setSimulation] = useState(false);
  const [problems, setProblems] = useState(0);
  const [toReview, setToReview] = useState(0);
  const [inboxNew, setInboxNew] = useState(0);

  const refreshProjects = useCallback(() => api.get("/projects").then((list) => {
    setProjects(list);
    setProjectIdRaw((cur) => {
      const act = list.filter((p) => !p.archived);
      return act.some((p) => p.id === cur) ? cur : act[0]?.id ?? null;
    });
    return list;
  }).catch(() => setProjects([])), []);
  const setProjectId = useCallback((id) => {
    setProjectIdRaw(id);
    try {
      localStorage.setItem("tamtam:project", String(id));
    } catch {
      /* stockage indisponible : le choix vaut pour cette page seulement */
    }
  }, []);
  useEffect(() => {
    refreshProjects();
    api.get("/rules").then(setRules).catch(() => {});
    api.get("/connect/providers").then((r) => setSimulation(r.simulation)).catch(() => {});
  }, [refreshProjects]);
  useEffect(() => {
    if (projectId) api.get(`/posts?project_id=${projectId}&status=problems&limit=50`).then((r) => setProblems(r.length)).catch(() => {});
    if (projectId) api.get(`/inbox?project_id=${projectId}&status=new`).then((r) => setInboxNew(r.new)).catch(() => {});
    if (projectId && me.is_admin) api.get(`/posts?project_id=${projectId}&status=review&limit=50`).then((r) => setToReview(r.length)).catch(() => {});
  }, [projectId, hash]);

  if (projects === null || rules === null) return <div className="empty">Chargement…</div>;
  const project = projects.find((p) => p.id === projectId) || null;
  const ctx = { me, setMe, projects, project, projectId, setProjectId, refreshProjects, rules, simulation, problems, toReview, inboxNew };
  const needsProject = !project && !["projets", "admin", "profil", "aide", "etat", "musiques"].includes(route.section);
  return (
    <AppCtx.Provider value={ctx}>
      <Shell section={route.section}>
        {(route.section === "admin" || route.section === "etat") && !me.is_admin ? <div className="notice danger">Page réservée aux administrateurs.</div>
          : needsProject ? (
            <div className="card stack" style={{ maxWidth: 560 }}>
              <h1>Bienvenue sur Tamtam</h1>
              <p className="muted" style={{ margin: 0 }}>Commencez par créer un projet : une appli, un site ou un produit à faire connaître.
                Chaque projet a ses propres comptes Instagram, Facebook, X, TikTok, Threads, Bluesky, LinkedIn et YouTube.</p>
              <div><a className="btn primary" href="#/projets">Créer un projet</a></div>
            </div>
          ) : <Router route={route} n={n} />}
      </Shell>
    </AppCtx.Provider>
  );
}

export default function App() {
  const [me, setMe] = useState(undefined);
  useEffect(() => {
    api.get("/auth/me").then(setMe).catch(() => setMe(null));
    const out = () => setMe(null);
    window.addEventListener("tamtam:logout", out);
    return () => window.removeEventListener("tamtam:logout", out);
  }, []);
  return (
    <ToastProvider>
      {me === undefined ? <div className="empty">Chargement…</div>
        : me === null ? <Login onLogin={setMe} />
          : <Authed me={me} setMe={setMe} />}
    </ToastProvider>
  );
}
