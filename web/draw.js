"use strict";
// Geometry and drawing. No state in here, so it can be tested on its own.
const Draw = {
  LOG: "#ff5a1f", VID: "#4d9bff",
  apply(M, p) { return [0, 1, 2].map(i => M[i][0] * p[0] + M[i][1] * p[1] + M[i][2] * p[2] + M[i][3]); },
  mul(A, B) { return [0, 1, 2, 3].map(i => [0, 1, 2, 3].map(j => A[i][0] * B[0][j] + A[i][1] * B[1][j] + A[i][2] * B[2][j] + A[i][3] * B[3][j])); },
  inv(M) {
    const t = [0, 1, 2].map(i => -(M[0][i] * M[0][3] + M[1][i] * M[1][3] + M[2][i] * M[2][3]));
    return [[M[0][0], M[1][0], M[2][0], t[0]], [M[0][1], M[1][1], M[2][1], t[1]], [M[0][2], M[1][2], M[2][2], t[2]], [0, 0, 0, 1]];
  },
  // lens = [focal, cx, cy, k1] in source pixels
  project(M, lens, p) {
    const c = Draw.apply(M, p);
    if (c[2] < 0.03) return null;
    const x = c[0] / c[2], y = c[1] / c[2], g = 1 + (lens[3] || 0) * Math.min(x * x + y * y, 4);
    return [lens[0] * x * g + lens[1], lens[0] * y * g + lens[2]];
  },
  // clip a 3D segment to the space in front of the camera, then project
  segment(M, lens, a, b) {
    let p = Draw.apply(M, a), q = Draw.apply(M, b);
    const near = 0.04, I = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]];
    if (p[2] < near && q[2] < near) return null;
    const cut = (u, v) => { const s = (near - u[2]) / (v[2] - u[2]); return u.map((x, i) => x + s * (v[i] - x)); };
    if (p[2] < near) p = cut(p, q); else if (q[2] < near) q = cut(q, p);
    const A = Draw.project(I, lens, p), B = Draw.project(I, lens, q);
    return A && B ? [A, B] : null;
  },
  mix(a, b, s) { return a + (b - a) * s; },
  mixPose(A, B, s) { // blend camera positions, and directions by re-orthonormalised average
    const a = Draw.inv(A), b = Draw.inv(B), X = [0, 1, 2].map(c => [0, 1, 2].map(r => Draw.mix(a[r][c], b[r][c], s)));
    const n = v => { const l = Math.hypot(...v) || 1; return v.map(x => x / l); }, dot = (u, v) => u[0] * v[0] + u[1] * v[1] + u[2] * v[2];
    const z = n(X[2]), x0 = X[0], k = dot(x0, z), x = n(x0.map((v, i) => v - k * z[i])), y = [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]];
    return Draw.inv([[x[0], y[0], z[0], Draw.mix(a[0][3], b[0][3], s)], [x[1], y[1], z[1], Draw.mix(a[1][3], b[1][3], s)], [x[2], y[2], z[2], Draw.mix(a[2][3], b[2][3], s)], [0, 0, 0, 1]]);
  },
  stroke(g, segs, color, w, halo) {
    g.lineCap = g.lineJoin = "round";
    for (const [c, k] of [[halo, w + 4], [color, w]]) {
      if (!c) continue;
      g.strokeStyle = c; g.lineWidth = k; g.beginPath();
      for (const s of segs) if (s) { g.moveTo(...s[0]); g.lineTo(...s[1]); }
      g.stroke();
    }
  },
  arm(g, M, lens, line, color, k) {
    const segs = line.slice(1).map((p, i) => Draw.segment(M, lens, line[i], p)).filter(Boolean).map(s => s.map(p => [p[0] * k, p[1] * k]));
    Draw.stroke(g, segs, color, 5, "#0008");
    const tip = Draw.project(M, lens, line[line.length - 1]);
    if (tip) { g.beginPath(); g.arc(tip[0] * k, tip[1] * k, 9, 0, 7); g.fillStyle = color; g.fill(); g.lineWidth = 2; g.strokeStyle = "#fff"; g.stroke(); return [tip[0] * k, tip[1] * k]; }
    return null;
  },
  // for a camera on the arm: a square grid that should stay glued to the table
  grid(g, M, lens, spot, color, k) {
    const segs = [], n = 4, d = 0.05, [x, y, z] = spot;
    for (let i = -n; i <= n; i++) for (let j = -n; j < n; j++) {
      segs.push(Draw.segment(M, lens, [x + i * d, y + j * d, z], [x + i * d, y + (j + 1) * d, z]), Draw.segment(M, lens, [x + j * d, y + i * d, z], [x + (j + 1) * d, y + i * d, z]));
    }
    Draw.stroke(g, segs.filter(Boolean).map(s => s.map(p => [p[0] * k, p[1] * k])), color, 2, "#0006");
  },
  // for a camera on the arm: solved points of the scene, each shown while it was being followed
  dots(g, M, lens, pts, frame, color, k, r) {
    g.beginPath();
    for (const p of pts) if (frame >= p[3] - 3 && frame <= p[4] + 3) { const u = Draw.project(M, lens, p); if (u) { g.moveTo(u[0] * k + r, u[1] * k); g.arc(u[0] * k, u[1] * k, r, 0, 7); } }
    g.fillStyle = color; g.strokeStyle = "#000a"; g.lineWidth = 3; g.stroke(); g.fill();
  },
  handToCam(cam, hand) { // camera <- hand, hand <- base
    const T = [hand.slice(0, 4), hand.slice(4, 8), hand.slice(8, 12), [0, 0, 0, 1]];
    return Draw.mul(cam, Draw.inv(T));
  },
  // 3D view of the rig: simple orbit projection
  rig(g, W, H, o) {
    const { line, cams, yaw, pitch, ink, soft } = o, pts = [...line, ...cams.map(c => c.at)];
    const lo = [0, 1, 2].map(i => Math.min(...pts.map(p => p[i]))), hi = [0, 1, 2].map(i => Math.max(...pts.map(p => p[i])));
    const mid = lo.map((v, i) => (v + hi[i]) / 2), size = Math.max(0.5, Math.hypot(...lo.map((v, i) => hi[i] - v)));
    const s = Math.min(W, H) * 0.92 / size, cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const P = p => { const a = p.map((v, i) => v - mid[i]), x = cy * a[0] - sy * a[1], y = sy * a[0] + cy * a[1]; return [W / 2 + x * s, H / 2 - (a[2] * cp + y * sp) * s]; };
    g.clearRect(0, 0, W, H);
    g.lineWidth = 1; g.strokeStyle = soft; g.globalAlpha = 0.35; g.beginPath();
    const f = Math.min(0, lo[2]);
    for (let i = -4; i <= 6; i++) { const v = i * 0.2; g.moveTo(...P([v, -0.9, f])); g.lineTo(...P([v, 0.9, f])); }
    for (let i = -4; i <= 4; i++) { const v = i * 0.225; g.moveTo(...P([-0.8, v, f])); g.lineTo(...P([1.2, v, f])); }
    g.stroke(); g.globalAlpha = 1;
    Draw.stroke(g, line.slice(1).map((p, i) => [P(line[i]), P(p)]), ink, 7);
    for (const c of cams) {
      const e = 0.09, C = [[-1.6, -0.9], [1.6, -0.9], [1.6, 0.9], [-1.6, 0.9]].map(([a, b]) => Draw.apply(c.pose, [a * e * .7, b * e * .7, e * 1.3]));
      Draw.stroke(g, [...C.map((q, i) => [P(q), P(C[(i + 1) % 4])]), ...C.map(q => [P(c.at), P(q)])], c.color, 2.5);
    }
    if (cams.length === 2) {
      const [a, b] = cams.map(c => P(c.at)); g.setLineDash([4, 5]); g.strokeStyle = ink; g.lineWidth = 1.5; g.beginPath(); g.moveTo(...a); g.lineTo(...b); g.stroke(); g.setLineDash([]);
    }
  },
  curve(svg, rows, best, half, limit) {
    const W = svg.clientWidth || 600, H = svg.clientHeight || 300, L = 8, R = 8, T = 26, B = 34, top = Math.max(...rows.map(r => r[1]), 0.1);
    const x = v => L + (v + 160) / 320 * (W - L - R), y = v => H - B - v / top * (H - T - B);
    const d = rows.map((r, i) => (i ? "L" : "M") + x(r[0]).toFixed(1) + " " + y(r[1]).toFixed(1)).join("");
    const ticks = W < 420 ? [-150, 0, 150] : [-150, -100, -50, 0, 50, 100, 150], bx = Math.max(L, Math.min(W - R, x(best))), side = best < 0 ? "end" : "start", ls = best < 0 ? "start" : "end";
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.innerHTML = `<rect x="${x(-limit)}" y="${T}" width="${x(limit) - x(-limit)}" height="${H - T - B}" fill="var(--panel)"/>
<line x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}" stroke="var(--line)"/>
${ticks.map(t => `<text x="${x(t)}" y="${H - 12}" text-anchor="middle" font-size="13" fill="var(--soft)">${t > 0 ? "+" : ""}${t}${t ? "" : " ms"}</text>`).join("")}
<line x1="${x(0)}" x2="${x(0)}" y1="${T}" y2="${H - B}" stroke="var(--log)" stroke-width="3"/><text x="${x(0) + (ls === "end" ? -7 : 7)}" y="${T - 8}" text-anchor="${ls}" font-size="14" font-weight="600" fill="var(--logtext)">Log</text>
<path d="${d}" fill="none" stroke="var(--ink)" stroke-width="2.5" stroke-linejoin="round"/>
<rect x="${x(best - half)}" y="${T}" width="${Math.max(2, x(best + half) - x(best - half))}" height="${H - T - B}" fill="var(--vid)" opacity=".28"/>
<line x1="${bx}" x2="${bx}" y1="${T}" y2="${H - B}" stroke="var(--vid)" stroke-width="3"/><text x="${bx + (side === "end" ? -7 : 7)}" y="${T - 8}" text-anchor="${side}" font-size="14" font-weight="600" fill="var(--vidtext)">Video</text>`;
  }
};
if (typeof module !== "undefined") module.exports = Draw;
