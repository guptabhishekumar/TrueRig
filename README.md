# TrueRig

Robot training data is video plus a motion log. If the camera was bumped after calibration, or the clock is off, the two disagree and a model learns the wrong thing. TrueRig measures that disagreement from the recording itself: no markers, no CAD model, no GPU.

For every camera it answers three things, each with a 95% range:

1. How far the logged calibration puts the hand from where the video shows it (mm).
2. How far apart the video clock and the robot clock are (ms).
3. Pass, fail, or can't tell. It does not guess.

It also gives the corrected camera pose, the joint angles at the true moment of each picture, the likely cause, and a signed certificate.

## Run

```
pip install -r requirements.txt
python -m truerig check FOLDER --fix fix.zip
python -m truerig serve
```

The app is at http://127.0.0.1:8000. `docker build -t truerig .` works too; data is kept in `/data`.

| Setting | Meaning |
|---|---|
| `TRUERIG_KEYS` | `name:key,name:key`. Each key opens its own workspace. Without it there is one open workspace, so set it before putting the app on a network. |
| `TRUERIG_HOME` | Where files are kept. |
| `TRUERIG_MAX_MB`, `TRUERIG_MAX_EPISODES`, `TRUERIG_WORKERS`, `TRUERIG_KEEP_DAYS` | Limits: 2048, 200, 2, 14. |

Expect 20 to 30 seconds of one CPU core per camera for a 25 second clip.

## Read next

- [What to send](docs/RIG.md)
- [How it works, and how well](docs/METHOD.md)

## Test

```
pip install pytest httpx && python -m pytest
```

The screen test needs Node with `jsdom` and `@napi-rs/canvas`: `node tests/ui/app.test.mjs WEB_FOLDER_WITH_DEMO`. `tools/build_demo.py` makes the example delivery from DROID files.
