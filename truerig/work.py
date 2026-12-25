"""What a worker process does with one uploaded file."""
import json
import os
import threading
import time
import zipfile
from pathlib import Path

MAX_UNPACKED = 4 * (int(os.environ.get("TRUERIG_MAX_MB", "2048")) << 20)
MAX_EPISODES = int(os.environ.get("TRUERIG_MAX_EPISODES", "200"))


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
    from .run import check_recording, pool_rigs, summary
    from .scene import scene
    from .seal import file_hash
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
        rigs = pool_rigs(recs, res, limits)
        out = dict(summary=summary(res), rigs=rigs, recordings=res, limits=dict(clock_ms=limits.clock_ms, place_mm=limits.place_mm))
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
