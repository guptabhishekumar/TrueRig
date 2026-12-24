"""Readers. Each returns Recording objects: one robot, one clock, some cameras.

droid     a DROID raw episode folder (trajectory.h5, metadata, mp4)
lerobot   a LeRobot dataset, v2.1 or v3, plus a rig.json that says which columns are joints
folder    any robot: rig.json + log.csv + videos
"""
import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R

from .geometry import inverse, pose_from_xyz_euler
from .robots import PANDA, JointRobot, PoseRobot, chain_from_urdf


class BadRecording(ValueError):
    """Something the person can fix; the message says what."""


@dataclass
class CameraLog:
    name: str
    video: Path
    times: np.ndarray            # seconds on the robot's clock, one per frame, as logged
    carried: bool = False
    logged: np.ndarray = None    # 4x4: base (fixed) or hand (carried) coordinates -> camera coordinates
    focal: float = None
    centre: tuple = None
    crop: tuple = None
    start: int = 0
    notes: list = field(default_factory=list)


@dataclass
class Recording:
    name: str
    robot: object
    cameras: list
    seconds: float = 0.0
    notes: list = field(default_factory=list)


def _inside(root, rel):
    p = (Path(root) / rel).resolve()
    if Path(root).resolve() not in p.parents:
        raise BadRecording(f"{rel} points outside the folder")
    if not p.is_file():
        raise BadRecording(f"{rel} is missing")
    return p


def read_droid(folder, focal_fixed=530.0, focal_wrist=730.0, eye="left"):
    import h5py
    folder = Path(folder)
    meta = sorted(folder.glob("metadata*.json"))
    meta = json.loads(meta[0].read_text()) if meta else {}
    out, notes = [], []
    with h5py.File(_inside(folder, "trajectory.h5")) as h:
        ts = h["observation/timestamp"]
        ms = ts["robot_state/read_start"][:].astype(float)
        t0 = ms[0]
        robot = JointRobot((ms - t0) / 1e3, h["observation/robot_state/joint_positions"][:])
        own = ts["robot_state/robot_timestamp_seconds"][:] + ts["robot_state/robot_timestamp_nanos"][:] / 1e9
        skew = float(np.median(own - ms / 1e3))
        if abs(skew) > 1:
            notes.append(f"The robot's own clock is {abs(skew):.1f} s {'ahead of' if skew > 0 else 'behind'} the computer's. The computer's clock was used.")
        ext = h["observation/camera_extrinsics"]
        for cam in h["observation/camera_type"]:
            stereo, mono = folder / f"{cam}-stereo.mp4", folder / f"{cam}.mp4"
            for sub in (folder, folder / "recordings" / "MP4"):
                if (sub / stereo.name).exists() or (sub / mono.name).exists():
                    stereo, mono = sub / stereo.name, sub / mono.name
            video = mono if mono.exists() and eye == "left" else stereo
            if not video.exists():
                continue
            carried = int(h[f"observation/camera_type/{cam}"][0]) == 0
            key = f"{cam}_{eye}" + ("_gripper_offset" if carried else "")
            logged = inverse(pose_from_xyz_euler(ext[key][0])) if key in ext else None
            t = (ts[f"cameras/{cam}_estimated_capture"][:].astype(float) - t0) / 1e3
            out.append(CameraLog("wrist" if carried else f"fixed {cam}", video, t, carried, logged, focal_wrist if carried else focal_fixed,
                                 crop=None if video == mono else ((0, .5) if eye == "left" else (.5, 1))))
    if not out:
        raise BadRecording("no camera video found beside trajectory.h5")
    out.sort(key=lambda c: (c.carried, c.name))
    return Recording(meta.get("uuid") or folder.name, robot, out, float(robot.t[-1]), notes)


def _pose(spec, name):
    """Read a camera pose. 'convention' says what the numbers mean."""
    if spec is None:
        return None
    try:
        if "matrix" in spec:
            T = np.array(spec["matrix"], float).reshape(4, 4)
        else:
            T = np.eye(4)
            T[:3, 3] = [float(v) for v in spec["xyz"]]
            if "quat_xyzw" in spec:
                T[:3, :3] = R.from_quat(spec["quat_xyzw"]).as_matrix()
            else:
                T[:3, :3] = R.from_euler("xyz", spec["rpy"]).as_matrix()
    except (KeyError, ValueError, TypeError) as e:
        raise BadRecording(f"camera {name}: the pose needs a 4x4 matrix, or xyz with quat_xyzw or rpy") from e
    if not np.isfinite(T).all() or abs(np.linalg.det(T[:3, :3]) - 1) > 0.02 or np.abs(T[:3, :3] @ T[:3, :3].T - np.eye(3)).max() > 0.02:
        raise BadRecording(f"camera {name}: the pose matrix is not a rigid motion")
    conv = spec.get("convention", "camera_in_robot")
    if conv == "camera_in_robot":
        return inverse(T)
    if conv == "robot_in_camera":
        return T
    raise BadRecording(f"camera {name}: convention must be camera_in_robot or robot_in_camera")


def _rig(root):
    f = Path(root) / "rig.json"
    if not f.is_file():
        raise BadRecording("rig.json is missing. It names the cameras and says how the robot is built.")
    try:
        rig = json.loads(f.read_text())
    except json.JSONDecodeError as e:
        raise BadRecording(f"rig.json is not valid JSON (line {e.lineno})") from e
    if not isinstance(rig, dict) or not isinstance(rig.get("cameras"), dict) or not rig["cameras"]:
        raise BadRecording("rig.json needs a list of cameras")
    return rig


def _chain(root, rig):
    if rig.get("robot") == "panda":
        return PANDA
    if rig.get("urdf"):
        try:
            return chain_from_urdf(_inside(root, rig["urdf"]).read_text(), rig.get("tip"), rig.get("base"))
        except BadRecording:
            raise
        except Exception as e:
            raise BadRecording(f"the URDF could not be used: {e}") from e
    return None


def _robot(t, cols, rig, chain, source):
    """cols: name -> (n,) or (n, k) array"""
    if chain is not None:
        names = rig.get("joints")
        if isinstance(names, str):
            q = cols.get(names)
            if q is None:
                raise BadRecording(f"{source} has no column {names}")
            a, b = rig.get("joint_range", [0, sum(j.moving for j in chain)])
            q = np.atleast_2d(q)[:, a:b]
        else:
            names = names or [f"q{i + 1}" for i in range(sum(j.moving for j in chain))]
            miss = [n for n in names if n not in cols]
            if miss:
                raise BadRecording(f"{source} has no column {miss[0]}")
            q = np.stack([cols[n] for n in names], 1)
        q = np.asarray(q, float)
        if rig.get("joint_units") == "degrees":
            q = np.radians(q)
        elif np.abs(q).max() > 12:
            raise BadRecording("joint angles look like degrees. Set joint_units to degrees in rig.json.")
        q = q * np.array(rig.get("joint_signs", np.ones(q.shape[1])), float) + np.array(rig.get("joint_offsets", np.zeros(q.shape[1])), float)
        if not np.isfinite(q).all():
            raise BadRecording("the joint log has gaps (not a number)")
        try:
            return JointRobot(t, q, chain)
        except ValueError as e:
            raise BadRecording(str(e)) from e
    need = ["x", "y", "z", "qx", "qy", "qz", "qw"]
    miss = [n for n in need if n not in cols]
    if miss:
        raise BadRecording(f"give a robot or urdf in rig.json, or put the hand pose in {source} as x, y, z, qx, qy, qz, qw")
    T = np.tile(np.eye(4), (len(t), 1, 1))
    T[:, :3, 3] = np.stack([cols[n] for n in need[:3]], 1)
    Q = np.stack([cols[n] for n in need[3:]], 1)
    if not np.isfinite(T).all() or not np.isfinite(Q).all() or (np.linalg.norm(Q, axis=1) < 0.5).any():
        raise BadRecording("the hand pose log has gaps or empty rotations")
    T[:, :3, :3] = R.from_quat(Q).as_matrix()
    return PoseRobot(t, T, ["hand"])


def _camera(name, spec, video, times, start=0):
    mounted = spec.get("mounted", "fixed")
    if mounted not in ("fixed", "hand"):
        raise BadRecording(f"camera {name}: mounted must be fixed or hand")
    f = spec.get("focal")
    c = spec.get("centre") or spec.get("center")
    return CameraLog(name, video, times, mounted == "hand", _pose(spec.get("pose"), name), float(f) if f else None, tuple(c) if c else None, start=start)


def read_folder(root):
    root = Path(root)
    rig = _rig(root)
    with open(_inside(root, rig.get("log", "log.csv")), newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) < 20:
        raise BadRecording("log.csv needs a header and at least 20 rows")
    try:
        cols = {k.strip(): np.array([float(r[k]) for r in rows]) for k in rows[0] if k and (rows[0][k] or "").strip()}
    except (TypeError, ValueError) as e:
        raise BadRecording("log.csv has a cell that is not a number") from e
    if "t" not in cols:
        raise BadRecording("log.csv needs a column t with the time in seconds")
    t = cols.pop("t")
    t0 = t[0]
    robot = _robot(t - t0, cols, rig, _chain(root, rig), "log.csv")
    cams = []
    for name, spec in rig["cameras"].items():
        video = _inside(root, spec.get("video", f"{name}.mp4"))
        if spec.get("times"):
            ft = np.loadtxt(_inside(root, spec["times"]), delimiter=",", ndmin=1)
            ft = ft if ft.ndim == 1 else ft[:, -1]
        else:
            fps = float(spec.get("fps") or 0)
            if fps <= 0:
                import cv2
                fps = cv2.VideoCapture(str(video)).get(cv2.CAP_PROP_FPS) or 30.0
            ft = float(spec.get("start", t0)) + np.arange(200000) / fps
        cams.append(_camera(name, spec, video, ft - t0))
    return [Recording(rig.get("name", root.name), robot, cams, float(robot.t[-1]))]


def read_lerobot(root, episodes=None):
    import pyarrow.parquet as pq
    root = Path(root)
    info = json.loads(_inside(root, "meta/info.json").read_text())
    rig = _rig(root)
    chain = _chain(root, rig)
    if chain is None:
        raise BadRecording("rig.json needs a robot or a urdf for a LeRobot dataset")
    fps = float(info["fps"])
    v3 = str(info.get("codebase_version", "")).lstrip("v").startswith("3")
    rows = []
    if v3:
        for f in sorted((root / "meta/episodes").rglob("*.parquet")):
            tb = pq.read_table(f)
            rows += tb.select([c for c in tb.column_names if not c.startswith("stats/")]).to_pylist()
    else:
        with open(_inside(root, "meta/episodes.jsonl")) as f:
            rows = [json.loads(x) for x in f if x.strip()]
    out = []
    joints = rig.get("joints", "observation.state")
    for r in rows:
        i = r["episode_index"]
        if episodes is not None and i not in episodes:
            continue
        if v3:
            path = info["data_path"].format(chunk_index=r["data/chunk_index"], file_index=r["data/file_index"])
        else:
            path = info["data_path"].format(episode_chunk=i // info.get("chunks_size", 1000), episode_index=i)
        tb = pq.read_table(_inside(root, path), columns=["episode_index", "timestamp", joints])
        tb = tb.filter(np.asarray(tb["episode_index"]) == i)
        t = np.asarray(tb["timestamp"], float)
        q = np.array(tb[joints].to_pylist(), float)
        robot = _robot(t, {joints: q}, dict(rig, joints=joints), chain, "the dataset")
        cams = []
        for name, spec in rig["cameras"].items():
            key = spec.get("feature", name)
            if v3:
                c, fl = r.get(f"videos/{key}/chunk_index"), r.get(f"videos/{key}/file_index")
                if c is None:
                    raise BadRecording(f"the dataset has no video called {key}")
                v = info["video_path"].format(video_key=key, chunk_index=c, file_index=fl)
                start = int(round(r.get(f"videos/{key}/from_timestamp", 0) * fps))
            else:
                v = info["video_path"].format(episode_chunk=i // info.get("chunks_size", 1000), video_key=key, episode_index=i)
                start = 0
            cams.append(_camera(name, spec, _inside(root, v), t.copy(), start))
        out.append(Recording(f"episode {i}", robot, cams, float(t[-1])))
    if not out:
        raise BadRecording("no episodes found")
    return out


def read_any(root, episodes=None):
    root = Path(root)
    if (root / "trajectory.h5").exists():
        return [read_droid(root)]
    if (root / "meta/info.json").exists():
        return read_lerobot(root, episodes)
    if (root / "rig.json").exists():
        return read_folder(root)
    subs = [d for d in sorted(root.iterdir()) if d.is_dir() and any((d / n).exists() for n in ("trajectory.h5", "rig.json", "meta/info.json"))]
    if not subs:
        raise BadRecording("nothing recognised here. Expected trajectory.h5, a LeRobot meta folder, or rig.json.")
    return [r for d in subs for r in read_any(d, episodes)]
