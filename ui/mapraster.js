// Map Reader: draws the game's map mesh top-down into pixels, in a background worker so the
// page never freezes. Same look as before (rooftops coloured by height, walls skipped), but
// filled with a scanline rasterizer on typed arrays instead of a 160,000-shape canvas path,
// which took 15 seconds or more on the page's main thread.
const BINS = [1, 4, 10, 20, 35, 55, 80, 120, 180, Infinity];
const COLORS = ['#20262d', '#2a3138', '#37352f', '#4a3d31', '#654830', '#83532b', '#a25d26', '#c26a23', '#dc7724', '#f28c28'];
const BG = '#0b0d10';

function rgba(hex) {   // little-endian RGBA packed in a Uint32
  const n = parseInt(hex.slice(1), 16);
  return (255 << 24) | ((n & 255) << 16) | (((n >> 8) & 255) << 8) | (n >> 16);
}

onmessage = e => {
  try {
    const buf = e.data.buf, R = e.data.res || 3072;
    const dv = new DataView(buf);
    if (String.fromCharCode(...new Uint8Array(buf, 0, 4)) !== 'DTM1') throw new Error('bad map data');
    const nv = dv.getUint32(4, true), ni = dv.getUint32(8, true), isz = dv.getUint32(12, true);
    const bbox = [0, 1, 2, 3, 4, 5].map(i => dv.getFloat32(16 + i * 4, true));
    const pos = new Int16Array(buf, 40, nv * 4);
    const idx = isz === 2 ? new Uint16Array(buf, 40 + nv * 8, ni) : new Uint32Array(buf, 40 + nv * 8, ni);
    const [x0, , z0, x1, , z1] = bbox, sc = R / Math.max(x1 - x0, z1 - z0);
    const W = Math.ceil((x1 - x0) * sc), H = Math.ceil((z1 - z0) * sc);
    // screen position and height of every vertex
    const SX = new Float32Array(nv), SY = new Float32Array(nv), HT = new Float32Array(nv);
    for (let i = 0; i < nv; i++) {
      const s = pos[i * 4 + 3] / 32768;
      SX[i] = (pos[i * 4] * s - x0) * sc; HT[i] = pos[i * 4 + 1] * s; SY[i] = (z1 - pos[i * 4 + 2] * s) * sc;
    }
    // sort the triangles into height bins (lower roofs first, taller ones drawn over them)
    const nt = ni / 3, bin = new Uint8Array(nt), count = new Uint32Array(BINS.length);
    for (let t = 0; t < nt; t++) {
      const a = idx[t * 3], b = idx[t * 3 + 1], c = idx[t * 3 + 2];
      const area = (SX[b] - SX[a]) * (SY[c] - SY[a]) - (SY[b] - SY[a]) * (SX[c] - SX[a]);
      if (Math.abs(area) < 0.05) { bin[t] = 255; continue; }       // walls seen from above
      const h = Math.max(HT[a], HT[b], HT[c]);
      let k = 0; while (h > BINS[k]) k++;
      bin[t] = k; count[k]++;
    }
    const start = new Uint32Array(BINS.length); for (let k = 1; k < BINS.length; k++) start[k] = start[k - 1] + count[k - 1];
    const order = new Uint32Array(start[BINS.length - 1] + count[BINS.length - 1]), fillAt = start.slice();
    for (let t = 0; t < nt; t++) if (bin[t] !== 255) order[fillAt[bin[t]]++] = t;
    const px = new Uint32Array(W * H).fill(rgba(BG));
    const cols = COLORS.map(rgba);
    let drawn = 0;
    for (let o = 0; o < order.length; o++) {
      const t = order[o], col = cols[bin[t]];
      let a = idx[t * 3], b = idx[t * 3 + 1], c = idx[t * 3 + 2];
      // sort the three corners top to bottom
      if (SY[b] < SY[a]) { const x = a; a = b; b = x; }
      if (SY[c] < SY[a]) { const x = a; a = c; c = x; }
      if (SY[c] < SY[b]) { const x = b; b = c; c = x; }
      const ax = SX[a], ay = SY[a], bx = SX[b], by = SY[b], cx = SX[c], cy = SY[c];
      const yS = Math.max(0, Math.ceil(ay - 0.5)), yE = Math.min(H - 1, Math.floor(cy - 0.5));
      for (let y = yS; y <= yE; y++) {
        const py = y + 0.5;
        // long edge a-c, and the short edge on this side of b
        let xl = cy > ay ? ax + (cx - ax) * (py - ay) / (cy - ay) : ax;
        let xr = py < by ? (by > ay ? ax + (bx - ax) * (py - ay) / (by - ay) : bx) : (cy > by ? bx + (cx - bx) * (py - by) / (cy - by) : bx);
        if (xl > xr) { const x = xl; xl = xr; xr = x; }
        const xs = Math.max(0, Math.ceil(xl - 0.5)), xe = Math.min(W - 1, Math.floor(xr - 0.5));
        if (xe >= xs) px.fill(col, y * W + xs, y * W + xe + 1);
        else if (xl >= 0 && xl < W) px[y * W + Math.min(W - 1, Math.round(xl))] = col;   // keep thin slivers visible
      }
      drawn++;
    }
    postMessage({ok: true, w: W, h: H, bbox, sc, drawn, pixels: px.buffer}, [px.buffer]);
  } catch (err) {
    postMessage({ok: false, error: String(err && err.message || err)});
  }
};
