"""Rigid motion helpers. A pose is a 4x4 matrix; T_ab maps b coordinates into a."""
import numpy as np
from scipy.spatial.transform import Rotation as R


def skew(v):
    x, y, z = v[..., 0], v[..., 1], v[..., 2]
    o = np.zeros_like(x)
    return np.stack([o, -z, y, z, o, -x, -y, x, o], -1).reshape(v.shape[:-1] + (3, 3))


def pose_from_xyz_euler(p6):
    """[x, y, z, roll, pitch, yaw] (extrinsic xyz, radians) to 4x4. Accepts one row or many."""
    p6 = np.asarray(p6, float)
    one = p6.ndim == 1
    p6 = np.atleast_2d(p6)
    T = np.tile(np.eye(4), (len(p6), 1, 1))
    T[:, :3, :3] = R.from_euler("xyz", p6[:, 3:]).as_matrix()
    T[:, :3, 3] = p6[:, :3]
    return T[0] if one else T


def inverse(T):
    out = np.zeros_like(T)
    Rt = np.swapaxes(T[..., :3, :3], -1, -2)
    out[..., :3, :3] = Rt
    out[..., :3, 3] = -(Rt @ T[..., :3, 3:])[..., 0]
    out[..., 3, 3] = 1
    return out


def small_motion(w, v):
    T = np.eye(4)
    T[:3, :3] = R.from_rotvec(w).as_matrix()
    T[:3, 3] = v
    return T


def angle_deg(Ra, Rb):
    return float(np.degrees(np.linalg.norm(R.from_matrix(Ra.T @ Rb).as_rotvec())))


def pose_gap(Ta, Tb):
    """Distance in mm and angle in degrees between two poses."""
    return float(np.linalg.norm(Ta[:3, 3] - Tb[:3, 3]) * 1e3), angle_deg(Ta[:3, :3], Tb[:3, :3])
