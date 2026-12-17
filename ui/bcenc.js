// Texture encoders for the Texture Studio: mip generation and BC1, BC3, BC4, BC7 (mode 6),
// plus RGBA8/BGRA8/R8. Runs in the browser, no libraries. Quality is "good, not perfect":
// for the best results make the .dds in your own tool with the same format and size.
(function (root) {
  // ---------- mips (box filter, edges clamped) ----------
  function downsample(src, w, h) {
    const nw = Math.max(1, w >> 1), nh = Math.max(1, h >> 1), out = new Uint8ClampedArray(nw * nh * 4);
    for (let y = 0; y < nh; y++) for (let x = 0; x < nw; x++) {
      const x0 = Math.min(w - 1, x * 2), x1 = Math.min(w - 1, x * 2 + 1), y0 = Math.min(h - 1, y * 2), y1 = Math.min(h - 1, y * 2 + 1);
      for (let c = 0; c < 4; c++) out[(y * nw + x) * 4 + c] = (src[(y0 * w + x0) * 4 + c] + src[(y0 * w + x1) * 4 + c] + src[(y1 * w + x0) * 4 + c] + src[(y1 * w + x1) * 4 + c] + 2) >> 2;
    }
    return {px: out, w: nw, h: nh};
  }
  function mips(px, w, h, n) {
    const out = [{px, w, h}];
    while (out.length < n) { const l = out[out.length - 1]; out.push(downsample(l.px, l.w, l.h)); }
    return out;
  }

  // read a 4x4 block (edges clamped) into a 64-byte RGBA array
  function grab(px, w, h, bx, by, blk) {
    for (let y = 0; y < 4; y++) for (let x = 0; x < 4; x++) {
      const sx = Math.min(w - 1, bx * 4 + x), sy = Math.min(h - 1, by * 4 + y), s = (sy * w + sx) * 4, d = (y * 4 + x) * 4;
      blk[d] = px[s]; blk[d + 1] = px[s + 1]; blk[d + 2] = px[s + 2]; blk[d + 3] = px[s + 3];
    }
  }

  // principal axis of the colors (power iteration), returns endpoints along it
  function axisEnds(blk, ch, mask) {
    const n = 16, mean = [0, 0, 0, 0]; let cnt = 0;
    for (let i = 0; i < n; i++) { if (mask && !mask[i]) continue; cnt++; for (let c = 0; c < ch; c++) mean[c] += blk[i * 4 + c]; }
    if (!cnt) return [[0, 0, 0, 0], [0, 0, 0, 0]];
    for (let c = 0; c < ch; c++) mean[c] /= cnt;
    const cov = Array.from({length: ch}, () => new Array(ch).fill(0));
    for (let i = 0; i < n; i++) { if (mask && !mask[i]) continue;
      for (let a = 0; a < ch; a++) for (let b = a; b < ch; b++) cov[a][b] += (blk[i * 4 + a] - mean[a]) * (blk[i * 4 + b] - mean[b]); }
    for (let a = 0; a < ch; a++) for (let b = 0; b < a; b++) cov[a][b] = cov[b][a];
    let v = new Array(ch).fill(1);
    for (let it = 0; it < 8; it++) {
      const nv = new Array(ch).fill(0);
      for (let a = 0; a < ch; a++) for (let b = 0; b < ch; b++) nv[a] += cov[a][b] * v[b];
      const len = Math.hypot(...nv); if (len < 1e-9) break; v = nv.map(x => x / len);
    }
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < n; i++) { if (mask && !mask[i]) continue; let t = 0; for (let c = 0; c < ch; c++) t += (blk[i * 4 + c] - mean[c]) * v[c]; lo = Math.min(lo, t); hi = Math.max(hi, t); }
    const e0 = [], e1 = [];
    for (let c = 0; c < 4; c++) { e0.push(c < ch ? mean[c] + v[c] * lo : 255); e1.push(c < ch ? mean[c] + v[c] * hi : 255); }
    return [e0, e1];
  }
  const clamp = (x, a, b) => x < a ? a : x > b ? b : x;

  // ---------- BC1 color block ----------
  function to565(c) { return (clamp(Math.round(c[0] * 31 / 255), 0, 31) << 11) | (clamp(Math.round(c[1] * 63 / 255), 0, 63) << 5) | clamp(Math.round(c[2] * 31 / 255), 0, 31); }
  function from565(v) { const r = (v >> 11) & 31, g = (v >> 5) & 63, b = v & 31; return [(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)]; }
  function colorBlock(blk, out, o, allowAlpha) {
    let transparent = null;
    if (allowAlpha) { for (let i = 0; i < 16; i++) if (blk[i * 4 + 3] < 128) { transparent = transparent || new Array(16).fill(false); transparent[i] = true; } }
    const mask = transparent ? transparent.map(t => !t) : null;
    const [e0, e1] = axisEnds(blk, 3, mask);
    let c0 = to565(e1), c1 = to565(e0);
    const three = !!transparent;
    if (three) { if (c0 > c1) [c0, c1] = [c1, c0]; }
    else { if (c0 < c1) [c0, c1] = [c1, c0]; if (c0 === c1) { if (c1 > 0) c1--; else c0++; } }
    const p0 = from565(c0), p1 = from565(c1), pal = [p0, p1];
    if (c0 > c1) { pal.push(p0.map((a, k) => (2 * a + p1[k] + 1) / 3 | 0)); pal.push(p0.map((a, k) => (a + 2 * p1[k] + 1) / 3 | 0)); }
    else { pal.push(p0.map((a, k) => (a + p1[k]) >> 1)); pal.push(null); }
    let idx = 0;
    for (let i = 15; i >= 0; i--) {
      let best = 0;
      if (transparent && transparent[i]) best = 3;
      else { let bd = Infinity; for (let k = 0; k < 4; k++) { if (!pal[k]) continue; const d = (pal[k][0] - blk[i * 4]) ** 2 + (pal[k][1] - blk[i * 4 + 1]) ** 2 + (pal[k][2] - blk[i * 4 + 2]) ** 2; if (d < bd) { bd = d; best = k; } } }
      idx = (idx << 2) | best;
    }
    out[o] = c0 & 255; out[o + 1] = c0 >> 8; out[o + 2] = c1 & 255; out[o + 3] = c1 >> 8;
    out[o + 4] = idx & 255; out[o + 5] = (idx >>> 8) & 255; out[o + 6] = (idx >>> 16) & 255; out[o + 7] = (idx >>> 24) & 255;
  }
  // BC3's color part is always 4-color, whatever the endpoint order
  function colorBlock4(blk, out, o) {
    const [e0, e1] = axisEnds(blk, 3, null);
    const c0 = to565(e1), c1 = to565(e0), p0 = from565(c0), p1 = from565(c1);
    const pal = [p0, p1, p0.map((a, k) => (2 * a + p1[k] + 1) / 3 | 0), p0.map((a, k) => (a + 2 * p1[k] + 1) / 3 | 0)];
    let idx = 0;
    for (let i = 15; i >= 0; i--) { let best = 0, bd = Infinity;
      for (let k = 0; k < 4; k++) { const d = (pal[k][0] - blk[i * 4]) ** 2 + (pal[k][1] - blk[i * 4 + 1]) ** 2 + (pal[k][2] - blk[i * 4 + 2]) ** 2; if (d < bd) { bd = d; best = k; } }
      idx = (idx << 2) | best; }
    out[o] = c0 & 255; out[o + 1] = c0 >> 8; out[o + 2] = c1 & 255; out[o + 3] = c1 >> 8;
    out[o + 4] = idx & 255; out[o + 5] = (idx >>> 8) & 255; out[o + 6] = (idx >>> 16) & 255; out[o + 7] = (idx >>> 24) & 255;
  }

  // ---------- BC4-style single channel block (8-value mode) ----------
  function channelBlock(blk, ch, out, o) {
    let lo = 255, hi = 0;
    for (let i = 0; i < 16; i++) { const v = blk[i * 4 + ch]; lo = Math.min(lo, v); hi = Math.max(hi, v); }
    let a0 = hi, a1 = lo;
    if (a0 === a1) { if (a0 < 255) a0++; else a1--; }
    const pal = [a0, a1]; for (let i = 1; i < 7; i++) pal.push(((7 - i) * a0 + i * a1 + 3) / 7 | 0);
    let bits = 0n;
    for (let i = 15; i >= 0; i--) { const v = blk[i * 4 + ch]; let best = 0, bd = 1e9; for (let k = 0; k < 8; k++) { const d = Math.abs(pal[k] - v); if (d < bd) { bd = d; best = k; } } bits = (bits << 3n) | BigInt(best); }
    out[o] = a0; out[o + 1] = a1;
    for (let k = 0; k < 6; k++) out[o + 2 + k] = Number((bits >> BigInt(8 * k)) & 255n);
  }

  // ---------- BC7 mode 6 (one subset, RGBA 7777 + p-bit, 4-bit indices) ----------
  const W4 = [0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64];
  function quant7(e) { // returns [q(7 bits x4), p] minimizing error for this endpoint
    let best = null;
    for (const p of [0, 1]) {
      const q = e.map(v => clamp(Math.round((v - p) / 2), 0, 127));
      const err = e.reduce((s, v, c) => s + (((q[c] << 1) | p) - v) ** 2, 0);
      if (!best || err < best[2]) best = [q, p, err];
    }
    return best;
  }
  function bc7Block(blk, out, o) {
    const [e0, e1] = axisEnds(blk, 4, null);
    const [q0, p0] = quant7(e0), [q1, p1] = quant7(e1);
    const E0 = q0.map(v => (v << 1) | p0), E1 = q1.map(v => (v << 1) | p1);
    const pal = W4.map(w => [0, 1, 2, 3].map(c => ((64 - w) * E0[c] + w * E1[c] + 32) >> 6));
    const idx = [];
    for (let i = 0; i < 16; i++) { let best = 0, bd = Infinity;
      for (let k = 0; k < 16; k++) { let d = 0; for (let c = 0; c < 4; c++) d += (pal[k][c] - blk[i * 4 + c]) ** 2; if (d < bd) { bd = d; best = k; } }
      idx.push(best); }
    let A = q0, B = q1, PA = p0, PB = p1;
    if (idx[0] >= 8) { A = q1; B = q0; PA = p1; PB = p0; for (let i = 0; i < 16; i++) idx[i] = 15 - idx[i]; }
    let bits = 1n << 6n, pos = 7n; // mode 6: six 0 bits then a 1
    const put = (v, n) => { bits |= BigInt(v) << pos; pos += BigInt(n); };
    for (let c = 0; c < 4; c++) { put(A[c], 7); put(B[c], 7); }
    put(PA, 1); put(PB, 1);
    for (let i = 0; i < 16; i++) put(idx[i], i === 0 ? 3 : 4);
    for (let k = 0; k < 16; k++) out[o + k] = Number((bits >> BigInt(8 * k)) & 255n);
  }

  // ---------- one mip level ----------
  async function encodeLevel(fmt, px, w, h, progress) {
    const bw = Math.max(1, (w + 3) >> 2), bh = Math.max(1, (h + 3) >> 2), blk = new Uint8Array(64);
    if (fmt === 'RGBA8' || fmt === 'BGRA8' || fmt === 'BGRX8' || fmt === 'R8') {
      const bpp = fmt === 'R8' ? 1 : 4, out = new Uint8Array(w * h * bpp);
      for (let i = 0; i < w * h; i++) {
        if (fmt === 'R8') out[i] = px[i * 4];
        else if (fmt === 'RGBA8') { out.set(px.subarray(i * 4, i * 4 + 4), i * 4); }
        else { out[i * 4] = px[i * 4 + 2]; out[i * 4 + 1] = px[i * 4 + 1]; out[i * 4 + 2] = px[i * 4]; out[i * 4 + 3] = fmt === 'BGRX8' ? 255 : px[i * 4 + 3]; }
      }
      return out;
    }
    const bpb = fmt === 'BC1' || fmt === 'BC4' ? 8 : 16, out = new Uint8Array(bw * bh * bpb);
    let o = 0;
    for (let by = 0; by < bh; by++) {
      for (let bx = 0; bx < bw; bx++, o += bpb) {
        grab(px, w, h, bx, by, blk);
        if (fmt === 'BC1') colorBlock(blk, out, o, true);
        else if (fmt === 'BC3') { channelBlock(blk, 3, out, o); colorBlock4(blk, out, o + 8); }
        else if (fmt === 'BC4') channelBlock(blk, 0, out, o);
        else if (fmt === 'BC7') bc7Block(blk, out, o);
        else throw new Error('Can not encode ' + fmt + ' here. Make the .dds in your own tool.');
      }
      if (progress && by % 16 === 0) { progress(by / bh); await new Promise(r => setTimeout(r, 0)); }
    }
    return out;
  }

  // Build a .dds using the target texture's own header, so format, size and mip count match exactly.
  async function encodeDDS(header, fmt, px, w, h, nmips, progress) {
    const levels = mips(px, w, h, nmips), parts = [];
    let total = 0;
    for (let i = 0; i < levels.length; i++) {
      const L = levels[i];
      const d = await encodeLevel(fmt, L.px, L.w, L.h, p => progress && progress((i + p) / levels.length));
      parts.push(d); total += d.length;
    }
    const out = new Uint8Array(header.length + total);
    out.set(header, 0);
    let o = header.length;
    for (const d of parts) { out.set(d, o); o += d.length; }
    return out;
  }

  root.BCEnc = {encodeDDS, mips, downsample, encodeLevel};
  if (typeof module !== 'undefined') module.exports = root.BCEnc;
})(typeof window !== 'undefined' ? window : globalThis);
