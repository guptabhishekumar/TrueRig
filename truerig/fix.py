"""Corrections a data team can apply: the right camera pose, the right clock, and joint angles at the moment of each picture."""
import csv
import io
import json

import numpy as np
from scipy.spatial.transform import Rotation as R

from .robots import JointRobot


def corrections(rec, result):
    """Only for answers that are sure. Everything else is listed as left alone."""
    out = dict(recording=rec.name, cameras={}, left_alone=[])
    for cam, r in zip(rec.cameras, result["cameras"]):
        if r["verdict"] == "unsure" or "found" not in r:
            out["left_alone"].append(dict(camera=cam.name, why=r.get("why", "not sure enough")))
            continue
        T = np.array(r["found"]["pose"])
        out["cameras"][cam.name] = dict(
            frame="hand" if cam.carried else "robot base", convention="camera_in_robot", matrix=T.round(6).tolist(),
            xyz=T[:3, 3].round(5).tolist(), quat_xyzw=R.from_matrix(T[:3, :3]).as_quat().round(6).tolist(),
            rpy=R.from_matrix(T[:3, :3]).as_euler("xyz").round(6).tolist(),
            focal=r["found"]["focal"], centre=r["found"]["centre"],
            clock=dict(add_ms=r["clock"]["offset_ms"], plus_minus_ms=r["clock"]["half_ms"],
                       meaning="picture time + add_ms = time on the robot log"),
            sure_to=r["half"])
    return out


def aligned_csv(rec, cam, result):
    """Joint angles (or hand pose) at the true moment of every picture."""
    tau = result["clock"]["offset_ms"] / 1e3
    n = min(len(cam.times), int(result.get("frames") or len(cam.times)))
    t = cam.times[:n] + tau
    s = np.clip(t, rec.robot.t[0], rec.robot.t[-1])
    if isinstance(rec.robot, JointRobot):
        head, V = [f"q{i + 1}" for i in range(rec.robot.dof)], rec.robot.spline(s)
    else:
        T = rec.robot.tip(s)
        head, V = ["x", "y", "z", "qx", "qy", "qz", "qw"], np.hstack([T[:, :3, 3], R.from_matrix(T[:, :3, :3]).as_quat()])
    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(["frame", "robot_time"] + head)
    for i, (a, v) in enumerate(zip(t, V)):
        w.writerow([i, f"{a:.4f}"] + [f"{x:.6f}" for x in v])
    return f.getvalue()


def bundle(recs, results, extra=None):
    """A zip with everything needed to apply the corrections."""
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("corrections.json", json.dumps([corrections(a, b) for a, b in zip(recs, results)], indent=1))
        for a, b in zip(recs, results):
            for cam, r in zip(a.cameras, b["cameras"]):
                if r["verdict"] != "unsure" and "found" in r:
                    z.writestr(f"aligned/{_safe(a.name)}/{_safe(cam.name)}.csv", aligned_csv(a, cam, r))
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


def _safe(s):
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s).strip(".") or "item"
