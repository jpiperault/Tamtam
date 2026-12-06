"""Vidéos promo : scénarios, API, file d'attente et vrai rendu (Chromium + ffmpeg, dans un processus séparé)."""
from __future__ import annotations

import asyncio
import io
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from test_api import URL, client, login, ok, png_bytes, project  # noqa: F401 - fixtures partagées
from tamtam import ai, media as media_mod
from tamtam.video import clips, compose, director, look as lk, music as mu, render, runner, scenario as sc
from tamtam.video.scenario import Scenario, Scene

db = pytest.mark.skipif(not URL.rsplit("/", 1)[-1].endswith("_test"), reason="TEST_DATABASE_URL non défini")
tools = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
VID = {"media_id": 1, "kind": "video", "width": 1080, "height": 1920, "duration": 10, "has_audio": True}
IMG = {"media_id": 2, "kind": "image", "width": 1170, "height": 2532, "duration": 0, "has_audio": False}
MEDIA = {"m1": VID, "m2": IMG}


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True, stdin=subprocess.DEVNULL)


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("src")
    # Portrait : rouge pendant 3 s puis bleu ; bip seulement à partir de 3 s. Cadence de 24 images/s.
    ff("-f", "lavfi", "-i", "color=red:s=360x640:r=24:d=3", "-f", "lavfi", "-i", "color=blue:s=360x640:r=24:d=3",
       "-f", "lavfi", "-i", "sine=f=440:d=6", "-filter_complex",
       "[0:v][1:v]concat=n=2[v];[2:a]volume=enable='lt(t,3)':volume=0[a]", "-map", "[v]", "-map", "[a]",
       "-pix_fmt", "yuv420p", d / "jeu.mp4")
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", "-pix_fmt", "yuv420p", d / "base.mp4")
    ff("-display_rotation", "90", "-i", d / "base.mp4", "-c", "copy", d / "tourne.mov")
    (d / "liste.mp4").write_text("#EXTM3U\n#EXTINF:10,\nfile:///etc/passwd\n#EXT-X-ENDLIST\n")
    return d


def test_clean():
    s, notes = sc.clean(Scenario(scenes=[
        Scene(type="plein", media="m1", start=9, duration=4, focus_x=7, zoom=99, sound=True),
        Scene(type="duo", media="m1", duration=2), Scene(type="zoom", media="m2", duration=2, start=5, sound=True),
        Scene(type="plein", media="disparu", text="Salut", duration=2), Scene(type="fin", media="m1", duration=2)]),
        MEDIA)
    a, b, c, d, e = s.scenes
    assert (a.start, a.focus_x, a.zoom, a.sound) == (6, 1, 3, True)
    assert b.type == "telephone" and (c.start, c.sound) == (0, False) and d.type == "texte" and e.media == ""
    assert len(notes) == 4
    for bad in ([Scene(type="plein", media="disparu", duration=6)], [Scene(type="fin", duration=2)]):
        with pytest.raises(sc.ScenarioError):
            sc.clean(Scenario(scenes=bad), MEDIA)


@pytest.mark.parametrize("ids", [["m1"], ["m2"], ["m1", "m2"]])
@pytest.mark.parametrize("duration", [8, 15, 45])
def test_offline(ids, duration):
    m = {k: MEDIA[k] for k in ids}
    found = sc.offline({"name": "Jeu", "description": "", "cta": "", "duration": duration}, m)
    assert len(found) == 3
    for s in found:
        s, _ = sc.clean(s, m)
        assert s.scenes[-1].type == "fin" and abs(sc.total(s) - duration) <= 2 and any(x.media for x in s.scenes)


def test_looks():
    """Chaque réglage proposé existe dans le moteur ; trois thèmes différents, les moins récents d'abord."""
    js, css = ((render.SCENE_DIR / n).read_text() for n in ("scene.js", "scene.css"))

    def keys(name):
        block = re.search(rf"const {name} = \{{(.*?)^\}};", js, re.S | re.M).group(1)
        return set(re.findall(r"(?:^|[,{\s])([a-z0-9]+)(?:: |\()", block))

    new = set(lk.BASE)
    assert set(lk.THEMES) == new | {"punch", "clair", "neon"} and set(lk.BASE.values()) <= {"punch", "clair", "neon"}
    assert new <= keys("DECOR") and new <= keys("THEME")
    for name, table in (("font", "FONT"), ("anim", "REVEAL"), ("transition", "TRANSITION")):
        assert set(lk.OPTIONS[name]) <= keys(table), name
    assert all(f".fr-{k} " in css for k in lk.OPTIONS["frame"]) and all(f".f-{k} " in css for k in lk.OPTIONS["font"])
    assert all(f"#stage.{k} " in css for k in lk.THEMES)
    for url in re.findall(r"url\(/fonts/([^)]+)\)", css):
        assert (render.FONT_DIR / url).is_file(), url
    assert set(lk.PAIRS) == set(lk.THEMES)
    for theme, pair in lk.PAIRS.items():
        for k, values in pair.items():
            for v in values:
                assert lk.Look(theme=theme, **{k: v})
    for bad in ({"theme": "x"}, {"font": "image"}, {"color": "red"}, {"background": "url(x)"}):
        with pytest.raises(ValueError):
            lk.Look(**bad)

    order = list(lk.THEMES)
    assert lk.vary(["", "", ""], []) == order[:3]
    assert lk.vary(["", "", ""], order[:9]) == order[9:] + [order[8]]
    assert lk.vary(["sport", "sport", "bd"], []) == ["sport", "magazine", "bd"]
    assert lk.vary(["sport", "bd"], [], "doux") == ["doux", "doux"]
    assert len(set(lk.vary(["", "bd", "inconnu"], order))) == 3


def test_look_in_spec(tmp_path):
    s = Scenario(style="neon", scenes=[Scene(type="texte", text="a", duration=6)])
    p = {"name": "Jeu", "color": "#112233"}
    old = render.build_spec(p, s, {}, tmp_path, tmp_path)
    assert (old["style"], old["color"], old["look"]) == ("neon", "#112233", {})      # anciennes vidéos : inchangées
    new = render.build_spec(p, s, {}, tmp_path, tmp_path, {**lk.Look(theme="bd", color="#FFFFFF", pace="calme").model_dump(),
                                                           "bg_file": "x.jpg"})
    assert (new["style"], new["color"], new["look"]) == ("bd", "#FFFFFF", {"pace": "calme", "bg": "/media/x.jpg"})


def test_schema_matches_scene():
    scene = director.schema(["m1"])["properties"]["videos"]["items"]["properties"]["scenes"]["items"]
    assert set(scene["properties"]) == set(Scene.model_fields)


def test_resolve_and_env(tmp_path, monkeypatch):
    root = tmp_path / "media"
    root.mkdir()
    (root / "a.jpg").write_text("x")
    (tmp_path / "secret").write_text("x")
    r = {"media": root}
    assert render.resolve("http://render.local/media/a.jpg", r)
    for u in ("http://render.local/media/../secret", "http://render.local/media/%2e%2e/secret",
              "http://ailleurs.test/media/a.jpg", "http://render.local/autre/a.jpg", "file:///etc/passwd"):
        assert render.resolve(u, r) is None
    for k in ("DATABASE_URL", "TOKEN_KEY", "SESSION_SECRET", "ADMIN_PASSWORD"):
        monkeypatch.setenv(k, "secret-a-ne-pas-transmettre")
    assert "secret-a-ne-pas-transmettre" not in clips.clean_env().values()


def test_ram_limit(monkeypatch):
    monkeypatch.setattr(runner, "ram_limit_mb", lambda: 512)
    assert "512 Mo" in runner.unavailable() and "RAM max" in runner.unavailable()


@tools
def test_probe(files):
    a = clips.probe(files / "jeu.mp4")
    assert (a["width"], a["height"], a["has_audio"]) == (360, 640, True) and abs(a["duration"] - 6) < 0.2
    t = clips.probe(files / "tourne.mov")
    assert (t["width"], t["height"], t["has_audio"]) == (360, 640, False)      # rotation prise en compte
    with pytest.raises(clips.ClipError):
        clips.probe(files / "liste.mp4")


def test_job_killed(tmp_path, monkeypatch):
    """Processus tué (manque de mémoire) : message clair, et Tamtam continue."""
    fake = tmp_path / "python"
    fake.write_text("#!/bin/sh\necho 'P 12'\nkill -9 $$\n")
    fake.chmod(0o755)
    monkeypatch.setattr(runner.sys, "executable", str(fake))
    seen = []

    async def progress(n):
        seen.append(n)

    with pytest.raises(runner.JobError, match="mémoire"):
        asyncio.run(runner.run_job({}, tmp_path, progress))
    assert seen == [12]


def upload(client, pid, name, data):
    return ok(client.post(f"/api/v1/projects/{pid}/media", files={"file": (name, data)}), 201)


def volume(path, start, length):
    r = subprocess.run(["ffmpeg", "-ss", str(start), "-t", str(length), "-i", path, "-af", "volumedetect", "-vn", "-f",
                        "null", "-"], capture_output=True, text=True).stderr
    return float(re.search(r"max_volume: (-?[\d.]+|-inf)", r).group(1))


def pixel(path, at, tmp):
    ff("-ss", at, "-i", path, "-frames:v", "1", tmp / "p.png")
    return Image.open(tmp / "p.png").convert("RGB").getpixel((540, 600))


@db
@tools
def test_claude(client, project, files, monkeypatch):  # noqa: F811
    pid = project["id"]
    m = upload(client, pid, "jeu.mp4", (files / "jeu.mp4").read_bytes())
    i = upload(client, pid, "capture.png", png_bytes())
    body = {"mode": "claude", "media_ids": [m["id"], i["id"]]}
    url = f"/api/v1/projects/{pid}/videos"
    current = next(p for p in ok(client.get("/api/v1/projects")) if p["id"] == pid)
    assert not current["description"]
    assert "présentation" in client.post(url, json=body).json()["detail"]
    ok(client.patch(f"/api/v1/projects/{pid}", json={"description": "Un jeu {entre amis}."}))
    r = ok(client.post(url, json=body), 201)
    assert len(r["videos"]) == 3 and "simulation" in r["note"] and r["videos"][0]["source"] == "simulation"

    key = f"m{m['id']}"
    scene = Scene(type="plein", media=key, start=3, duration=3, sound=True).model_dump()
    good = {"title": "Angle", "style": "neon", "scenes": [scene, {**scene, "type": "fin", "media": ""}]}
    reply, calls = {"videos": [{**good, "style": "bd"}, {**good, "style": "inconnu"}], "note": "Il manque un logo."}, []

    async def fake(_client, model, base):
        calls.append((model, base))
        return SimpleNamespace(stop_reason="end_turn", model=model, usage=SimpleNamespace(input_tokens=10, output_tokens=5),
                               content=[SimpleNamespace(type="text", text=json.dumps(reply))])

    monkeypatch.setattr(ai, "_call", fake)
    settings = {"model": "claude-opus-5-5", "daily_limit": 50}
    ok(client.put("/api/v1/admin/ai", json={**settings, "api_key": "sk-ant-test"}))
    try:
        used = ok(client.get("/api/v1/ai/status"))["used_today"]
        r = ok(client.post(url, json=body), 201)
        assert len(r["videos"]) == 1 and r["videos"][0]["source"] == "Claude" and "logo" in r["note"]
        assert ok(client.get("/api/v1/ai/status"))["used_today"] == used + 1       # compte dans la limite quotidienne
        blocks = calls[0][1]["messages"][0]["content"]
        texts = [b["text"] for b in blocks if b["type"] == "text"]
        assert sum(b["type"] == "image" for b in blocks) == 11                     # 10 images de la vidéo + la capture
        assert any("avec son" in t for t in texts) and "{scenes}" not in calls[0][1]["system"]
        made = r["videos"][0]
        assert made["look"]["theme"] == "bd" and made["scenario"]["style"] == "punch"      # style connu d'Android
        assert re.search(r'"themes_recents": \[\s*"', texts[-1]) and '"theme_impose": ""' in texts[-1]
        assert made["language"] == "en"
        ok(client.patch(f"/api/v1/projects/{pid}", json={"names": {"en": "Think You Know"}}))
        ok(client.post(url, json=body), 201)
        assert '"nom": "Think You Know"' in [b["text"] for b in calls[1][1]["messages"][0]["content"]
                                              if b["type"] == "text"][-1]
        ok(client.put("/api/v1/admin/ai", json={**settings, "daily_limit": 0}))
        assert client.post(url, json=body).status_code == 429 and len(calls) == 2
    finally:
        ok(client.put("/api/v1/admin/ai", json={**settings, "api_key": ""}))
        ok(client.patch(f"/api/v1/projects/{pid}", json={"names": {"en": ""}}))


@db
@tools
def test_api_and_render(client, project, files, tmp_path, monkeypatch):  # noqa: F811
    pid, app = project["id"], client.app_ref
    if runner.unavailable():
        pytest.skip(runner.unavailable())
    url = f"/api/v1/projects/{pid}/videos"
    assert ok(client.get("/api/v1/videos/status"))["available"]
    m = upload(client, pid, "jeu.mp4", (files / "jeu.mp4").read_bytes())
    rot = upload(client, pid, "tourne.mov", (files / "tourne.mov").read_bytes())
    img = upload(client, pid, "capture.png", png_bytes())
    logo = upload(client, pid, "logo.png", png_bytes())
    body = {"mode": "types", "media_ids": [m["id"], rot["id"], img["id"]], "logo_id": logo["id"]}
    assert client.post(url, json={**body, "media_ids": [999999]}).status_code == 422
    assert client.post(url, json={**body, "logo_id": m["id"]}).status_code == 422
    other = ok(client.post("/api/v1/projects", json={"name": "Autre appli vidéo"}), 201)
    assert client.post(f"/api/v1/projects/{other['id']}/videos", json=body).status_code == 422   # médias d'un autre projet
    assert client.post(url, json={**body, "language": "xx"}).status_code == 422
    fr = ok(client.post(url, json={**body, "language": "fr"}), 201)["videos"]      # écran de fin dans la langue choisie
    assert fr[0]["scenario"]["scenes"][-1]["text"] == "Téléchargez l'appli"
    mine = ok(client.post(url, json={**body, "language": "de", "cta": "Jetzt spielen"}), 201)["videos"]
    assert mine[0]["scenario"]["scenes"][-1]["text"] == "Jetzt spielen"                # texte saisi gardé tel quel
    vids = ok(client.post(url, json=body), 201)["videos"]
    assert len(vids) == 3 and all(v["status"] == "draft" for v in vids)
    assert vids[0]["scenario"]["scenes"][-1]["text"] == "Download the app"           # anglais par défaut
    v, key = vids[0], f"m{m['id']}"
    # 0-2 s : texte ; 2-4 s : extrait à partir de 2 s (rouge 1 s puis bleu, le bip commence avec le bleu) ; puis le reste
    scenes = [Scene(type="texte", text="<b>Prêts ?</b>", duration=2),
              Scene(type="plein", media=key, start=2, duration=2, sound=True),
              Scene(type="duo", media=key, media2=f"m{rot['id']}", duration=1, text="Deux"),
              Scene(type="zoom", media=f"m{img['id']}", duration=1), Scene(type="fin", text="Jouer", duration=1)]
    ok(client.put(f"/api/v1/videos/{v['id']}", json=Scenario(style="clair", scenes=scenes).model_dump()))
    assert ok(client.post(f"/api/v1/videos/{v['id']}/render"), 202)["status"] == "queued"
    assert client.post(f"/api/v1/videos/{v['id']}/render").status_code == 409
    assert client.delete(f"/api/v1/media/{m['id']}").status_code == 409        # sert à une vidéo en cours
    assert client.delete(f"/api/v1/media/{logo['id']}").status_code == 409

    async def work():
        job = await runner.claim(app.state.pool)
        assert job["id"] == v["id"] and await runner.claim(app.state.pool) is None
        await runner.render_one(app, job)

    client.portal.call(work)
    v = next(x for x in ok(client.get(url)) if x["id"] == v["id"])
    assert v["status"] == "done", v["error"]
    res = v["result"]
    assert (res["kind"], res["width"], res["height"]) == ("video", 1080, 1920) and abs(res["duration_s"] - 7) < 0.1
    assert res["id"] in [x["id"] for x in ok(client.get(f"/api/v1/projects/{pid}/media"))]
    out = tmp_path / "out.mp4"
    out.write_bytes(client.get(res["url"]).content)
    red, blue = pixel(out, 2.8, tmp_path), pixel(out, 3.2, tmp_path)
    assert red[0] > 180 and red[2] < 80 and blue[2] > 180 and blue[0] < 80     # bon extrait, bonne image
    assert volume(out, 0.5, 2) < -60 and volume(out, 3.2, 0.5) > -30 and volume(out, 5, 1.5) < -60
    assert not [p for p in Path("/proc").glob("[0-9]*/cmdline") if b"headless_shell" in _read(p)]   # Chromium est fermé
    assert not list(Path(runner.tempfile.gettempdir()).glob("tamtam-video-*"))

    # Un rendu raté n'abîme ni la file ni l'ancienne vidéo ; un rendu coupé par un redémarrage n'est pas relancé seul.
    async def broken(*_a):
        raise runner.JobError("panne de test")

    monkeypatch.setattr(runner, "run_job", broken)
    ok(client.post(f"/api/v1/videos/{v['id']}/render"), 202)
    client.portal.call(work)
    v = next(x for x in ok(client.get(url)) if x["id"] == v["id"])
    assert (v["status"], v["error"], v["result"]["id"]) == ("error", "panne de test", res["id"])
    ok(client.post(f"/api/v1/videos/{v['id']}/render"), 202)
    client.portal.call(runner.claim, app.state.pool)
    assert client.delete(f"/api/v1/videos/{v['id']}").status_code == 409
    client.portal.call(runner.reset_interrupted, app.state.pool)
    v = next(x for x in ok(client.get(url)) if x["id"] == v["id"])
    assert v["status"] == "error" and "redémarrage" in v["error"]

    # RAM insuffisante : aucun rendu, et la raison est donnée.
    monkeypatch.setattr(runner, "ram_limit_mb", lambda: 512)
    assert client.post(f"/api/v1/videos/{v['id']}/render").status_code == 409
    assert "512" in ok(client.get("/api/v1/videos/status"))["reason"]
    ok(client.delete(f"/api/v1/videos/{v['id']}"))
    assert media_mod.path_for(app.state.settings.data_dir, *os.path.splitext(res["url"].split("/")[-1])).exists()
    cookies = dict(client.cookies)
    client.cookies.clear()
    assert client.get(url).status_code == 401 and client.get("/api/v1/videos/status").status_code == 401
    client.cookies.update(cookies)


def test_ai_music_flag():
    v = {"music": None, "media": {"m1": {"media_id": 1}, "m2": {"media_id": 2}},
         "scenario": {"scenes": [{"media": "m1", "sound": True}, {"media": "m2", "sound": False}]}}
    assert not runner.has_ai_music(v, set()) and not runner.has_ai_music(v, {2})      # son coupé
    assert runner.has_ai_music(v, {1}) and runner.has_ai_music({**v, "music": {"license": "ai"}}, set())
    assert not runner.has_ai_music({**v, "music": {"license": "cc0"}}, {2})


@db
@tools
def test_ai_music_kept(client, project, files, monkeypatch):  # noqa: F811
    """La vidéo garde la trace de sa musique IA, même si on change de morceau ou supprime le scénario ensuite."""
    pid, app = project["id"], client.app_ref
    if runner.unavailable():
        pytest.skip(runner.unavailable())
    m = upload(client, pid, "jeu.mp4", (files / "jeu.mp4").read_bytes())
    assert m["ai_music"] is False

    async def sql(q, *args):
        async with app.state.pool.connection() as conn:
            cur = await conn.execute(q, args)
            row = await cur.fetchone() if cur.description else None
            await conn.commit()
            return row

    token = "essaiia"
    mu.path_for(app.state.settings.data_dir, token).parent.mkdir(parents=True, exist_ok=True)
    mu.path_for(app.state.settings.data_dir, token).write_bytes(b"son")
    t = client.portal.call(sql, "INSERT INTO music(token, title, license, mood, duration_s, size) "
                                "VALUES (%s,'IA','ai','retro',30,3) RETURNING id", token)
    url = f"/api/v1/projects/{pid}/videos"
    v = ok(client.post(url, json={"mode": "types", "media_ids": [m["id"]], "music": False}), 201)["videos"][0]
    assert not [n for n in v["notes"] if "IA" in n]
    v = ok(client.put(f"/api/v1/videos/{v['id']}/music", json={"music_id": t["id"]}))
    assert sum("IA" in n for n in v["notes"]) == 1

    async def job(request, *_a):
        shutil.copy(files / "jeu.mp4", request["out"])

    async def work():
        await runner.render_one(app, await runner.claim(app.state.pool))

    def make():
        ok(client.post(f"/api/v1/videos/{v['id']}/render"), 202)
        client.portal.call(work)
        return next(x for x in ok(client.get(url)) if x["id"] == v["id"])["result"]

    monkeypatch.setattr(runner, "run_job", job)
    first = make()
    assert first["ai_music"] is True
    ok(client.put(f"/api/v1/videos/{v['id']}/music", json={}))
    assert make()["ai_music"] is False
    ok(client.delete(f"/api/v1/videos/{v['id']}"))
    ok(client.delete(f"/api/v1/music/{t['id']}"))
    assert next(x for x in ok(client.get(f"/api/v1/projects/{pid}/media")) if x["id"] == first["id"])["ai_music"] is True


# --- 1.13 : musiques

def tone(path, freq, seconds, *codec):
    ff("-f", "lavfi", "-i", f"sine=f={freq}:d={seconds}", *codec, path)
    return path


def band(path, start, length, freq):
    """Volume maximal (dB) autour d'une fréquence."""
    r = subprocess.run(["ffmpeg", "-ss", str(start), "-t", str(length), "-i", path, "-af",
                        f"bandpass=f={freq}:w=60:t=h,bandpass=f={freq}:w=60:t=h,volumedetect", "-vn", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    return float(re.search(r"max_volume: (-?[\d.]+|-inf)", r).group(1))


@tools
def test_music_convert(tmp_path):
    for ext, codec in (("mp3", ()), ("wav", ()), ("flac", ()), ("ogg", ("-c:a", "libvorbis")), ("m4a", ()), ("aac", ())):
        src = tone(tmp_path / f"a.{ext}", 1000, 6, "-metadata", "comment=secret", *codec)
        d = mu.convert(src, tmp_path / "out.m4a")
        assert abs(d - 6) < 0.3, ext
        assert clips._run(["ffprobe", "-v", "error", *clips.SAFE, "-show_entries", "format_tags=comment", "-of",
                           "csv=p=0", str(tmp_path / "out.m4a")], 30).strip() == b""
    bad = tmp_path / "bad.mp3"
    for data in (b"#EXTM3U\nfile:///etc/passwd\n", b"ID3" + b"\0" * 200, b""):
        bad.write_bytes(data)
        with pytest.raises(clips.ClipError):
            mu.convert(bad, tmp_path / "x.m4a")
    with pytest.raises(clips.ClipError):
        mu.convert(tone(tmp_path / "court.wav", 500, 2), tmp_path / "x.m4a")
    assert not (tmp_path / "x.m4a").exists()


def test_music_choice():
    tracks = [{"id": 1, "mood": "detendu"}, {"id": 2, "mood": "energique"}, {"id": 3, "mood": "retro"}]
    assert [mu.pick("neon", tracks, n)["id"] for n in range(3)] == [2, 3, 2]
    assert mu.pick("punch", tracks[:1], 0)["id"] == 1 and mu.pick("punch", [], 0) is None
    assert mu.volume_filter(0.5, []) == "volume=0.500"
    f = mu.volume_filter(0.5, [(5, 6), (1, 2), (2.2, 3)])       # passages proches réunis
    assert f.count("clip(") == 2 and "(t-1.000)" in f and "(3.000-t)" in f


@tools
def test_music_mix(files, tmp_path):
    """Musique (1000 Hz) en boucle, baissée pendant le jeu (440 Hz), coupée en douceur à la fin."""
    mu.convert(tone(tmp_path / "m.wav", 1000, 5), tmp_path / "m.m4a")
    Image.new("RGB", (64, 64)).save(tmp_path / "f.jpg")
    s = Scenario(scenes=[Scene(type="texte", text="a", duration=3),
                         Scene(type="plein", media="m1", start=3, duration=2, sound=True),
                         Scene(type="fin", duration=5)])
    media = {"m1": {**VID, "duration": 6, "file": "jeu.mp4"}}
    out = tmp_path / "v.mp4"
    cmd = render.ffmpeg_cmd(s, media, files, out, {"path": str(tmp_path / "m.m4a"), "volume": 70, "start": 1.5})
    subprocess.run(cmd, input=(tmp_path / "f.jpg").read_bytes() * 300, check=True)
    assert abs(clips.probe(out)["duration"] - 10) < 0.1
    alone, under, looped = band(out, 1, 1, 1000), band(out, 3.5, 1, 1000), band(out, 6, 2, 1000)
    assert alone > -30 and abs(looped - alone) < 3                     # encore là après la fin du morceau
    assert 8 < alone - under < 13                                       # environ -10 dB pendant le jeu
    assert band(out, 3.5, 1, 440) > band(out, 1, 1, 440) + 20           # on entend le jeu
    assert volume(out, 9.9, 0.1) < alone - 10                           # fin en douceur


@db
@tools
def test_music_api(client, project, files, tmp_path, monkeypatch):  # noqa: F811
    pid, app = project["id"], client.app_ref
    if runner.unavailable():
        pytest.skip(runner.unavailable())
    data = tone(tmp_path / "m.mp3", 1000, 8).read_bytes()
    form = {"title": " Nuit ", "license": "by", "mood": "energique", "author": "Ada", "rights": "true",
            "source_url": "https://exemple.test/nuit"}

    def add(code=201, content=data, **kw):
        return ok(client.post("/api/v1/music", data={**form, **kw}, files={"file": ("m.mp3", content)}), code)

    for bad in ({"rights": "false"}, {"license": "nc"}, {"mood": "x"}, {"author": ""}, {"source_url": ""},
                {"source_url": "javascript:alert(1)"}, {"title": " "}, {"content": b"pas du son"}):
        add(422, **bad)
    root = Path(app.state.settings.data_dir) / "music"
    assert not list(root.glob("*")) and ok(client.get("/api/v1/music"))["tracks"] == []
    t = add()
    assert t["title"] == "Nuit" and t["can_edit"] and abs(t["duration_s"] - 8) < 0.3 and "token" not in t
    r = client.get(t["url"], headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and r.headers["content-type"] == "audio/mp4"
    own = add(license="own", source_url="", author="", title="Maison", mood="detendu")
    assert own["credit"] == "" and "Ada" in t["credit"] and "exemple.test" in t["credit"]
    assert ok(client.patch(f"/api/v1/music/{t['id']}", json={"mood": "retro", "license": "cc0"}))["license"] == "by"
    assert client.patch(f"/api/v1/music/{t['id']}", json={"mood": "x"}).status_code == 422

    # Scénarios types : musique choisie ; l'appli Android ne l'efface pas quand elle modifie le scénario.
    m = upload(client, pid, "jeu.mp4", (files / "jeu.mp4").read_bytes())
    url = f"/api/v1/projects/{pid}/videos"
    body = {"mode": "types", "media_ids": [m["id"]]}
    vids = ok(client.post(url, json=body), 201)["videos"]
    assert vids[0]["music"]["id"] == t["id"] and vids[2]["music"]["id"] == own["id"] and vids[1]["music"]
    assert all(v["music"] is None for v in ok(client.post(url, json={**body, "music": False}), 201)["videos"])
    v = vids[0]
    v = ok(client.put(f"/api/v1/videos/{v['id']}/music", json={"music_id": t["id"], "volume": 35, "start": 99}))
    assert v["music"]["volume"] == 35 and v["music"]["start"] < 8 and v["music"]["license"] == "by"
    assert "Ada" in v["credit"] and any("Ada" in n for n in v["notes"])
    v = ok(client.put(f"/api/v1/videos/{v['id']}", json=v["scenario"]))
    assert v["music"]["id"] == t["id"] and sum("Ada" in n for n in v["notes"]) == 1
    assert client.put(f"/api/v1/videos/{v['id']}/music", json={"music_id": 999999}).status_code == 422
    assert client.put(f"/api/v1/videos/{v['id']}/music", json={"volume": 500}).status_code == 422

    # Claude choisit dans la liste ; un identifiant inconnu est ignoré.
    ok(client.patch(f"/api/v1/projects/{pid}", json={"description": "Un jeu."}))
    scene = Scene(type="plein", media=f"m{m['id']}", duration=3).model_dump()
    base = {"title": "A", "style": "neon", "scenes": [scene, {**scene, "type": "fin"}]}
    calls = []

    async def fake(_client, model, req):
        calls.append(req)
        reply = {"videos": [{**base, "music": f"t{own['id']}"}, {**base, "music": "t999999"}, base], "note": ""}
        return SimpleNamespace(stop_reason="end_turn", model=model, usage=SimpleNamespace(input_tokens=1, output_tokens=1),
                               content=[SimpleNamespace(type="text", text=json.dumps(reply))])

    monkeypatch.setattr(ai, "_call", fake)
    ok(client.put("/api/v1/admin/ai", json={"model": "claude-opus-5-5", "daily_limit": 50, "api_key": "sk-ant-test"}))
    try:
        made = ok(client.post(url, json={**body, "mode": "claude"}), 201)["videos"]
    finally:
        ok(client.put("/api/v1/admin/ai", json={"model": "claude-opus-5-5", "daily_limit": 50, "api_key": ""}))
    assert [(x["music"] or {}).get("id") for x in made] == [own["id"], None, None]
    sent = calls[0]["messages"][0]["content"][-1]["text"]
    assert '"titre": "Nuit"' in sent and '"ambiance": "Rétro"' in sent and "exemple.test" not in sent
    enum = calls[0]["output_config"]["format"]["schema"]["properties"]["videos"]["items"]["properties"]["music"]["enum"]
    assert set(enum) == {"", f"t{t['id']}", f"t{own['id']}"}

    # Rendu : le bon fichier est transmis ; morceau protégé pendant la file, puis message clair s'il a disparu.
    seen = []

    async def job(request, *_a):
        seen.append(request["music"])
        raise runner.JobError("arrêt du test")

    async def work():
        await runner.render_one(app, await runner.claim(app.state.pool))

    monkeypatch.setattr(runner, "run_job", job)
    ok(client.post(f"/api/v1/videos/{v['id']}/render"), 202)
    assert client.delete(f"/api/v1/music/{t['id']}").status_code == 409
    assert client.put(f"/api/v1/videos/{v['id']}/music", json={}).status_code == 409
    client.portal.call(work)
    assert seen[0]["volume"] == 35 and Path(seen[0]["path"]).is_file() and Path(seen[0]["path"]).parent == root
    ok(client.delete(f"/api/v1/music/{t['id']}"))
    assert client.get(t["url"]).status_code == 404 and len(list(root.glob("*"))) == 1
    v = next(x for x in ok(client.get(url)) if x["id"] == v["id"])
    assert not [x for x in v["notes"] if "IA" in x]
    assert v["music"]["title"] == "Nuit" and "Ada" in v["credit"]        # la trace de la licence reste
    assert "n'existe plus" in client.post(f"/api/v1/videos/{v['id']}/render").json()["detail"]
    assert ok(client.put(f"/api/v1/videos/{v['id']}/music", json={}))["music"] is None
    ok(client.delete(f"/api/v1/music/{own['id']}"))
    cookies = dict(client.cookies)
    client.cookies.clear()
    assert client.get("/api/v1/music").status_code == 401 and client.get(own["url"]).status_code == 401
    client.cookies.update(cookies)


def _read(p: Path) -> bytes:
    try:
        return p.read_bytes()
    except OSError:
        return b""


# --- 1.14 : morceaux composés par Claude

PART = {"chords": [[57, 60, 64]] * 4, "melody": [[0, 72, 1], [1, 76, 1], [2, 79, 1], [4, 76, 2], [8, 74, 2]]}
SCORE = {"title": "Essai", "mood": "joyeux", "description": "Vif.", "bpm": 160, "swing": 0, "lead": "carre",
         "pad": "aucune", "bass": "marche", "drums": "chip", "arp": True, "a": PART, "b": PART, "form": ["a2", "b3"]}


def test_compose_clean():
    s = compose.clean({**SCORE, "bpm": 9999, "swing": 5, "mood": "inconnue", "arp": "oui", "intrus": "x",
                       "form": ["a2", "z9"] + ["b3"] * 50,
                       "a": {"chords": [[64, 57, 60, 60, -500]] * 9,
                             "melody": [[0, 999, 99], [0.1, 60, 1], [2, 72, 5], [3, 74, 1], [5, 76, 1], [99, 70, 1],
                                        [-4, 70, 1], [1]]}})
    assert (s["bpm"], s["swing"], s["mood"], s["arp"]) == (170, 0.2, "energique", False) and "intrus" not in s
    assert s["a"]["chords"] == [[45, 57, 60, 64]] * 4
    assert s["a"]["melody"] == [[0, 88, 2], [2, 72, 1], [3, 74, 1], [5, 76, 1]]      # une seule note à la fois
    assert "z9" not in s["form"] and compose.MIN_S <= compose.length(s) <= compose.MAX_S
    for bpm in (60, 97, 170):
        for form in (["a2"], ["a1", "b3"] * 4):
            assert compose.MIN_S <= compose.length(compose.clean({**SCORE, "bpm": bpm, "form": form})) <= compose.MAX_S
    many = {**PART, "melody": [[i / 4, 72, .25] for i in range(64)]}
    assert len(compose.clean({**SCORE, "a": many})["a"]["melody"]) == compose.MAX_NOTES
    nan, inf = float("nan"), float("inf")
    for bad in ({"bpm": nan}, {"bpm": inf}, {"bpm": "120"}, {"bpm": True}, {"swing": None}, {"lead": "../../etc"},
                {"drums": ["house"]}, {"form": []}, {"form": ["z"]}, {"form": 3}, {"a": None}, {"mood": {}},
                {"a": {**PART, "chords": [[57, 60, 64]] * 3}}, {"a": {**PART, "chords": [[57, 57, 57]] * 4}},
                {"a": {**PART, "melody": []}}, {"a": {**PART, "melody": [[nan, 72, 1]] * 5}},
                {"a": {**PART, "melody": [[0, [72], 1]] * 5}}, {"a": {**PART, "melody": 5}}):
        with pytest.raises(compose.ScoreError):
            compose.clean({**SCORE, **bad})
    with pytest.raises(compose.ScoreError):
        compose.clean({})
    with pytest.raises(compose.ScoreError):
        compose.clean([])
    good, note = compose.parse(json.dumps({"pieces": [{**SCORE, "lead": "x"}, SCORE], "note": " a\nb "}))
    assert len(good) == 1 and note == "a b"
    for raw in ("", "[]", "{}", '{"pieces": 3}', '{"pieces": []}', '{"pieces": [{}, 4, null]}'):
        with pytest.raises(ai.AIError):
            compose.parse(raw)


def test_compose_schema():
    piece = compose.schema()["properties"]["pieces"]["items"]["properties"]
    assert set(piece) == set(SCORE) == set(compose.clean(SCORE))
    found = compose.simulated()
    assert {s["mood"] for s in found} == set(mu.MOODS)
    for s in found:
        for p in "ab":      # aucune note de plus d'un temps ne frotte avec l'accord, sur un temps fort
            for start, m, length in s[p]["melody"]:
                chord = {c % 12 for c in s[p]["chords"][int(start // 4)]}
                assert start % 1 or length < 1 or m % 12 in chord or not {(m - 1) % 12, (m + 1) % 12} & chord, s["title"]


@tools
def test_compose_render(tmp_path):
    """Chaque instrument et chaque rythme produit un son continu, sans saturation."""
    np = pytest.importorskip("numpy")
    from tamtam.video import synth
    assert set(compose.DRUMS) == set(synth.DRUMS) and set(compose.BASSES) == set(synth.BASS)
    assert set(compose.LEADS) == set(synth.GAIN) == set(synth.ECHO)
    every = [list(compose.LEADS), list(compose.PADS), list(compose.BASSES), list(compose.DRUMS)]
    for i in range(7):
        lead, pad, bass, drums = (v[i % len(v)] for v in every)
        s = {**compose.clean({**SCORE, "lead": lead, "pad": pad, "bass": bass, "drums": drums}), "form": ["a1", "b3"]}
        x = synth.play(s)
        label = f"{lead} {pad} {bass} {drums}"
        assert x.shape[0] == 2 and np.isfinite(x).all() and 0.5 < np.abs(x).max() <= 0.9, label
        assert abs(x.shape[1] / synth.SR - compose.length(s) - synth.TAIL) < 0.01
        assert np.abs(np.diff(x[:, -50:])).max() < 0.01 and np.abs(x[:, -5:]).max() < 0.001, label      # fin sans clic
        for second in range(int(compose.length(s))):
            part = x[:, second * synth.SR:(second + 1) * synth.SR]
            assert np.sqrt((part ** 2).mean()) > 0.01, f"{label} : silence à {second} s"
    s = compose.clean(SCORE)
    out = tmp_path / "m.m4a"
    assert abs(compose.render(s, out) - compose.length(s) - synth.TAIL) < 0.3 and out.is_file()
    assert (synth.play(s) == synth.play(s)).all()
    with pytest.raises(clips.ClipError):
        compose.render({}, tmp_path / "x.m4a")
    assert not (tmp_path / "x.m4a").exists()


@db
@tools
def test_compose_api(client, project, monkeypatch):  # noqa: F811
    import time

    from tamtam.api import music as api_music

    app = client.app_ref
    root = mu.music_dir(app.state.settings.data_dir)
    files_before = len(list(root.glob("*")))
    url, body = "/api/v1/music/compose", {"request": "vif et joyeux"}
    played = []

    def render_fake(score, dst):
        played.append(score["title"])
        if score["title"] == "Muet":
            raise clips.ClipError("non")
        Path(dst).write_bytes(b"son")
        return 30.0

    def wait():
        for _ in range(200):
            r = ok(client.get("/api/v1/music/drafts"))
            if not r["job"]["running"]:
                return r
            time.sleep(0.05)
        raise AssertionError("composition sans fin")

    monkeypatch.setattr(compose, "render", render_fake)
    for bad in ({"request": " "}, {"request": "a", "mood": "x"}, {}):
        assert client.post(url, json=bad).status_code == 422

    monkeypatch.setattr(runner, "ram_limit_mb", lambda: 512)
    assert "512 Mo" in client.post(url, json=body).json()["detail"]
    monkeypatch.setattr(runner, "ram_limit_mb", lambda: 2048)

    # Jamais pendant la fabrication d'une vidéo : la composition attend son tour.
    client.portal.call(runner.heavy.acquire)
    ok(client.post(url, json=body), 202)
    time.sleep(0.5)
    assert ok(client.get("/api/v1/music/drafts"))["job"]["running"] and not played
    assert "déjà en cours" in client.post(url, json=body).json()["detail"]

    async def release():
        runner.heavy.release()

    client.portal.call(release)
    for x in wait()["drafts"]:
        ok(client.delete(f"/api/v1/music/drafts/{x['id']}"))

    # Sans clé, en simulation : l'ambiance choisie d'abord, aucun appel compté.
    calls_before = ok(client.get("/api/v1/ai/status"))["used_today"]
    assert ok(client.post(url, json={**body, "mood": "retro"}), 202)["running"]
    r = wait()
    assert r["job"]["done"] == 3 and "simulation" in r["job"]["note"] and r["drafts"][-1]["mood"] == "retro"
    assert ok(client.get("/api/v1/ai/status"))["used_today"] == calls_before
    d = r["drafts"][0]
    assert "token" not in d and client.get(d["url"]).content == b"son"
    n = len(ok(client.get("/api/v1/music"))["tracks"])
    for bad in ("", "  "):
        assert client.post(f"/api/v1/music/drafts/{d['id']}/keep", json={"title": bad}).status_code == 422
    t = ok(client.post(f"/api/v1/music/drafts/{d['id']}/keep", json={"title": " Mon titre "}), 201)
    assert (t["title"], t["license"], t["license_label"], t["credit"]) == ("Mon titre", "ai", mu.GENERATED, "")
    assert client.get(t["url"]).content == b"son" and client.get(d["url"]).status_code == 404
    assert client.post(f"/api/v1/music/drafts/{d['id']}/keep", json={"title": "x"}).status_code == 404
    lib = ok(client.get("/api/v1/music"))
    assert len(lib["tracks"]) == n + 1 and "ai" not in lib["licenses"]
    assert client.post("/api/v1/music", data={"title": "x", "license": "ai", "mood": "retro", "rights": "true"},
                       files={"file": ("m.mp3", b"ID3")}).status_code == 422      # réservée aux morceaux de Tamtam
    gone = r["drafts"][1]
    ok(client.delete(f"/api/v1/music/drafts/{gone['id']}"))
    assert client.get(gone["url"]).status_code == 404 and len(list(root.glob("*"))) == files_before + 2

    # Vrai appel (faux Claude) : une partition refusée, une injouable, une bonne ; une rédaction comptée.
    sent = []

    async def fake(_client, model, req):
        sent.append(req)
        assert client.portal is not None
        pieces = [{**SCORE, "title": "Muet"}, {**SCORE, "bpm": "x"}, {**SCORE, "title": "Bon"}]
        return SimpleNamespace(stop_reason=sent_reason[0], model=model,
                               usage=SimpleNamespace(input_tokens=5, output_tokens=7),
                               content=[SimpleNamespace(type="text", text=json.dumps({"pieces": pieces, "note": "Ok."}))])

    sent_reason = ["end_turn"]
    monkeypatch.setattr(ai, "_call", fake)
    key = {"model": "claude-opus-5-5", "daily_limit": calls_before + 2, "api_key": "sk-ant-test"}
    ok(client.put("/api/v1/admin/ai", json=key))
    try:
        ok(client.post(url, json=body), 202)
        r = wait()
        assert r["job"]["done"] == 1 and r["job"]["note"].startswith("Ok. 1 morceau") and r["drafts"][0]["title"] == "Bon"
        assert ok(client.get("/api/v1/ai/status"))["used_today"] == calls_before + 1
        asked = sent[0]["messages"][0]["content"]
        assert "vif et joyeux" in asked and "Mon titre" in asked and "{" not in sent[0]["system"]
        sent_reason[0] = "refusal"
        ok(client.post(url, json=body), 202)
        assert "refusé" in wait()["job"]["error"]
        assert ok(client.get("/api/v1/ai/status"))["used_today"] == calls_before + 1      # un échec ne compte pas
        # Une seule composition à la fois, pour tout Tamtam.
        api_music._jobs[-1] = {"running": True}
        assert "autre personne" in client.post(url, json=body).json()["detail"]
        del api_music._jobs[-1]
        ok(client.put("/api/v1/admin/ai", json={**key, "daily_limit": calls_before + 1}))
        assert client.post(url, json=body).status_code == 429
    finally:
        ok(client.put("/api/v1/admin/ai", json={**key, "daily_limit": 50, "api_key": ""}))

    # Au-delà de la limite, les plus anciennes propositions et leurs fichiers disparaissent.
    monkeypatch.setattr(api_music, "MAX_DRAFTS", 3)
    ok(client.post(url, json=body), 202)
    r = wait()
    assert len(r["drafts"]) == 3 and "Bon" not in [x["title"] for x in r["drafts"]]
    assert len(list(root.glob("*"))) == files_before + 4

    # Les propositions d'une autre personne sont invisibles.
    d = r["drafts"][0]

    async def give(user_id):
        async with app.state.pool.connection() as conn:
            await conn.execute("UPDATE music_drafts SET created_by=%s WHERE id=%s", (user_id, d["id"]))
            await conn.commit()

    client.portal.call(give, None)
    assert client.get(d["url"]).status_code == 404 and client.delete(f"/api/v1/music/drafts/{d['id']}").status_code == 404
    assert client.post(f"/api/v1/music/drafts/{d['id']}/keep", json={"title": "x"}).status_code == 404
    assert len(ok(client.get("/api/v1/music/drafts"))["drafts"]) == 2
    client.portal.call(api_music._purge, app, 0)
    for x in r["drafts"][1:]:
        ok(client.delete(f"/api/v1/music/drafts/{x['id']}"))
    ok(client.delete(f"/api/v1/music/{t['id']}"))
    assert len(list(root.glob("*"))) == files_before
    cookies = dict(client.cookies)
    client.cookies.clear()
    assert client.get("/api/v1/music/drafts").status_code == 401 and client.post(url, json=body).status_code == 401
    client.cookies.update(cookies)


# --- 1.15 : posts préparés en parallèle

@db
def test_autosave_guard(client, project):  # noqa: F811
    """L'enregistrement automatique ne déprogramme rien et n'écrase pas un changement fait ailleurs."""
    pid = project["id"]
    base = {"project_id": pid, "body": "Un", "link_url": "htt", "auto": True, "mode": "now"}
    post = ok(client.post("/api/v1/posts", json=base), 201)
    assert post["status"] == "draft"
    url = f"/api/v1/posts/{post['id']}"
    p2 = ok(client.put(url, json={**base, "body": "Deux", "base_updated_at": post["updated_at"]}))
    assert p2["body"] == "Deux" and p2["updated_at"] != post["updated_at"]
    r = client.put(url, json={**base, "body": "Vieux", "base_updated_at": post["updated_at"]})
    assert r.status_code == 409 and "ailleurs" in r.json()["detail"]
    assert client.put(url, json={**base, "auto": False, "mode": "draft"}).status_code == 422     # lien contrôlé au bouton
    p3 = ok(client.put(url, json={"project_id": pid, "body": "Android"}))       # sans base : comme avant

    async def schedule():
        async with client.app_ref.state.pool.connection() as conn:
            await conn.execute("UPDATE posts SET status='scheduled', scheduled_at=now() + interval '1 year' WHERE id=%s",
                               (post["id"],))
            await conn.commit()

    client.portal.call(schedule)
    assert client.put(url, json={**base, "base_updated_at": p3["updated_at"]}).status_code == 409
    assert ok(client.get(url))["status"] == "scheduled"

    # Plusieurs langues : mêmes règles, et un refus n'enregistre rien.
    def v(lang, **kw):
        return {"project_id": pid, "language": lang, "body": lang, "mode": "now", **kw}

    g = ok(client.post("/api/v1/post-groups", json={"project_id": pid, "auto": True,
                                                    "versions": [v("fr", original=True), v("en")]}))
    fr, en = g["posts"]
    assert fr["status"] == en["status"] == "draft"
    body = {"project_id": pid, "group_id": g["group_id"], "auto": True}
    r = client.post("/api/v1/post-groups", json={**body, "versions": [
        v("fr", original=True, id=fr["id"], body="nouveau", base_updated_at=fr["updated_at"]),
        v("en", id=en["id"], base_updated_at=fr["created_at"].replace("20", "19", 1))]})
    assert r.status_code == 409 and ok(client.get(f"/api/v1/posts/{fr['id']}"))["body"] == "fr"
    ok(client.post("/api/v1/post-groups", json={**body, "remove": [en["id"]]}))
    for i in (post["id"], fr["id"]):
        ok(client.delete(f"/api/v1/posts/{i}"))


@db
def test_claude_background(client, project, monkeypatch):  # noqa: F811
    from tamtam.api import preparation as prep

    pid, app = project["id"], client.app_ref
    posts = [ok(client.post("/api/v1/posts", json={"project_id": pid, "body": f"Post {n}"}), 201) for n in range(4)]
    ids = [p["id"] for p in posts]
    body = {"project_id": pid, "instructions": "La version 2", "platforms": ["x"]}
    state = {"now": 0, "max": 0, "go": False}

    async def slow(_app, _conn, _user, b):
        state["now"] += 1
        state["max"] = max(state["max"], state["now"])
        while not state["go"]:
            await asyncio.sleep(0.02)
        state["now"] -= 1
        if b.instructions == "panne":
            raise prep.HTTPException(502, "Claude ne répond pas")
        return {"common": "Proposition", "versions": {}, "note": "", "too_long": []}

    monkeypatch.setattr(prep, "run_draft", slow)

    def task(i):
        t = ok(client.get(f"/api/v1/posts/{i}/preparation"))["tasks"]
        return t[0] if t else None

    def wait(check):
        for _ in range(200):
            if check():
                return
            time.sleep(0.02)
        raise AssertionError("trop long")

    assert client.post(f"/api/v1/posts/{ids[0]}/claude", json={**body, "instructions": ""}).status_code == 422
    for n, i in enumerate(ids):
        ok(client.post(f"/api/v1/posts/{i}/claude", json={**body, "instructions": "panne" if n == 1 else "ok"}), 202)
    assert client.post(f"/api/v1/posts/{ids[0]}/claude", json=body).status_code == 409
    wait(lambda: state["now"] == prep.PARALLEL)
    assert [task(i)["status"] for i in ids] == ["running", "running", "queued", "queued"]
    entry = next(e for e in ok(client.get(f"/api/v1/preparation?project_id={pid}")) if e["id"] == ids[2])
    assert entry["text"] == "Post 2" and entry["tasks"][0]["status"] == "queued" and "result" not in entry["tasks"][0]
    ok(client.delete(f"/api/v1/post-tasks/{task(ids[2])['id']}"))       # annulée avant son tour
    ok(client.delete(f"/api/v1/posts/{ids[3]}"))                        # post supprimé pendant l'attente
    state["go"] = True
    wait(lambda: not prep.tasks)
    assert state["max"] == prep.PARALLEL and task(ids[2]) is None
    assert task(ids[0])["status"] == "done" and task(ids[0])["result"]["common"] == "Proposition"
    assert task(ids[1])["status"] == "error" and "ne répond pas" in task(ids[1])["error"]
    assert ok(client.get(f"/api/v1/posts/{ids[0]}"))["body"] == "Post 0"       # jamais appliquée toute seule

    # Redémarrage : la demande coupée est signalée, pas relancée.
    async def sql(q, *args):
        async with app.state.pool.connection() as conn:
            await conn.execute(q, args)
            await conn.commit()

    client.portal.call(sql, "UPDATE post_tasks SET status='running' WHERE post_id=%s", ids[0])
    client.portal.call(prep.reset_interrupted, app.state.pool)
    assert "redémarrage" in task(ids[0])["error"]
    monkeypatch.setattr(prep, "MAX_ACTIVE", 0)
    assert client.post(f"/api/v1/posts/{ids[0]}/claude", json=body).status_code == 429
    for i in ids[:3]:
        ok(client.delete(f"/api/v1/posts/{i}"))
    assert client.get(f"/api/v1/posts/{ids[0]}/preparation").status_code == 404


@db
@tools
def test_video_attached_to_post(client, project, files, monkeypatch):  # noqa: F811
    """Chaque vidéo rejoint le brouillon pour lequel elle a été demandée, dans toutes les langues qui le suivent."""
    pid, app = project["id"], client.app_ref
    if runner.unavailable():
        pytest.skip(runner.unavailable())
    src = upload(client, pid, "jeu.mp4", (files / "jeu.mp4").read_bytes())
    img = upload(client, pid, "capture.png", png_bytes())
    credit = "Musique : « Nuit » de Ada, licence CC BY, https://exemple.test"

    def v(lang, body, media=(img["id"],), **kw):
        return {"project_id": pid, "language": lang, "body": body, "media_ids": list(media), **kw}

    g = ok(client.post("/api/v1/post-groups", json={"project_id": pid, "versions": [
        v("fr", "Bonjour", original=True), v("en", "Hello"), v("es", ""), v("de", "Hallo", media=())]}))
    by = {p["language"]: p for p in g["posts"]}
    other = ok(client.post("/api/v1/posts", json={"project_id": pid, "body": "Autre"}), 201)

    async def job(request, *_a):
        shutil.copy(files / "jeu.mp4", request["out"])

    async def work():
        await runner.render_one(app, await runner.claim(app.state.pool))

    monkeypatch.setattr(runner, "run_job", job)
    monkeypatch.setattr(mu, "credit", lambda m: credit)
    vids = ok(client.post(f"/api/v1/projects/{pid}/videos", json={"mode": "types", "media_ids": [src["id"]],
                                                                 "music": False}), 201)["videos"]

    def render(n, post_id, code=202):
        return client.post(f"/api/v1/videos/{vids[n]['id']}/render", json={"post_id": post_id}).status_code == code

    def get(i):
        return ok(client.get(f"/api/v1/posts/{i}"))

    def prep(i):
        return ok(client.get(f"/api/v1/posts/{i}/preparation"))

    # Deux posts attendent leur vidéo en même temps ; chacun reçoit la sienne.
    assert render(0, 999999, 409) and render(0, by["fr"]["id"]) and render(1, other["id"])
    assert [x["ahead"] for x in prep(other["id"])["videos"]] == [1]
    client.portal.call(work)
    client.portal.call(work)
    assert [m["kind"] for m in get(other["id"])["media"]] == ["video"]
    r = prep(by["fr"]["id"])
    added = {a["post_id"]: a for a in r["attachments"]}
    assert set(added) == {by[x]["id"] for x in ("fr", "en", "es")}
    for lang in ("fr", "en", "es"):
        p, a = get(by[lang]["id"]), added[by[lang]["id"]]
        assert [m["id"] for m in p["media"]] == [img["id"], a["media_id"]] and a["main"] == (lang == "fr")
        assert (a["before_at"], a["after_at"]) == (by[lang]["updated_at"], p["updated_at"])
        assert not p["translation_stale"] and (credit in p["body"]) == (lang != "es")
    assert get(by["de"]["id"])["media"] == [] and not get(by["de"]["id"])["translation_stale"]

    # Refaire la vidéo remplace l'ancienne ; une autre vidéo n'est pas ajoutée, et Tamtam dit pourquoi.
    first = added[by["fr"]["id"]]["media_id"]
    assert render(0, by["fr"]["id"])
    client.portal.call(work)
    media = [m["id"] for m in get(by["fr"]["id"])["media"]]
    assert len(media) == 2 and first not in media and get(by["fr"]["id"])["body"].count(credit) == 1
    assert prep(by["fr"]["id"])["attachments"][-1]["replaced_id"] == first
    assert render(2, by["fr"]["id"])
    client.portal.call(work)
    assert [m["id"] for m in get(by["fr"]["id"])["media"]] == media
    assert any("déjà une vidéo" in x["attach_note"] for x in prep(by["fr"]["id"])["videos"])

    # Post programmé pendant la fabrication : il ne change pas. Post supprimé : la vidéo reste dans la médiathèque.
    assert render(2, other["id"])

    async def schedule():
        async with app.state.pool.connection() as conn:
            await conn.execute("UPDATE posts SET status='scheduled', scheduled_at=now() + interval '1 year' WHERE id=%s",
                               (other["id"],))
            await conn.commit()

    before = [m["id"] for m in get(other["id"])["media"]]
    client.portal.call(schedule)
    assert any(e["id"] == other["id"] for e in ok(client.get(f"/api/v1/preparation?project_id={pid}")))
    client.portal.call(work)
    assert [m["id"] for m in get(other["id"])["media"]] == before
    assert any("plus un brouillon" in x["attach_note"] for x in prep(other["id"])["videos"])
    assert render(2, other["id"], 409) and render(2, by["de"]["id"])
    ok(client.delete(f"/api/v1/posts/{by['de']['id']}"))
    client.portal.call(work)
    done = next(x for x in ok(client.get(f"/api/v1/projects/{pid}/videos")) if x["id"] == vids[2]["id"])
    assert done["status"] == "done" and done["result"] and done["post_id"] is None

    # Si l'ajout échoue, la vidéo est quand même gardée.
    async def broken(*_a):
        raise RuntimeError("panne de test")

    monkeypatch.setattr(runner.attach, "attach", broken)
    assert render(2, by["fr"]["id"])
    client.portal.call(work)
    x = next(x for x in prep(by["fr"]["id"])["videos"] if x["id"] == vids[2]["id"])
    assert x["status"] == "done" and "pas ajoutée" in x["attach_note"]

    # La page regroupe les langues d'un même post.
    e = next(e for e in ok(client.get(f"/api/v1/preparation?project_id={pid}")) if e["group_id"] == g["group_id"])
    assert e["id"] == by["fr"]["id"] and [p["language"] for p in e["posts"]] == ["fr", "en", "es"]
    for i in [other["id"], *(by[x]["id"] for x in ("fr", "en", "es"))]:
        ok(client.delete(f"/api/v1/posts/{i}"))


# --- 1.16 : apparence

@db
@tools
def test_look_api(client, project, files, monkeypatch):  # noqa: F811
    pid, app = project["id"], client.app_ref
    if runner.unavailable():
        pytest.skip(runner.unavailable())
    looks = ok(client.get("/api/v1/videos/status"))["looks"]
    assert looks["themes"]["bd"] == "Bande dessinée" and looks["pairs"]["bd"]
    m = upload(client, pid, "jeu.mp4", (files / "jeu.mp4").read_bytes())
    img = upload(client, pid, "fond.png", png_bytes())
    other = ok(client.post("/api/v1/projects", json={"name": "Autre fond"}), 201)
    far = upload(client, other["id"], "loin.png", png_bytes())
    url = f"/api/v1/projects/{pid}/videos"
    body = {"mode": "types", "media_ids": [m["id"]], "music": False}
    first, second = (ok(client.post(url, json=body), 201)["videos"] for _ in range(2))
    a, b = ({v["look"]["theme"] for v in x} for x in (first, second))
    assert len(a) == len(b) == 3 and not a & b                                  # les thèmes récents ne reviennent pas
    assert all(v["scenario"]["style"] in ("punch", "clair", "neon") for v in first + second)
    vids = ok(client.post(url, json={**body, "theme": "sport"}), 201)["videos"]
    assert [v["look"]["theme"] for v in vids] == ["sport"] * 3
    assert client.post(url, json={**body, "theme": "x"}).status_code == 422

    v = vids[0]
    one = f"/api/v1/videos/{v['id']}"
    for bad in ({"theme": "x"}, {"color": "rouge"}, {"background": "image"}, {"background": "image", "bg_media": m["id"]},
                {"background": "image", "bg_media": far["id"]}):
        assert client.put(f"{one}/look", json=bad).status_code == 422, bad
    look = {"theme": "papier", "color": "#123456", "font": "anton", "background": "image", "bg_media": img["id"]}
    v = ok(client.put(f"{one}/look", json=look))
    assert {k: v["look"][k] for k in look} == look and v["status"] == "draft"
    # L'appli Android renvoie le scénario sans l'apparence : elle reste. Elle change de style : il remplace le thème.
    v = ok(client.put(one, json={**v["scenario"], "title": "Android"}))
    assert {k: v["look"][k] for k in look} == look
    v2 = ok(client.put(one, json={**v["scenario"], "style": "clair"}))
    assert v2["look"]["theme"] == "" and v2["look"]["font"] == "anton" and v2["scenario"]["style"] == "clair"
    ok(client.put(f"{one}/look", json=look))

    # Le fond est transmis au moteur, protégé pendant la file, puis signalé s'il a disparu.
    seen = []

    async def job(request, *_a):
        seen.append(request["look"])
        raise runner.JobError("arrêt du test")

    async def work():
        await runner.render_one(app, await runner.claim(app.state.pool))

    monkeypatch.setattr(runner, "run_job", job)
    ok(client.post(f"{one}/render"), 202)
    assert client.delete(f"/api/v1/media/{img['id']}").status_code == 409
    assert client.put(f"{one}/look", json={}).status_code == 409
    client.portal.call(work)
    assert seen[0]["theme"] == "papier" and seen[0]["bg_file"] == img["url"].split("/")[-1]
    ok(client.delete(f"/api/v1/media/{img['id']}"))
    assert "fond" in client.post(f"{one}/render").json()["detail"]
    v = ok(client.put(f"{one}/look", json={"theme": "bd", "bg_media": 5}))
    assert v["look"]["bg_media"] is None and ok(client.post(f"{one}/render"), 202)
    client.portal.call(work)
    assert "bg_file" not in seen[1]

    # Aperçu : image d'un extrait, et fichiers du moteur dans un cadre de la même origine seulement.
    r = client.get(f"{one}/frames/m{m['id']}?at=4")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "private" in r.headers["cache-control"]
    red, _, blue = Image.open(io.BytesIO(r.content)).convert("RGB").getpixel((100, 100))
    assert blue > 180 > red
    for at in ("999", "-5", "nan", "inf"):
        assert client.get(f"{one}/frames/m{m['id']}?at={at}").status_code == 200, at
    assert client.get(f"{one}/frames/m{img['id']}").status_code == 404
    assert client.get(f"{one}/frames/x%27").status_code == 404
    cookies = dict(client.cookies)
    client.cookies.clear()
    assert client.get(f"{one}/frames/m{m['id']}").status_code == 401
    client.cookies.update(cookies)
    page = client.get("/scene/index.html")
    assert page.headers["x-frame-options"] == "SAMEORIGIN" and "frame-ancestors 'self'" in page.headers["content-security-policy"]
    assert client.get("/fonts/themes/anton-latin-400-normal.woff2").headers["content-type"] == "font/woff2"
    for bad in ("/scene/..%2frender.py", "/fonts/..%2flook.py", "/fonts/%2e%2e/main.py", "/fonts/OFL.txt", "/scene/x.js"):
        r = client.get(bad)
        assert r.status_code == 404 or "from __future__" not in r.text, bad


# --- 1.17.0 : nouvelles scènes, variantes, avis et chiffres saisis

def test_new_scenes_clean():
    m = {**MEDIA, "m3": {**IMG, "media_id": 3}, "m4": {**IMG, "media_id": 4}}
    s, notes = sc.clean(Scenario(scenes=[
        Scene(type="mosaique", media="", media2="m2", media3="m1", start3=4, media4="disparu", duration=2),
        Scene(type="mosaique", media="m2", duration=2),
        Scene(type="avant_apres", media="m2", duration=2, label=" Avant ", label2="x" * 50),
        Scene(type="defile", media="m1", duration=2),
        Scene(type="liste", text="Pourquoi", items=[" a ", "", "b", "c", "d", "e", "f"], duration=2, layout=9),
        Scene(type="texte", text="t", layout=-3, stars=9, items=["x"], duration=2),
        Scene(type="avis", text="x" * 250, stars=8, duration=2), Scene(type="fin", layout=2, duration=2)]), m)
    a, b, c, d, e, f, g, h = s.scenes
    assert (a.type, a.media, a.media2, a.media3, a.media4, a.start2) == ("mosaique", "m2", "m1", "", "", 4)
    assert b.type == "telephone" and c.type == "telephone" and c.label == "Avant" and len(c.label2) == 30
    assert d.type == "telephone" and e.items == ["a", "b", "c", "d", "e"] and e.layout == 1
    assert (f.layout, f.stars, f.items) == (0, 5, []) and len(g.text) == 200 and g.stars == 5 and h.layout == 2
    assert len(notes) == 4
    for bad in (Scene(type="liste", text="t", items=["seul"]), Scene(type="compte"), Scene(type="chiffre")):
        with pytest.raises(sc.ScenarioError):
            sc.clean(Scenario(scenes=[bad.model_copy(update={"duration": 6})]), MEDIA)
    # Un scénario d'avant la 1.17.0 garde ses valeurs et reçoit les nouvelles par défaut.
    old = {"type": "plein", "media": "m1", "duration": 6, "text": "a"}
    x = sc.clean(Scenario(scenes=[old]), MEDIA)[0].scenes[0]
    assert (x.layout, x.words, x.items, x.mark, x.stars, x.media3) == (0, False, [], "cercle", 0, "")


def test_proofs():
    from tamtam.video import proofs
    reviews = proofs.lines("« Le meilleur jeu de soirée. On rit du début à la fin » — Camille\n\n  Génial  ")
    figures = proofs.lines("50 000 joueurs chaque semaine\n4,8/5 sur le Play Store\nTop 10 des jeux")
    assert reviews == ["« Le meilleur jeu de soirée. On rit du début à la fin » — Camille", "Génial"]
    assert proofs.figure_parts(figures[0]) == ("50 000", "joueurs chaque semaine")
    assert proofs.figure_parts(figures[1]) == ("4,8/5", "sur le Play Store")
    assert proofs.review_parts(reviews[0]) == ("Le meilleur jeu de soirée. On rit du début à la fin", "Camille")
    keep = [Scene(type="avis", text="Le meilleur jeu de soirée.", sub="Camille", stars=5),
            Scene(type="avis", text="Génial", duration=2), Scene(type="chiffre", text="50 000", sub="joueurs chaque semaine"),
            Scene(type="chiffre", text="4,8/5", sub=""), Scene(type="chiffre", text="Top 10 des jeux")]
    drop = [Scene(type="avis", text="Le meilleur jeu du monde", sub="Camille"), Scene(type="avis", text="Génial", sub="Marc"),
            Scene(type="avis", text="Le"), Scene(type="chiffre", text="60 000", sub="joueurs chaque semaine"),
            Scene(type="chiffre", text="50 000", sub="joueurs chaque jour")]
    s, notes = proofs.check(Scenario(scenes=[*keep, *drop, Scene(type="fin")]), reviews, figures)
    assert [x.text for x in s.scenes] == [x.text for x in keep] + [""] and len(notes) == len(drop)
    assert all(x.stars == 0 for x in s.scenes)
    s, _ = proofs.check(Scenario(scenes=drop), [], [])
    with pytest.raises(sc.ScenarioError):
        sc.clean(s, MEDIA)


def test_offline_proofs():
    m = {"m1": VID, "m2": IMG, "m3": {**IMG, "media_id": 3}, "m4": {**IMG, "media_id": 4}}
    found = sc.offline({"name": "Jeu", "description": "Un jeu.", "cta": "", "duration": 20,
                        "reviews": ["x" * 210 + " — Trop long", "Génial — Léa"], "figures": ["50 000 joueurs"]}, m)
    types = [[x.type for x in s.scenes] for s in found]
    assert "chiffre" in types[0] and "avis" in types[1] and "mosaique" in types[2]
    avis = next(x for x in found[1].scenes if x.type == "avis")
    chiffre = next(x for x in found[0].scenes if x.type == "chiffre")
    assert (avis.text, avis.sub, chiffre.text, chiffre.sub) == ("Génial", "Léa", "50 000", "joueurs")
    for s in found:
        s, _ = sc.clean(s, m)
        assert s.scenes[-1].type == "fin" and abs(sc.total(s) - 20) <= 2


def test_engine_knows_scenes(tmp_path):
    js = (render.SCENE_DIR / "scene.js").read_text()
    block = js[js.index("const BUILD = {"):js.index("window.init")]
    assert set(sc.SCENES) <= set(re.findall(r"^  ([a-z_]+)\(root", block, re.M))
    up = Path(__file__).resolve().parents                      # en CI, les tests sont dans /tests : pas de parents[2]
    source = up[2] / "web/src/pages/VideoDialog.jsx" if len(up) > 2 else None    # absent de l'image Docker
    dialog = source.read_text() if source and source.is_file() else ""
    for kind, n in sc.LAYOUTS.items() if dialog else ():
        row = re.search(rf"\b{kind}: \[([^\]]*)\]", dialog).group(1)
        assert row.count('"') == 2 * n, kind
    s = Scenario(scenes=[Scene(type="mosaique", media="m1", media2="m2", media3="m2", duration=6)])
    spec = render.build_spec({"name": "Jeu", "color": "#112233"}, s, {"m1": {**IMG, "file": "a.png"},
                                                                    "m2": {**IMG, "file": "b.png"}}, tmp_path, tmp_path)
    assert spec["scenes"][0]["m3"]["url"] == "/media/b.png" and "m4" not in spec["scenes"][0]


@tools
def test_new_scenes_draw(tmp_path):
    """Le moteur dessine chaque nouvelle scène et chaque variante sans erreur, avec chaque thème."""
    from playwright.sync_api import sync_playwright
    Image.new("RGB", (600, 2400), "#3366cc").save(tmp_path / "long.png")
    Image.new("RGB", (900, 600), "#cc6633").save(tmp_path / "large.png")
    m = {"m1": {**IMG, "width": 600, "height": 2400, "file": "long.png"}, "m2": {**IMG, "width": 900, "height": 600, "file": "large.png"}}
    scenes = [Scene(type="defile", media="m1", text="Défile", duration=2), Scene(type="mosaique", media="m1", media2="m2", media3="m2", duration=2),
              Scene(type="avant_apres", media="m2", media2="m1", label="Avant", label2="Après", duration=2),
              Scene(type="liste", text="Liste", items=["un", "deux"], layout=1, duration=2), Scene(type="compte", text="Go", media="m2", duration=3),
              Scene(type="compte", text="Go", duration=3), Scene(type="pointe", media="m2", mark="fleche", duration=2),
              Scene(type="pointe", media="m2", text="Ici", duration=2, focus_x=0.9, focus_y=0.1),
              Scene(type="avis", text="Très bien", sub="Léa", stars=4, layout=1, duration=2), Scene(type="chiffre", text="4,8/5", sub="note", duration=2),
              Scene(type="chiffre", text="Top 10", layout=1, duration=2), Scene(type="plein", media="m2", text="un deux trois quatre cinq", words=True, duration=2)]
    variants = [Scene(type=t, text="Texte", media="m2" if t in ("accroche", "telephone") else "", layout=i, duration=1.5)
                for t in ("texte", "accroche", "telephone", "fin") for i in range(3)]
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--disable-dev-shm-usage"])
        page = b.new_page(viewport={"width": 1080, "height": 1920})
        page.on("pageerror", lambda e: errors.append(str(e)))
        roots = {"scene": render.SCENE_DIR, "fonts": render.FONT_DIR, "media": tmp_path, "frames": tmp_path}
        page.route("**/*", lambda r: r.fulfill(path=str(f)) if (f := render.resolve(r.request.url, roots)) else r.abort())
        page.goto("http://render.local/scene/index.html")
        for theme in lk.THEMES:
            for group in (scenes, variants):
                s = Scenario.model_construct(title="", style=lk.BASE.get(theme, theme), scenes=group)
                spec = render.build_spec({"name": "Jeu", "color": "#6C3BD1"}, s, m, tmp_path, tmp_path, {"theme": theme})
                total = page.evaluate("s => window.init(s)", spec)
                for k in range(int(total * 4)):
                    page.evaluate("t => window.seek(t)", k / 4)
        b.close()
    assert not errors, errors[:3]


def test_claude_proofs(client, project, files, monkeypatch):  # noqa: F811
    """Claude ne garde que les avis et chiffres saisis dans le projet ; ils sont nettoyés à l'enregistrement."""
    pid = project["id"]
    m = upload(client, pid, "jeu.mp4", (files / "jeu.mp4").read_bytes())
    p = ok(client.patch(f"/api/v1/projects/{pid}", json={"description": "Un jeu.", "reviews": "  Génial — Léa \n\n" + "x\n" * 20,
                                                          "figures": "50 000 joueurs"}))
    assert p["reviews"].split("\n")[0] == "Génial — Léa" and len(p["reviews"].split("\n")) == 10
    ok(client.patch(f"/api/v1/projects/{pid}", json={"reviews": "Génial — Léa"}))
    key = f"m{m['id']}"
    plein = Scene(type="plein", media=key, duration=3).model_dump()
    scenes = [plein, {**plein, "type": "avis", "media": "", "text": "Génial", "sub": "Léa", "stars": 5},
              {**plein, "type": "avis", "media": "", "text": "Incroyable"}, {**plein, "type": "chiffre", "media": "", "text": "50 000", "sub": "joueurs"},
              {**plein, "type": "fin", "media": ""}]
    reply, calls = {"videos": [{"title": "A", "style": "sport", "music": "", "scenes": scenes}], "note": ""}, []

    async def fake(_client, model, base):
        calls.append(base)
        return SimpleNamespace(stop_reason="end_turn", model=model, usage=SimpleNamespace(input_tokens=1, output_tokens=1),
                               content=[SimpleNamespace(type="text", text=json.dumps(reply))])

    monkeypatch.setattr(ai, "_call", fake)
    settings = {"model": "claude-opus-5-5", "daily_limit": 50}
    ok(client.put("/api/v1/admin/ai", json={**settings, "api_key": "sk-ant-test"}))
    try:
        r = ok(client.post(f"/api/v1/projects/{pid}/videos", json={"mode": "claude", "media_ids": [m["id"]]}), 201)
        v = r["videos"][0]
        assert [x["type"] for x in v["scenario"]["scenes"]] == ["plein", "avis", "chiffre", "fin"]
        assert v["scenario"]["scenes"][1]["stars"] == 0 and any("avis absent" in n for n in v["notes"])
        text = [b["text"] for b in calls[0]["messages"][0]["content"] if b["type"] == "text"][-1]
        assert '"Génial — Léa"' in text and '"50 000 joueurs"' in text
        # L'utilisateur peut lui-même ajouter la note réelle.
        sc2 = {**v["scenario"], "scenes": [{**x, "stars": 5} if x["type"] == "avis" else x for x in v["scenario"]["scenes"]]}
        assert ok(client.put(f"/api/v1/videos/{v['id']}", json=sc2))["scenario"]["scenes"][1]["stars"] == 5
    finally:
        ok(client.put("/api/v1/admin/ai", json={**settings, "api_key": ""}))


# --- 1.18.0 : identité des vidéos (Mon thème, police, logo pendant la vidéo), formats, scènes sur les temps

def test_on_beat():
    p = 60 / 120
    got = mu.on_beat([2.5, 3.1, 2.9, 2.2, 4], 120, 0.3)
    ends = [sum(got[:i + 1]) for i in range(len(got))]
    assert all(abs(((e + 0.3) / p) - round((e + 0.3) / p)) < 0.01 for e in ends)      # chaque fin tombe sur un temps
    assert all(1 <= d <= 12 for d in got) and abs(sum(got) - 14.7) < p
    assert mu.on_beat([2, 3], 0, 0) == [2, 3] and mu.on_beat([2, 3], None, 0) == [2, 3]
    fast = mu.on_beat([1, 1, 1, 1], 170, 0)      # temps trop rapprochés : un sur deux, jamais moins d'une seconde
    assert all(d >= 1 for d in fast)
    assert all(d <= 12 for d in mu.on_beat([11.9, 11.9], 61, 0.4))


def test_identity_look(tmp_path):
    full = lk.Look(theme="bd", format="paysage", badge="droite", beat=True, font="perso")
    assert (full.format, full.badge, full.beat, full.font) == ("paysage", "droite", True, "perso")
    for bad in ({"format": "rond"}, {"badge": "milieu"}, {"font": "comic"}):
        with pytest.raises(ValueError):
            lk.Look(**bad)
    assert lk.Look().model_dump()["format"] == "" and lk.Look().beat is False      # anciennes vidéos : verticales
    s = Scenario(style="punch", scenes=[Scene(type="texte", text="a", duration=6)])
    spec = render.build_spec({"name": "Jeu", "color": "#112233"}, s, {}, tmp_path, tmp_path,
                             {**full.model_dump(), "font_file": "abc.woff2"})
    assert spec["look"] == {"format": "paysage", "badge": "droite", "font": "perso", "font_url": "/pfont/abc.woff2"}
    assert render.size_of(spec["look"]) == (1920, 1080) and render.size_of({}) == (1080, 1920)
    assert render.size_of({"format": "carre"}) == (1080, 1080)


@tools
def test_fonts(tmp_path):
    from tamtam.video import fonts
    assert fonts.check(render.FONT_DIR / "Inter-Bold.ttf") == "Inter"
    assert fonts.kind((render.FONT_DIR / "Inter-Bold.ttf").read_bytes()[:4]) == ".ttf"
    assert fonts.kind(b"wOF2") == ".woff2" and fonts.kind(b"\x89PNG") is None
    bad = tmp_path / "piege.ttf"
    bad.write_bytes(b"\x00\x01\x00\x00" + b"\xff" * 5000)
    with pytest.raises(fonts.FontError, match="lisible"):
        fonts.check(bad)
    ext = render.FONT_DIR / "themes" / "jersey-10-latin-ext-400-normal.woff2"      # sans les lettres courantes
    with pytest.raises(fonts.FontError, match="ne contient pas"):
        fonts.check(ext)


@tools
def test_formats_draw(tmp_path):
    """Chaque scène, en carré et en paysage, avec un logo pendant la vidéo : aucun texte hors de l'image, le logo
    au-dessus du contenu. En vertical, la police envoyée est utilisée."""
    from playwright.sync_api import sync_playwright
    Image.new("RGB", (600, 2400), "#3366cc").save(tmp_path / "long.png")
    Image.new("RGB", (900, 600), "#cc6633").save(tmp_path / "large.png")
    Image.new("RGB", (300, 300), "#22aa55").save(tmp_path / "logo.png")
    fdir = tmp_path / "fonts"
    fdir.mkdir()
    shutil.copy(render.FONT_DIR / "themes" / "bangers-latin-400-normal.woff2", fdir / "perso.woff2")
    m = {"m1": {**IMG, "width": 600, "height": 2400, "file": "long.png"}, "m2": {**IMG, "width": 900, "height": 600, "file": "large.png"}}
    long = "Un texte assez long pour passer sur plusieurs lignes et tester la place disponible"
    scenes = [Scene(type=t, text=long if t not in ("chiffre",) else "50 000", sub="Sous-texte", media=med, media2="m1",
                    items=["Premier point", "Deuxième point"], layout=lay, duration=2)
              for t, med, lays in (("accroche", "m2", 3), ("texte", "", 3), ("telephone", "m1", 3), ("zoom", "m2", 1), ("plein", "m2", 1),
                                   ("duo", "m2", 1), ("defile", "m1", 1), ("mosaique", "m2", 1), ("avant_apres", "m2", 1), ("liste", "", 2),
                                   ("compte", "m2", 1), ("pointe", "m2", 1), ("avis", "", 2), ("chiffre", "", 2), ("fin", "", 3))
              for lay in range(lays)]
    errors, outside, covered = [], [], []
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--disable-dev-shm-usage"])
        for fmt, (w, h) in (("carre", (1080, 1080)), ("paysage", (1920, 1080)), ("", (1080, 1920))):
            page = b.new_page(viewport={"width": w, "height": h})
            page.on("pageerror", lambda e: errors.append(str(e)))
            roots = {"scene": render.SCENE_DIR, "fonts": render.FONT_DIR, "media": tmp_path, "frames": tmp_path, "pfont": fdir}
            page.route("**/*", lambda r: r.fulfill(path=str(f)) if (f := render.resolve(r.request.url, roots)) else r.abort())
            page.goto("http://render.local/scene/index.html")
            for theme in ("punch", "bd", "magazine", "cinema", "sport") if fmt else ("punch",):
                s = Scenario.model_construct(title="", style=lk.BASE.get(theme, theme), scenes=scenes)
                look = {"theme": theme, "format": fmt, "badge": "gauche"}
                if not fmt:
                    look.update(font="perso", font_file="perso.woff2")
                spec = render.build_spec({"name": "Jeu", "color": "#6C3BD1", "logo_file": "logo.png"}, s, m, tmp_path, tmp_path, look)
                page.evaluate("s => window.init(s)", spec)
                assert page.evaluate("window.problems()") == []
                t = 0
                for i, x in enumerate(s.scenes):
                    page.evaluate("t => window.seek(t)", t + x.duration * 0.9)
                    t += x.duration
                    boxes = page.evaluate("""i => {
                      const root = document.querySelectorAll('.scene')[i], r = (e) => e.getBoundingClientRect();
                      const texts = [...root.querySelectorAll('.txt, .name, .cta, .item, .big, .label, .who, .qtext, .tag')]
                        .filter((e) => e.offsetParent && getComputedStyle(e).visibility !== 'hidden').map((e) => { const b = r(e); return [b.left, b.top, b.right, b.bottom, e.className]; });
                      const badge = root.querySelector('.badge');
                      const font = getComputedStyle(root.querySelector('.txt') || root).fontFamily;
                      return { texts, badge: badge ? [r(badge).bottom] : null, top: [...root.querySelectorAll('.txt.top')].map((e) => r(e).top), font };
                    }""", i)
                    for l, tp, r, btm, cls in boxes["texts"]:
                        if l < -2 or tp < -2 or r > w + 2 or btm > h + 2:
                            outside.append((fmt, theme, x.type, x.layout, cls, round(l), round(tp), round(r), round(btm)))
                    if x.type == "fin":
                        assert boxes["badge"] is None
                    else:
                        assert boxes["badge"], (fmt, x.type)
                        covered += [(fmt, theme, x.type) for top in boxes["top"] if top < boxes["badge"][0]]
                    if not fmt and x.type == "texte":
                        assert "Perso" in boxes["font"], boxes["font"]
            page.close()
        b.close()
    assert not errors, errors[:3]
    assert not outside, outside[:5]
    assert not covered, covered[:5]


@tools
def test_identity_api(client, project, files, monkeypatch):  # noqa: F811
    pid, app = project["id"], client.app_ref
    if runner.unavailable():
        pytest.skip(runner.unavailable())
    font = (render.FONT_DIR / "themes" / "anton-latin-400-normal.woff2").read_bytes()
    url = f"/api/v1/projects/{pid}/font"

    def send(data=font, **form):
        return client.post(url, data={"license": "libre", "rights": "true", **form}, files={"file": ("ma.woff2", data)})

    assert send(rights="false").status_code == 422 and send(license="x").status_code == 422
    assert "pas une police" in send(png_bytes()).json()["detail"]
    assert "lisible" in send(b"wOF2" + b"\x00" * 300).json()["detail"]
    root = app.state.settings.data_dir + "/fonts"
    p = ok(send())
    assert p["font_name"] == "Anton" and p["font_license"] == "libre" and len(list(Path(root).glob("*"))) == 1
    r = client.get(url)
    assert r.status_code == 200 and r.content == font and r.headers["content-type"] == "font/woff2"
    p = ok(send())      # remplacée : l'ancien fichier est supprimé
    assert len(list(Path(root).glob("*"))) == 1

    m = upload(client, pid, "jeu.mp4", (files / "jeu.mp4").read_bytes())
    logo = upload(client, pid, "logo.png", png_bytes())
    vurl = f"/api/v1/projects/{pid}/videos"
    body = {"mode": "types", "media_ids": [m["id"]], "logo_id": logo["id"], "music": False}
    assert client.post(vurl, json={**body, "theme": "mien"}).status_code == 422      # pas encore de Mon thème
    v = ok(client.post(vurl, json=body), 201)["videos"][0]
    one = f"/api/v1/videos/{v['id']}"
    mine = {"theme": "cinema", "color": "#224466", "font": "perso", "format": "carre", "badge": "droite", "beat": True}
    assert client.put(f"/api/v1/projects/{pid}/my-look", json={**mine, "format": "rond"}).status_code == 422
    p = ok(client.put(f"/api/v1/projects/{pid}/my-look", json=mine))
    assert {k: p["my_look"][k] for k in mine} == mine
    vids = ok(client.post(vurl, json={**body, "theme": "mien", "remember": True}), 201)["videos"]
    assert all({k: x["look"][k] for k in mine} == mine for x in vids)
    assert all(x["scenario"]["style"] == "neon" for x in vids)      # style connu d'Android, le plus proche
    assert next(x for x in ok(client.get("/api/v1/projects")) if x["id"] == pid)["video_theme"] == "mien"
    assert client.patch(f"/api/v1/projects/{pid}", json={"video_theme": "x"}).status_code == 422
    ok(client.put(f"{one}/look", json=mine))

    # Le moteur reçoit la police ; le tempo du morceau cale les scènes.
    seen = []

    async def job(request, *_a):
        seen.append(request)
        raise runner.JobError("arrêt du test")

    async def work():
        await runner.render_one(app, await runner.claim(app.state.pool))

    async def sql(q, *args):
        async with app.state.pool.connection() as conn:
            cur = await conn.execute(q, args)
            row = await cur.fetchone() if cur.description else None
            await conn.commit()
            return row

    token = "tempo"
    mu.path_for(app.state.settings.data_dir, token).parent.mkdir(parents=True, exist_ok=True)
    mu.path_for(app.state.settings.data_dir, token).write_bytes(b"son")
    t = client.portal.call(sql, "INSERT INTO music(token, title, license, mood, duration_s, size, bpm) "
                                "VALUES (%s,'Tempo','ai','retro',60,3,100) RETURNING id", token)
    v = ok(client.put(f"{one}/music", json={"music_id": t["id"], "start": 1.3}))
    assert v["music"]["bpm"] == 100
    monkeypatch.setattr(runner, "run_job", job)
    ok(client.post(f"{one}/render"), 202)
    assert client.delete(url).status_code == 409      # police utilisée par une vidéo en file
    client.portal.call(work)
    req = seen[0]
    assert req["look"]["font_file"].endswith(".woff2") and Path(req["look"]["font_dir"]).name == "fonts"
    beat = 0.6
    ends = [sum(x["duration"] for x in req["scenario"]["scenes"][:i + 1]) for i in range(len(req["scenario"]["scenes"]))]
    assert all(abs((e + 1.3) / beat - round((e + 1.3) / beat)) < 0.01 for e in ends)
    kept = next(x for x in ok(client.get(f"/api/v1/projects/{pid}/videos")) if x["id"] == v["id"])
    assert kept["scenario"]["scenes"] != req["scenario"]["scenes"]      # le scénario enregistré reste tel quel

    # Police supprimée : Mon thème reprend la police de son thème, la vidéo le signale à la fabrication.
    p = ok(client.delete(url))
    assert p["font_token"] is None and p["my_look"]["font"] == "" and not list(Path(root).glob("*"))
    assert client.get(url).status_code == 404
    assert "police" in client.post(f"{one}/render").json()["detail"]
    cookies = dict(client.cookies)
    client.cookies.clear()
    assert client.get(url).status_code == 401 and client.post(url).status_code == 401
    client.cookies.update(cookies)
    p = ok(client.delete(f"/api/v1/projects/{pid}/my-look"))
    assert p["my_look"] is None and p["video_theme"] == ""
