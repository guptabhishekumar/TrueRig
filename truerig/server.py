"""Web app and API. Files stay on this machine; nothing is sent anywhere."""
import json
import os
import re
import secrets
import shutil
import threading
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .audit import Limits
from .seal import Sealer, file_hash, verify

HOME = Path(os.environ.get("TRUERIG_HOME", Path.home() / ".truerig"))
WEB = Path(__file__).resolve().parent.parent / "web"
MAX_UPLOAD = int(os.environ.get("TRUERIG_MAX_MB", "2048")) << 20
MAX_UNPACKED = 4 * MAX_UPLOAD
MAX_EPISODES = int(os.environ.get("TRUERIG_MAX_EPISODES", "200"))
KEEP_DAYS = float(os.environ.get("TRUERIG_KEEP_DAYS", "14"))
WORKERS = int(os.environ.get("TRUERIG_WORKERS", "2"))
ID = re.compile(r"^[a-z0-9]{16}$")
pool, sealer, lock = None, None, threading.Lock()


def keys():
    """TRUERIG_KEYS='alpha:LONGKEY,beta:OTHERKEY'. Without it the app serves one local workspace."""
    raw = os.environ.get("TRUERIG_KEYS", "")
    return dict((k.strip(), n.strip()) for n, _, k in (p.partition(":") for p in raw.split(",")) if k.strip())


def workspace(request: Request):
    ks = keys()
    if not ks:
        return "local"
    given = request.headers.get("x-key") or request.cookies.get("truerig_key") or ""
    for k, name in ks.items():
        if secrets.compare_digest(k.encode(), given.encode()):
            return name
    raise HTTPException(401, "Enter your workspace key.")


def write_state(folder, **kw):
    f = Path(folder) / "state.json"
    s = json.loads(f.read_text()) if f.exists() else {}
    s.update(kw)
    tmp = f.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(s))
    tmp.replace(f)
    return s


def unpack(src, dst):
    """Unzip without trusting it: no paths outside, no links, no bombs."""
    dst = Path(dst).resolve()
    total = 0
    with zipfile.ZipFile(src) as z:
        infos = z.infolist()
        if len(infos) > 20000:
            raise ValueError("the zip holds too many files")
        for i in infos:
            if i.is_dir():
                continue
            if (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("the zip holds links")
            out = (dst / i.filename).resolve()
            if dst not in out.parents:
                raise ValueError("the zip holds paths outside its folder")
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as a, open(out, "wb") as b:
                while chunk := a.read(1 << 20):
                    total += len(chunk)
                    if total > MAX_UNPACKED:
                        raise ValueError("the zip is too large once opened")
                    b.write(chunk)


def data_root(folder):
    """The folder people zipped often sits one level down."""
    p = Path(folder)
    while True:
        kids = [k for k in p.iterdir() if not k.name.startswith((".", "__MACOSX"))]
        marks = {"trajectory.h5", "rig.json", "meta"}
        if len(kids) == 1 and kids[0].is_dir() and kids[0].name not in marks:
            p = kids[0]
        else:
            return p


def job(folder, limits):
    """Runs in a worker process."""
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    import cv2
    cv2.setNumThreads(1)
    from .fix import bundle
    from .records import BadRecording, read_any
    from .run import check_recording, summary
    from .scene import scene
    folder = Path(folder)
    try:
        write_state(folder, status="running", progress=0.01, doing="Opening the files")
        (folder / "in").mkdir(exist_ok=True)
        unpack(folder / "upload.zip", folder / "in")
        root = data_root(folder / "in")
        recs = read_any(root)
        if len(recs) > MAX_EPISODES:
            raise BadRecording(f"this file holds {len(recs)} episodes; the limit is {MAX_EPISODES} per check")
        res, hashes = [], []
        last = [0.0]
        for i, r in enumerate(recs):
            def say(x, text, i=i):
                if time.time() - last[0] > 0.7:
                    last[0] = time.time()
                    write_state(folder, progress=round((i + x) / len(recs), 3), doing=f"{text} ({i + 1} of {len(recs)})" if len(recs) > 1 else text)
            x = check_recording(r, limits, say)
            res.append(x)
            hashes.append({c.name: file_hash(c.video) for c in r.cameras})
            (folder / f"scene{i}.json").write_text(json.dumps(scene(r, x)))
            (folder / f"video{i}.json").write_text(json.dumps([dict(path=str(c.video), crop=c.crop, start=c.start) for c in r.cameras]))
            write_state(folder, partial=[dict(name=y["name"], verdict=y["verdict"]) for y in res])
        out = dict(summary=summary(res), recordings=res, limits=dict(clock_ms=limits.clock_ms, place_mm=limits.place_mm))
        (folder / "result.json").write_text(json.dumps(out))
        (folder / "hashes.json").write_text(json.dumps(hashes))
        (folder / "fix.zip").write_bytes(bundle(recs, res))
        write_state(folder, status="done", progress=1, doing="")
    except (BadRecording, ValueError, zipfile.BadZipFile) as e:
        write_state(folder, status="failed", error=str(e) if not isinstance(e, zipfile.BadZipFile) else "this is not a zip file")
    except Exception as e:  # keep the reason for the log, show a plain line
        write_state(folder, status="failed", error="something went wrong while checking this file", detail=repr(e)[:500])
    finally:
        (folder / "upload.zip").unlink(missing_ok=True)


def sweep():
    for d in (HOME / "checks").glob("*/*"):
        f = d / "state.json"
        if f.exists() and time.time() - f.stat().st_mtime > KEEP_DAYS * 86400:
            shutil.rmtree(d, ignore_errors=True)


@asynccontextmanager
async def lifespan(app):
    global pool, sealer
    HOME.mkdir(parents=True, exist_ok=True)
    sealer = Sealer(HOME)
    sweep()
    for f in (HOME / "checks").glob("*/*/state.json"):
        if json.loads(f.read_text()).get("status") in ("queued", "running"):
            write_state(f.parent, status="failed", error="the server restarted during this check; please send it again")
    pool = ProcessPoolExecutor(WORKERS)
    yield
    pool.shutdown(cancel_futures=True)


app = FastAPI(title="TrueRig", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)


@app.middleware("http")
async def guard(request, call_next):
    n = request.headers.get("content-length")
    if n and n.isdigit() and int(n) > MAX_UPLOAD + (1 << 20):
        return JSONResponse(dict(detail=f"The limit is {MAX_UPLOAD >> 20} MB per file."), 413)
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["X-Frame-Options"] = "DENY"
    if not request.url.path.startswith("/api/docs"):
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    return r


def find(ws, cid):
    if not ID.match(cid):
        raise HTTPException(404, "No such check.")
    d = HOME / "checks" / ws / cid
    if not (d / "state.json").exists():
        raise HTTPException(404, "No such check.")
    return d


def done(ws, cid):
    d = find(ws, cid)
    if not (d / "result.json").exists():
        raise HTTPException(409, "This check has not finished.")
    return d


@app.get("/api/me")
def me(ws=Depends(workspace)):
    return dict(workspace=ws, version=__version__, max_mb=MAX_UPLOAD >> 20, keep_days=KEEP_DAYS)


@app.post("/api/key")
def enter_key(request: Request, key: str = Form(...)):
    if key not in keys():
        time.sleep(0.5)
        raise HTTPException(401, "That key is not known.")
    r = JSONResponse(dict(ok=True))
    r.set_cookie("truerig_key", key, httponly=True, samesite="strict", secure=request.url.scheme == "https", max_age=30 * 86400)
    return r


@app.post("/api/checks", status_code=202)
def start(file: UploadFile = File(...), clock_ms: float = Form(10), place_mm: float = Form(20), ws=Depends(workspace)):
    if not (0.5 <= clock_ms <= 1000 and 1 <= place_mm <= 1000):
        raise HTTPException(422, "Limits must be between 0.5 and 1000 ms, and 1 and 1000 mm.")
    cid = secrets.token_hex(8)
    d = HOME / "checks" / ws / cid
    d.mkdir(parents=True)
    size = 0
    try:
        with open(d / "upload.zip", "wb") as f:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, f"The limit is {MAX_UPLOAD >> 20} MB per file.")
                f.write(chunk)
    except HTTPException:
        shutil.rmtree(d, ignore_errors=True)
        raise
    name = re.sub(r"[^\w .()+-]", "_", Path(file.filename or "recording.zip").name)[:80]
    s = write_state(d, id=cid, name=name, status="queued", progress=0, doing="Waiting for a free slot", created=time.time(), mb=round(size / 1e6, 1))
    pool.submit(job, str(d), Limits(clock_ms, place_mm))
    return s


@app.get("/api/checks")
def listing(ws=Depends(workspace)):
    out = [json.loads(f.read_text()) for f in (HOME / "checks" / ws).glob("*/state.json")]
    for s in out:
        s.pop("detail", None)
        f = HOME / "checks" / ws / s["id"] / "result.json"
        if f.exists():
            s["summary"] = json.loads(f.read_text())["summary"]
    return sorted(out, key=lambda s: -s["created"])


@app.get("/api/checks/{cid}")
def status(cid: str, ws=Depends(workspace)):
    s = json.loads((find(ws, cid) / "state.json").read_text())
    s.pop("detail", None)
    return s


@app.delete("/api/checks/{cid}", status_code=204)
def remove(cid: str, ws=Depends(workspace)):
    d = find(ws, cid)
    if json.loads((d / "state.json").read_text())["status"] in ("queued", "running"):
        raise HTTPException(409, "Wait for this check to finish, then delete it.")
    shutil.rmtree(d)
    return Response(status_code=204)


@app.get("/api/checks/{cid}/result")
def result(cid: str, ws=Depends(workspace)):
    return FileResponse(done(ws, cid) / "result.json", media_type="application/json")


@app.get("/api/checks/{cid}/scene/{rec}")
def scene_of(cid: str, rec: int, ws=Depends(workspace)):
    f = done(ws, cid) / f"scene{rec}.json"
    if not f.exists():
        raise HTTPException(404, "No such recording.")
    return FileResponse(f, media_type="application/json")


@app.get("/api/checks/{cid}/frame/{rec}/{cam}/{k}.jpg")
def frame(cid: str, rec: int, cam: int, k: int, ws=Depends(workspace)):
    import cv2
    d = done(ws, cid)
    f = d / f"video{rec}.json"
    vids = json.loads(f.read_text()) if f.exists() else []
    if not (0 <= cam < len(vids)) or k < 0:
        raise HTTPException(404, "No such frame.")
    cache = d / "frames" / f"{rec}_{cam}_{k}.jpg"
    if not cache.exists():
        v = vids[cam]
        with lock:
            cap = cv2.VideoCapture(v["path"])
            cap.set(cv2.CAP_PROP_POS_FRAMES, v["start"] + k)
            ok, im = cap.read()
            cap.release()
        if not ok:
            raise HTTPException(404, "No such frame.")
        if v["crop"]:
            w = im.shape[1]
            im = im[:, int(v["crop"][0] * w):int(v["crop"][1] * w)]
        s = 960 / im.shape[1]
        if s < 1:
            im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        cache.parent.mkdir(exist_ok=True)
        cache.write_bytes(cv2.imencode(".jpg", im, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes())
    return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/checks/{cid}/fix.zip")
def fixes(cid: str, ws=Depends(workspace)):
    return FileResponse(done(ws, cid) / "fix.zip", media_type="application/zip", filename=f"truerig-fix-{cid}.zip")


def certificate_of(ws, cid):
    d = done(ws, cid)
    f = d / "certificate.json"
    if not f.exists():
        s, r = json.loads((d / "state.json").read_text()), json.loads((d / "result.json").read_text())
        slim = [dict(name=x["name"], verdict=x["verdict"], seconds=x["seconds"], clock=x["clock"], files=h,
                     cameras=[{k: c[k] for k in ("camera", "verdict", "clock", "place", "half", "cause", "why") if k in c} | ({"clock": {k: v for k, v in c["clock"].items() if k != "curve"}} if "clock" in c else {}) for c in x["cameras"]])
                for x, h in zip(r["recordings"], json.loads((d / "hashes.json").read_text()))]
        body = dict(product="TrueRig", engine=__version__, check=cid, delivery=s["name"], made=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    limits=r["limits"], summary=r["summary"], recordings=slim)
        f.write_text(json.dumps(sealer.seal(body)))
    return json.loads(f.read_text())


@app.get("/api/checks/{cid}/certificate.json")
def certificate(cid: str, ws=Depends(workspace)):
    return JSONResponse(certificate_of(ws, cid), headers={"Content-Disposition": f'attachment; filename="truerig-{cid}.json"'})


@app.get("/checks/{cid}/report", response_class=HTMLResponse)
def report_page(cid: str, ws=Depends(workspace)):
    from .report import page
    return page(certificate_of(ws, cid))


@app.get("/api/public-key")
def public_key():
    return dict(public_key=sealer.public)


@app.post("/api/verify")
async def verify_cert(request: Request):
    raw = await request.body()
    if len(raw) > 5_000_000:
        raise HTTPException(413, "That file is too large to be a certificate.")
    try:
        c = json.loads(raw)
        good = isinstance(c, dict) and verify(c, [sealer.public])
    except ValueError:
        good, c = False, None
    b = c.get("body") if good else None
    return dict(genuine=good, delivery=b and b["delivery"], made=b and b["made"], summary=b and b["summary"])


@app.get("/healthz")
def health():
    return dict(ok=True)


app.mount("/", StaticFiles(directory=WEB, html=True, check_dir=False), name="web")
