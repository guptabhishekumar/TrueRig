# Bring your own recording

Zip one folder (or several) and drop it in. Three layouts are read.

**DROID.** The raw episode folder: `trajectory.h5`, `metadata_*.json` and the mp4 files.

**LeRobot v2.1 or v3.** The dataset folder as it is, plus a `rig.json` beside `meta/`.

**Anything else.** `rig.json`, `log.csv` and one video per camera.

## log.csv

A header and one row per robot reading. `t` is in seconds. Then either joint angles (`q1, q2, ...`) or the hand pose (`x, y, z, qx, qy, qz, qw`, metres, base frame).

## rig.json

```json
{
  "urdf": "robot.urdf",
  "tip": "tool0",
  "joint_units": "degrees",
  "joints": ["q1", "q2", "q3", "q4", "q5", "q6"],
  "cameras": {
    "front": {
      "video": "front.mp4",
      "mounted": "fixed",
      "times": "front_times.csv",
      "focal": 610, "centre": [640, 360],
      "pose": {"xyz": [0.6, -0.5, 0.4], "quat_xyzw": [0, 0, 0, 1], "convention": "camera_in_robot"}
    },
    "wrist": {"video": "wrist.mp4", "mounted": "hand"}
  }
}
```

| Field | Meaning |
|---|---|
| `robot` | `"panda"` for Franka Panda or FR3. Otherwise give `urdf`. With neither, `log.csv` must hold the hand pose. |
| `joints` | Column names. For LeRobot, the feature name (default `observation.state`) with `joint_range: [0, 6]` to leave out the gripper. |
| `joint_units` | `radians` (default) or `degrees`. |
| `joint_signs`, `joint_offsets` | Optional, radians, applied as `angle * sign + offset`. |
| `mounted` | `fixed` or `hand`. |
| `times` | Optional file with one time per frame, same clock as `t`. Without it, `fps` and `start` are used. |
| `focal`, `centre` | Pixels of the full-size video. Optional, but a known focal length makes the answer sharper. |
| `pose` | Optional. The calibration to be checked. A 4x4 `matrix`, or `xyz` with `quat_xyzw` or `rpy`. For a hand camera the pose is relative to the hand. |

Only turning joints are supported. The camera must see the arm for fixed cameras, and a textured scene for hand cameras. About 15 seconds with some wrist turning is enough.
