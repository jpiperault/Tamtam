import React, { useCallback, useMemo, useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { Icon, Loading, Net, Seg, useLoad, useToast } from "../ui.jsx";
import { RescheduleDialog } from "./TimePicks.jsx";

// Calendrier : semaine ou mois, posts déplaçables à la souris, créneaux libres du projet.
function monday(d) {
  const x = new Date(d);
  x.setHours(0, 0, 0, 0);
  x.setDate(x.getDate() - ((x.getDay() + 6) % 7));
  return x;
}
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const hhmm = (s) => new Date(s).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
const MOVABLE = ["draft", "scheduled", "review"];
const WEEKDAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."];

function readMode() {
  try { return localStorage.getItem("tamtam:cal") === "mois" ? "mois" : "semaine"; } catch { return "semaine"; }
}

// Même heure, autre jour.
function sameTimeOn(src, dayKey) {
  const s = new Date(src);
  const [y, m, d] = dayKey.split("-").map(Number);
  return new Date(y, m - 1, d, s.getHours(), s.getMinutes());
}

function Slot({ p, compact, onDragStart, onMove }) {
  const movable = MOVABLE.includes(p.status);
  const label = p.status === "draft" ? "Brouillon · " : p.status === "failed" ? "Échec · " : p.status === "review" ? "À valider · " : "";
  return (
    <div className="slot-wrap">
    <a className={`slot st-${p.status}${compact ? " compact" : ""}`} href={movable ? `#/nouveau/${p.id}` : "#/publications"}
      draggable={movable} onDragStart={(e) => onDragStart(e, p)} data-post={p.id}
      title={movable ? "Glissez sur un autre jour pour changer la date" : undefined}>
      <div className="pfs">
        {p.targets.map((t) => <Net key={t.id} platform={t.platform} size="s" />)}
        {p.language && <span className="small mono">{p.language.toUpperCase()}</span>}
        <time style={{ marginLeft: "auto" }}>{hhmm(p.scheduled_at)}</time>
      </div>
      {!compact && <span className="t">{label}{p.body || "(texte par réseau)"}</span>}
    </a>
    {movable && <button type="button" className="slot-move" aria-label="Changer la date" title="Changer la date" onClick={() => onMove(p)}><Icon name="move" size={13} /></button>}
    </div>
  );
}

export default function Calendar() {
  const { projectId, project } = useApp();
  const toast = useToast();
  const [mode, setModeRaw] = useState(readMode);
  const [anchor, setAnchor] = useState(() => new Date());
  const [over, setOver] = useState(null);
  const [moved, setMoved] = useState({});      // id → nouvelle date, affichée avant la réponse du serveur
  const [moving, setMoving] = useState(null);  // post dont on change la date dans la fenêtre
  const closeMove = useCallback(() => setMoving(null), []);
  const setMode = (m) => { setModeRaw(m); try { localStorage.setItem("tamtam:cal", m); } catch { /* sans mémoire */ } };
  const [start, end] = useMemo(() => {
    if (mode === "semaine") { const s = monday(anchor); return [s, new Date(s.getFullYear(), s.getMonth(), s.getDate() + 7)]; }
    const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1);
    const s = monday(first);
    const last = new Date(anchor.getFullYear(), anchor.getMonth() + 1, 0);
    const e = monday(last);
    return [s, new Date(e.getFullYear(), e.getMonth(), e.getDate() + 7)];
  }, [mode, anchor]);
  const { data, error, reload } = useLoad(
    () => api.get(`/posts?project_id=${projectId}&start=${start.toISOString()}&end=${end.toISOString()}&limit=500`),
    [projectId, start.getTime(), end.getTime()]);
  const days = [];
  for (let d = new Date(start); d < end; d = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1)) days.push(d);
  const today = iso(new Date());
  const shift = (n) => setAnchor(mode === "semaine" ? new Date(anchor.getFullYear(), anchor.getMonth(), anchor.getDate() + 7 * n)
    : new Date(anchor.getFullYear(), anchor.getMonth() + n, 1));
  const title = mode === "semaine" ? `Semaine du ${start.toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}`
    : anchor.toLocaleDateString("fr-FR", { month: "long", year: "numeric" }).replace(/^./, (c) => c.toUpperCase());

  const posts = (data || []).map((p) => (moved[p.id] ? { ...p, scheduled_at: moved[p.id] } : p)).filter((p) => p.scheduled_at);
  const byDay = {};
  for (const p of posts) (byDay[iso(new Date(p.scheduled_at))] ||= []).push(p);
  Object.values(byDay).forEach((l) => l.sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at)));

  const move = async (p, when, back) => {
    setMoved((m) => ({ ...m, [p.id]: when.toISOString() }));
    try {
      await api.patch(`/posts/${p.id}/schedule`, { scheduled_at: when.toISOString() });
      const label = when.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
      if (back) toast(`Post remis au ${label}`);
      else toast(`Post déplacé au ${label} à ${hhmm(when)}`, false, () => move(p, new Date(p.scheduled_at), true));
      await reload();
    } catch (e) {
      toast(e.message || "Déplacement impossible", true);
    }
    setMoved((m) => { const n = { ...m }; delete n[p.id]; return n; });
  };
  const onDragStart = (e, p) => { e.dataTransfer.setData("text/plain", String(p.id)); e.dataTransfer.effectAllowed = "move"; };
  const drop = (e, key) => {
    e.preventDefault();
    setOver(null);
    const p = posts.find((x) => x.id === Number(e.dataTransfer.getData("text/plain")));
    if (!p || iso(new Date(p.scheduled_at)) === key) return;
    const when = sameTimeOn(p.scheduled_at, key);
    if (p.status !== "draft" && when < new Date()) { toast("Ce jour est déjà passé : choisissez un jour à venir.", true); return; }
    move(p, when);
  };
  const dropProps = (key) => ({
    onDragOver: (e) => { e.preventDefault(); if (over !== key) setOver(key); },
    onDragLeave: (e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver(null); },
    onDrop: (e) => drop(e, key),
  });
  // Créneaux du projet encore libres ce jour-là (semaine seulement).
  const freeSlots = (d, items) => {
    const wd = (d.getDay() + 6) % 7;
    const taken = new Set(items.map((p) => hhmm(p.scheduled_at)));
    const now = new Date();
    return (project.slots || []).filter((s) => s.day === wd && !taken.has(s.time)).filter((s) => {
      const [h, m] = s.time.split(":").map(Number);
      return new Date(d.getFullYear(), d.getMonth(), d.getDate(), h, m) > now;
    });
  };

  return (
    <>
      <div className="page-head">
        <div><h1>{title}</h1><p>{project.name} · glissez un post sur un autre jour, ou touchez <Icon name="move" size={13} /> pour changer sa date.</p></div>
        <div className="row">
          <Seg label="Affichage" value={mode} onChange={setMode} options={[{ value: "semaine", label: "Semaine" }, { value: "mois", label: "Mois" }]} />
          <div className="row" style={{ gap: 4 }}>
            <button type="button" className="btn icon" aria-label={mode === "semaine" ? "Semaine précédente" : "Mois précédent"} onClick={() => shift(-1)}><Icon name="left" size={16} /></button>
            <button type="button" className="btn" onClick={() => setAnchor(new Date())}>Aujourd'hui</button>
            <button type="button" className="btn icon" aria-label={mode === "semaine" ? "Semaine suivante" : "Mois suivant"} onClick={() => shift(1)}><Icon name="right" size={16} /></button>
          </div>
        </div>
      </div>
      {!data ? <Loading error={error} /> : mode === "semaine" ? (
        <div className="cal-wrap">
          <div className="cal">
            {days.map((d) => {
              const key = iso(d);
              const items = byDay[key] || [];
              const past = key < today;
              const free = past ? [] : freeSlots(d, items);
              return (
                <div key={key} className={`day${key === today ? " today" : ""}${over === key ? " over" : ""}`} data-day={key} {...dropProps(key)}>
                  <h4>{d.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric" })}{key === today && <span>auj.</span>}</h4>
                  {items.map((p) => <Slot key={p.id} p={p} onDragStart={onDragStart} onMove={setMoving} />)}
                  {free.map((s) => (
                    <a key={s.time} className="free-slot" href={`#/nouveau?date=${key}T${s.time}`} title="Créneau du projet encore libre">
                      <Icon name="plus" size={13} />{s.time}<span>créneau libre</span></a>
                  ))}
                  {!past && <a className="add-day" href={`#/nouveau?date=${key}`}>+ Programmer</a>}
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="month">
          {WEEKDAYS.map((w) => <div key={w} className="month-h">{w}</div>)}
          {days.map((d) => {
            const key = iso(d);
            const items = byDay[key] || [];
            const out = d.getMonth() !== anchor.getMonth();
            return (
              <div key={key} className={`mday${out ? " out" : ""}${key === today ? " today" : ""}${over === key ? " over" : ""}`} data-day={key} {...dropProps(key)}>
                <a className="mday-n" href={key >= today ? `#/nouveau?date=${key}` : undefined} title={key >= today ? "Programmer ce jour-là" : undefined}>{d.getDate()}</a>
                {items.slice(0, 3).map((p) => <Slot key={p.id} p={p} compact onDragStart={onDragStart} onMove={setMoving} />)}
                {items.length > 3 && <button type="button" className="mday-more" onClick={() => { setAnchor(d); setMode("semaine"); }}>+{items.length - 3} autres</button>}
              </div>
            );
          })}
        </div>
      )}
      {moving && <RescheduleDialog post={moving} onClose={closeMove} onDone={reload} />}
      {(project.slots || []).length === 0 && mode === "semaine" && data && (
        <p className="small muted" style={{ marginTop: 12 }}>Astuce : ajoutez des créneaux de publication dans <a href="#/projets">Projets</a> ; les créneaux libres s'afficheront ici.
          Les heures qui marchent le mieux sont dans <a href="#/stats">Statistiques</a>.</p>
      )}
    </>
  );
}
