"""A printable certificate."""
from html import escape as e

WORD = {"pass": "Pass", "fail": "Fail", "unsure": "Can't tell"}
CSS = """@page{size:A4;margin:16mm}*{box-sizing:border-box}body{font:14px/1.5 'Helvetica Neue',Arial,sans-serif;color:#111;max-width:820px;margin:32px auto;padding:0 20px}
h1{font-size:34px;line-height:1.1;margin:0 0 6px}h2{font-size:17px;margin:28px 0 6px}table{width:100%;border-collapse:collapse;margin:8px 0}
th,td{text-align:left;padding:7px 8px 7px 0;border-bottom:1px solid #ccc;vertical-align:top}th{font-weight:600}.n{text-align:right;font-variant-numeric:tabular-nums}
.fail{color:#c22f00;font-weight:700}.pass{color:#0647c8;font-weight:700}.unsure{color:#555;font-weight:700}small,.dim{color:#555}code{font-size:11px;overflow-wrap:anywhere}.wrap{overflow-x:auto}"""


def _num(v, unit, sign=False):
    return "" if v is None else f"{v:+.0f} {unit}" if sign else f"{v:.0f} {unit}"


def page(cert):
    b = cert["body"]
    s = b["summary"]
    rows = []
    for r in b["recordings"]:
        for i, c in enumerate(r["cameras"]):
            ck, pl, h = c.get("clock"), c.get("place"), c.get("half", {})
            note = (c.get("cause") or {}).get("text") or c.get("why") or ""
            rows.append(f"<tr><td>{e(r['name']) if i == 0 else ''}</td><td>{e(c['camera'])}</td><td class={c['verdict']}>{WORD[c['verdict']]}</td>"
                        f"<td class=n>{_num(ck['offset_ms'], 'ms', True) + ' ± ' + _num(ck['half_ms'], 'ms') if ck else ''}</td>"
                        f"<td class=n>{_num(pl['off_mm'], 'mm') + ' ± ' + _num(h.get('place_mm'), 'mm') if pl else ''}</td><td>{e(note)}</td></tr>")
    files = "".join(f"<tr><td>{e(r['name'])}</td><td>{e(k)}</td><td><code>{e(v)}</code></td></tr>" for r in b["recordings"] for k, v in r["files"].items())
    head = f"{s['pass']} of {s['episodes']} recordings pass" if s["episodes"] != 1 else f"This recording: {WORD[b['recordings'][0]['verdict']].lower()}"
    return f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width"><title>TrueRig certificate</title><style>{CSS}</style>
<h1>{e(head)}</h1><p class=dim>{e(b['delivery'])}, checked {e(b['made'][:10])} with TrueRig {e(b['engine'])}. Check {e(b['check'])}.</p>
<p>A camera passes when its clock is within {b['limits']['clock_ms']:g} ms of the robot log and the logged calibration places the hand within {b['limits']['place_mm']:g} mm of where the video shows it.
The ± figures are 95% ranges. When a range straddles the limit, the answer is "can't tell".</p>
<h2>Results</h2><div class=wrap><table><tr><th>Recording<th>Camera<th>Result<th class=n>Clock offset<th class=n>Placement error<th>Notes</tr>{''.join(rows)}</table></div>
<h2>Files checked (SHA-256)</h2><div class=wrap><table>{files}</table></div>
<h2>What this does not say</h2><p>It does not judge the task, the labels, consent or licences. It measures agreement between video and motion log, not the absolute accuracy of the robot.</p>
<p><small>Signed with Ed25519. Signature <code>{e(cert['signature'])}</code>, public key <code>{e(cert['public_key'])}</code>.</small></p></html>"""
