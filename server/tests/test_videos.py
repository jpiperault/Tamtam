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
from tamtam.video import clips, director, render, runner, scenario as sc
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


def _read(p: Path) -> bytes:
    try:
        return p.read_bytes()
    except OSError:
        return b""
