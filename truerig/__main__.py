"""python -m truerig check FOLDER [--clock 10] [--place 30] [--json out.json] [--fix out.zip]"""
import argparse
import json
import sys

from .audit import Limits
from .fix import bundle
from .records import BadRecording, read_any
from .run import check_recording, pool_rigs, summary

WORD = dict(**{"pass": "PASS"}, fail="FAIL", unsure="CAN'T TELL")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="truerig", description="Does the video agree with the robot's motion log?")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check a folder of recordings")
    c.add_argument("folder")
    c.add_argument("--clock", type=float, default=10, help="allowed clock error, ms")
    c.add_argument("--place", type=float, default=30, help="allowed placement error at the hand, mm")
    c.add_argument("--episodes", type=int, nargs="*")
    c.add_argument("--json")
    c.add_argument("--fix")
    s = sub.add_parser("serve", help="run the web app")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        import uvicorn
        uvicorn.run("truerig.server:app", host=a.host, port=a.port)
        return 0
    try:
        recs = read_any(a.folder, a.episodes)
    except BadRecording as e:
        print(f"Can't read this folder: {e}", file=sys.stderr)
        return 2
    res = []
    for r in recs:
        x = check_recording(r, Limits(a.clock, a.place))
        res.append(x)
        print(f"{WORD[x['verdict']]:<11}{r.name}")
        for m in x["cameras"]:
            line = f"  {m['camera']}: "
            if "clock" in m:
                line += f"clock {m['clock']['offset_ms']:+.0f} ms (+/-{m['clock']['half_ms']:.0f})"
            if "place" in m:
                line += f", {m['place']['off_mm']:.0f} mm off at the hand (+/-{m['half']['place_mm']:.0f})"
            if m.get("cause"):
                line += f". {m['cause']['text']}"
            if m.get("why"):
                line += f". {m['why']}"
            print(line)
    for g in pool_rigs(recs, res, Limits(a.clock, a.place)):
        print(f"RIG {WORD[g['verdict']]:<11}{g['camera']} over {len(g['recordings'])} recordings: {g['off_mm']:.0f} mm off (+/-{g['half_mm']:.0f})" + ("" if g["steady"] else ". The camera moved between recordings."))
    print(json.dumps(summary(res)))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(dict(summary=summary(res), recordings=res), f, indent=1)
    if a.fix:
        with open(a.fix, "wb") as f:
            f.write(bundle(recs, res))
    return 1 if any(r["verdict"] == "fail" for r in res) else 0


if __name__ == "__main__":
    sys.exit(main())
