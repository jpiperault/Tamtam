"""1.19 : vidéo longue découpée en vidéos courtes, chacune avec son post (séries)."""
from __future__ import annotations

import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from test_api import URL, accounts, client, login, ok, png_bytes, project  # noqa: F401 - fixtures partagées
from tamtam import ai, slots
from tamtam.api import series as series_api
from tamtam.video import clips, music as music_mod, runner, scenario as sc, series as se

PARIS = ZoneInfo("Europe/Paris")


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True, stdin=subprocess.DEVNULL)


@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    """70 s : un plan de couleur différente toutes les 10 s, son fort seulement de 40 à 50 s ; et une vidéo de 10 s."""
    d = tmp_path_factory.mktemp("longues")
    colors = ["black", "white", "navy", "yellow", "darkgreen", "pink", "gray"]
    inputs = [a for c in colors for a in ("-f", "lavfi", "-i", f"color={c}:s=320x180:r=15:d=10")]
    ff(*inputs, "-f", "lavfi", "-i", "sine=f=440:d=70", "-filter_complex",
       "".join(f"[{i}:v]" for i in range(7)) + "concat=n=7[v];[7:a]volume=eval=frame:volume='if(between(t,40,50),1,0.02)'[a]",
       "-map", "[v]", "-map", "[a]", "-pix_fmt", "yuv420p", "-c:a", "aac", d / "longue.mp4")
    ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=15:d=10", "-pix_fmt", "yuv420p", d / "courte.mp4")
    ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=15:d=65", "-f", "lavfi", "-i", "sine=f=660:d=65", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-shortest", d / "longue2.mp4")
    ff("-f", "lavfi", "-i", "color=black:s=360x640:r=30:d=3", "-pix_fmt", "yuv420p", d / "rendu.mp4")
    return d


def test_analyse(videos):
    an = se.analyse(videos / "longue.mp4")
    assert abs(an["duration"] - 70) < 0.5 and an["has_audio"] and an["width"] == 320
    assert all(any(abs(c - t) <= 0.4 for c in an["cuts"]) for t in (10, 20, 30, 40, 50, 60)), an["cuts"]
    loud = an["loud"]
    assert len(loud) == 70 and min(loud[41:49]) >= 8 and max(loud[:39] + loud[51:]) <= 1
    times = se.still_times(an)
    assert se.STILLS * 2 // 3 <= len(times) <= se.STILLS and times == sorted(times) and 0 < times[0] and times[-1] < 70
    assert any(40 <= t <= 50 for t in times)
    with pytest.raises(clips.ClipError, match="entre 1 et 20 min"):
        se.analyse(videos / "courte.mp4")


def test_clean_clips():
    an = {"duration": 100.0, "cuts": [10.5, 30.0, 52.0]}
    C = se.Clip
    got, notes = se.clean_clips([
        C(start=9, end=25, hook="  Le   moment  ", focus_x=4),     # calé sur le plan à 10,5 s
        C(start=20, end=40),                                         # chevauche : commence après le précédent
        C(start=36, end=42),                                         # trop court une fois décalé
        C(start=95, end=130),                                        # au-delà de la fin
        C(start=60, end=61),                                         # rallongé à la durée minimale
    ], [an], 8, 20, 0)
    assert [(c.start, c.end) for c in got] == [(10.5, 26.5), (26.5, 40.0), (60.0, 68.0), (92.0, 100.0)]
    assert got[0].hook == "Le moment" and got[0].focus_x == 1
    assert len(notes) == 1 and "chevauchait" in notes[0]
    assert len(se.clean_clips(got, [an], 8, 20, 2)[0]) == 2
    assert all(c.video == 0 for c in got)
    # Plusieurs vidéos : chaque extrait est contrôlé dans sa propre vidéo, et rangé vidéo par vidéo.
    short = {"duration": 30.0, "cuts": []}
    got, notes = se.clean_clips([C(start=20, end=40, video=1), C(start=5, end=15, video=0), C(start=1, end=12, video=1),
                                 C(start=0, end=10, video=3)], [an, short], 8, 20, 0)
    assert [(c.video, c.start, c.end) for c in got] == [(0, 5, 15), (1, 1, 12), (1, 20, 30)]
    assert any("absente" in n for n in notes)


def test_offline_several():
    """Sans Claude : les extraits sont partagés entre les vidéos selon leur durée."""
    def an(d):
        return {"duration": d, "cuts": [float(t) for t in range(10, int(d), 10)], "loud": [1] * int(d)}
    brief = {"name": "Jeu", "description": "Un jeu", "count": 6, "min_s": 10, "max_s": 14, "videos": 2}
    got = se.offline([an(600), an(300)], brief)
    per = [sum(c.video == v for c in got) for v in (0, 1)]
    assert per == [4, 2] and all(c.title.startswith(f"Vidéo {c.video + 1}") for c in got)
    got = se.offline([an(600), an(300), an(120)], {**brief, "count": 2})
    assert sorted(c.video for c in got) == [0, 1]       # moins d'extraits que de vidéos : les plus longues
    assert se.still_counts([an(600)]) == [se.STILLS]
    counts = se.still_counts([an(1800), an(600), an(60)])
    assert counts[0] > counts[1] > counts[2] == se.STILLS_MIN and sum(counts) <= se.STILLS_MULTI + se.STILLS_MIN


def test_scenario_for():
    clip = se.Clip(start=12, end=37, hook="Il gagne au dernier moment", focus_x=0.3)
    media = {"m5": {"media_id": 5, "kind": "video", "width": 1920, "height": 1080, "duration": 600, "has_audio": True}}
    s, notes = sc.clean(se.scenario_for(clip, "m5", True, True, "Jouer", "remplir"), media)
    plein, fin = s.scenes
    assert (plein.type, plein.start, plein.duration, plein.place, plein.fit, plein.sound) == \
        ("plein", 12, 25, "haut", "remplir", True)
    assert (fin.type, fin.text) == ("fin", "Jouer") and sc.total(s) == 27.5 and not notes
    s, _ = sc.clean(se.scenario_for(clip, "m5", False, False, "", "auto"), media)
    assert len(s.scenes) == 1 and not s.scenes[0].sound
    s, _ = sc.clean(se.scenario_for(clip.model_copy(update={"place": "bande"}), "m5", False, False, "", "auto"), media)
    assert s.scenes[0].place == "bande"           # texte dans une bande au-dessus de la vidéo


def test_post_times():
    now = datetime(2026, 12, 4, 17, 0, tzinfo=PARIS)
    got = se.post_times(3, date(2026, 12, 4), "18:00", 2, "Europe/Paris", now)
    assert [t.astimezone(PARIS).strftime("%d %H:%M") for t in got] == ["04 18:00", "06 18:00", "08 18:00"]
    assert all(t.tzinfo == timezone.utc for t in got)
    late = se.post_times(1, date(2026, 12, 1), "18:00", 1, "Europe/Paris", datetime(2026, 12, 4, 18, 30, tzinfo=PARIS))
    assert late[0].astimezone(PARIS).strftime("%d %H:%M") == "05 18:00"      # jamais dans le passé


def test_parse():
    raw = ('{"clips": [{"start": 10, "end": 25, "title": "But", "hook": "Regarde", "focus_x": 0.4, "common": "Texte",'
           ' "versions": [{"platform": "x", "text": "Court"}, {"platform": "tiktok", "text": "Pas demandé"}]},'
           ' {"start": "abc", "end": 5}], "note": "Rien à signaler"}')
    got, note = se.parse(raw, ["x", "instagram"])
    assert len(got) == 1 and got[0].versions == {"x": "Court"} and note == "Rien à signaler" and got[0].video == 0
    assert got[0].place == "bande"                # position absente : la bande, qui ne cache rien
    got, _ = se.parse('{"clips": [{"start": 1, "end": 20, "place": "bas"}, {"start": 30, "end": 50, "place": "loin"}]}',
                      ["x"])
    assert [c.place for c in got] == ["bas", "bande"]
    assert se.schema(["x"])["properties"]["clips"]["items"]["properties"]["place"]["enum"] == ["haut", "bas", "bande"]
    raw = '{"clips": [{"video": 2, "start": 1, "end": 20}, {"video": 7, "start": 1, "end": 20}], "note": ""}'
    got, _ = se.parse(raw, ["x"], 2)
    assert [c.video for c in got] == [1]                 # numéro de vidéo inventé : extrait écarté
    assert "video" in se.schema(["x"])["properties"]["clips"]["items"]["required"]
    with pytest.raises(ai.AIError):
        se.parse("pas du json", ["x"])
    blocks = se.schema(["x"])
    assert blocks["properties"]["clips"]["items"]["required"]


def test_post_writing_rules(monkeypatch):
    """Les posts d'une série suivent les mêmes règles de rédaction que les posts classiques, avec le ton choisi."""
    assert ai.WRITING_RULES in se.SYSTEM and ai.WRITING_RULES in ai.SYSTEM_PROMPT
    assert "emoji" in se.SYSTEM and "hashtag" in se.SYSTEM
    monkeypatch.setattr(se, "still_times", lambda *a: [])
    an = {"duration": 70, "width": 1280, "height": 720, "has_audio": True, "cuts": [], "loud": [1] * 70}
    brief = {"name": "Jeu", "description": "Un jeu", "count": 0, "min_s": 12, "max_s": 25, "instructions": "",
             "platforms": ["instagram", "tiktok"], "tone": "humour"}
    text = se.build_content([Path("/nope.mp4")], [an], brief)[-1]["text"]
    assert f"<ton>{ai.TONES['humour']}</ton>" in text
    assert "<langue_des_textes>anglais</langue_des_textes>" in text                    # anglais par défaut
    brief["language"] = "es"
    assert "<langue_des_textes>espagnol</langue_des_textes>" in se.build_content([Path("/nope.mp4")], [an], brief)[-1]["text"]
    assert ai.cta_for("Téléchargez l'appli", "en") == "Download the app" and ai.cta_for("", "ja") == ai.DEFAULT_CTA["ja"]
    assert ai.cta_for("Jouez maintenant", "en") == "Jouez maintenant"
    assert set(ai.DEFAULT_CTA) == set(ai.LANGUAGES)
    brief.pop("tone")
    assert f"<ton>{ai.TONES['']}</ton>" in se.build_content([Path("/nope.mp4")], [an], brief)[-1]["text"]


def test_series_api(client, project, accounts, videos, monkeypatch, tmp_path):
    pid, app = project["id"], client.app_ref
    if runner.unavailable():
        pytest.skip(runner.unavailable())
    ok(client.patch(f"/api/v1/projects/{pid}", json={"description": "Un jeu de cartes entre amis. Parties rapides."}))

    # Envoi par morceaux, avec reprise.
    monkeypatch.setattr(series_api, "CHUNK", 64 * 1024)
    data = (videos / "longue.mp4").read_bytes()
    assert client.post(f"/api/v1/projects/{pid}/uploads", json={"size": 900 * 1024 ** 3}).status_code == 413
    up = ok(client.post(f"/api/v1/projects/{pid}/uploads", json={"filename": "partie.mp4", "size": len(data)}), 201)
    url = f"/api/v1/uploads/{up['id']}"
    put = lambda off, part: client.put(f"{url}/data?offset={off}", content=part,  # noqa: E731
                                       headers={"Content-Type": "application/octet-stream"})
    assert put(0, data[:64 * 1024 + 1]).status_code == 413
    ok(put(0, data[:50000]))
    assert put(0, data[:50000]).status_code == 409                 # déjà reçu : la position attendue est donnée
    assert ok(client.get(url))["received"] == 50000
    assert client.post(f"{url}/finish").status_code == 409
    off = 50000
    while off < len(data):
        ok(put(off, data[off:off + 60000]))
        off += 60000
    m = ok(client.post(f"{url}/finish"), 201)
    assert m["kind"] == "video" and m["filename"] == "partie.mp4" and abs(m["duration_s"] - 70) < 0.5
    assert not list(Path(app.state.settings.data_dir, "uploads").glob("*.part"))
    assert client.get(url).status_code == 404

    # Série automatique : analyse, une vidéo et un post par extrait, programmation quand tout est prêt.
    acc = [accounts["x"]["id"], accounts["tiktok"]["id"]]
    body = {"media_id": m["id"], "count": 3, "min_s": 8, "max_s": 12, "account_ids": acc, "cta": "Jouer",
            "tiktok": {"privacy_level": "SELF_ONLY", "allow_comment": True},
            "schedule": {"enabled": True, "hour": "18:00", "every_days": 2}}
    surl = f"/api/v1/projects/{pid}/series"
    assert client.post(surl, json={**body, "min_s": 20, "max_s": 10}).status_code == 422
    assert client.post(surl, json={**body, "account_ids": [], "schedule": {"enabled": True}}).status_code == 422
    no_slots = {**body, "schedule": {"enabled": True, "mode": "slots"}}
    assert "créneaux" in client.post(surl, json=no_slots).json()["detail"]      # projet sans créneaux
    assert client.post(surl, json={**body, "schedule": {"enabled": True, "mode": "x"}}).status_code == 422
    assert client.post(surl, json={**body, "tone": "agressif"}).status_code == 422
    assert client.post(surl, json={**body, "language": "klingon"}).status_code == 422
    s = ok(client.post(surl, json={**body, "tone": "humour"}), 201)
    assert s["status"] == "queued" and s["settings"]["schedule"]["start"] and s["settings"]["tone"] == "humour"

    async def analyse():
        row = await series_api.claim(app.state.pool)
        assert row and await series_api.claim(app.state.pool) is None
        await series_api.analyse_one(app, row)

    client.portal.call(analyse)
    s = ok(client.get(f"/api/v1/series/{s['id']}"))
    assert s["status"] == "producing" and s["source"] == "simulation" and "simulation" in s["note"]
    assert len(s["clips"]) == 3 and len(s["items"]) == 3
    starts = [c["start"] for c in s["clips"]]
    assert any(35 <= c["start"] <= 45 for c in s["clips"]), starts      # le passage fort est retenu
    assert all(i["status"] == "queued" and i["post"]["status"] == "draft" for i in s["items"])
    post = ok(client.get(f"/api/v1/posts/{s['items'][0]['post']['id']}"))
    assert {t["platform"] for t in post["targets"]} == {"x", "tiktok"}
    tt = next(t for t in post["targets"] if t["platform"] == "tiktok")
    assert tt["options"]["privacy_level"] == "SELF_ONLY" and "Un jeu de cartes" in post["body"]
    vids = [v for v in ok(client.get(f"/api/v1/projects/{pid}/videos")) if v["id"] in [i["video_id"] for i in s["items"]]]
    scen = next(v for v in vids if v["id"] == s["items"][0]["video_id"])["scenario"]
    assert [x["type"] for x in scen["scenes"]] == ["plein", "fin"] and scen["scenes"][0]["sound"]
    assert scen["scenes"][0]["start"] == s["clips"][0]["start"]

    async def fake_job(job, work, on_progress):
        shutil.copy(videos / "rendu.mp4", job["out"])

    monkeypatch.setattr(runner, "run_job", fake_job)

    async def render_all():
        while v := await runner.claim(app.state.pool):
            await runner.render_one(app, v)

    client.portal.call(render_all)
    s = ok(client.get(f"/api/v1/series/{s['id']}"))
    assert s["status"] == "done" and all(i["status"] == "done" and i["url"] for i in s["items"]), s["items"]
    assert s["schedule_note"].startswith("3 post(s) programmé(s)"), s["schedule_note"]
    when = [datetime.fromisoformat(i["post"]["scheduled_at"]).astimezone(PARIS) for i in s["items"]]
    assert all(i["post"]["status"] == "scheduled" for i in s["items"])
    assert [w.hour for w in when] == [18, 18, 18] and [(b - a).days for a, b in zip(when, when[1:])] == [2, 2]
    post = ok(client.get(f"/api/v1/posts/{s['items'][0]['post']['id']}"))
    assert [x["kind"] for x in post["media"]] == ["video"]      # la vidéo a été ajoutée à son post

    # Mode « créneaux » : chaque post prend le créneau libre suivant du projet, sans heure déjà prise.
    ok(client.patch(f"/api/v1/projects/{pid}", json={"slots": [{"day": d, "time": "09:15"} for d in range(7)]}))
    first_slot = slots.upcoming([{"day": d, "time": "09:15"} for d in range(7)], "Europe/Paris", set(),
                                datetime.now(timezone.utc), 1)[0]
    other = ok(client.post("/api/v1/posts", json={"project_id": pid, "mode": "at", "body": "Déjà là",
                                                  "scheduled_at": first_slot.isoformat(),
                                                  "account_ids": [accounts["x"]["id"]]}), 201)

    async def back_to_draft():
        async with app.state.pool.connection() as conn:
            await conn.execute("UPDATE posts SET status='draft', scheduled_at=NULL WHERE series_id=%s", (s["id"],))
            await conn.execute("UPDATE video_series SET settings=jsonb_set(settings, '{schedule,mode}', '\"slots\"') "
                               "WHERE id=%s", (s["id"],))

    client.portal.call(back_to_draft)
    r = ok(client.post(f"/api/v1/series/{s['id']}/schedule"))
    assert r["schedule_note"].startswith("3 post(s) programmé(s)"), r["schedule_note"]
    when = sorted(datetime.fromisoformat(i["post"]["scheduled_at"]) for i in r["items"])
    assert [w.astimezone(PARIS).strftime("%H:%M") for w in when] == ["09:15"] * 3
    assert when[0] == first_slot + timedelta(days=1) and [(b - a).days for a, b in zip(when, when[1:])] == [1, 1]
    ok(client.delete(f"/api/v1/posts/{other['id']}"))
    ok(client.patch(f"/api/v1/projects/{pid}", json={"slots": []}))

    assert all(i["music"] is None for i in s["items"])      # bibliothèque vide : seulement le son de la vidéo

    # Extraits validés à la main avant la fabrication, avec une musique de la bibliothèque et sans le son de la vidéo.
    async def sql(q, *args):
        async with app.state.pool.connection() as conn:
            cur = await conn.execute(q, args)
            row = await cur.fetchone() if cur.description else None
            await conn.commit()
            return row

    music_mod.path_for(app.state.settings.data_dir, "serie").parent.mkdir(parents=True, exist_ok=True)
    music_mod.path_for(app.state.settings.data_dir, "serie").write_bytes(b"son")
    track = client.portal.call(sql, "INSERT INTO music(token, title, author, license, source_url, mood, duration_s, size) "
                                    "VALUES ('serie','Nuit','Ada','by','https://exemple.test/nuit','energique',30,3) "
                                    "RETURNING id")
    s2 = ok(client.post(surl, json={**body, "review": True, "sound": False, "schedule": {"enabled": False}}), 201)
    assert s2["settings"]["music"] and not s2["settings"]["sound"]
    client.portal.call(analyse)
    s2 = ok(client.get(f"/api/v1/series/{s2['id']}"))
    assert s2["status"] == "review" and not s2["items"]
    edited = [{**s2["clips"][0], "start": 1, "end": 9, "hook": "Mon texte", "common": "Mon post"}]
    s2 = ok(client.put(f"/api/v1/series/{s2['id']}/clips", json={"clips": edited}))
    assert len(s2["clips"]) == 1 and s2["clips"][0]["hook"] == "Mon texte"
    s2 = ok(client.put(f"/api/v1/series/{s2['id']}/clips", json={"clips": [{**edited[0], "place": "bas"}]}))
    old_app = [{k: v for k, v in s2["clips"][0].items() if k != "place"}]     # appli Android sans ce champ
    s2 = ok(client.put(f"/api/v1/series/{s2['id']}/clips", json={"clips": old_app}))
    assert s2["clips"][0]["place"] == "bas"
    s2 = ok(client.post(f"/api/v1/series/{s2['id']}/produce"), 202)
    assert s2["status"] == "producing" and len(s2["items"]) == 1
    assert s2["items"][0]["music"]["id"] == track["id"]
    v2 = next(v for v in ok(client.get(f"/api/v1/projects/{pid}/videos")) if v["id"] == s2["items"][0]["video_id"])
    assert not v2["scenario"]["scenes"][0]["sound"] and v2["scenario"]["scenes"][0]["place"] == "bas"
    assert client.post(f"/api/v1/series/{s2['id']}/produce").status_code == 409
    assert client.put(f"/api/v1/series/{s2['id']}/clips", json={"clips": edited}).status_code == 409
    client.portal.call(render_all)
    s2 = ok(client.get(f"/api/v1/series/{s2['id']}"))
    assert s2["status"] == "done" and s2["items"][0]["post"]["status"] == "draft"      # pas de programmation demandée
    assert "« Nuit » de Ada" in ok(client.get(f"/api/v1/posts/{s2['items'][0]['post']['id']}"))["body"]   # crédit CC BY
    # Musique enlevée pour une vidéo, puis vidéo refaite pour son post.
    vid = s2["items"][0]["video_id"]
    assert ok(client.put(f"/api/v1/videos/{vid}/music", json={}))["music"] is None
    s2 = ok(client.get(f"/api/v1/series/{s2['id']}"))
    assert s2["items"][0]["status"] == "draft" and s2["items"][0]["music"] is None and s2["status"] == "done"
    ok(client.post(f"/api/v1/videos/{vid}/render", json={"post_id": s2["items"][0]["post"]["id"]}), 202)
    client.portal.call(render_all)
    s2 = ok(client.get(f"/api/v1/series/{s2['id']}"))
    assert s2["items"][0]["status"] == "done" and s2["status"] == "done" and s2["items"][0]["post"]["status"] == "draft"
    s2 = ok(client.post(f"/api/v1/series/{s2['id']}/schedule"))
    assert s2["items"][0]["post"]["status"] == "scheduled", s2["schedule_note"]

    # Plusieurs vidéos longues dans une même série.
    m2 = ok(client.post(f"/api/v1/projects/{pid}/media", files={"file": ("partie2.mp4", (videos / "longue2.mp4").read_bytes())}), 201)
    multi = {**body, "media_id": None, "media_ids": [m["id"], m2["id"]], "count": 4, "review": True,
             "schedule": {"enabled": False}}
    assert client.post(surl, json={**multi, "media_ids": [m["id"], 999999]}).status_code == 422
    assert client.post(surl, json={**multi, "media_ids": [m["id"]] * 6}).status_code == 422       # 5 au plus
    assert client.post(surl, json={**multi, "media_ids": []}).status_code == 422
    s3 = ok(client.post(surl, json=multi), 201)
    assert s3["media_ids"] == [m["id"], m2["id"]] and s3["video"]["id"] == m["id"] and len(s3["videos"]) == 2
    assert s3["title"].endswith("+ 1 autre(s)")
    client.portal.call(analyse)
    s3 = ok(client.get(f"/api/v1/series/{s3['id']}"))
    assert s3["status"] == "review" and len(s3["clips"]) == 4, (s3["error"], s3["clips"])
    assert {c["video"] for c in s3["clips"]} == {0, 1} and s3["clips"] == sorted(s3["clips"], key=lambda c: (c["video"], c["start"]))
    old_app = [{k: v for k, v in c.items() if k != "video"} for c in s3["clips"]]
    assert client.put(f"/api/v1/series/{s3['id']}/clips", json={"clips": old_app}).status_code == 409   # Android 0.10
    bad = [{**s3["clips"][0], "video": 3}]
    assert client.put(f"/api/v1/series/{s3['id']}/clips", json={"clips": bad}).status_code == 422
    kept = [c for c in s3["clips"] if c["video"] == 1][:1] + [{**s3["clips"][0], "start": 2, "end": 11}]
    s3 = ok(client.put(f"/api/v1/series/{s3['id']}/clips", json={"clips": kept}))
    assert [(c["video"], c["start"]) for c in s3["clips"]][0] == (0, 2) and s3["clips"][1]["video"] == 1
    s3 = ok(client.post(f"/api/v1/series/{s3['id']}/produce"), 202)
    vids = {v["id"]: v for v in ok(client.get(f"/api/v1/projects/{pid}/videos"))}
    keys = [vids[i["video_id"]]["scenario"]["scenes"][0]["media"] for i in sorted(s3["items"], key=lambda i: i["clip"])]
    assert keys == [f"m{m['id']}", f"m{m2['id']}"]          # chaque vidéo courte part de la bonne vidéo longue
    client.portal.call(render_all)
    assert ok(client.get(f"/api/v1/series/{s3['id']}"))["status"] == "done"

    # Plusieurs langues : une vidéo et un post par extrait et par langue, reliés comme dans « Nouveau post ».
    ok(client.patch(f"/api/v1/accounts/{accounts['x']['id']}", json={"language": "es"}))
    langs = {**body, "count": 2, "languages": ["es", "fr", "es", "en"]}
    assert client.post(surl, json={**langs, "languages": ["klingon"]}).status_code == 422
    assert client.post(surl, json={**langs, "mode": "auto"}).status_code == 422        # traduire demande Claude
    s4 = ok(client.post(surl, json=langs), 201)
    assert s4["settings"]["languages"] == ["es", "fr"]                                 # doublon et principale retirés
    client.portal.call(analyse)
    s4 = ok(client.get(f"/api/v1/series/{s4['id']}"))
    assert s4["status"] == "producing" and len(s4["items"]) == 6, s4["error"]
    assert [(i["clip"], i["language"]) for i in s4["items"]] == [(0, "en"), (0, "es"), (0, "fr"), (1, "en"), (1, "es"), (1, "fr")]
    posts = [ok(client.get(f"/api/v1/posts/{i['post']['id']}")) for i in s4["items"]]
    assert len({p["group_id"] for p in posts[:3]}) == 1 and posts[0]["group_id"] != posts[3]["group_id"]
    assert [p["language"] for p in posts[:3]] == ["en", "es", "fr"] and not posts[1]["translation_stale"]
    assert [t["platform"] for t in posts[0]["targets"]] == ["tiktok"]                  # compte sans langue : principale
    assert [t["platform"] for t in posts[1]["targets"]] == ["x"] and posts[1]["body"].startswith("[ES] ")
    assert not posts[2]["targets"]                                                     # aucun compte en français
    vids = {v["id"]: v for v in ok(client.get(f"/api/v1/projects/{pid}/videos"))}
    ends = [vids[i["video_id"]]["scenario"]["scenes"][-1]["text"] for i in s4["items"][:3]]
    assert ends == ["Jouer", "[ES] Jouer", "[FR] Jouer"]                               # bouton saisi : traduit
    assert [vids[i["video_id"]]["language"] for i in s4["items"][:3]] == ["en", "es", "fr"]
    client.portal.call(render_all)
    s4 = ok(client.get(f"/api/v1/series/{s4['id']}"))
    st = {(i["clip"], i["language"]): i["post"] for i in s4["items"]}
    assert st[(0, "en")]["status"] == st[(0, "es")]["status"] == "scheduled" and st[(0, "fr")]["status"] == "draft"
    assert st[(0, "en")]["scheduled_at"] == st[(0, "es")]["scheduled_at"] != st[(1, "en")]["scheduled_at"]
    assert "français resté en brouillon" in s4["schedule_note"]

    # Validation avant envoi : rien ne part tout seul ; on valide un post, puis tout le reste.
    s5 = ok(client.post(surl, json={**langs, "schedule": {**body["schedule"], "approve": True}}), 201)
    assert s5["settings"]["schedule"]["approve"] is True
    client.portal.call(analyse)
    client.portal.call(render_all)
    s5 = ok(client.get(f"/api/v1/series/{s5['id']}"))
    assert s5["status"] == "done" and not s5["schedule_note"]
    assert all(i["post"]["status"] == "draft" and i["post"]["body"] for i in s5["items"])
    by = {(i["clip"], i["language"]): i["post"]["id"] for i in s5["items"]}
    assert client.post(f"/api/v1/series/{s5['id']}/schedule", json={"post_ids": [s4["items"][0]["post"]["id"]]}).status_code == 422   # post d'une autre série
    s5 = ok(client.post(f"/api/v1/series/{s5['id']}/schedule", json={"post_ids": [by[(1, "en")]]}))
    st = {(i["clip"], i["language"]): i["post"] for i in s5["items"]}
    assert st[(1, "en")]["status"] == "scheduled" and all(p["status"] == "draft" for k, p in st.items() if k != (1, "en"))
    s5 = ok(client.post(f"/api/v1/series/{s5['id']}/schedule", json={"post_ids": [by[(1, "es")]]}))
    st = {(i["clip"], i["language"]): i["post"] for i in s5["items"]}
    assert st[(1, "es")]["status"] == "scheduled" and st[(1, "es")]["scheduled_at"] == st[(1, "en")]["scheduled_at"]
    s5 = ok(client.post(f"/api/v1/series/{s5['id']}/schedule", json={}))                # tout valider
    st = {(i["clip"], i["language"]): i["post"] for i in s5["items"]}
    assert st[(0, "en")]["status"] == st[(0, "es")]["status"] == "scheduled" and st[(0, "fr")]["status"] == "draft"
    assert st[(0, "en")]["scheduled_at"] == st[(0, "es")]["scheduled_at"] != st[(1, "en")]["scheduled_at"]
    ok(client.patch(f"/api/v1/accounts/{accounts['x']['id']}", json={"language": ""}))

    # Supprimer la série garde ses vidéos et ses posts.
    post_id = s2["items"][0]["post"]["id"]
    ok(client.delete(f"/api/v1/series/{s2['id']}"))
    assert client.get(f"/api/v1/series/{s2['id']}").status_code == 404
    assert ok(client.get(f"/api/v1/posts/{post_id}"))["status"] == "scheduled"

    # Une vidéo trop courte est refusée dès la création de la série.
    short = ok(client.post(f"/api/v1/projects/{pid}/media", files={"file": ("c.mp4", (videos / "courte.mp4").read_bytes())}), 201)
    r = client.post(surl, json={**body, "media_id": short["id"]})
    assert r.status_code == 422 and "entre 1 et 20 min" in r.json()["detail"]


def test_director_language():
    """Vidéo classique : les textes affichés sont dans la langue choisie, l'anglais si rien n'est choisi."""
    from tamtam.video import director
    project = {"name": "Jeu", "description": "Un jeu", "cta": "Download the app", "duration": 15, "instructions": ""}
    assert '"langue_des_textes": "anglais"' in director.build_content(project, {})[-1]["text"]
    project["language"] = "it"
    assert '"langue_des_textes": "italien"' in director.build_content(project, {})[-1]["text"]
    assert "langue_des_textes" in director.SYSTEM
