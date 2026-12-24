"""Where every part of the robot is, at any time, from what the robot logged.

JointRobot  joint angles + a kinematic chain (built in, or read from a URDF)
PoseRobot   logged poses of one or more bodies, for robots with no chain at hand
"""
import xml.etree.ElementTree as ET
from collections import namedtuple

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation as R, Slerp

from .geometry import inverse

Motion = namedtuple("Motion", "pose vel axis origin upstream")
# pose[l, k] body l in base at frame k, vel its time derivative,
# axis/origin[j, k] joint j in base, upstream[l, j] True when joint j moves body l
Joint = namedtuple("Joint", "name fixed axis moving")  # fixed: parent->joint 4x4


def _strict(t, *arrays):
    keep = np.r_[True, np.diff(t) > 1e-6]
    # a later stamp must also beat every earlier one
    keep &= t >= np.maximum.accumulate(t)
    return (t[keep],) + tuple(a[keep] for a in arrays)


def _craig(rows):
    out = []
    for i, (a, d, al) in enumerate(rows):
        ca, sa = np.cos(al), np.sin(al)
        F = np.array([[1, 0, 0, a], [0, ca, -sa, -d * sa], [0, sa, ca, d * ca], [0, 0, 0, 1.0]])
        out.append(Joint(f"joint{i + 1}", F, np.array([0, 0, 1.0]), i < 7))
    return out


# Franka Emika Panda / FR3, published Craig parameters, flange as the last body
PANDA = _craig([(0, .333, 0), (0, 0, -np.pi / 2), (0, .316, np.pi / 2), (.0825, 0, np.pi / 2),
                (-.0825, .384, -np.pi / 2), (0, 0, np.pi / 2), (.088, 0, np.pi / 2), (0, .107, 0)])


def chain_from_urdf(text, tip=None, base=None):
    """Read the chain base->tip from URDF text. Fixed joints are folded in."""
    if "<!ENTITY" in text or "<!DOCTYPE" in text:
        raise ValueError("URDF with a document type is not accepted")
    root = ET.fromstring(text)
    joints = {}
    for j in root.findall("joint"):
        o = j.find("origin")
        xyz = [float(v) for v in ((o.get("xyz") if o is not None else None) or "0 0 0").split()]
        rpy = [float(v) for v in ((o.get("rpy") if o is not None else None) or "0 0 0").split()]
        F = np.eye(4)
        F[:3, :3] = R.from_euler("xyz", rpy).as_matrix()
        F[:3, 3] = xyz
        ax = j.find("axis")
        ax = np.array([float(v) for v in ax.get("xyz").split()]) if ax is not None else np.array([1.0, 0, 0])
        joints[j.find("child").get("link")] = (j.get("name"), j.get("type"), F, ax, j.find("parent").get("link"))
    if not joints:
        raise ValueError("no joints found in the URDF")
    if tip is None:
        parents = {v[4] for v in joints.values()}
        depth = {}

        def d(link):
            if link not in joints:
                return 0
            if link not in depth:
                depth[link] = d(joints[link][4]) + (joints[link][1] in ("revolute", "continuous"))
            return depth[link]
        tip = max((c for c in joints if c not in parents), key=d)
    chain, link = [], tip
    while link in joints and link != base:
        name, kind, F, ax, parent = joints[link]
        if kind in ("prismatic", "planar", "floating"):
            raise ValueError(f"joint {name} is {kind}; only turning joints are supported")
        chain.append(Joint(name, F, ax / max(np.linalg.norm(ax), 1e-9), kind != "fixed"))
        link = parent
    if not chain:
        raise ValueError(f"link {tip} not found in the URDF")
    return chain[::-1]


class JointRobot:
    """Joint angles in radians at times t (seconds)."""

    def __init__(self, t, q, chain=PANDA, bodies=None):
        t, q = _strict(np.asarray(t, float), np.asarray(q, float))
        self.chain = chain
        self.dof = sum(j.moving for j in chain)
        if q.shape[1] < self.dof:
            raise ValueError(f"the chain has {self.dof} joints but the log has {q.shape[1]} columns")
        self.t, self.q = t, q[:, :self.dof]
        self.spline = PchipInterpolator(t, self.q, axis=0)
        self.moving = [i for i, j in enumerate(chain) if j.moving]
        # bodies worth tracking: skip the first two joints, which barely move the shell
        last = len(chain) - 1
        self.bodies = bodies or sorted({i for i in self.moving[2:]} | {last})
        self.names = [chain[i].name for i in self.bodies]

    def fk(self, q):
        """q (n, dof) -> body poses (bodies, n, 4, 4), joint axes and origins (dof, n, 3)."""
        n = len(q)
        T = np.tile(np.eye(4), (n, 1, 1))
        keep, ax, og, k = [], [], [], 0
        for i, j in enumerate(self.chain):
            T = T @ j.fixed
            if j.moving:
                ax.append(T[:, :3, :3] @ j.axis)
                og.append(T[:, :3, 3].copy())
                Q = np.tile(np.eye(4), (n, 1, 1))
                Q[:, :3, :3] = R.from_rotvec(q[:, k:k + 1] * j.axis).as_matrix()
                T = T @ Q
                k += 1
            if i in self.bodies:
                keep.append(T.copy())
        return np.array(keep), np.array(ax), np.array(og)

    def at(self, t, zero=None):
        t = np.clip(t, self.t[0], self.t[-1])
        z = 0 if zero is None else zero
        P, ax, og = self.fk(self.spline(t) + z)
        h = 0.004
        a, b = np.clip(t + h, self.t[0], self.t[-1]), np.clip(t - h, self.t[0], self.t[-1])
        Pa, Pb = self.fk(self.spline(a) + z)[0], self.fk(self.spline(b) + z)[0]
        V = (Pa - Pb) / np.maximum(a - b, 1e-6)[None, :, None, None]
        up = np.array([[m <= b for m in self.moving] for b in self.bodies])
        return Motion(P, V, ax, og, up)

    def tip(self, t, zero=None):
        P, _, _ = self.fk(self.spline(np.clip(t, self.t[0], self.t[-1])) + (0 if zero is None else zero))
        return P[-1]


class PoseRobot:
    """Logged body poses (n, 4, 4) or (bodies, n, 4, 4) at times t."""

    def __init__(self, t, poses, names=None):
        poses = np.asarray(poses, float)
        if poses.ndim == 3:
            poses = poses[None]
        t, p = _strict(np.asarray(t, float), np.swapaxes(poses, 0, 1))
        self.t, self.P = t, np.swapaxes(p, 0, 1)
        self.rot = [Slerp(t, R.from_matrix(P[:, :3, :3])) for P in self.P]
        self.pos = [PchipInterpolator(t, P[:, :3, 3], axis=0) for P in self.P]
        self.names = names or [f"body{i + 1}" for i in range(len(self.P))]
        self.dof = 0

    def _eval(self, t):
        t = np.clip(t, self.t[0], self.t[-1])
        out = np.tile(np.eye(4), (len(self.P), len(t), 1, 1))
        for i, (r, p) in enumerate(zip(self.rot, self.pos)):
            out[i, :, :3, :3] = r(t).as_matrix()
            out[i, :, :3, 3] = p(t)
        return out

    def at(self, t, zero=None):
        h = 0.004
        a, b = np.clip(t + h, self.t[0], self.t[-1]), np.clip(t - h, self.t[0], self.t[-1])
        V = (self._eval(a) - self._eval(b)) / np.maximum(a - b, 1e-6)[None, :, None, None]
        n = len(t)
        return Motion(self._eval(t), V, np.zeros((0, n, 3)), np.zeros((0, n, 3)), np.zeros((len(self.P), 0), bool))

    def tip(self, t, zero=None):
        return self._eval(t)[-1]


def carried(m):
    """Motion as seen from the last body: used when the camera rides on the arm."""
    P = m.pose[-1:]
    Pi = inverse(P)
    # d(T^-1)/dt = -T^-1 (dT/dt) T^-1
    V = -(Pi @ m.vel[-1:] @ Pi)
    return Motion(Pi, V, m.axis, m.origin, m.upstream[-1:])
