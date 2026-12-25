"""Build web/demo from DROID raw episodes on disk.

python tools/build_demo.py OUT EPISODE_FOLDER[=Title][@start_share] ...

Pictures are written beside the app and never committed. DROID is CC BY 4.0; the app shows the credit.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from truerig.records import read_droid
from truerig.run import check_recording, summary
from truerig.scene import scene

COLS, ROWS, SHEETS, W, H, STEP = 4, 6, 2, 800, 450, 2


def one(a):
    i, spec, out = a
    cv2.setNumThreads(1)
    spec, _, start = spec.partition("@")
    folder, _, title = spec.partition("=")
    rec = read_droid(folder)
    cache = Path(folder) / "demo_result.json"
    if cache.exists():
        res = json.loads(cache.read_text())
    else:
        res = check_recording(rec)
        cache.write_text(json.dumps(res))
    res["title"], res["start"] = title or rec.name, 0.4
    sc = scene(rec, res, STEP)
    n = COLS * ROWS * SHEETS
    for c, (cam, item) in enumerate(zip(rec.cameras, sc["cameras"])):
        total = len(item["t"])
        a0 = int(np.clip(float(start or 0.35) * total - n / 2, 0, max(0, total - n)))
        for key in ("t", "line_log", "line_true", "hand", "hand_log"):
            if item.get(key):
                item[key] = item[key][a0:a0 + n]
        item["sheet"] = [COLS, ROWS]
        cap = cv2.VideoCapture(str(cam.video))
        frames, k = [], 0
        want = {(a0 + j) * STEP for j in range(len(item["t"]))}
        while len(frames) < len(want):
            ok, im = cap.read()
            if not ok:
                break
            if k in want:
                if cam.crop:
                    im = im[:, int(cam.crop[0] * im.shape[1]):int(cam.crop[1] * im.shape[1])]
                frames.append(cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA))
            k += 1
        for s in range(SHEETS):
            sheet = np.zeros((ROWS * H, COLS * W, 3), np.uint8)
            for j, im in enumerate(frames[s * COLS * ROWS:(s + 1) * COLS * ROWS]):
                y, x = divmod(j, COLS)
                sheet[y * H:(y + 1) * H, x * W:(x + 1) * W] = im
            cv2.imwrite(str(out / "f" / f"{i}_{c}_{s}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 74])
    (out / f"scene{i}.json").write_text(json.dumps(sc, separators=(",", ":")))
    return res


if __name__ == "__main__":
    out = Path(sys.argv[1])
    (out / "f").mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(3) as p:
        res = list(p.map(one, [(i, s, out) for i, s in enumerate(sys.argv[2:])]))
    (out / "result.json").write_text(json.dumps(dict(
        summary=summary(res), recordings=res, limits=dict(clock_ms=10, place_mm=30),
        credit="Recordings: DROID dataset, Khazatsky et al. 2024, CC BY 4.0, resized. Every number was measured by TrueRig from these files. Results describe these recordings, not the labs today."), separators=(",", ":")))
