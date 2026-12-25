"""What the viewer needs to draw: the arm as a line in 3D for every frame, and both cameras."""
import numpy as np

from .geometry import inverse
from .robots import JointRobot


def arm_line(robot, t, reach=0.15):
    """(n, points, 3) in base coordinates, base first, fingertips last."""
    t = np.clip(t, robot.t[0], robot.t[-1])
    tip = robot.tip(t)
    end = tip[:, :3, :3] @ np.array([0, 0, reach]) + tip[:, :3, 3]
    if isinstance(robot, JointRobot):
        _, _, og = robot.fk(robot.spline(t))
        pts = [np.zeros((len(t), 3))] + list(og) + [tip[:, :3, 3], end]
    else:
        pts = [p.__getitem__((slice(None), slice(None, 3), 3)) for p in robot._eval(t)] + [end]
    P = np.stack(pts, 1)
    keep = [0]
    for i in range(1, P.shape[1]):
        if np.linalg.norm(P[:, i] - P[:, keep[-1]], axis=1).max() > 0.01:
            keep.append(i)
    return P[:, keep]


def still_spans(points, hand, mm=4.0, deg=0.6):
    """Tracks are only kept while the arm moves. A point is still in view while the arm rests, so stretch its frames over the rest."""
    def same(i, j):
        turn = np.degrees(np.arccos(np.clip((np.trace(hand[i, :3, :3].T @ hand[j, :3, :3]) - 1) / 2, -1, 1)))
        return np.linalg.norm(hand[i, :3, 3] - hand[j, :3, 3]) * 1e3 < mm and turn < deg
    ends, starts, last = {}, {}, len(hand) - 1
    def stretch(memo, i, d):
        if i not in memo:
            j = i
            while 0 <= j + d <= last and same(i, j + d):
                j += d
            memo[i] = j
        return memo[i]
    return [[*p[:3], stretch(starts, min(p[3], last), -1), stretch(ends, min(p[4], last), 1)] for p in points]


def scene(rec, result, step=2):
    """Compact JSON for one recording."""
    out = dict(name=rec.name, cameras=[])
    for cam, res in zip(rec.cameras, result["cameras"]):
        n = min(len(cam.times), int(res.get("frames") or len(cam.times)))
        k = np.arange(0, n, step)
        tau = res["clock"]["offset_ms"] / 1e3 if res.get("clock") else 0.0
        now, true = cam.times[k], cam.times[k] + tau
        item = dict(name=cam.name, carried=cam.carried, step=step, width=res.get("width", 1280), height=res.get("height", 720), frames=int(n), t=np.round(now, 3).tolist(),
                    line_log=np.round(arm_line(rec.robot, now), 4).tolist(), line_true=np.round(arm_line(rec.robot, true), 4).tolist(),
                    logged=None if cam.logged is None else np.round(cam.logged, 6).tolist(),
                    found=None if "found" not in res else np.round(inverse(np.array(res["found"]["pose"])), 6).tolist(),
                    lens=None if "found" not in res else [res["found"]["focal"], *res["found"]["centre"], res["found"]["lens"]],
                    lens_log=[cam.focal, *(cam.centre or (None, None))] if cam.focal else None,
                    ground=res.get("found", {}).get("ground"), points=still_spans(res["found"]["points"], rec.robot.tip(cam.times[:n] + tau)) if cam.carried and res.get("found", {}).get("points") else None,
                    hand=np.round(rec.robot.tip(true)[:, :3], 5).reshape(len(k), 12).tolist() if cam.carried else None,
                    hand_log=np.round(rec.robot.tip(now)[:, :3], 5).reshape(len(k), 12).tolist() if cam.carried else None)
        out["cameras"].append(item)
    return out
