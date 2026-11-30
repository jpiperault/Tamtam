import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "./api.js";
import { useToast } from "./ui.jsx";
import { applyAttachments, autosavable, groupPayload, hasContent, isGrouped, originOf, payload, snapshot } from "./versions.js";

// Enregistrement automatique de l'écran de rédaction. Il ne concerne que les brouillons : un post programmé ou à valider
// ne change qu'avec les boutons. Le serveur refuse aussi d'écraser un changement fait ailleurs (base_updated_at).

const DELAY = 1500;
const POLL = 3000;

// Une seule file pour toute la page : le dernier enregistrement d'un écran fermé passe avant l'ouverture du suivant.
let chain = Promise.resolve();
function enqueue(fn) {
  const p = chain.then(fn);
  chain = p.catch(() => {});
  return p;
}
export const settled = () => Promise.race([chain, new Promise((ok) => { setTimeout(ok, 8000); })]);

// État dont la dernière valeur se lit tout de suite, même avant le prochain affichage ou écran fermé.
export function useLive(initial) {
  const [state, setState] = useState(initial);
  const ref = useRef(state);
  const set = useCallback((next) => {
    ref.current = typeof next === "function" ? next(ref.current) : next;
    setState(ref.current);
  }, []);
  return [state, set, ref];
}

export function useAutosave({ ready, projectId, accounts, recycleId, versions, setVersions, versionsRef, setGroupId, groupRef,
  removed, setRemoved, removedRef }) {
  const toast = useToast();
  const [state, setState] = useState({ status: "idle", message: "" });     // idle, saving, saved, error, conflict
  const [prep, setPrep] = useState({ tasks: [], videos: [] });
  const live = useRef({});
  live.current = { ready, projectId, accounts, recycleId };
  const alive = useRef(true);
  const stopped = useRef(false);     // enregistrement par un bouton en cours ou réussi
  const blocked = useRef(false);     // changement fait ailleurs : c'est à l'utilisateur de choisir
  const retry = useRef();

  const snap = (v, list) => snapshot(v, originOf(list), live.current.accounts, live.current.projectId);
  // Première langue ajoutée à un post déjà programmé : le lien entre les deux se crée avec le bouton.
  const manual = (list) => !groupRef.current && list.length > 1 && !autosavable(originOf(list));
  const pending = () => {
    const list = versionsRef.current;
    if (!live.current.ready || manual(list)) return false;
    if (removedRef.current.some((r) => r.draft)) return true;
    return list.some((v) => autosavable(v) && snap(v, list) !== v.sent) && (list.some((v) => v.id) || hasContent(list));
  };

  const conflict = useCallback((message) => {
    blocked.current = true;
    setState({ status: "conflict", message });
  }, []);

  // Lit ce qui est en cours, et reprend les vidéos que le serveur a ajoutées. Toujours dans la file.
  const pull = async () => {
    const id = versionsRef.current.find((v) => v.id)?.id;
    if (!id) return false;
    const r = await api.get(`/posts/${id}/preparation`);
    const before = versionsRef.current;
    const next = applyAttachments(before, r.attachments);
    if (next !== before) {
      setVersions(next);
      if (alive.current) toast("Vidéo prête : elle est dans le post");
    }
    if (alive.current) setPrep(r);
    return next !== before;
  };

  const send = async (force) => {
    const list = versionsRef.current;
    const src = originOf(list);
    const { accounts: accs, projectId: project, recycleId: recycled } = live.current;
    const drop = removedRef.current.filter((r) => r.draft);
    const out = list.filter((v) => autosavable(v) && (!v.id || snap(v, list) !== v.sent));
    if (!out.length && !drop.length) return;
    if (!force && !pending()) return;
    const snaps = out.map((v) => snap(v, list));
    const extra = (v) => ({ auto: true, base_updated_at: v.base || null, recycled_from: recycled || null });
    if (alive.current) setState({ status: "saving", message: "" });
    let posts;
    if (isGrouped(list, groupRef.current, removedRef.current)) {
      const r = await api.post("/post-groups", { project_id: project, group_id: groupRef.current, auto: true, remove: drop.map((x) => x.id),
        versions: out.map((v) => ({ ...groupPayload(v, src, accs, project, true), ...extra(v) })) });
      posts = out.map((v) => r.posts.find((p) => p.language === v.language));
      setGroupId(r.group_id);
    } else {
      const body = { ...payload(out[0], src, accs, project, true), ...extra(out[0]) };
      posts = [await (out[0].id ? api.put(`/posts/${out[0].id}`, body) : api.post("/posts", body))];
    }
    const saved = Object.fromEntries(out.map((v, i) => [v.key, { id: posts[i].id, base: posts[i].updated_at, status: "draft", sent: snaps[i] }]));
    // Langue retirée pendant son premier enregistrement : elle sera supprimée au prochain.
    const gone = out.filter((v) => !v.id && !versionsRef.current.some((x) => x.key === v.key));
    setVersions((l) => l.map((v) => (saved[v.key] ? { ...v, ...saved[v.key] } : v)));
    setRemoved((l) => [...l.filter((r) => !drop.includes(r)), ...gone.map((v) => ({ id: saved[v.key].id, draft: true }))]);
    if (alive.current) {
      setState({ status: "saved", message: "" });
      const id = originOf(versionsRef.current).id;
      // L'adresse désigne maintenant ce post. replaceState ne recharge pas l'écran.
      if (id && !stopped.current) window.history.replaceState(null, "", `#/nouveau/${id}`);
    }
  };

  // Vrai si tout est enregistré.
  const save = (force = false) => enqueue(async () => {
    if (!live.current.ready || stopped.current || blocked.current || manual(versionsRef.current)) return false;
    clearTimeout(retry.current);
    try {
      try {
        await send(force);
      } catch (e) {
        // Une vidéo vient peut-être d'être ajoutée : on la reprend, puis on réessaie.
        if (!(e instanceof ApiError) || e.status !== 409 || !(await pull())) throw e;
        await send(force);
      }
      return true;
    } catch (e) {
      const known = e instanceof ApiError && e.status < 500;
      const message = known ? e.message : "Tamtam ne répond pas";
      if (!alive.current) toast(`Vos derniers changements ne sont pas enregistrés : ${message}`, true);
      else if (known && (e.status === 409 || e.status === 404)) conflict(message);
      else {
        setState({ status: "error", message });
        if (!known) retry.current = setTimeout(() => saveRef.current(), 5000);
      }
      return false;
    }
  });
  const saveRef = useRef();
  saveRef.current = save;

  const dirty = pending();
  const content = ready ? JSON.stringify([versions.map((v) => snap(v, versions)), removed]) : "";
  useEffect(() => {
    if (!dirty) return undefined;
    const t = setTimeout(() => saveRef.current(), DELAY);
    return () => clearTimeout(t);
  }, [content, dirty]);

  const refresh = useCallback(() => enqueue(() => pullRef.current()).catch(() => {}), []);
  const pullRef = useRef();
  pullRef.current = pull;
  const working = prep.tasks.some((t) => t.status === "queued" || t.status === "running")
    || prep.videos.some((v) => v.status === "queued" || v.status === "rendering");
  useEffect(() => {
    if (!working) return undefined;
    const t = setInterval(refresh, POLL);
    return () => clearInterval(t);
  }, [working, refresh]);
  useEffect(() => { if (ready) refresh(); }, [ready, refresh]);

  const pendingRef = useRef();
  pendingRef.current = pending;
  useEffect(() => {
    alive.current = true;
    const hide = () => { if (document.hidden) saveRef.current(); else refresh(); };
    const leave = (e) => {
      if (stopped.current || !pendingRef.current()) return;
      saveRef.current();
      e.preventDefault();
      e.returnValue = "";
    };
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("beforeunload", leave);
    return () => {
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("beforeunload", leave);
      clearTimeout(retry.current);
      alive.current = false;
      if (blocked.current && !stopped.current && pendingRef.current())
        toast("Ce post a été modifié ailleurs : vos derniers changements ici n'ont pas été enregistrés.", true);
      saveRef.current();       // dernier enregistrement en quittant l'écran
    };
  }, [refresh, toast]);

  return {
    state, prep, dirty, refresh, conflict, save, isAlive: () => alive.current,
    // Avant un enregistrement par un bouton : plus aucun enregistrement automatique, et ceux en cours sont finis.
    stop: async () => { stopped.current = true; await chain; },
    resume: () => { stopped.current = false; },
    // Post enregistré de cette version, créé si besoin (pour Claude et les vidéos).
    ensure: async (key) => {
      await save(true);
      const v = versionsRef.current.find((x) => x.key === key);
      if (!v?.id) throw new Error("enregistrez d'abord le post");
      return v;
    },
    // « Garder ma version » : repart de l'état actuel du serveur, sans changer le statut d'un post.
    keepMine: () => enqueue(async () => {
      const found = {};
      for (const v of versionsRef.current.filter((x) => x.id && !x.locked)) {
        try {
          // eslint-disable-next-line no-await-in-loop
          const p = await api.get(`/posts/${v.id}`);
          if (p.status !== v.status) throw new Error("le statut de ce post a changé ailleurs (programmé, publié, refusé…). Copiez votre texte si besoin, puis rechargez.");
          found[v.key] = { base: p.updated_at, sent: null };
        } catch (e) {
          if (!(e instanceof ApiError) || e.status !== 404) throw e;
          found[v.key] = { id: null, base: null, sent: null, status: "" };      // supprimé ailleurs : il sera recréé
        }
      }
      setVersions((l) => l.map((v) => (found[v.key] ? { ...v, ...found[v.key] } : v)));
      if (!versionsRef.current.some((v) => v.id)) { setGroupId(null); setRemoved([]); }
      blocked.current = false;
      setState({ status: "idle", message: "" });
    }).then(() => save(), (e) => toast(e.message, true)),
    reload: async () => {
      const id = versionsRef.current.find((v) => v.id)?.id;
      stopped.current = true;
      if (id && await api.get(`/posts/${id}`).catch(() => null)) window.location.reload();
      else window.location.hash = "#/preparation";
    },
  };
}
