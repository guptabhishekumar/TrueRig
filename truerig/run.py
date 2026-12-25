"""Check whole recordings and sum up a delivery."""
import numpy as np

from scipy.spatial.transform import Rotation as R

from .audit import FLOOR_DEG, FLOOR_MM, Limits, Shot, _place, check_camera, judge, likely_cause, probe_points
from .geometry import inverse, pose_gap, small_motion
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
    res["verdict"] = _worst([c["verdict"] for c in out])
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


def _log(A, B):
    """Small motion that takes B to A, as rotation vector and shift."""
    D = A @ inverse(B)
    return np.r_[R.from_matrix(D[:3, :3]).as_rotvec(), D[:3, 3]]


def pool_rigs(recs, results, limits=Limits()):
    """Recordings that claim the same calibration for the same camera are one rig. Together they give a sharper answer,
    and they show whether the camera was moved between them. Unsure recordings of a steady rig take the rig's answer."""
    groups = {}
    for i, (rec, res) in enumerate(zip(recs, results)):
        for j, (cam, c) in enumerate(zip(rec.cameras, res["cameras"])):
            if cam.logged is not None and "found" in c and not c.get("doubts"):
                groups.setdefault((cam.name, cam.carried, np.round(cam.logged, 5).tobytes()), []).append((i, j))
    out = []
    floor = np.diag([np.radians(FLOOR_DEG) ** 2 / 3] * 3 + [(FLOOR_MM / 1e3) ** 2 / 3] * 3)
    for (name, on_arm, _), at in groups.items():
        if len(at) < 3:
            continue
        cam = recs[at[0][0]].cameras[at[0][1]]
        found = [inverse(np.array(results[i]["cameras"][j]["found"]["pose"])) for i, j in at]
        W = [np.linalg.inv(np.array(results[i]["cameras"][j]["found"]["cov"]) + floor + 1e-12 * np.eye(6)) for i, j in at]
        M = found[int(np.argmax([np.trace(w) for w in W]))]
        for _ in range(10):  # weighted mean on the space of poses, with far answers held back
            e = [_log(A, M) for A in found]
            c2 = np.array([v @ w @ v for v, w in zip(e, W)])
            u = 1 / np.maximum(1, np.sqrt(c2 / 12.6))
            H = sum(k * w for k, w in zip(u, W))
            d = np.linalg.solve(H, sum(k * w @ v for k, w, v in zip(u, W, e)))
            M = small_motion(d[:3], d[3:]) @ M
            if np.abs(d).max() < 1e-7:
                break
        apart = [int(at[k][0]) for k in range(len(at)) if c2[k] > 22.5]  # 1 in 1000 for six numbers
        grow = max(1.0, float(np.median(c2)) / 5.35)
        cov = np.linalg.inv(H) * grow + floor / 4  # part of the floor may be common to all of them
        P = np.concatenate([probe_points(recs[i].robot, on_arm, np.linspace(recs[i].robot.t[0], recs[i].robot.t[-1], 6)) for i, _ in at])
        rng = np.random.default_rng(0)
        base = _place(M, P)
        dx = rng.multivariate_normal(np.zeros(6), cov, 200)
        half = float(np.quantile([np.sqrt((np.linalg.norm(_place(small_motion(v[:3], v[3:]) @ M, P) - base, axis=1) ** 2).mean()) for v in dx], .95) * 1e3)
        off = float(np.sqrt((np.linalg.norm(_place(cam.logged, P) - base, axis=1) ** 2).mean()) * 1e3)
        gap = pose_gap(inverse(cam.logged), inverse(M))
        steady = len(apart) <= len(at) // 4
        v = judge(off, half, limits.place_mm) if steady else "unsure"
        rig = dict(camera=name, recordings=[int(i) for i, _ in at], off_mm=round(off, 1), half_mm=round(half, 1), camera_mm=round(gap[0], 1), turn_deg=round(gap[1], 2),
                   pose=inverse(M).round(6).tolist(), steady=steady, apart=apart, verdict=v)
        if v == "fail":
            rig["cause"] = likely_cause(cam.logged, M)
        out.append(rig)
        if v == "unsure":
            continue
        for i, j in at:
            c = results[i]["cameras"][j]
            if i not in apart and c["place"]["verdict"] == "unsure":
                c["place"].update(verdict=v, settled_by=len(at), rig_off_mm=rig["off_mm"], rig_half_mm=rig["half_mm"])
                c["verdict"] = _worst([c["clock"]["verdict"], v])
                if v == "fail" and rig["cause"]:
                    c["cause"] = rig["cause"]
    for r in results:
        r["verdict"] = _worst([c["verdict"] for c in r["cameras"]])
    return out


def _worst(v):
    return "fail" if "fail" in v else "unsure" if "unsure" in v or not v else "pass"
