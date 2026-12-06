import React, { useState } from "react";
import { api } from "../api.js";
import { useApp } from "../App.jsx";
import { toLocalInput } from "../rules.js";
import { Dialog, Icon, useLoad, useToast } from "../ui.jsx";

// Heures proposées en un clic : prochains créneaux libres du projet et meilleurs moments d'après les statistiques.
const DAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."];

// Prochaine date (après maintenant) pour un jour de la semaine (0 = lundi) et une heure « HH:MM ».
function nextAt(day, time) {
  const [h, m] = time.split(":").map(Number);
  const now = new Date();
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate(), h, m);
  d.setDate(d.getDate() + ((day - ((d.getDay() + 6) % 7) + 7) % 7));
  if (d <= now) d.setDate(d.getDate() + 7);
  return d;
}

const label = (d) => `${d.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" })} ${d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}`;

export function TimePicks({ value, onPick }) {
  const { projectId } = useApp();
  const free = useLoad(() => api.get(`/projects/${projectId}/slots/next?count=3`).catch(() => ({ next: [] })), [projectId]);
  const best = useLoad(() => api.get(`/insights/best-times?project_id=${projectId}&days=90`).catch(() => ({ best: [] })), [projectId]);
  const picks = [];
  for (const iso of free.data?.next || []) picks.push({ d: new Date(iso), kind: "slot", title: "Créneau libre du projet" });
  for (const b of (best.data?.best || []).slice(0, 3)) {
    const d = nextAt(b.day, b.time);
    if (!picks.some((p) => Math.abs(p.d - d) < 6e4)) picks.push({ d, kind: "best", title: `Bon moment d'après vos statistiques (${DAYS[b.day]} ${b.time})` });
  }
  if (!picks.length) return null;
  return (
    <div className="time-picks" role="group" aria-label="Heures proposées">
      {picks.map((p) => {
        const v = toLocalInput(p.d);
        return (
          <button key={`${p.kind}${v}`} type="button" className={`time-pick tp-${p.kind}`} aria-pressed={value === v} title={p.title} onClick={() => onPick(v)}>
            <Icon name={p.kind === "slot" ? "calendar" : "chart"} size={13} />{label(p.d)}
          </button>
        );
      })}
    </div>
  );
}

// Changer la date d'un post sans l'ouvrir (au doigt sur téléphone, ou depuis Publications).
export function RescheduleDialog({ post, onClose, onDone }) {
  const toast = useToast();
  const [when, setWhen] = useState(() => toLocalInput(new Date(post.scheduled_at || Date.now() + 36e5)));
  const [busy, setBusy] = useState(false);
  const send = async (iso) => api.patch(`/posts/${post.id}/schedule`, { scheduled_at: iso });
  const save = async () => {
    const d = new Date(when);
    if (Number.isNaN(d.getTime())) return;
    setBusy(true);
    try {
      await send(d.toISOString());
      const old = post.scheduled_at;
      toast(`Post déplacé au ${label(d)}`, false, old ? async () => {
        try { await send(old); toast("Ancienne date remise"); } catch (e) { toast(e.message, true); }
        onDone();
      } : null);
      onDone();
      onClose();
    } catch (e) {
      toast(e.message || "Déplacement impossible", true);
    }
    setBusy(false);
  };
  return (
    <Dialog title="Changer la date" onClose={onClose}
      footer={<><button type="button" className="btn" onClick={onClose}>Annuler</button>
        <button type="button" id="move-save" className="btn primary" disabled={busy || !when} onClick={save}>Déplacer</button></>}>
      <p className="small muted" style={{ margin: 0 }}>Seule la date change : le texte, les comptes et les médias restent les mêmes.</p>
      <label className="field">Nouvelle date et heure
        <input id="move-when" className="input" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></label>
      <TimePicks value={when} onPick={setWhen} />
    </Dialog>
  );
}
