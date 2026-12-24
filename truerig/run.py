"""Check whole recordings and sum up a delivery."""
import numpy as np

from .audit import Limits, Shot, check_camera, judge
from .robots import carried
from .solver import Data
from .tracks import read_tracks


def shot_from(rec, cam, tr):
    n = min(tr["frames"], len(cam.times))
    ok = tr["fi"] < n
    fi, tid, uv = tr["fi"][ok], tr["tid"][ok], tr["uv"][ok]
    _, tid = np.unique(tid, return_inverse=True) if len(tid) else (None, tid)
    notes = list(cam.notes)
    if len(cam.times) < 100000 and abs(tr["frames"] - len(cam.times)) > 1:
        notes.append(f"The video has {tr['frames']} frames but the log lists {len(cam.times)}.")
    motion = (lambda t, z=None: carried(rec.robot.at(t, z))) if cam.carried else rec.robot.at
    d = Data(motion, np.asarray(cam.times[:n], float), fi, tid, uv, tr["height"], cam.carried)
    return Shot(cam.name, d, rec.robot, cam.carried, cam.logged, cam.focal, cam.centre, tr["width"], tr["height"], notes)


def check_recording(rec, limits=Limits(), progress=None, tracks=None, use_log=True):
    out, n = [], len(rec.cameras)
    for i, cam in enumerate(rec.cameras):
        say = (lambda k, tot, i=i: progress((i + 0.6 * k / max(tot, 1)) / n, f"Watching {cam.name}")) if progress else None
        try:
            tr = tracks[cam.name] if tracks else read_tracks(cam.video, cam.carried, crop=cam.crop, start=cam.start,
                                                              max_frames=len(cam.times) if len(cam.times) < 100000 else None, progress=say)
            if progress:
                progress((i + 0.65) / n, f"Solving {cam.name}")
            others = [(c.name, c.logged) for c in rec.cameras if c is not cam and c.logged is not None and c.carried == cam.carried]
            out.append(dict(check_camera(shot_from(rec, cam, tr), limits, others, use_log=use_log), frames=tr["frames"], width=tr["width"], height=tr["height"]))
        except ValueError as e:
            out.append(dict(camera=cam.name, mounted="on the arm" if cam.carried else "fixed", verdict="unsure", why=str(e), notes=list(cam.notes)))
    res = dict(name=rec.name, seconds=round(rec.seconds, 1), notes=list(rec.notes), cameras=out, clock=common_clock(out, limits))
    v = [c["verdict"] for c in out]
    res["verdict"] = "fail" if "fail" in v else "unsure" if "unsure" in v or not v else "pass"
    return res


def common_clock(cams, limits):
    """When cameras agree on one offset it is the log's fault; when they differ, a camera's."""
    c = [(x["clock"]["offset_ms"], x["clock"]["half_ms"]) for x in cams if x.get("clock") and x["clock"]["verdict"] != "unsure"]
    if not c:
        return None
    v, h = np.array(c).T
    w = 1 / (h / 1.96) ** 2
    m = float((v * w).sum() / w.sum())
    chi = float((((v - m) ** 2) * w).sum() / max(len(v) - 1, 1))
    half = float(1.96 * np.sqrt(max(chi, 1) / w.sum()))
    return dict(offset_ms=round(m, 1), half_ms=round(half, 1), cameras=len(c), shared=bool(len(c) > 1 and np.ptp(v) < 2 * np.hypot(h.max(), h.max())),
                verdict=judge(abs(m), half, limits.clock_ms))


def summary(results):
    """One delivery, counted by episodes and hours."""
    cams = [c for r in results for c in r["cameras"]]
    hours = lambda v: round(sum(r["seconds"] for r in results if r["verdict"] == v) / 3600, 4)
    clocks = [r["clock"]["offset_ms"] for r in results if r.get("clock")]
    causes = {}
    for c in cams:
        if c.get("cause"):
            causes[c["cause"]["key"]] = causes.get(c["cause"]["key"], 0) + 1
    count = {v: sum(r["verdict"] == v for r in results) for v in ("pass", "fail", "unsure")}
    return dict(episodes=len(results), cameras=len(cams), **count, hours={v: hours(v) for v in ("pass", "fail", "unsure")},
                clock_ms=round(float(np.median(clocks)), 1) if clocks else None, causes=causes)
