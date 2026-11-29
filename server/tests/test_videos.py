"""Vidéos promo : scénarios, API, file d'attente et vrai rendu (Chromium + ffmpeg, dans un processus séparé)."""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from test_api import URL, client, login, ok, png_bytes, project  # noqa: F401 - fixtures partagées
from tamtam import ai, media as media_mod
from tamtam.video import clips, director, music as mu, render, runner, scenario as sc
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
    reply, calls = {"videos": [good, {**good, "style": "inconnu"}], "note": "Il manque un logo."}, []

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
        ok(client.put("/api/v1/admin/ai", json={**settings, "daily_limit": 0}))
        assert client.post(url, json=body).status_code == 429 and len(calls) == 1
    finally:
        ok(client.put("/api/v1/admin/ai", json={**settings, "api_key": ""}))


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
    vids = ok(client.post(url, json=body), 201)["videos"]
    assert len(vids) == 3 and all(v["status"] == "draft" for v in vids)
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
