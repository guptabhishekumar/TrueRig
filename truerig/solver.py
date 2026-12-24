"""Known-motion bundle adjustment.

Every tracked pixel is a witness. A point q fixed to a body l whose motion M_l(t) was logged
must be seen at

    u = project( A * M_l(t + tau + rho * row) * q ; f, c, k1 )

A    camera pose (6 numbers), shared by all points
f    focal length, c principal point, k1 radial lens term
tau  clock offset between video and log, rho time to read the sensor from top to bottom
z    optional joint zero offsets
q    one unknown 3D point per track, eliminated in closed form (Schur complement)

Cauchy weights keep hands, shadows and cloths from voting. The covariance is a two-way
cluster sandwich: errors may be shared along a track and shared inside a second of time.
"""
import numpy as np

from .geometry import skew, small_motion

POSE, F, CX, CY, K1, TAU, RHO, ZERO = slice(0, 6), 6, 7, 8, 9, 10, 11, 12


class Camera:
    """State of one camera hypothesis."""
    __slots__ = ("A", "f", "c", "k1", "tau", "rho", "zero")

    def __init__(self, A, f, c, k1=0.0, tau=0.0, rho=0.0, zero=None):
        self.A, self.f, self.c, self.k1, self.tau, self.rho = np.array(A, float), float(f), np.array(c, float), float(k1), float(tau), float(rho)
        self.zero = None if zero is None else np.array(zero, float)

    def copy(self, **kw):
        o = Camera(self.A, self.f, self.c, self.k1, self.tau, self.rho, self.zero)
        for k, v in kw.items():
            setattr(o, k, v)
        return o

    def project(self, Y):
        z = np.where(np.abs(Y[..., 2]) < 1e-3, 1e-3, Y[..., 2])
        x, y = Y[..., 0] / z, Y[..., 1] / z
        g = 1 + self.k1 * np.minimum(x * x + y * y, 4.0)
        return np.stack([self.f * x * g + self.c[0], self.f * y * g + self.c[1]], -1)


class Prior:
    """What is known before looking: values and one-sigma widths."""

    def __init__(self, f, c, sf=0.05, sc=10.0, k1=0.0, sk=0.01, stau=0.25, rho=0.008, srho=0.008, spoint=0.12, szero=np.radians(1.0), pose=None, spose=None):
        self.f, self.c, self.sf, self.sc, self.k1, self.sk = f, np.array(c, float), sf, sc, k1, sk
        self.stau, self.rho, self.srho, self.spoint, self.szero = stau, rho, srho, spoint, szero
        self.pose, self.spose = pose, spose


class Data:
    """Observations of one camera: frame index, track index, pixel; plus body label per track."""

    def __init__(self, motion, times, fi, tid, uv, height, carried=False):
        self.motion, self.times, self.fi, self.tid, self.uv = motion, np.asarray(times, float), fi, tid, np.asarray(uv, float)
        self.h, self.carried = float(height), carried
        self.row = self.uv[:, 1] / self.h - 0.5
        self.n = int(tid.max()) + 1 if len(tid) else 0

    def subset(self, keep, every=1):
        m = keep[self.tid]
        if every > 1:
            m = m & (self.fi % every == 0)
        new = np.cumsum(keep) - 1
        return Data(self.motion, self.times, self.fi[m], new[self.tid[m]], self.uv[m], self.h, self.carried)


def _sum(idx, v, n):
    flat = v.reshape(len(v), -1)
    out = np.empty((n, flat.shape[1]))
    for k in range(flat.shape[1]):
        out[:, k] = np.bincount(idx, flat[:, k], n)
    return out.reshape((n,) + v.shape[1:])


def _look(d, cam, lab, q, mo):
    l, k, qi = lab[d.tid], d.fi, q[d.tid]
    P, V = mo.pose[l, k], mo.vel[l, k]
    speed = np.einsum("nij,nj->ni", V[:, :3, :3], qi) + V[:, :3, 3]
    X = np.einsum("nij,nj->ni", P[:, :3, :3], qi) + P[:, :3, 3] + speed * (cam.rho * d.row)[:, None]
    Y = X @ cam.A[:3, :3].T + cam.A[:3, 3]
    return X, Y, P, speed


def residuals(d, cam, lab, q, mo=None):
    mo = mo or d.motion(d.times + cam.tau, cam.zero)
    X, Y, _, _ = _look(d, cam, lab, q, mo)
    e = np.linalg.norm(cam.project(Y) - d.uv, axis=1)
    return np.where(Y[:, 2] < 0.05, 1e3, e), X, Y


def _cost(d, cam, lab, q, mo, pr, scale):
    e, X, Y = residuals(d, cam, lab, q, mo)
    c = scale ** 2 * np.log1p((e / scale) ** 2).sum()
    c += ((q / pr.spoint) ** 2).sum() + (np.log(cam.f / pr.f) / pr.sf) ** 2 + (((cam.c - pr.c) / pr.sc) ** 2).sum()
    c += ((cam.k1 - pr.k1) / pr.sk) ** 2 + (cam.tau / pr.stau) ** 2 + ((cam.rho - pr.rho) / pr.srho) ** 2
    if cam.zero is not None:
        c += ((cam.zero / pr.szero) ** 2).sum()
    return c


def _jacobians(d, cam, lab, q, mo, nz):
    X, Y, P, speed = _look(d, cam, lab, q, mo)
    z = np.maximum(Y[:, 2], 1e-3)
    x, y = Y[:, 0] / z, Y[:, 1] / z
    r2 = np.minimum(x * x + y * y, 4.0)
    g = 1 + cam.k1 * r2
    res = np.stack([cam.f * x * g + cam.c[0], cam.f * y * g + cam.c[1]], 1) - d.uv
    a, b, c2 = g + 2 * cam.k1 * x * x, 2 * cam.k1 * x * y, g + 2 * cam.k1 * y * y
    J = np.empty((len(z), 2, 3))
    J[:, 0, 0], J[:, 0, 1], J[:, 1, 0], J[:, 1, 1] = a / z, b / z, b / z, c2 / z
    J[:, 0, 2], J[:, 1, 2] = -(a * x + b * y) / z, -(b * x + c2 * y) / z
    J *= cam.f
    Ra = cam.A[:3, :3]
    S = np.zeros((len(z), 2, ZERO + nz))
    S[:, :, 0:3] = -J @ skew(Y)
    S[:, :, 3:6] = J
    S[:, 0, F], S[:, 1, F] = cam.f * x * g, cam.f * y * g
    S[:, 0, CX] = S[:, 1, CY] = 1
    S[:, 0, K1], S[:, 1, K1] = cam.f * x * r2, cam.f * y * r2
    JR = J @ Ra
    S[:, :, TAU] = np.einsum("nij,nj->ni", JR, speed)
    S[:, :, RHO] = S[:, :, TAU] * d.row[:, None]
    if nz:
        l, k = lab[d.tid], d.fi
        for j in range(nz):
            ax, og = mo.axis[j, k], mo.origin[j, k]
            if d.carried:
                v = -np.einsum("nij,nj->ni", P[:, :3, :3], np.cross(ax, q[d.tid] - og))
            else:
                v = np.cross(ax, X - og)
            S[:, :, ZERO + j] = np.einsum("nij,nj->ni", JR, v) * mo.upstream[l, j][:, None]
    Q = JR @ P[:, :3, :3]
    return res, Y, S, Q


def solve(d, cam, lab, prior, q=None, iters=15, free=("pose", "f", "c", "tau"), scale=1.0, zeros=(), motion=None, covariance=True):
    """Levenberg-Marquardt with the points eliminated. Returns a dict with camera, points and covariance."""
    q = np.zeros((d.n, 3)) if q is None else q.copy()
    nz = len(cam.zero) if cam.zero is not None else 0
    on = np.zeros(ZERO + nz, bool)
    on[POSE] = "pose" in free
    on[F], on[CX], on[CY], on[K1] = "f" in free, "c" in free, "c" in free, "k1" in free
    on[TAU], on[RHO] = "tau" in free, "rho" in free
    for j in zeros:
        on[ZERO + j] = True
    pw = np.zeros(ZERO + nz)
    pw[F], pw[CX], pw[CY], pw[K1] = 1 / prior.sf ** 2, 1 / prior.sc ** 2, 1 / prior.sc ** 2, 1 / prior.sk ** 2
    pw[TAU], pw[RHO] = 1 / prior.stau ** 2, 1 / prior.srho ** 2
    pw[ZERO:] = 1 / prior.szero ** 2

    def gap(c):
        g = np.zeros(ZERO + nz)
        g[F], g[CX], g[CY], g[K1] = np.log(c.f / prior.f), c.c[0] - prior.c[0], c.c[1] - prior.c[1], c.k1 - prior.k1
        g[TAU], g[RHO] = c.tau, c.rho - prior.rho
        if nz:
            g[ZERO:] = c.zero
        return g

    moves_time = on[TAU] or on[ZERO:].any()
    mo = motion or d.motion(d.times + cam.tau, cam.zero)
    C, lam = _cost(d, cam, lab, q, mo, prior, scale), 1e-3
    I3 = np.eye(3)

    def normal(cam, q, mo):
        res, Y, S, Q = _jacobians(d, cam, lab, q, mo, nz)
        e2 = (res ** 2).sum(1)
        w = np.where(Y[:, 2] < 0.05, 0, 1 / (1 + e2 / scale ** 2))
        S = S * on
        wS, wr = w[:, None, None] * S, w[:, None] * res
        V = _sum(d.tid, np.swapaxes(Q, 1, 2) @ (w[:, None, None] * Q), d.n) + I3 / prior.spoint ** 2
        B = _sum(d.tid, np.swapaxes(wS, 1, 2) @ Q, d.n)
        sq = np.einsum("nki,nk->ni", Q, wr)
        ss = np.einsum("nki,nk->ni", S, wr)
        gq = _sum(d.tid, sq, d.n) + q / prior.spoint ** 2
        U = np.einsum("nki,nkj->ij", wS, S) + np.diag(pw * on)
        gs = ss.sum(0) + pw * gap(cam) * on
        return U, V, B, gs, gq, ss, sq

    for _ in range(iters):
        U, V, B, gs, gq, _, _ = normal(cam, q, mo)
        better = False
        for _ in range(7):
            Vi = np.linalg.inv(V + (lam * np.einsum("nii->ni", V)[:, :, None] + 1e-9) * I3)
            BV = B @ Vi
            M = U + lam * np.diag(np.diag(U)) - (BV @ np.swapaxes(B, 1, 2)).sum(0)
            g = gs - np.einsum("nij,nj->i", BV, gq)
            dx = np.zeros(len(on))
            if on.any():
                dx[on] = -np.linalg.solve(M[np.ix_(on, on)] + 1e-12 * np.eye(on.sum()), g[on])
            dq = -np.einsum("nij,nj->ni", Vi, gq + np.einsum("nji,j->ni", B, dx))
            c2 = cam.copy(A=small_motion(dx[:3], dx[3:6]) @ cam.A, f=cam.f * np.exp(np.clip(dx[F], -.2, .2)), c=cam.c + dx[7:9],
                          k1=cam.k1 + dx[K1], tau=cam.tau + np.clip(dx[TAU], -.06, .06), rho=cam.rho + dx[RHO])
            if nz:
                c2.zero = cam.zero + dx[ZERO:]
            mo2 = d.motion(d.times + c2.tau, c2.zero) if moves_time else mo
            C2 = _cost(d, c2, lab, q + dq, mo2, prior, scale)
            if C2 < C:
                better = True
                break
            lam = max(lam, 1e-6) * 8
        if not better:
            break
        gain, C, cam, q, mo = C - C2, C2, c2, q + dq, mo2
        lam = max(lam / 5, 1e-9)
        if gain < 1e-5 * C:
            break

    if not covariance:
        err, X, Y = residuals(d, cam, lab, q, mo)
        return dict(cam=cam, q=q, cost=C, err=err, X=X, Y=Y)
    U, V, B, gs, gq, ss, sq = normal(cam, q, mo)
    Vi = np.linalg.inv(V + 1e-9 * I3)
    BV = B @ Vi
    M = U - (BV @ np.swapaxes(B, 1, 2)).sum(0)
    cov = np.zeros_like(M)
    if on.any():
        H = np.linalg.inv(M[np.ix_(on, on)] + 1e-12 * np.eye(on.sum()))
        score = (ss - np.einsum("nij,nj->ni", BV[d.tid], sq))[:, on]
        sec = np.floor(d.times[d.fi]).astype(int)
        sec -= sec.min()
        a = _sum(d.tid, score, d.n)
        b = _sum(sec, score, sec.max() + 1)
        both = d.tid * (sec.max() + 1) + sec
        _, both = np.unique(both, return_inverse=True)
        ab = _sum(both, score, both.max() + 1)
        meat = a.T @ a + b.T @ b - ab.T @ ab
        ev, Q_ = np.linalg.eigh(meat)
        meat = (Q_ * np.maximum(ev, 0)) @ Q_.T
        cov[np.ix_(on, on)] = H @ meat @ H + H * 0.05 ** 2
    err, X, Y = residuals(d, cam, lab, q, mo)
    return dict(cam=cam, q=q, cost=C, err=err, X=X, Y=Y, cov=cov, info=M, on=on)
