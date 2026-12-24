import io
import json
import time
import zipfile

import numpy as np
import pytest

from truerig import fix, records, run
from truerig.audit import Limits
from truerig.seal import Sealer, verify


@pytest.fixture(scope="session")
def checked(folder):
    rec = records.read_any(folder)[0]
    return rec, run.check_recording(rec)


def test_real_pixels_end_to_end(checked):
    rec, r = checked
    c = r["cameras"][0]
    assert c["verdict"] == "fail" and abs(c["clock"]["offset_ms"] - 60) < 6
    assert abs(c["place"]["camera_mm"] - 120) < 15
    assert c["place"]["unseen_error_px"]["found"] < c["place"]["unseen_error_px"]["logged"]


def test_corrections_put_it_right(checked, folder):
    rec, r = checked
    k = fix.corrections(rec, r)["cameras"]["front"]
    rig = json.loads((folder / "rig.json").read_text())
    true = np.array(rig["cameras"]["front"]["pose"]["matrix"])[:3, 3] - [.12, 0, 0]
    miss = np.linalg.norm(np.array(k["xyz"]) - true) * 1e3
    assert miss < k["sure_to"]["camera_mm"] < 60  # the stated range must hold
    rows = fix.aligned_csv(rec, rec.cameras[0], r["cameras"][0]).splitlines()
    assert rows[0].startswith("frame,robot_time,q1") and len(rows) == r["cameras"][0]["frames"] + 1
    names = zipfile.ZipFile(io.BytesIO(fix.bundle([rec], [r]))).namelist()
    assert "corrections.json" in names and any(n.startswith("aligned/") for n in names)


def test_summary_counts(checked):
    s = run.summary([checked[1]])
    assert s["episodes"] == 1 and s["fail"] == 1 and s["pass"] == 0


def lerobot(folder, d, v3):
    import csv
    import shutil

    import pyarrow as pa
    import pyarrow.parquet as pq
    rows = list(csv.DictReader(open(folder / "log.csv")))
    t = np.array([float(r["t"]) for r in rows])
    q = np.degrees([[float(r[f"q{i + 1}"]) for i in range(7)] for r in rows])
    n = len(t)
    if v3:
        ep = [dict(episode_index=0, length=n, **{"data/chunk_index": 0, "data/file_index": 0, "videos/cam/chunk_index": 0, "videos/cam/file_index": 0, "videos/cam/from_timestamp": 0.0})]
        paths = dict(data_path="data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet", video_path="videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4")
        data, vid = "data/chunk-000/file-000.parquet", "videos/cam/chunk-000/file-000.mp4"
        (d / "meta/episodes/chunk-000").mkdir(parents=True)
        pq.write_table(pa.Table.from_pylist(ep), d / "meta/episodes/chunk-000/file-000.parquet")
    else:
        paths = dict(data_path="data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet", video_path="videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4")
        data, vid = "data/chunk-000/episode_000000.parquet", "videos/chunk-000/cam/episode_000000.mp4"
        (d / "meta").mkdir(parents=True)
        (d / "meta/episodes.jsonl").write_text(json.dumps(dict(episode_index=0, length=n)))
    (d / "meta/info.json").write_text(json.dumps(dict(codebase_version="v3.0" if v3 else "v2.1", fps=15, chunks_size=1000, **paths)))
    for p in (data, vid):
        (d / p).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"episode_index": [0] * n, "timestamp": t, "observation.state": q.tolist()}), d / data)
    shutil.copy(folder / "front.mp4", d / vid)
    (d / "rig.json").write_text(json.dumps(dict(robot="panda", joint_units="degrees", cameras={"cam": dict(focal=264)})))


@pytest.mark.parametrize("v3", [False, True])
def test_lerobot_layouts(folder, tmp_path, v3):
    lerobot(folder, tmp_path, v3)
    rec = records.read_any(tmp_path)[0]
    r = run.check_recording(rec)["cameras"][0]
    assert abs(r["clock"]["offset_ms"] - 60) < 6 and "place" not in r


@pytest.mark.parametrize("edit,word", [(lambda r: r.pop("cameras"), "cameras"), (lambda r: r.pop("robot"), "robot or urdf"),
                                       (lambda r: r["cameras"]["front"].update(video="../../etc/passwd"), "outside"),
                                       (lambda r: r["cameras"]["front"].update(video="gone.mp4"), "missing"),
                                       (lambda r: r["cameras"]["front"]["pose"].update(convention="x"), "convention"),
                                       (lambda r: r["cameras"]["front"]["pose"].update(matrix=[2] * 16), "rigid")])
def test_plain_words_for_bad_input(folder, tmp_path, edit, word):
    import shutil
    d = tmp_path / "x"
    shutil.copytree(folder, d)
    rig = json.loads((d / "rig.json").read_text())
    edit(rig)
    (d / "rig.json").write_text(json.dumps(rig))
    with pytest.raises(records.BadRecording, match=word):
        records.read_any(d)


def test_seal(tmp_path):
    s = Sealer(tmp_path)
    c = s.seal(dict(a=1, name="é"))
    assert verify(c, [s.public]) and Sealer(tmp_path).public == s.public
    c["body"]["a"] = 2
    assert not verify(c, [s.public]) and not verify({}, [s.public])
    assert not verify(Sealer(tmp_path / "other").seal(dict(a=1)), [s.public])


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    import os
    os.environ.update(TRUERIG_HOME=str(tmp_path_factory.mktemp("home")), TRUERIG_KEYS="one:KEYONE,two:KEYTWO", TRUERIG_WORKERS="1", TRUERIG_MAX_MB="50")
    from fastapi.testclient import TestClient

    from truerig.server import app
    with TestClient(app) as c:
        yield c


ONE, TWO = {"x-key": "KEYONE"}, {"x-key": "KEYTWO"}


def zipped(folder, extra=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for f in folder.iterdir():
            z.write(f, f"delivery/{f.name}")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return b.getvalue()


def wait(c, cid, h):
    for _ in range(240):
        s = c.get(f"/api/checks/{cid}", headers=h).json()
        if s["status"] in ("done", "failed"):
            return s
        time.sleep(.5)
    raise AssertionError("too slow")


def test_server_whole_path(client, folder):
    r = client.post("/api/checks", headers=ONE, files={"file": ("../bench.zip", zipped(folder))}, data=dict(clock_ms=10, place_mm=20))
    assert r.status_code == 202 and r.json()["name"] == "bench.zip"
    cid = r.json()["id"]
    assert client.delete(f"/api/checks/{cid}", headers=ONE).status_code in (409, 204)
    s = wait(client, cid, ONE)
    assert s["status"] == "done", s
    u = f"/api/checks/{cid}"
    assert client.get(u + "/result", headers=ONE).json()["summary"]["fail"] == 1
    assert client.get(u + "/scene/0", headers=ONE).json()["cameras"][0]["found"]
    assert client.get(u + "/frame/0/0/20.jpg", headers=ONE).content[:2] == b"\xff\xd8"
    assert client.get(u + "/frame/0/0/99999.jpg", headers=ONE).status_code == 404
    assert client.get(u + "/fix.zip", headers=ONE).content[:2] == b"PK"
    cert = client.get(u + "/certificate.json", headers=ONE).json()
    assert client.post("/api/verify", json=cert).json()["genuine"] is True
    cert["body"]["summary"]["fail"] = 0
    assert client.post("/api/verify", json=cert).json() == dict(genuine=False, delivery=None, made=None, summary=None)
    page = client.get(f"/checks/{cid}/report", headers=ONE)
    assert page.status_code == 200 and "Fail" in page.text
    # the other workspace sees nothing
    for path in ("", "/result", "/scene/0", "/frame/0/0/1.jpg", "/fix.zip", "/certificate.json"):
        assert client.get(u + path, headers=TWO).status_code == 404
    assert client.get("/api/checks", headers=TWO).json() == []
    assert client.delete(u, headers=ONE).status_code == 204 and client.get(u, headers=ONE).status_code == 404


def test_server_keys(client):
    client.cookies.clear()
    assert client.get("/api/checks").status_code == 401
    assert client.get("/api/me", headers={"x-key": "nope"}).status_code == 401
    assert client.post("/api/key", data=dict(key="bad")).status_code == 401
    assert client.post("/api/key", data=dict(key="KEYTWO")).status_code == 200
    assert client.get("/api/me").json()["workspace"] == "two"
    client.cookies.clear()


@pytest.mark.parametrize("body,word", [(b"not a zip", "zip"), (None, "outside"), (b"EMPTY", "recognised")])
def test_server_refuses_bad_files(client, folder, body, word):
    if body is None:
        body = zipped(folder, {"../../evil.txt": "x"})
    elif body == b"EMPTY":
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("a/readme.txt", "hello")
        body = b.getvalue()
    cid = client.post("/api/checks", headers=ONE, files={"file": ("a.zip", body)}).json()["id"]
    s = wait(client, cid, ONE)
    assert s["status"] == "failed" and word in s["error"]


def test_server_limits(client):
    assert client.post("/api/checks", headers=ONE, files={"file": ("a.zip", b"0" * (52 << 20))}).status_code == 413
    assert client.post("/api/checks", headers=ONE, files={"file": ("a.zip", b"1")}, data=dict(clock_ms=-1)).status_code == 422
    assert client.get("/api/checks/../../etc", headers=ONE).status_code == 404
