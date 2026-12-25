"use strict";
// Where data comes from: the bundled example delivery, or the server.
const Source = {
  async json(url, opt) {
    const r = await fetch(url, opt);
    if (r.status === 401) { const e = new Error("key"); e.key = true; throw e; }
    if (!r.ok) { let m = "The server did not answer as expected."; try { m = (await r.json()).detail || m; } catch { /* plain error */ } const e = new Error(typeof m === "string" ? m : "Check the numbers you entered."); e.status = r.status; throw e; }
    return r.status === 204 ? null : r.json();
  },
  example: {
    id: "example",
    result: () => Source.json("demo/result.json"),
    scene: i => Source.json(`demo/scene${i}.json`),
    frame: (i, c, k, sheet) => ({ url: `demo/f/${i}_${c}_${Math.floor(k / (sheet[0] * sheet[1]))}.jpg`, cell: k % (sheet[0] * sheet[1]) })
  },
  check: id => ({
    id,
    result: () => Source.json(`api/checks/${id}/result`),
    scene: i => Source.json(`api/checks/${id}/scene/${i}`),
    frame: (i, c, k, sheet, step) => ({ url: `api/checks/${id}/frame/${i}/${c}/${k * step}.jpg` })
  }),
  async server() { // null when this page is served without its API
    try { return await Source.json("api/me"); } catch (e) { return e.key ? { needsKey: true } : null; }
  },
  list: () => Source.json("api/checks"),
  status: id => Source.json(`api/checks/${id}`),
  remove: id => Source.json(`api/checks/${id}`, { method: "DELETE" }),
  key(k) { const f = new FormData(); f.set("key", k); return Source.json("api/key", { method: "POST", body: f }); },
  send(form, onProgress) {
    return new Promise((ok, no) => {
      const x = new XMLHttpRequest();
      x.open("POST", "api/checks"); x.responseType = "json";
      x.upload.onprogress = e => e.lengthComputable && onProgress(e.loaded, e.total);
      x.onload = () => x.status === 202 ? ok(x.response) : no(new Error((x.response && typeof x.response.detail === "string" && x.response.detail) || "The file was not accepted."));
      x.onerror = () => no(new Error("The connection dropped. Nothing was checked."));
      x.send(form);
    });
  }
};
