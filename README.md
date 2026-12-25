<div align="center">

# TrueRig

**Does the robot's video agree with its own log?**

Robot training data is video plus a motion log. If the camera was bumped after
calibration, or the clock is off, the two disagree and a model learns the wrong
thing. TrueRig measures that disagreement from the recording itself.

No markers. No CAD model. No GPU.

<img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
<img src="https://img.shields.io/badge/NumPy_and_SciPy-solver-013243?style=flat-square&logo=numpy&logoColor=white" alt="NumPy and SciPy">
<img src="https://img.shields.io/badge/OpenCV-tracking-5C3EE8?style=flat-square&logo=opencv&logoColor=white" alt="OpenCV">
<img src="https://img.shields.io/badge/FastAPI-web_app-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
<img src="https://img.shields.io/badge/Docker-ready-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker">
<a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-8a8175?style=flat-square" alt="License"></a>

[What to send](docs/RIG.md) &nbsp;&middot;&nbsp;
[How it works, and how well](docs/METHOD.md) &nbsp;&middot;&nbsp;
[Run the validation again](validation/README.md)

</div>

---

## What it is

For every camera in a recording, TrueRig answers three questions. The first two come
with a 95% range.

| Question | Answer |
|---|---|
| **Where is the camera, really?** | How far the logged calibration puts the hand from where the video shows it, in mm |
| **When was each picture taken?** | How far apart the video clock and the robot clock are, in ms |
| **Can this recording be trusted?** | Pass, fail, or can't tell. It does not guess |

It also gives back what is needed to repair the data: the corrected camera pose, the joint
angles at the true moment of each picture, the likely cause, and a signed certificate.

---

## What it found

In 94 recordings picked at random from 12 labs of [DROID](https://droid-dataset.github.io),
the public Franka dataset, 231 of 279 cameras could be answered.

- **31% of fixed cameras** had a logged pose that puts the hand more than 5 cm from where
  the video shows it. The median was 25 mm.
- **13 of 65 answered wrist views** were upside down against their calibration, in 9 labs.
- **On points kept out of the solve**, the corrected camera missed by 1.07 px on fixed
  cameras and 0.80 px on wrist cameras. The logged one missed by 2.51 px and 6.05 px.

These results describe those recordings, not the labs today.

---

## How it works

```mermaid
flowchart LR
  V["Video"] --> T["Track<br/>follow corners,<br/>forwards and back"]
  L["Motion log<br/>joint angles"] --> M["Move<br/>where every arm link<br/>is at any time"]
  T --> S["Solve<br/>camera, lens, clock<br/>and sensor readout"]
  M --> S
  S --> C["Compare<br/>with the logged<br/>calibration"]
  C --> A["Answer<br/>pass, fail<br/>or can't tell"]
  A --> F["Repair<br/>pose, clock,<br/>certificate"]
```

One model explains every tracked point:

```
pixel = lens(camera * link motion(t + clock + row * readout) * point)
```

No starting guess from the log is needed. [The method notes](docs/METHOD.md) have the
details.

### When it refuses

An answer is pass or fail only when the whole 95% range is on one side of the limit. It
says "can't tell" when the arm hardly moves, when too few points are seen, or when the
solve disagrees with itself. The refusal rules were set on six labs and frozen before the
other six were opened.

### How well it does

| Test on real recordings | Result |
|---|---|
| Fixed cameras, left and right eye solved apart, against the factory geometry | median 6.4 mm and 0.63 deg |
| Wrist cameras, same test | median 4.0 mm and 0.45 deg |
| Clock, 231 views, against the 41 ms the recording code subtracts | median 42.6 ms, 98.3% within 5 ms |
| Refused | 10% of fixed views, 24% of wrist views |

---

## Quick start

Python 3.10 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Fetch one public DROID recording, about 20 MB, into data/
python validation/get.py robotics/droid_raw/1.0.1/RAIL/success/2023-04-26/Wed_Apr_26_16:06:32_2023/

# Check it, and write the corrections
python -m truerig check data/RAIL__Wed_Apr_26_16-06-32_2023 --fix fix.zip
```

```
FAIL       RAIL+80edfcb1+2023-04-26-16h-06m-32s
  fixed 20521388: clock +43 ms (+/-3), 84 mm off at the hand (+/-13). The camera or the robot base was moved after calibration, or the calibration run went wrong.
  fixed 24259877: clock +42 ms (+/-5), 15 mm off at the hand (+/-34)
  wrist: clock +45 ms (+/-4), 16 mm off at the hand (+/-22). Too little of the scene could be followed.
```

Expect 8 to 30 seconds of one CPU core per camera for a 25 second clip, depending on the
machine. `--clock` and `--place` set the allowed error, 10 ms and 30 mm by default. The
command exits with 0 when nothing fails, 1 when something does, and 2 when the folder
cannot be read, so it can guard a data pipeline.

### The web app

```bash
python -m truerig serve          # http://127.0.0.1:8000
```

Drop in a zip and slide from Logged to Corrected to watch the line move onto the arm.
Files stay on the machine that runs it. The API is described at `/api/docs`.

With Docker:

```bash
docker build -t truerig .
docker run -p 127.0.0.1:8000:8000 -v truerig:/data truerig
```

| Setting | Meaning |
|---|---|
| `TRUERIG_KEYS` | `name:key,name:key`. Each key opens its own workspace. **Without it there is one open workspace, so set it before putting the app on a network** |
| `TRUERIG_HOME` | Where files are kept |
| `TRUERIG_MAX_MB` | Largest upload, 2048 by default |
| `TRUERIG_MAX_EPISODES` | Most recordings in one check, 200 by default |
| `TRUERIG_WORKERS` | Checks run at the same time, 2 by default |
| `TRUERIG_KEEP_DAYS` | Days before a check is deleted, 14 by default |

---

## Bring your own recording

| Layout | What to send |
|---|---|
| **DROID** | The raw episode folder, as it is |
| **LeRobot v2.1 or v3** | The dataset folder, plus a `rig.json` |
| **Anything else** | `rig.json`, `log.csv` and one video per camera |

About 15 seconds with some wrist turning is enough. A fixed camera must see the arm, and a
wrist camera needs a scene with some texture. [What to send](docs/RIG.md) has every field.

---

## What works today

| | Status |
|---|:---:|
| Franka arms, fixed and wrist cameras | Tested on real recordings |
| Several recordings of one rig, pooled for a sharper answer | Tested on real recordings |
| Other arms, from a URDF | Built, not yet tested on real recordings |
| LeRobot reader | Built, tested only on made-up recordings |
| Sliding joints | Not supported |
| Video of people, with no robot log | Not supported |

**Know this before you rely on it.** One recording gives placement to about 18 mm either
way, so TrueRig cannot certify a 2 to 5 mm tip error. If the joint readings themselves are
wrong, it sees a misfit but does not say which joint. The
[method notes](docs/METHOD.md#limits) list every limit.

---

## Where things are

| Path | What |
|---|---|
| `truerig/` | The engine, the command line and the API |
| `web/` | The web app, plain JavaScript with no build step |
| `docs/` | What to send, and the method with its results |
| `validation/` | The scripts behind the published numbers |
| `tools/build_demo.py` | Makes the example delivery the web app opens with |
| `tests/` | Engine, API and screen tests |

## Testing

```bash
pip install pytest httpx
python -m pytest
```

The screen test needs Node with `jsdom` and `@napi-rs/canvas`, and an example delivery
built from DROID episode folders:

```bash
python tools/build_demo.py web/demo EPISODE_FOLDER ...
npm install --no-save jsdom @napi-rs/canvas
node tests/ui/app.test.mjs web
```

---

<div align="center">

**Apache License 2.0. Copyright 2026 Abhishek Gupta.**
See [LICENSE](LICENSE).

Example recordings: [DROID](https://droid-dataset.github.io), Khazatsky et al. 2024, CC BY 4.0.
Typeface: Archivo, [SIL Open Font License](web/font/OFL.txt).

<sub>Designed and built with precision by <a href="https://github.com/guptabhishekumar">Abhishek Gupta</a></sub>

</div>
