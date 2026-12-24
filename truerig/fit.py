"""Find the camera from motion alone, then measure how far the logged calibration is from it."""
import cv2
import numpy as np
from scipy.spatial.transform import Rotation as R

from .geometry import inverse, small_motion
from .solver import Camera, Data, Prior, residuals, solve

STAGES = (12.0, 6.0, 3.5, 2.5, 2.5)


def track_rms(d, err):
    c = np.bincount(d.tid, minlength=d.n)
    r = np.sqrt(np.bincount(d.tid, np.minimum(err, 1e3) ** 2, d.n) / np.maximum(c, 1))
    return np.where(c < 4, 1e3, r)


def assign(d, cam, prior, iters=6, scale=1.5):
    """For every track, the body it rides on best. Returns rms (bodies, tracks), labels, points."""
    mo = d.motion(d.times + cam.tau, cam.zero)
    E, Q = [], []
    for l in range(mo.pose.shape[0]):
        s = solve(d, cam, np.full(d.n, l), prior, iters=iters, scale=scale, free=(), motion=mo, covariance=False)
        E.append(track_rms(d, s["err"]))
        Q.append(s["q"])
    E = np.array(E)
    lab = E.argmin(0)
    return E, lab, np.array(Q)[lab, np.arange(d.n)]


def refine(d, cam, prior, stages=STAGES, free=("pose", "f", "c", "tau", "rho"), max_tracks=600, seed=0, zeros=(), use=None):
    """Alternate between who rides on what and where the camera is, with a tightening gate."""
    rng = np.random.default_rng(seed)
    use = np.ones(d.n, bool) if use is None else use
    thin = d.subset(np.ones(d.n, bool), 3)
    out = None
    for k, gate in enumerate(stages):
        E, lab, q = assign(thin, cam, prior)
        e = np.where(use, E.min(0), 1e3)
        ok = np.where(e < gate)[0]
        if len(ok) < 25:
            ok = np.argsort(e)[:max(30, d.n // 10)]
        pick = np.concatenate([rng.permutation(ok[lab[ok] == l])[:max_tracks // len(E)] for l in range(len(E))]).astype(int)
        keep = np.zeros(d.n, bool)
        keep[pick] = True
        s = solve(thin.subset(keep), cam, lab[keep], prior, q=q[keep], iters=14, scale=max(1.0, gate / 3),
                  free=free if k else ("pose",), zeros=zeros if k >= 2 else (), covariance=k == len(stages) - 1)
        cam = s["cam"]
        out = s
    out.update(keep=keep, lab=lab[keep], cloud=thin.subset(keep))
    return out


def guess_static(d, prior, tries=3, seed=0):
    """Camera pose with no starting guess: pixels that move are near the hand, so P3P + RANSAC on the hand's path."""
    m = d.motion(d.times, None)
    out = []
    n = np.bincount(d.tid, minlength=d.n)
    first = np.unique(d.tid, return_index=True)[1]
    rng = np.random.default_rng(seed)
    K = np.array([[prior.f, 0, prior.c[0]], [0, prior.f, prior.c[1]], [0, 0, 1.0]])
    pick = np.unique(np.concatenate([np.minimum(first + (n * a).astype(int), len(d.tid) - 1) for a in (0, .33, .66, .99)]))
    pick = rng.permutation(pick)[:2500]
    B = m.pose.shape[0]
    for l in range(B - 1, max(B - 1 - tries, -1), -1):
        for off in ((0, 0, 0), (0, 0, .12)):
            P = m.pose[l, d.fi[pick]]
            X = P[:, :3, :3] @ np.array(off, float) + P[:, :3, 3]
            for gate in (90.0, 45.0):
                cv2.setRNGSeed(seed + 1)
                ok, r, t, inl = cv2.solvePnPRansac(X, d.uv[pick], K, None, iterationsCount=1500, reprojectionError=gate, flags=cv2.SOLVEPNP_EPNP)
                if ok and inl is not None and len(inl) > 30:
                    out.append(small_motion(r[:, 0], t[:, 0]))
    return out


def guess_carried(d, prior, seed=0):
    """Camera on the arm: relative turns from epipolar geometry against relative turns of the hand (AX = XB)."""
    m = d.motion(d.times, None).pose[0]  # base seen from hand
    K = np.array([[prior.f, 0, prior.c[0]], [0, prior.f, prior.c[1]], [0, 0, 1.0]])
    by = [np.where(d.fi == k)[0] for k in range(len(d.times))]
    A, Bm = [], []
    for step in (8, 15, 25, 40):
        for k in range(0, len(d.times) - step, max(step // 2, 5)):
            a, b = by[k], by[k + step]
            _, ia, ib = np.intersect1d(d.tid[a], d.tid[b], return_indices=True)
            if len(ia) < 25:
                continue
            Rh = m[k + step, :3, :3] @ m[k, :3, :3].T
            ang = np.linalg.norm(R.from_matrix(Rh).as_rotvec())
            if ang < 0.12:
                continue
            pa, pb = d.uv[a[ia]], d.uv[b[ib]]
            E, inl = cv2.findEssentialMat(pa, pb, K, cv2.RANSAC, 0.999, 1.0)
            if E is None or E.shape != (3, 3):
                continue
            cnt, Rc, _, _ = cv2.recoverPose(E, pa, pb, K, mask=inl)
            if cnt < 15 or abs(np.linalg.norm(R.from_matrix(Rc).as_rotvec()) - ang) > 0.06:
                continue
            A.append(R.from_matrix(Rc).as_rotvec())
            Bm.append(R.from_matrix(Rh).as_rotvec())
    if len(A) < 4:
        return []
    X, _ = R.align_vectors(np.array(A), np.array(Bm), weights=np.linalg.norm(A, axis=1))
    T = np.eye(4)
    T[:3, :3] = X.as_matrix()
    out = []
    for back in (0.0, 0.08):
        G = T.copy()
        G[2, 3] = back
        out.append(G)
    return out


def score(d, cam, prior, gate=3.0):
    E, lab, q = assign(d, cam, prior, iters=5)
    return float((E.min(0) < gate).mean())


def find_camera(d, prior, claimed=None, f0=None, seed=0, **kw):
    """Best camera over several starts. claimed is one start among others and gets no extra weight."""
    f0 = f0 or prior.f
    starts = [] if claimed is None else [("logged", np.asarray(claimed, float))]
    pick = np.random.default_rng(seed).permutation(d.n)
    tiny, small = d.subset(pick < 160, 4), d.subset(pick < 350, 4)
    if d.carried:
        starts += [("motion", A) for A in guess_carried(d, prior, seed)]
    else:
        starts += [("motion", A) for A in guess_static(d, prior, seed=seed)]

    def run(data, cam, gates, free, n):
        try:
            c = refine(data, cam, prior, stages=gates, free=free, max_tracks=n, seed=seed)["cam"]
            return score(data, c, prior, max(3.0, gates[-1] / 2)), c
        except np.linalg.LinAlgError:
            return None

    first = []
    for tag, A in starts:
        r = run(tiny, Camera(A, f0, prior.c, prior.k1, 0, prior.rho), (40.0, 20.0) if tag == "motion" else (15.0,), ("pose", "tau"), 160)
        if r:
            first.append((r[0], tag, r[1]))
    first.sort(key=lambda x: -x[0])
    distinct = []
    for s0, tag, c in first:
        if len(distinct) < 3 and all(np.abs(c.A - o.A).max() > 0.05 for _, _, o in distinct):
            distinct.append((s0, tag, c))
    seen = []
    for _, tag, c in distinct:
        r = run(small, c, (10.0, 5.0), ("pose", "tau"), 300)
        if r:
            seen.append((r[0], tag, r[1]))
    if not seen:
        return None
    seen.sort(key=lambda x: -x[0])
    out = refine(d, seen[0][2], prior, stages=(8.0, 4.0, 2.5, 2.5), seed=seed, **kw)
    out["starts"] = [(round(a, 3), b) for a, b, _ in seen]
    return out
