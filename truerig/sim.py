"""Synthetic recordings with known truth, for tests and for checking that the stated ranges are honest."""
import numpy as np

from .geometry import inverse
from .robots import JointRobot, carried
from .solver import Camera, Data


def smooth_joints(rng, seconds=22, hz=15, turn=0.5):
    """Franka-like motion: a rest pose plus slow random swings."""
    t = np.arange(0, seconds, 1 / hz)
    q = np.tile([0.0, -0.4, 0.0, -2.2, 0.0, 1.9, 0.0], (len(t), 1))
    for j in range(7):
        for _ in range(4):
            q[:, j] += turn * rng.uniform(.1, .5) * np.sin(2 * np.pi * rng.uniform(.04, .35) * t + rng.uniform(0, 6.28))
    return t, q


def look_at(eye, target):
    z = np.array(target, float) - eye
    z /= np.linalg.norm(z)
    x = np.cross(z, [0, 0, 1.0])
    x /= np.linalg.norm(x)
    T = np.eye(4)
    T[:3, :3] = np.stack([x, np.cross(z, x), z], 1)
    T[:3, 3] = eye
    return inverse(T)


def world(seed=0, on_arm=False, tau=0.0, rho=0.012, noise=0.35, junk=0.35, tracks=700, turn=0.5, slide=0.02, log_noise=0.0003):
    """Returns Data, the robot as logged, and the true Camera."""
    rng = np.random.default_rng(seed)
    t, q = smooth_joints(rng, turn=turn)
    true = JointRobot(t, q)
    robot = JointRobot(t, q + rng.normal(0, log_noise, q.shape))
    if on_arm:
        from scipy.spatial.transform import Rotation as R
        T = np.eye(4)
        T[:3, :3] = R.from_euler("xyz", [-0.32, 0.02, -1.57]).as_matrix()
        T[:3, 3] = [-0.075, 0.045, 0.0]
        cam = Camera(inverse(T), 730 * rng.uniform(.99, 1.01), [640 + rng.normal(0, 6), 360 + rng.normal(0, 6)], 0, tau, rho)
    else:
        a, r, h = rng.uniform(-1.3, 1.3), rng.uniform(.7, 1.0), rng.uniform(.35, .7)
        eye = np.array([.45 + r * np.cos(a) * .6, r * np.sin(a) if abs(np.sin(a)) > .4 else .7, h])
        cam = Camera(look_at(eye, [.45, 0, .35]), 528 * rng.uniform(.99, 1.01), [640 + rng.normal(0, 6), 360 + rng.normal(0, 6)], 0, tau, rho)
    frames = t[t < t[-1] - 0.3]
    move = (lambda s: carried(true.at(s))) if on_arm else true.at
    M = move(frames + tau)
    fi, tid, uv, n = [], [], [], 0
    for _ in range(tracks):
        L = int(rng.integers(14, 80))
        k0 = int(rng.integers(0, len(frames) - 14))
        k = np.arange(k0, min(k0 + L, len(frames)))
        b = int(rng.integers(0, M.pose.shape[0]))
        if on_arm:
            tip = true.tip(frames[k[:1]])[0]
            p = tip[:3, 3] + rng.uniform([-.25, -.25, -.3], [.25, .25, -.02])
            p[2] = rng.uniform(0, .12)
        else:
            p = rng.normal(0, .045, 3) + ([0, 0, .08] if b == M.pose.shape[0] - 1 else 0)
        X = M.pose[b, k, :3, :3] @ p + M.pose[b, k, :3, 3]
        V = M.vel[b, k, :3, :3] @ p + M.vel[b, k, :3, 3]
        u = cam.project(X @ cam.A[:3, :3].T + cam.A[:3, 3])
        for _ in range(2):
            u = cam.project((X + V * (rho * (u[:, 1] / 720 - .5))[:, None]) @ cam.A[:3, :3].T + cam.A[:3, 3])
        z = (X @ cam.A[:3, :3].T + cam.A[:3, 3])[:, 2]
        if rng.random() < junk:  # something else moves: a hand, a cloth, a shadow
            u = u[:1] + np.cumsum(rng.normal(0, 2.0, (len(k), 2)) + rng.normal(0, 2, 2), 0)
        else:  # corners slide a little, and each track in its own direction
            u = u + np.cumsum(rng.normal(0, slide, (len(k), 2)), 0) * 3
        u = u + rng.normal(0, noise, u.shape)
        ok = (z > .1) & (u > 3).all(1) & (u[:, 0] < 1277) & (u[:, 1] < 717)
        if ok.sum() < 12 or np.linalg.norm(np.ptp(u[ok], 0)) < 8:
            continue
        fi.append(k[ok]); tid.append(np.full(ok.sum(), n)); uv.append(u[ok]); n += 1
    motion = (lambda s, z=None: carried(robot.at(s, z))) if on_arm else robot.at
    return Data(motion, frames, np.concatenate(fi), np.concatenate(tid), np.concatenate(uv), 720, on_arm), robot, cam
