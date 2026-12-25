"use strict";
{
  const $ = id => document.getElementById(id), stage = $("stage"), rig = $("rig");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const WORD = { pass: "Pass", fail: "Fail", unsure: "Can't tell" };
  const S = { src: null, res: null, rec: 0, cam: 0, scene: null, k: 0, mix: 0, playing: false, yaw: -0.7, pitch: 0.45, filter: "all", imgs: new Map(), server: null, turn: 0 };
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
  const cm = v => v >= 100 ? `${(v / 10).toFixed(0)} cm` : v >= 20 ? `${(v / 10).toFixed(1)} cm` : `${v.toFixed(0)} mm`;
  const ms = v => `${Math.round(Math.abs(v))} ms`;
  const R = () => S.res.recordings[S.rec], C = () => R().cameras[S.cam], G = () => S.scene.cameras[S.cam];
  const title = r => r.title || r.name;

  // ---- words
  function answer() {
    const c = C(), r = R(), p = c.place, k = c.clock, L = S.res.limits;
    $("verdict").className = c.verdict;
    $("verdict").textContent = `${WORD[c.verdict]}: ${c.carriedName || (c.mounted === "on the arm" ? "wrist camera" : c.camera)}`;
    let h, s;
    if (c.why || !k) { h = "This recording can't settle it."; s = c.why || "Not enough moved in the picture."; }
    else if (p && p.verdict === "fail") { h = `The log puts this hand ${cm(p.off_mm)} from where it is.`; s = c.mounted === "on the arm" ? "Blue dots are points on the scene. Slide from Logged to Corrected and watch the orange ones land on them." : "Slide from Logged to Corrected and watch the line move onto the arm."; }
    else if (k.verdict === "fail") { h = `The video and the log are ${ms(k.offset_ms)} apart.`; s = !p ? "The clock is off by more than you allow. This log had no camera position to check." : p.verdict === "pass" ? "The camera position holds up. The clock does not." : `The clock is off by more than you allow. The camera is likely within ${cm(p.off_mm + c.half.place_mm)}, too close to your limit to call.`; }
    else if (c.verdict === "pass") { h = "The video agrees with the log."; s = p ? "Camera position and clock are both inside your limits." : "The clock is inside your limit. This log had no camera position to check."; }
    else { h = "Too close to call."; s = `The likely error straddles your limit of ${L.place_mm} mm or ${L.clock_ms} ms, so this is not called a pass.`; }
    $("head").textContent = h; $("say").textContent = s;
    const rows = [];
    if (p) {
      rows.push(["Hand misplaced by", `${p.off_mm.toFixed(0)} mm`, `± ${c.half.place_mm.toFixed(0)}`]);
      if (p.off_px != null) rows.push(["In the picture", `${p.off_px.toFixed(0)} px`]);
      rows.push(["Camera moved by", `${p.camera_mm.toFixed(0)} mm, ${p.turn_deg.toFixed(1)}°`]);
    }
    if (p && p.settled_by) rows.push([`Settled by ${p.settled_by} recordings`, `${p.rig_off_mm.toFixed(0)} mm`, `± ${p.rig_half_mm.toFixed(0)}`]);
    if (k) rows.push(["Clock offset", `${k.offset_ms > 0 ? "+" : ""}${k.offset_ms.toFixed(0)} ms`, `± ${k.half_ms.toFixed(0)}`]);
    if (c.used) rows.push(["Points that testified", c.used.toLocaleString("en")]);
    $("facts").replaceChildren(...rows.flatMap(([a, b, x]) => { const d = el("dd", b); if (x) d.append(" ", el("small", x)); return [el("dt", a), d]; }));
    $("cause").textContent = c.cause ? c.cause.text : (r.notes || [])[0] || (c.notes || [])[0] || "";
    // evidence
    const show = !!(k && k.curve);
    $("why").hidden = !show;
    if (show) {
      const early = k.offset_ms > 0;
      $("clockT").textContent = k.verdict === "pass" ? "The clock holds" : `Each picture shows the arm ${ms(k.offset_ms)} ${early ? "later" : "earlier"} than its time stamp`;
      $("clockS").textContent = "Mismatch between video and log, in pixels, as the clock is shifted. The dip is the true offset.";
      $("rigT").textContent = p ? `Camera: ${p.camera_mm.toFixed(0)} mm and ${p.turn_deg.toFixed(1)}° from its calibration` : "Camera position, found from motion";
      $("rigS").textContent = c.mounted === "on the arm" ? "Seen from the hand. Drag to turn." : "Orange is the calibration in the log, blue is what the video shows. Drag to turn.";
    }
    const A = $("actions"); A.replaceChildren();
    if (S.src.id !== "example") {
      for (const [t, h, q] of [["Download corrections", `api/checks/${S.src.id}/fix.zip`, "go"], ["Certificate", `checks/${S.src.id}/report`, "quiet"], ["Signed file", `api/checks/${S.src.id}/certificate.json`, "quiet"]]) { const a = el("a", t, q); a.href = h; if (h.startsWith("checks")) a.target = "_blank"; A.append(a); }
    }
    $("credit").textContent = S.res.credit || "";
  }

  // ---- picture
  function image(k) {
    const g = G(), f = S.src.frame(S.rec, S.cam, k, g.sheet, g.step);
    let i = S.imgs.get(f.url);
    if (!i) {
      i = new Image(); i.decoding = "async";
      i.onload = () => { i.ok = true; if (S.scene && S.src.frame(S.rec, S.cam, S.k, G().sheet, G().step).url === f.url) paint(); };
      i.onerror = () => { i.bad = true; $("loading").hidden = false; $("loading").textContent = "This frame can't be shown"; };
      i.src = f.url;
      S.imgs.set(f.url, i);
      if (S.imgs.size > 400) S.imgs.delete(S.imgs.keys().next().value);
    }
    const w = i.naturalWidth / (g.sheet ? g.sheet[0] : 1), h = i.naturalHeight / (g.sheet ? g.sheet[1] : 1), n = f.cell || 0;
    return { img: i, ok: i.ok, bad: i.bad, x: (n % (g.sheet ? g.sheet[0] : 1)) * w, y: Math.floor(n / (g.sheet ? g.sheet[0] : 1)) * h, w, h };
  }
  let shown = null;
  function paint() {
    if (!S.scene) return;
    const g = G(), i = image(S.k), W = stage.clientWidth, H = stage.clientHeight, dpr = Math.min(devicePixelRatio || 1, 2), x = stage.getContext("2d");
    if (stage.width !== Math.round(W * dpr)) { stage.width = Math.round(W * dpr); stage.height = Math.round(H * dpr); }
    x.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (i.ok) shown = i;
    $("loading").hidden = !!(shown && shown.ok);
    x.fillStyle = "#0c0d0e"; x.fillRect(0, 0, W, H);
    const w0 = g.width || 1280, h0 = g.height || 720, k = Math.min(W / w0, H / h0), ox = (W - w0 * k) / 2, oy = (H - h0 * k) / 2;
    x.save(); x.beginPath(); x.rect(ox, oy, w0 * k, h0 * k); x.clip(); x.translate(ox, oy);
    if (shown && shown.ok) x.drawImage(shown.img, shown.x, shown.y, shown.w, shown.h, 0, 0, w0 * k, h0 * k);
    const Lf = g.lens, Ll = g.lens_log && g.lens_log[1] != null ? [...g.lens_log, 0] : Lf && [Lf[0], w0 / 2, h0 / 2, 0], s = S.mix / 100;
    if (g.carried) {
      const a = Math.floor(g.hand.length / 2), hand = g.hand[S.k], spot = [g.hand[a][3], g.hand[a][7], g.ground || 0], fr = (g.first || 0) + S.k * g.step;
      const mark = (M, L, c, r) => g.points && g.points.length ? Draw.dots(x, M, L, g.points, fr, c, k, r) : Draw.grid(x, M, L, spot, c, k);
      if (g.logged && Ll && s < .999) {
        const M = g.found && s > 0 ? Draw.mixPose(g.logged, g.found, s) : g.logged, h = g.hand_log && s < .5 ? g.hand_log[S.k] : hand;
        mark(Draw.handToCam(M, h), Ll.map((v, j) => Draw.mix(v, (Lf || Ll)[j], s)), Draw.LOG, 5);
      }
      if (g.found) mark(Draw.handToCam(g.found, hand), Lf, Draw.VID, 4);
    } else {
      if (g.found && Lf) Draw.arm(x, g.found, Lf, g.line_true[S.k], Draw.VID, k);
      if (g.logged && Ll && s < .999) {
        const M = g.found && s > 0 ? Draw.mixPose(g.logged, g.found, s) : g.logged, line = g.line_log[S.k].map((p, i) => p.map((v, j) => Draw.mix(v, g.line_true[S.k][i][j], s)));
        Draw.arm(x, M, Lf ? Ll.map((v, j) => Draw.mix(v, Lf[j], s)) : Ll, line, Draw.LOG, k);
      }
    }
    x.restore();
    $("time").value = S.k;
    $("time").setAttribute("aria-valuetext", `${g.t[S.k].toFixed(1)} seconds`);
    paintRig();
    for (let n = 1; n < (g.sheet ? 26 : 6); n += g.sheet ? 25 : 1) image((S.k + n) % g.t.length);
  }
  function paintRig() {
    if ($("why").hidden || !S.scene) return;
    const g = G(), W = rig.clientWidth, H = rig.clientHeight, dpr = Math.min(devicePixelRatio || 1, 2), x = rig.getContext("2d");
    if (!W) return;
    if (rig.width !== Math.round(W * dpr)) { rig.width = Math.round(W * dpr); rig.height = Math.round(H * dpr); }
    x.setTransform(dpr, 0, 0, dpr, 0, 0);
    const css = getComputedStyle(document.documentElement), ink = getComputedStyle(rig).color, probe = $("clockS"), soft = getComputedStyle(probe).color;
    const T = g.carried ? (h => [h.slice(0, 4), h.slice(4, 8), h.slice(8, 12), [0, 0, 0, 1]])(g.hand[S.k]) : null, cams = [];
    for (const [M, color] of [[g.logged, css.getPropertyValue("--log").trim()], [g.found, css.getPropertyValue("--vid").trim()]]) if (M) { const P = T ? Draw.mul(T, Draw.inv(M)) : Draw.inv(M); cams.push({ pose: P, at: [P[0][3], P[1][3], P[2][3]], color }); }
    Draw.rig(x, W, H, { line: g.line_true[S.k], cams, yaw: S.yaw, pitch: S.pitch, ink, soft });
  }
  function evidence() {
    const c = C();
    if (!$("why").hidden) Draw.curve($("curve"), c.clock.curve, c.clock.offset_ms, c.clock.half_ms, S.res.limits.clock_ms);
    $("curve").setAttribute("aria-label", c.clock ? `Mismatch is smallest at ${c.clock.offset_ms} milliseconds` : "");
  }

  // ---- moving between things
  function cams() {
    $("cams").replaceChildren(...R().cameras.map((c, i) => { const b = el("button", c.mounted === "on the arm" ? "Wrist" : R().cameras.filter(x => x.mounted !== "on the arm").length > 1 ? `Fixed ${i + 1}` : "Fixed"); b.type = "button"; b.role = "tab"; b.setAttribute("aria-selected", i === S.cam); b.onclick = () => pick(S.rec, i); return b; }));
  }
  async function pick(rec, cam) {
    const turn = ++S.turn, same = rec === S.rec && S.scene;
    if (!same) { const sc = await S.src.scene(rec); if (turn !== S.turn) return; S.scene = sc; S.k = 0; }
    const at = same ? S.k / Math.max(1, G().t.length - 1) : null;
    S.rec = rec; S.cam = cam ?? worst(R());
    S.k = at != null ? Math.round(at * (G().t.length - 1)) : Math.floor(G().t.length * (R().start || .35));
    shown = null; S.mix = 0; $("mix").value = 0;
    $("time").max = G().t.length - 1; $("mixWrap").style.visibility = G().logged && G().found ? "" : "hidden";
    $("legend").hidden = !G().logged && !G().found;
    cams(); answer(); evidence(); paint(); list();
  }
  const worst = r => { const s = c => (c.verdict === "fail" ? 1e6 : 0) + (c.place ? c.place.off_mm : 0); return r.cameras.reduce((b, c, i, a) => s(c) > s(a[b]) ? i : b, 0); };
  async function open(src, rec = 0) {
    stop(); document.body.classList.remove("empty");
    try {
      S.src = src; S.scene = null; S.res = await src.result(); S.filter = "all"; S.imgs.clear();
      await pick(Math.min(rec, S.res.recordings.length - 1));
      history();
    } catch (e) { src === Source.example && e.status === 404 ? noExample() : e.key ? askKey() : ($("loading").hidden = false, $("loading").textContent = e.message); }
  }

  // a fresh copy of the source has no example delivery: show the newest finished check, or say how to start
  async function noExample() {
    S.noExample = true;
    const c = (await Source.list().catch(() => [])).find(c => c.status === "done");
    if (c) return open(Source.check(c.id));
    S.res = null; document.body.classList.add("empty");
    $("verdict").textContent = ""; $("head").textContent = "Nothing checked yet.";
    $("say").textContent = "Press Check a recording and drop in a zip of robot video with its motion log.";
  }

  // ---- list
  function list() {
    const s = S.res.summary, r = S.res.recordings, f = { all: "All", fail: "Fail", unsure: "Can't tell", pass: "Pass" };
    $("listT").textContent = S.src.id === "example" ? "Example delivery" : "This delivery";
    $("sum").textContent = `${s.fail} of ${s.episodes} fail, ${s.unsure} can't be told, ${s.pass} pass.` + (s.clock_ms != null ? ` The usual clock offset is ${Math.round(s.clock_ms)} ms.` : "");
    $("filters").replaceChildren(...Object.entries(f).filter(([k]) => k === "all" || s[k]).map(([k, t]) => { const b = el("button", `${t} ${k === "all" ? s.episodes : s[k]}`); b.type = "button"; b.setAttribute("aria-pressed", S.filter === k); b.onclick = () => { S.filter = k; list(); }; return b; }));
    $("list").replaceChildren(...r.map((x, i) => [x, i]).filter(([x]) => S.filter === "all" || x.verdict === S.filter).map(([x, i]) => {
      const li = el("li"), b = el("button"), p = x.cameras.filter(c => c.place && !c.why).map(c => c.place.off_mm);
      b.type = "button"; b.setAttribute("aria-current", i === S.rec);
      b.append(el("b", title(x)), el("b", WORD[x.verdict], x.verdict), el("span", p.length ? `Worst camera ${cm(Math.max(...p))} off` : "No placement to compare"), el("span", x.clock ? `${x.clock.offset_ms > 0 ? "+" : ""}${Math.round(x.clock.offset_ms)} ms` : ""));
      b.onclick = () => { pick(i); if (innerWidth < 900) drawer(false); };
      li.append(b); return li;
    }));
    rigs();
  }
  function rigs() {
    const G = S.res.rigs || [], box = $("rigs"); box.replaceChildren();
    if (!G.length) return;
    box.append(el("h3", "Cameras across recordings"));
    for (const g of G) {
      const d = el("div", null, "rigrow"), who = title(S.res.recordings[g.recordings[0]]).replace(/,? (take|recording) \d+$/, "");
      d.append(el("b", `${who}, ${/wrist/.test(g.camera) ? "wrist" : g.camera}`), el("b", WORD[g.verdict], g.verdict),
        el("span", g.steady ? `${g.off_mm.toFixed(0)} mm off, ± ${g.half_mm.toFixed(0)}, from ${g.recordings.length} recordings` : `Moved during these ${g.recordings.length} recordings`));
      box.append(d);
    }
  }
  async function history() {
    const H = $("history"); H.replaceChildren();
    if (!S.server || S.server.needsKey) return;
    const L = await Source.list().catch(() => []);
    if (S.src.id !== "example" && !S.noExample) { const b = el("button", "Open the example delivery", "quiet"); b.type = "button"; b.style.marginTop = "18px"; b.onclick = () => open(Source.example); H.append(b); }
    if (!L.length) return;
    H.append(el("h3", "Your checks"));
    for (const c of L) {
      const b = el("button", null, "open"); b.type = "button";
      b.append(el("b", c.name), el("b", c.status === "done" ? (c.summary.fail ? `${c.summary.fail} fail` : c.summary.unsure ? "Can't tell" : "Pass") : c.status === "failed" ? "Stopped" : `${Math.round(c.progress * 100)}%`), el("span", c.error || c.doing || new Date(c.created * 1000).toLocaleString()));
      b.disabled = c.status !== "done"; b.onclick = () => open(Source.check(c.id)); H.append(b);
      if (c.status === "done" || c.status === "failed") { const d = el("button", "Delete", "quiet"); d.type = "button"; d.setAttribute("aria-label", `Delete ${c.name}`); d.onclick = async () => { if (d.dataset.sure) { await Source.remove(c.id); S.src.id === c.id ? open(Source.example) : history(); } else { d.dataset.sure = 1; d.textContent = "Delete for good"; } }; H.append(d); }
    }
  }
  function drawer(on) { $("drawer").hidden = !on; $("openList").setAttribute("aria-expanded", on); if (on) { history(); $("closeList").focus(); } else $("openList").focus(); }

  // ---- playback
  let last = 0;
  function tick(t) {
    if (!S.playing) return;
    const g = G(), dt = (g.t[g.t.length - 1] - g.t[0]) / g.t.length * 1000;
    if (t - last > dt) { const n = (S.k + 1) % g.t.length, i = image(n); if (i.ok || i.bad) { S.k = n; last = t; paint(); } }
    requestAnimationFrame(tick);
  }
  const stop = () => { S.playing = false; $("toggle").textContent = "Play"; $("toggle").setAttribute("aria-label", "Play"); };
  $("toggle").onclick = () => { if (S.playing) return stop(); S.playing = true; $("toggle").textContent = "Pause"; $("toggle").setAttribute("aria-label", "Pause"); requestAnimationFrame(tick); };
  $("time").oninput = e => { stop(); S.k = +e.target.value; paint(); };
  $("mix").oninput = e => { S.mix = +e.target.value; paint(); };
  let grab = null;
  rig.onpointerdown = e => { grab = [e.clientX, e.clientY, S.yaw, S.pitch]; rig.setPointerCapture(e.pointerId); };
  rig.onpointermove = e => { if (grab) { S.yaw = grab[2] + (e.clientX - grab[0]) / 160; S.pitch = Math.max(-.1, Math.min(1.5, grab[3] + (e.clientY - grab[1]) / 200)); paintRig(); } };
  rig.onpointerup = rig.onpointercancel = () => { grab = null; };
  addEventListener("keydown", e => {
    if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName) || document.querySelector("dialog[open]")) return;
    if (e.key === "Escape" && !$("drawer").hidden) return drawer(false);
    if (!S.scene) return;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") { stop(); const n = G().t.length; S.k = (S.k + (e.key === "ArrowRight" ? 1 : n - 1)) % n; paint(); }
  });

  // ---- new check
  $("sample").textContent = JSON.stringify({ urdf: "robot.urdf", joint_units: "degrees", joints: ["q1", "q2", "q3", "q4", "q5", "q6"], cameras: { front: { video: "front.mp4", mounted: "fixed", focal: 610, pose: { xyz: [0.6, -0.5, 0.4], quat_xyzw: [0, 0, 0, 1], convention: "camera_in_robot" } }, wrist: { video: "wrist.mp4", mounted: "hand" } } }, null, 1);
  $("copy").onclick = async () => { try { await navigator.clipboard.writeText($("sample").textContent); $("copy").textContent = "Copied"; } catch { $("copy").textContent = "Select the text to copy it"; } };
  $("openNew").onclick = () => { if (S.server && S.server.needsKey) return askKey(); $("new").showModal(); if (!S.server) { $("formMsg").textContent = "This preview shows finished results only. Checks run in the installed app."; $("send").disabled = true; } };
  $("closeNew").onclick = () => $("new").close();
  $("file").onchange = () => { const f = $("file").files[0]; $("dropT").textContent = f ? `${f.name} (${(f.size / 1e6).toFixed(0)} MB)` : "Drop a zip here, or choose one"; $("formMsg").textContent = ""; };
  for (const t of ["dragover", "dragleave", "drop"]) $("drop").addEventListener(t, e => { e.preventDefault(); $("drop").classList.toggle("over", t === "dragover"); if (t === "drop" && e.dataTransfer.files.length) { $("file").files = e.dataTransfer.files; $("file").onchange(); } });
  $("form").onsubmit = async e => {
    e.preventDefault();
    const f = $("file").files[0];
    if (!f) return void ($("formMsg").textContent = "Choose a zip file first.");
    if (f.size > S.server.max_mb * 1e6 * 1.048) return void ($("formMsg").textContent = `The limit is ${S.server.max_mb} MB per file.`);
    const data = new FormData($("form")); $("formBody").hidden = true; $("busy").hidden = false; $("formMsg").textContent = "";
    const fail = m => { $("formBody").hidden = false; $("busy").hidden = true; $("formMsg").textContent = m; };
    try {
      const c = await Source.send(data, (a, b) => { $("busyT").textContent = "Sending the file"; $("bar").value = a / b; $("busyS").textContent = `${(a / 1e6).toFixed(0)} of ${(b / 1e6).toFixed(0)} MB`; });
      for (;;) {
        await new Promise(r => setTimeout(r, 900));
        const s = await Source.status(c.id);
        if (s.status === "failed") return fail(`${s.error[0].toUpperCase()}${s.error.slice(1)}.`.replace("..", "."));
        if (s.status === "done") { $("new").close(); $("form").reset(); $("file").onchange(); $("formBody").hidden = false; $("busy").hidden = true; return open(Source.check(c.id)); }
        $("busyT").textContent = s.doing || "Checking"; $("bar").value = s.progress; $("busyS").textContent = "You can close this window. The result will wait under Recordings.";
      }
    } catch (err) { fail(err.message); }
  };
  function askKey() { $("keyBox").showModal(); }
  $("keyForm").onsubmit = async e => { e.preventDefault(); try { await Source.key($("key").value); $("key").value = ""; $("keyBox").close(); S.server = await Source.server(); history(); } catch (err) { $("keyMsg").textContent = err.key ? "That key is not known." : err.message; } };

  $("openList").onclick = () => drawer($("drawer").hidden);
  $("closeList").onclick = () => drawer(false);
  $("home").onclick = e => { e.preventDefault(); open(Source.example); };
  const size = new ResizeObserver(() => { if (S.scene) { paint(); evidence(); } });
  size.observe(stage); size.observe($("curve"));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => paintRig());
  Source.server().then(s => { S.server = s; });
  open(Source.example).then(() => { if (!still.matches && S.scene) setTimeout(() => S.playing || S.mix || demoSlide(), 900); });
  // one slow pass from logged to corrected, once, so the slider explains itself
  function demoSlide() {
    if (!(G().logged && G().found)) return;
    let t0 = null; const go = t => { t0 ??= t; const x = Math.min(1, (t - t0) / 1800); if (document.activeElement === $("mix") || S.playing) return; S.mix = 100 * (x < .5 ? 2 * x * x : 1 - 2 * (1 - x) ** 2); $("mix").value = S.mix; paint(); if (x < 1) requestAnimationFrame(go); }; requestAnimationFrame(go);
  }
}
