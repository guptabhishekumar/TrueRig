import csv
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2
import numpy as np
import pytest
from scipy.spatial.transform import Rotation as R

from truerig.geometry import inverse
from truerig.robots import JointRobot
from truerig.sim import look_at, smooth_joints
from truerig.solver import Camera

CAM = Camera(look_at(np.array([.95, .75, .55]), [.45, 0, .35]), 264, [320, 180])
TAU = 0.06


def film(path, seconds=12, hz=15, seed=5):
    """A tiny synthetic video: textured patches riding on the arm in front of a textured wall."""
    rng = np.random.default_rng(seed)
    t, q = smooth_joints(rng, seconds, hz, turn=.7)
    rob = JointRobot(t, q)
    wall = cv2.GaussianBlur(rng.integers(60, 200, (360, 640, 3), np.uint8), (0, 0), 2)
    spots = [(b, rng.normal(0, .05, 3) + [0, 0, .04], cv2.GaussianBlur(rng.integers(0, 255, (13, 13, 3), np.uint8), (0, 0), 1)) for b in range(len(rob.bodies)) for _ in range(9)]
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), hz, (640, 360))
    P = rob.at(t + TAU).pose
    for k in range(len(t)):
        im = wall.copy()
        for b, p, tex in spots:
            X = P[b, k, :3, :3] @ p + P[b, k, :3, 3]
            Y = X @ CAM.A[:3, :3].T + CAM.A[:3, 3]
            u, v = CAM.project(Y)
            if Y[2] > .2 and 10 < u < 630 and 10 < v < 350:
                M = np.float32([[1, 0, u - 6], [0, 1, v - 6]])
                a = cv2.warpAffine(np.full((13, 13), 255, np.uint8), M, (640, 360)) / 255.
                im = (im * (1 - a[..., None]) + cv2.warpAffine(tex, M, (640, 360)) * a[..., None]).astype(np.uint8)
        out.write(im)
    out.release()
    return t, q


@pytest.fixture(scope="session")
def folder(tmp_path_factory):
    """A plain recording whose logged camera is 12 cm out and whose clock is 60 ms out."""
    d = tmp_path_factory.mktemp("rec")
    t, q = film(d / "front.mp4")
    with open(d / "log.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t"] + [f"q{i + 1}" for i in range(7)])
        w.writerows(np.column_stack([t, q]).tolist())
    T = inverse(CAM.A)
    T[:3, 3] += [.12, 0, 0]
    rig = dict(name="bench", robot="panda", cameras=dict(front=dict(mounted="fixed", focal=264, fps=15, pose=dict(matrix=T.tolist(), convention="camera_in_robot"))))
    (d / "rig.json").write_text(json.dumps(rig))
    return d
