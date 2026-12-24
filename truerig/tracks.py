"""Corner tracks from a video. Pyramidal Lucas-Kanade, checked forwards and backwards."""
import cv2
import numpy as np


def read_tracks(path, carried=False, seed_every=8, max_len=90, min_len=12, points=250, crop=None, max_frames=None, start=0, max_side=1280, progress=None):
    """Returns dict(fi, tid, uv, frames, width, height).

    carried  True when the camera rides on the arm: look everywhere. Otherwise look only where something moves.
    start    first frame to use, for files that hold several episodes
    crop     (x0, x1) as fractions of the width, for side-by-side stereo files
    """
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError("the video could not be opened")
    total = max(int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) - start, 0)
    if max_frames:
        total = min(total, max_frames)
    for _ in range(start):
        if not cap.grab():
            raise ValueError("the video ends before this episode starts")
    lk = dict(winSize=(21, 21), maxLevel=3, criteria=(3, 30, 0.01))
    prev, blur, rec, k, nxt, scale = None, [], [], 0, 0, 1.0
    live, ids, age = np.zeros((0, 2), np.float32), np.zeros(0, int), np.zeros(0, int)
    while max_frames is None or k < max_frames:
        ok, im = cap.read()
        if not ok:
            break
        if crop:
            w = im.shape[1]
            im = im[:, int(crop[0] * w):int(crop[1] * w)]
        g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        H, W = g.shape
        if max(H, W) > max_side:
            scale = max_side / max(H, W)
            g = cv2.resize(g, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        h, w = g.shape
        if prev is not None and len(live):
            p1, s1, _ = cv2.calcOpticalFlowPyrLK(prev, g, live[:, None], None, **lk)
            p0, s0, _ = cv2.calcOpticalFlowPyrLK(g, prev, p1, None, **lk)
            q = p1[:, 0]
            good = (s1[:, 0] > 0) & (s0[:, 0] > 0) & (np.abs(p0[:, 0] - live).max(1) < 0.5) & (age < max_len)
            good &= (q[:, 0] > 4) & (q[:, 1] > 4) & (q[:, 0] < w - 5) & (q[:, 1] < h - 5)
            live, ids, age = q[good], ids[good], age[good] + 1
        soft = cv2.GaussianBlur(g, (5, 5), 0)
        if k % seed_every == 0:
            mask = np.full(g.shape, 255, np.uint8)
            if not carried:
                d = cv2.absdiff(soft, blur[0] if blur else soft)
                mask = cv2.dilate((d > 12).astype(np.uint8) * 255, np.ones((9, 9), np.uint8))
            for p in live:
                cv2.circle(mask, (int(p[0]), int(p[1])), 9, 0, -1)
            c = cv2.goodFeaturesToTrack(g, points, 0.005, 9, mask=mask, blockSize=7)
            if c is not None:
                c = c[:, 0]
                live = np.vstack([live, c])
                ids = np.r_[ids, np.arange(nxt, nxt + len(c))]
                age = np.r_[age, np.zeros(len(c), int)]
                nxt += len(c)
        rec.append((np.full(len(ids), k), ids.copy(), live.copy()))
        prev = g
        blur = (blur + [soft])[-6:]
        k += 1
        if progress and k % 20 == 0:
            progress(k, total)
    if not k:
        raise ValueError("the video has no readable frames")
    fi, tid, uv = [np.concatenate(x) for x in zip(*rec)]
    fi, tid, uv = clean(fi, tid, uv, min_len)
    return dict(fi=fi, tid=tid, uv=uv / scale, frames=k, width=W, height=H)


def clean(fi, tid, uv, min_len=12, min_span=8.0):
    """Keep tracks that last and that travel; a point that never moves says nothing about motion."""
    uv = np.asarray(uv, float)
    n = int(tid.max()) + 1 if len(tid) else 0
    if not n:
        return fi, tid, uv
    lo, hi = np.full((n, 2), 1e9), np.full((n, 2), -1e9)
    np.minimum.at(lo, tid, uv)
    np.maximum.at(hi, tid, uv)
    keep = (np.bincount(tid, minlength=n) >= min_len) & (np.linalg.norm(hi - lo, axis=1) > min_span)
    m = keep[tid]
    return fi[m], (np.cumsum(keep) - 1)[tid[m]], uv[m]
