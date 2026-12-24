// Map view: draws the game's own map mesh top-down (like the in-game map), the 600 m
// streaming tiles on top, and highlights a tile. Mouse wheel zooms, drag pans, click picks.
(function (root) {
  const TILE = 600;
  const BINS = [1, 4, 10, 20, 35, 55, 80, 120, 180, Infinity];
  const COLORS = ['#20262d', '#2a3138', '#37352f', '#4a3d31', '#654830', '#83532b', '#a25d26', '#c26a23', '#dc7724', '#f28c28'];
  const RENDERS = {};   // world -> {canvas, bbox, note}

  async function loadMesh(world, progress) {
    if (RENDERS[world]) return RENDERS[world];
    progress && progress('Loading the map…');
    const r = await fetch('/api/map/mesh?world=' + encodeURIComponent(world));
    if (!r.ok) { const e = await r.json().catch(() => ({error: r.statusText})); throw new Error(e.error); }
    const note = r.headers.get('X-Map-Note');
    const buf = await r.arrayBuffer();
    progress && progress('Drawing the map…');
    // draw in a background worker so the page stays responsive; the old way below is the fallback
    try {
      const out = await new Promise((res, rej) => {
        const w = new Worker('/static/mapraster.js');
        w.onmessage = e => { w.terminate(); e.data.ok ? res(e.data) : rej(new Error(e.data.error)); };
        w.onerror = e => { w.terminate(); rej(new Error(e.message || 'worker failed')); };
        w.postMessage({buf, res: 3072}, [buf]);
      });
      const cv = document.createElement('canvas'); cv.width = out.w; cv.height = out.h;
      cv.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(out.pixels), out.w, out.h), 0, 0);
      RENDERS[world] = {canvas: cv, bbox: out.bbox, sc: out.sc, note};
      return RENDERS[world];
    } catch (e) {
      if (buf.byteLength) console.warn('Map worker:', e.message, '- drawing on the page instead');
    }
    return drawOnPage(world, buf.byteLength ? buf : await (await fetch('/api/map/mesh?world=' + encodeURIComponent(world))).arrayBuffer(), note);
  }

  async function drawOnPage(world, buf, note) {
    await new Promise(res => setTimeout(res, 20));
    const dv = new DataView(buf);
    if (String.fromCharCode(...new Uint8Array(buf, 0, 4)) !== 'DTM1') throw new Error('bad map data');
    const nv = dv.getUint32(4, true), ni = dv.getUint32(8, true), isz = dv.getUint32(12, true);
    const bbox = [0, 1, 2, 3, 4, 5].map(i => dv.getFloat32(16 + i * 4, true));
    const off = 40, pos = new Int16Array(buf, off, nv * 4);
    const idx = isz === 2 ? new Uint16Array(buf, off + nv * 8, ni) : new Uint32Array(buf, off + nv * 8, ni);
    const X = new Float32Array(nv), Y = new Float32Array(nv), Z = new Float32Array(nv);
    for (let i = 0; i < nv; i++) { const s = pos[i * 4 + 3] / 32768; X[i] = pos[i * 4] * s; Y[i] = pos[i * 4 + 1] * s; Z[i] = pos[i * 4 + 2] * s; }
    const [x0, , z0, x1, , z1] = bbox, R = 3072, sc = R / Math.max(x1 - x0, z1 - z0);
    const cv = document.createElement('canvas'); cv.width = Math.ceil((x1 - x0) * sc); cv.height = Math.ceil((z1 - z0) * sc);
    const ctx = cv.getContext('2d');
    ctx.fillStyle = '#0b0d10'; ctx.fillRect(0, 0, cv.width, cv.height);
    const paths = BINS.map(() => new Path2D());
    for (let t = 0; t < ni; t += 3) {
      const a = idx[t], b = idx[t + 1], c = idx[t + 2];
      const ax = (X[a] - x0) * sc, ay = (z1 - Z[a]) * sc, bx = (X[b] - x0) * sc, by = (z1 - Z[b]) * sc, cx = (X[c] - x0) * sc, cy = (z1 - Z[c]) * sc;
      if (Math.abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) < 0.05) continue;   // walls seen from above
      const h = Math.max(Y[a], Y[b], Y[c]);
      let k = 0; while (h > BINS[k]) k++;
      const p = paths[k]; p.moveTo(ax, ay); p.lineTo(bx, by); p.lineTo(cx, cy); p.closePath();
    }
    paths.forEach((p, k) => { ctx.fillStyle = COLORS[k]; ctx.fill(p); });
    RENDERS[world] = {canvas: cv, bbox, sc, note};
    return RENDERS[world];
  }

  class MapView {
    constructor(canvas, opts = {}) {
      this.cv = canvas; this.opts = opts; this.render = null; this.tiles = []; this.sel = null; this.hover = null;
      this.points = []; this.markers = []; this.view = {cx: 0, cz: 0, s: 0.1}; this.hits = null;
      const c = this.cv;
      c.addEventListener('wheel', e => { e.preventDefault(); const p = this.toWorld(e.offsetX, e.offsetY); const f = e.deltaY < 0 ? 1.25 : 0.8;
        this.view.s = Math.min(20, Math.max(0.01, this.view.s * f)); const q = this.toWorld(e.offsetX, e.offsetY);
        this.view.cx += p[0] - q[0]; this.view.cz += p[1] - q[1]; this.draw(); }, {passive: false});
      let drag = null;
      c.addEventListener('mousedown', e => { drag = {x: e.offsetX, y: e.offsetY, cx: this.view.cx, cz: this.view.cz, moved: false}; });
      window.addEventListener('mouseup', e => {
        if (drag && !drag.moved && e.target === c) { const [x, z] = this.toWorld(e.offsetX, e.offsetY); const t = this.tileAt(x, z); this.opts.onPick && this.opts.onPick(t, x, z); }
        drag = null; });
      c.addEventListener('mousemove', e => {
        if (drag) { const dx = e.offsetX - drag.x, dy = e.offsetY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
          this.view.cx = drag.cx - dx / this.view.s; this.view.cz = drag.cz + dy / this.view.s; this.draw(); return; }
        const [x, z] = this.toWorld(e.offsetX, e.offsetY); const t = this.tileAt(x, z);
        if ((t && t.id) !== (this.hover && this.hover.id)) { this.hover = t; this.draw(); }
        c.title = t ? `${t.id}  (x ${t.x}, z ${t.z})` : `X ${Math.round(x)} m, Z ${Math.round(z)} m`;
      });
      c.addEventListener('mouseleave', () => { this.hover = null; this.draw(); });
      new ResizeObserver(() => this.draw()).observe(c);
    }
    toWorld(px, py) { const W = this.cv.clientWidth, H = this.cv.clientHeight; return [this.view.cx + (px - W / 2) / this.view.s, this.view.cz - (py - H / 2) / this.view.s]; }
    toScreen(x, z) { const W = this.cv.clientWidth, H = this.cv.clientHeight; return [W / 2 + (x - this.view.cx) * this.view.s, H / 2 - (z - this.view.cz) * this.view.s]; }
    tileAt(x, z) { const tx = Math.floor(x / TILE), tz = Math.floor(z / TILE); return this.tiles.find(t => t.x === tx && t.z === tz) || null; }
    setTiles(tiles) { this.tiles = tiles.filter(t => !t.special); }
    fit(x0, z0, x1, z1, margin = 1.08) {
      const W = this.cv.clientWidth || 300, H = this.cv.clientHeight || 300;
      this.view.cx = (x0 + x1) / 2; this.view.cz = (z0 + z1) / 2;
      this.view.s = Math.min(W / ((x1 - x0) * margin), H / ((z1 - z0) * margin)); this.draw();
    }
    fitTiles(pad = 0.4) {
      if (!this.tiles.length) { if (this.render) { const b = this.render.bbox; this.fit(b[0], b[2], b[3], b[5]); } return; }
      const xs = this.tiles.map(t => t.x), zs = this.tiles.map(t => t.z);
      this.fit((Math.min(...xs) - pad) * TILE, (Math.min(...zs) - pad) * TILE, (Math.max(...xs) + 1 + pad) * TILE, (Math.max(...zs) + 1 + pad) * TILE, 1);
    }
    focusTile(t, around = 1.6) { if (!t || t.special) return; const c = [(t.x + 0.5) * TILE, (t.z + 0.5) * TILE], h = TILE * around; this.fit(c[0] - h, c[1] - h, c[0] + h, c[1] + h, 1); }
    draw() {
      const c = this.cv, dpr = window.devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight;
      if (!W || !H) return;
      if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
      const ctx = c.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.fillStyle = '#0b0d10'; ctx.fillRect(0, 0, W, H);
      if (this.render) {
        const r = this.render, [sx, sy] = this.toScreen(r.bbox[0], r.bbox[5]), k = this.view.s / r.sc;
        ctx.imageSmoothingEnabled = k < 2; ctx.drawImage(r.canvas, sx, sy, r.canvas.width * k, r.canvas.height * k);
      }
      const big = this.view.s * TILE > 46;
      ctx.font = '10px "Segoe UI",sans-serif'; ctx.textBaseline = 'top';
      for (const t of this.tiles) {
        const [x0, y0] = this.toScreen(t.x * TILE, (t.z + 1) * TILE), w = TILE * this.view.s;
        const sel = this.sel && this.sel.id === t.id, hov = this.hover && this.hover.id === t.id;
        let hit = this.hits ? (this.hits[t.id] || {}).count || 0 : null;
        if (hit) { ctx.fillStyle = 'rgba(242,140,40,' + Math.min(0.55, 0.12 + 0.43 * Math.sqrt(hit / this.hitMax)) + ')'; ctx.fillRect(x0, y0, w, w); }
        ctx.strokeStyle = sel ? '#f28c28' : hov ? 'rgba(255,200,140,.9)' : 'rgba(242,140,40,.28)';
        ctx.lineWidth = sel ? 2.5 : 1; ctx.strokeRect(x0 + .5, y0 + .5, w - 1, w - 1);
        if (big) { ctx.fillStyle = sel || hov ? '#ffd2a3' : 'rgba(242,170,110,.65)'; ctx.fillText(t.x + ',' + t.z + (hit ? '  ' + hit : ''), x0 + 4, y0 + 3); }
      }
      if (this.sel && !this.sel.special) {
        const t = this.sel, [x0, y0] = this.toScreen(t.x * TILE, (t.z + 1) * TILE), w = TILE * this.view.s;
        ctx.save(); ctx.fillStyle = 'rgba(242,140,40,.16)'; ctx.fillRect(x0, y0, w, w);
        ctx.shadowColor = '#f28c28'; ctx.shadowBlur = 14; ctx.strokeStyle = '#f28c28'; ctx.lineWidth = 2.5; ctx.strokeRect(x0, y0, w, w); ctx.restore();
      }
      if (this.points.length) {
        ctx.fillStyle = 'rgba(255,214,160,.85)';
        const r = Math.max(1, Math.min(2.5, this.view.s * 1.2));
        for (const [x, z] of this.points) { const [px, py] = this.toScreen(x, z); if (px > -5 && py > -5 && px < W + 5 && py < H + 5) ctx.fillRect(px - r / 2, py - r / 2, r, r); }
      }
      for (const [x, z] of this.markers) {
        const [px, py] = this.toScreen(x, z);
        ctx.beginPath(); ctx.arc(px, py, 6, 0, 7); ctx.fillStyle = 'rgba(255,255,255,.95)'; ctx.fill();
        ctx.lineWidth = 2.5; ctx.strokeStyle = '#f28c28'; ctx.stroke();
      }
      // scale bar
      const m = this.view.s > 0.5 ? 100 : this.view.s > 0.12 ? 500 : 1000, L = m * this.view.s;
      ctx.fillStyle = 'rgba(14,16,19,.75)'; ctx.fillRect(8, H - 26, L + 52, 18);
      ctx.strokeStyle = '#cfd6dd'; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(14, H - 14); ctx.lineTo(14 + L, H - 14); ctx.stroke();
      ctx.fillStyle = '#cfd6dd'; ctx.fillText(m + ' m', 18 + L, H - 22);
    }
  }
  root.MapView = MapView; root.loadMapMesh = loadMesh; root.MAP_TILE = TILE;
})(window);
