"""Turn a fitted camera into plain answers: how far off, how sure, why, and what to write instead."""
from dataclasses import dataclass, field

import numpy as np

from .fit import assign, find_camera, track_rms
from .geometry import inverse, pose_gap, small_motion
from .solver import TAU, Camera, Data, Prior, solve

# Sampling error alone is too optimistic: links bend, corners slide, lenses are not perfect.
# These floors and factors come from the development recordings (see docs/METHOD.md), never from the held-out ones.
INFLATE = 2.5
FLOOR_MM = 4.0
FLOOR_DEG = 0.6
FLOOR_MS = 1.5


@dataclass
class Limits:
    clock_ms: float = 10.0
    place_mm: float = 30.0


@dataclass
class Shot:
    """One camera of one recording."""
    name: str
    data: Data
    robot: object
    carried: bool = False
    logged: np.ndarray = None      # 4x4, base (or hand) point -> camera point, as the log claims
    focal: float = None            # pixels, if known
    centre: tuple = None
    width: int = 1280
    height: int = 720
    notes: list = field(default_factory=list)


def prior_for(shot):
    w, h = shot.width, shot.height
    known = shot.focal is not None
    f = shot.focal if known else 0.5 * w
    c = shot.centre or (w / 2, h / 2)
    k = w / 1280
    return Prior(f, c, sf=(0.03 if shot.carried else 0.02) if known else 0.25, sc=(10 if known else 25) * k, sk=0.01 if known else 0.08,
                 spoint=1.0 if shot.carried else 0.12)


CORNERS = np.array([[0, 0], [1, 1], [1, -1], [-1, 1], [-1, -1]])


def probe_points(robot, on_arm, times, reach=0.15):
    """Points where placement matters: a hand-sized patch at the fingertips, or for a camera on the arm the patch of
    scene under the hand. A patch, not a single point, so that a turned or upside-down picture shows up too."""
    if on_arm:
        P = np.column_stack([CORNERS * 0.08, np.full(5, reach + 0.10)])
        return np.tile(P, (len(times), 1))
    T = robot.tip(times)
    P = np.column_stack([CORNERS * 0.05, np.full(5, reach)])
    return (np.einsum("nij,kj->nki", T[:, :3, :3], P) + T[:, None, :3, 3]).reshape(-1, 3)


def _place(A, P):
    return P @ A[:3, :3].T + A[:3, 3]


def spread(fit, P, n=300, seed=0):
    """95% half-widths of the camera answer, by sampling its covariance."""
    cov = fit["cov"] * INFLATE ** 2
    rng = np.random.default_rng(seed)
    ev, Q = np.linalg.eigh((cov + cov.T) / 2)
    dx = (rng.standard_normal((n, len(ev))) * np.sqrt(np.maximum(ev, 0))) @ Q.T
    cam = fit["cam"]
    base = _place(cam.A, P)
    move, rot, pos = [], [], []
    for d in dx:
        A = small_motion(d[:3], d[3:6]) @ cam.A
        move.append(np.sqrt((np.linalg.norm(_place(A, P) - base, axis=1) ** 2).mean()) * 1e3)
        g = pose_gap(inverse(A), inverse(cam.A))
        pos.append(g[0])
        rot.append(g[1])
    q = lambda v, fl: float(np.hypot(np.quantile(v, 0.95), 1.96 * fl))
    return dict(place_mm=q(move, FLOOR_MM), camera_mm=q(pos, FLOOR_MM), turn_deg=q(rot, FLOOR_DEG),
                clock_ms=float(1.96 * np.hypot(INFLATE * np.sqrt(cov_at(fit, TAU)) * 1e3, FLOOR_MS)))


def cov_at(fit, i):
    return max(fit["cov"][i, i], 0.0)


def judge(value, half, limit):
    """pass / fail / unsure, never a guess"""
    if value + half <= limit:
        return "pass"
    if value - half > limit:
        return "fail"
    return "unsure"


FLIP = np.diag([-1.0, -1, 1, 1])
GL = np.diag([1.0, -1, -1, 1])


def clock_curve(fit, prior, spread_ms=160, step_ms=10):
    """Unseen error against clock offset, camera held at the answer. The dip is the evidence for the offset."""
    d, cam, lab = fit["cloud"], fit["cam"], fit["lab"]
    pick = np.random.default_rng(3).permutation(d.n) < 250
    small, lab = d.subset(pick), lab[pick]
    out = []
    for ms in np.arange(-spread_ms, spread_ms + 1, step_ms):
        s = solve(small, cam.copy(tau=ms / 1e3), lab, prior, iters=5, free=(), covariance=False, scale=2.0)
        out.append([int(ms), round(float(np.median(s["err"])), 3)])
    return out


def ground_height(fit):
    """Height in base coordinates where most of the scene under the hand lies."""
    z = fit["q"][:, 2]
    r = np.median(np.abs(z)) + 1e-6
    z = z[np.abs(z) < 0.8]
    if len(z) < 20 or r > 5:
        return None
    n, e = np.histogram(z, np.arange(-0.8, 0.81, 0.02))
    i = int(n.argmax())
    m = np.abs(z - (e[i] + 0.01)) < 0.03
    return round(float(np.median(z[m])), 4)


def scene_points(fit, most=700):
    """Solved points of the scene with the frames in which each was followed: [x, y, z, first, last]."""
    d, q = fit["cloud"], fit["q"]
    e = track_rms(d, fit["err"])
    a, b = np.full(d.n, 10 ** 9), np.zeros(d.n, int)
    np.minimum.at(a, d.tid, d.fi)
    np.maximum.at(b, d.tid, d.fi)
    ok = np.where((e < 2) & (np.abs(q).max(1) < 3))[0]
    ok = np.random.default_rng(0).permutation(ok)[:most]
    return [[*np.round(q[i], 4).tolist(), int(a[i]), int(b[i])] for i in ok]


def likely_cause(logged, found, others=()):
    """Common bookkeeping slips. Each is tested, not guessed: undo it and see whether the log then agrees."""
    raw = pose_gap(inverse(logged), inverse(found))
    if raw[0] < 25 and raw[1] < 2.5:
        return None
    tests = [("upside_down", "The picture is upside down compared with its calibration.", FLIP @ logged),
             ("inverted", "The camera pose was saved the wrong way round (base to camera instead of camera to base).", inverse(logged)),
             ("axes", "The pose uses the graphics axis convention (y up, looking along minus z), not the camera one.", GL @ logged),
             ("millimetres", "The position was saved in millimetres but read as metres.", _scaled(logged, 1e-3)),
             ("metres", "The position was saved in metres but read as millimetres.", _scaled(logged, 1e3))]
    tests += [("swapped", f"This pose belongs to another camera ({n}).", A) for n, A in others]
    best = None
    for key, text, A in tests:
        g = pose_gap(inverse(A), inverse(found))
        s = g[0] / 25 + g[1] / 2.5
        if g[0] < 80 and g[1] < 8 and s < 0.35 * (raw[0] / 25 + raw[1] / 2.5) and (best is None or s < best[0]):
            best = (s, dict(key=key, text=text, left_mm=round(g[0], 1), left_deg=round(g[1], 2)))
    if best:
        return best[1]
    return dict(key="moved", text="The camera or the robot base was moved after calibration, or the calibration run went wrong.") if raw[0] > 25 or raw[1] > 2.5 else None


def _scaled(A, s):
    C = inverse(A)
    C[:3, 3] *= s
    return inverse(C)


def check_camera(shot, limits=Limits(), others=(), seed=0, use_log=True):
    """The whole test for one camera. Returns a plain dict, ready for JSON."""
    d, pr = shot.data, prior_for(shot)
    out = dict(camera=shot.name, mounted="on the arm" if shot.carried else "fixed", tracks=int(d.n), notes=list(shot.notes))

    def unsure(why):
        out.update(verdict="unsure", why=why)
        return out
    if d.n < 60:
        return unsure("Too few moving points in the picture to measure anything.")
    rng = np.random.default_rng(seed + 11)
    use = rng.random(d.n) > 0.2
    fit = find_camera(d, pr, shot.logged if use_log else None, seed=seed, use=use, free=("pose", "f", "c", "tau", "rho") + (() if shot.focal else ("k1",)))
    if fit is None:
        return unsure("The arm turned too little to locate the camera.")
    cam = fit["cam"]
    k = np.linspace(0, len(d.times) - 1, 25).astype(int)
    P = probe_points(shot.robot, shot.carried, d.times[k] + cam.tau)
    half = spread(fit, P)
    test = d.subset(~use, 3)
    E1, lab, _ = assign(test, cam, pr)
    e1 = E1.min(0)
    share = float((e1 < 2.5).mean())
    out.update(
        found=dict(pose=inverse(cam.A).round(6).tolist(), focal=round(cam.f, 1), centre=cam.c.round(1).tolist(), lens=round(cam.k1, 4),
                   readout_ms=round(cam.rho * 1e3, 1), cov=(fit["cov"][:6, :6] * INFLATE ** 2).tolist()),
        clock=dict(offset_ms=round(cam.tau * 1e3, 1), half_ms=round(half["clock_ms"], 1)),
        half=dict(camera_mm=round(half["camera_mm"], 1), turn_deg=round(half["turn_deg"], 2), place_mm=round(half["place_mm"], 1)),
        used=int(fit["keep"].sum()), agree=round(share, 3), by_part=np.bincount(fit["lab"], minlength=len(E1)).tolist())

    out["clock"]["curve"] = clock_curve(fit, pr)
    if shot.carried:
        out["found"]["ground"] = ground_height(fit)
        out["found"]["points"] = scene_points(fit)

    doubt = refuse(signs(fit, pr, share), shot.carried)
    out["doubts"] = doubt
    ct = judge(abs(out["clock"]["offset_ms"]), half["clock_ms"], limits.clock_ms)
    out["clock"]["verdict"] = "unsure" if doubt else ct
    if shot.logged is not None:
        L = np.asarray(shot.logged, float)
        gap = pose_gap(inverse(L), inverse(cam.A))
        Y1, Y0 = _place(cam.A, P), _place(L, P)
        mm = np.linalg.norm(Y1 - Y0, axis=1) * 1e3
        front = Y0[:, 2] > 0.05
        px = np.linalg.norm(cam.project(Y1) - cam.project(Y0), axis=1)[front]
        lg = Camera(L, pr.f, pr.c, pr.k1, 0, pr.rho)
        E0, _, _ = assign(test, lg, pr)
        place = float(np.sqrt((mm ** 2).mean()))
        # agreement is asked only of points that at least one of the two cameras can explain
        fair = np.minimum(e1, E0.min(0)) < 2.5
        out["place"] = dict(off_mm=round(place, 1), off_px=round(float(np.median(px)), 1) if len(px) else None,
                            camera_mm=round(gap[0], 1), turn_deg=round(gap[1], 2), verdict="unsure" if doubt else judge(place, half["place_mm"], limits.place_mm),
                            unseen_error_px=dict(logged=_mid(E0.min(0)[fair]), found=_mid(e1[fair])))
        if not doubt and (out["place"]["verdict"] == "fail" or gap[1] > 20):
            out["cause"] = likely_cause(L, cam.A, others)
    parts = [out["clock"]["verdict"]] + ([out["place"]["verdict"]] if "place" in out else [])
    out["verdict"] = "fail" if "fail" in parts else "unsure" if "unsure" in parts else "pass"
    if doubt:
        out["why"] = doubt[0]
    return out


def _mid(v):
    return round(float(np.median(np.minimum(v, 99))), 2) if len(v) else None


def signs(fit, prior, share):
    """The figures that decide whether an answer is given at all."""
    cam, v = fit["cam"], np.maximum(np.diag(fit["cov"]), 0)
    return dict(points=int(fit["keep"].sum()), share=share, lens=float(abs(np.log(cam.f / prior.f)) / prior.sf), centre=float(np.abs((cam.c - prior.c) / prior.sc).max()),
                mm=float(np.sqrt(v[3:6].sum()) * 1e3), deg=float(np.degrees(np.sqrt(v[:3].sum()))), ms=float(np.sqrt(v[TAU]) * 1e3))


def refuse(s, carried):
    """Reasons to give no answer. Limits were set on six labs and then frozen before the other six were opened."""
    why = []
    if s["points"] < 100:
        why.append("Too few points ride on the arm to be sure." if not carried else "Too little of the scene could be followed.")
    if s["share"] < (0.05 if carried else 0.20):
        why.append("Most of what moves in the picture is not the arm." if not carried else "The scene moves on its own, or is too plain to follow.")
    if s["lens"] > 2.5 or s["centre"] > 3.5:
        why.append("The picture only fits with an unlikely lens, so the answer is not trusted.")
    if s["mm"] > (15 if carried else 10) or s["deg"] > 1.0:
        why.append("The arm turned too little to locate the camera.")
    if s["ms"] > 3:
        why.append("The arm moved too evenly to time the video.")
    return why
