// Runs the page in jsdom with a real 2D canvas. node tests/ui/app.test.mjs WEB_DIR [OUT_DIR]
// Needs: npm i jsdom @napi-rs/canvas (set NODE_PATH or run from a folder that has them)
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
const need = createRequire(path.join(process.cwd(), "x.js"));
const { JSDOM } = need("jsdom"), { createCanvas, loadImage } = need("@napi-rs/canvas");
const web = path.resolve(process.argv[2]), out = process.argv[3];
let pass = 0; const bad = [];
const ok = (v, m) => { v ? pass++ : bad.push(m); };
const sleep = ms => new Promise(r => setTimeout(r, ms));

export async function boot({ width = 1280, api = null, reduced = true, example = true } = {}) {
  const dom = new JSDOM(fs.readFileSync(path.join(web, "index.html"), "utf8"), { url: "http://app.test/", runScripts: "outside-only", pretendToBeVisual: true });
  const w = dom.window, errors = [];
  w.addEventListener("error", e => errors.push(e.message)); w.onunhandledrejection = e => errors.push(String(e.reason)); process.on("unhandledRejection", e => errors.push(String(e && e.stack)));
  w.matchMedia = q => ({ matches: q.includes("reduced") ? reduced : false, addEventListener() {} });
  w.ResizeObserver = class { constructor(f) { this.f = f; } observe() { setTimeout(this.f, 0); } };
  w.innerWidth = width; w.devicePixelRatio = 1;
  const size = { stage: [Math.min(width, 1000), Math.min(width, 1000) * 9 / 16], rig: [Math.min(width - 32, 560), 300], curve: [Math.min(width - 32, 560), 300] };
  for (const id in size) { const e = w.document.getElementById(id); Object.defineProperty(e, "clientWidth", { value: size[id][0] }); Object.defineProperty(e, "clientHeight", { value: size[id][1] }); }
  for (const id of ["stage", "rig"]) {
    const e = w.document.getElementById(id), c = createCanvas(1, 1); e.real = c;
    Object.defineProperty(e, "width", { get: () => c.width, set: v => { c.width = v; } }); Object.defineProperty(e, "height", { get: () => c.height, set: v => { c.height = v; } });
    e.getContext = () => { const g = c.getContext("2d"); if (!g.wrapped) { const d = g.drawImage.bind(g); g.drawImage = (i, ...a) => d(i.real || i, ...a); g.wrapped = true; } return g; };
    e.setPointerCapture = () => {};
  }
  w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); }; w.HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); };
  w.Image = class { set src(u) { this.url = u; const f = path.join(web, u); (fs.existsSync(f) ? loadImage(f) : Promise.reject(new Error(u))).then(r => { this.real = r; this.naturalWidth = r.width; this.naturalHeight = r.height; this.onload && this.onload(); }, () => this.onerror && this.onerror()); } get src() { return this.url; } };
  w.fetch = async (u, opt = {}) => {
    if (u.startsWith("api/")) { if (!api) return { ok: false, status: 404, json: async () => ({ detail: "Not Found" }) }; return api(u, opt); }
    const f = path.join(web, u); if (!fs.existsSync(f) || (!example && u.startsWith("demo/"))) return { ok: false, status: 404, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => JSON.parse(fs.readFileSync(f, "utf8")) };
  };
  w.getComputedStyle = e => ({ color: e.id === "clockS" ? "#666" : "#111", getPropertyValue: n => ({ "--log": "#ff5a1f", "--vid": "#1667ff" })[n] || "" });
  for (const s of ["draw.js", "source.js", "app.js"]) w.eval(fs.readFileSync(path.join(web, s), "utf8").replace(/^"use strict";/, "").replace(/^const (Draw|Source) =/m, "var $1 ="));
  await sleep(900);
  return { w, d: w.document, errors, $: id => w.document.getElementById(id), save: (id, name) => out && fs.writeFileSync(path.join(out, name), w.document.getElementById(id).real.toBuffer("image/png")) };
}

const D = await boot(), { $, w } = D, fire = (e, t, o = {}) => e.dispatchEvent(new w.Event(t, { bubbles: true, ...o }));
ok(!D.errors.length, "start: " + D.errors.join("; "));
ok($("head").textContent.length > 10, "a headline"); ok($("loading").hidden, "picture shown");
const n0 = $("cams").children.length; ok(n0 >= 1, "camera tabs");
D.save("stage", "stage-logged.png"); D.save("rig", "rig.png");
$("mix").value = 100; fire($("mix"), "input"); await sleep(50); D.save("stage", "stage-corrected.png");
$("mix").value = 50; fire($("mix"), "input"); await sleep(50); D.save("stage", "stage-half.png");
ok($("curve").innerHTML.includes("<path"), "clock curve drawn"); ok(!/NaN|undefined/.test($("curve").innerHTML), "clock curve numbers");
if (out) fs.writeFileSync(path.join(out, "curve.svg"), $("curve").outerHTML);
for (let i = 0; i < n0; i++) { $("cams").children[i].click(); await sleep(120); ok($("cams").children[i].getAttribute("aria-selected") === "true", "tab " + i); ok(!/NaN|undefined|null/.test($("answer").textContent), "words " + i + ": " + $("answer").textContent); D.save("stage", `cam${i}.png`); D.save("rig", `rig${i}.png`); }
$("time").value = 5; fire($("time"), "input"); ok($("time").getAttribute("aria-valuetext").includes("seconds"), "time read out");
$("toggle").click(); await sleep(700); ok($("toggle").textContent === "Pause" && +$("time").value > 5, "plays"); $("toggle").click(); ok($("toggle").textContent === "Play", "pauses");
w.dispatchEvent(new w.KeyboardEvent("keydown", { key: "ArrowRight" })); ok(!D.errors.length, "keys");
$("openList").click(); await sleep(80); ok(!$("drawer").hidden, "list opens"); const rows = $("list").children.length; ok(rows >= 1, "rows");
for (let i = 0; i < rows; i++) { $("list").children[i].firstChild.click(); await sleep(260); ok(!/NaN|undefined|null/.test($("answer").textContent + $("list").textContent), "recording " + i); ok($("loading").hidden, "picture of recording " + i); D.save("stage", `rec${i}.png`); }
for (const b of [...$("filters").children]) { b.click(); await sleep(20); ok($("list").children.length >= 1, "filter " + b.textContent); $("filters").children[0].click(); }
$("closeList").click(); ok($("drawer").hidden, "list closes");
$("openNew").click(); ok($("new").hasAttribute("open") && /preview/.test($("formMsg").textContent) && $("send").disabled, "preview says checks run in the app"); $("closeNew").click();
ok(!/[\u2013\u2014]/.test(D.d.body.textContent), "no long dashes");
ok(!D.errors.length, "end: " + D.errors.join("; "));

// with a server
const res = JSON.parse(fs.readFileSync(path.join(web, "demo/result.json"))), sc = JSON.parse(fs.readFileSync(path.join(web, "demo/scene0.json"))); let gone = false;
const J = (v, s = 200) => ({ ok: s < 400, status: s, json: async () => v });
const E = await boot({ api: async (u, o) => u === "api/me" ? J({ workspace: "one", max_mb: 10 }) : u === "api/checks" ? J(gone ? [] : [{ id: "a".repeat(16), name: "<img src=x onerror=alert(1)>.zip", status: "done", progress: 1, created: 1.79e9, summary: res.summary }, { id: "b".repeat(16), name: "bad.zip", status: "failed", error: "this is not a zip file", created: 1.79e9 }]) : o.method === "DELETE" ? (gone = true, J(null, 204)) : u.endsWith("/result") ? J(res) : u.includes("/scene/") ? J(sc) : J({ detail: "No" }, 404) });
E.$("openList").click(); await sleep(80);
ok(E.$("history").querySelectorAll("button.open").length === 2, "history"); ok(!E.d.querySelector("img"), "names are text, not markup");
E.$("history").querySelector("button.open").click(); await sleep(400); ok(E.$("actions").children.length === 3, "downloads offered");
E.$("openList").getAttribute("aria-expanded") === "false" && E.$("openList").click(); await sleep(80);
const del = [...E.$("history").querySelectorAll("button")].find(b => b.textContent === "Delete"); del.click(); ok(del.textContent === "Delete for good" && !gone, "delete asks first"); del.click(); await sleep(80); ok(gone, "delete works");
E.$("openNew").click(); E.$("form").dispatchEvent(new E.w.Event("submit", { cancelable: true })); ok(/Choose/.test(E.$("formMsg").textContent), "asks for a file");
const K = await boot({ api: async u => u === "api/me" ? J({ detail: "key" }, 401) : u === "api/key" ? J({ detail: "x" }, 401) : J({}, 401) });
K.$("openNew").click(); ok(K.$("keyBox").hasAttribute("open"), "asks for the key"); K.$("keyForm").dispatchEvent(new K.w.Event("submit", { cancelable: true })); await sleep(50); ok(/not known/.test(K.$("keyMsg").textContent), "wrong key said plainly");
const P = await boot({ width: 390, reduced: false }); await sleep(2600); ok(+P.$("mix").value > 95, "slider explains itself once"); P.save("stage", "phone.png"); ok(![...P.errors].length, "phone " + P.errors);

// a fresh copy of the source has no example delivery
const N = await boot({ example: false, api: async u => u === "api/me" ? J({ workspace: "one", max_mb: 10 }) : u === "api/checks" ? J([]) : J({ detail: "Not Found" }, 404) });
ok(/Nothing checked yet/.test(N.$("head").textContent) && !/Not Found/.test(N.d.body.textContent), "says what to do without an example");
N.w.dispatchEvent(new N.w.KeyboardEvent("keydown", { key: "ArrowRight" })); N.$("openList").click(); await sleep(80);
ok(!/example delivery/.test(N.$("history").textContent), "does not offer a missing example"); ok(!N.errors.length, "no example: " + N.errors.join("; "));
const M = await boot({ example: false, api: async u => u === "api/me" ? J({ workspace: "one", max_mb: 10 }) : u === "api/checks" ? J([{ id: "b".repeat(16), name: "bad.zip", status: "failed", error: "this is not a zip file", created: 1.8e9 }, { id: "a".repeat(16), name: "one.zip", status: "done", progress: 1, created: 1.79e9, summary: res.summary }]) : u.endsWith("/result") ? J(res) : u.includes("/scene/") ? J(sc) : J({ detail: "No" }, 404) });
ok(M.$("head").textContent.length > 10 && M.$("actions").children.length === 3, "opens the newest finished check instead");
console.log(`${pass} passed, ${bad.length} failed`); bad.forEach(b => console.log("  x", b)); process.exit(bad.length ? 1 : 0);
