// DDS parsing and decoding (BC1-BC5, BC7, common uncompressed formats) for previews.
// Runs in the browser, no libraries. Output is RGBA8 pixels for a canvas.
(function (root) {
  const DXGI = {
    71: ['BC1', 8], 72: ['BC1', 8], 74: ['BC2', 16], 75: ['BC2', 16], 77: ['BC3', 16], 78: ['BC3', 16],
    80: ['BC4', 8], 81: ['BC4S', 8], 83: ['BC5', 16], 84: ['BC5S', 16], 95: ['BC6H', 16], 96: ['BC6H', 16],
    98: ['BC7', 16], 99: ['BC7', 16],
    28: ['RGBA8', 4], 29: ['RGBA8', 4], 87: ['BGRA8', 4], 88: ['BGRX8', 4], 91: ['BGRA8', 4],
    61: ['R8', 1], 65: ['A8', 1], 49: ['RG8', 2], 10: ['RGBA16F', 8], 2: ['RGBA32F', 16], 41: ['R32F', 4], 54: ['R16F', 2],
  };
  const FOURCC = {DXT1: ['BC1', 8], DXT2: ['BC2', 16], DXT3: ['BC2', 16], DXT4: ['BC3', 16], DXT5: ['BC3', 16],
    ATI1: ['BC4', 8], BC4U: ['BC4', 8], BC4S: ['BC4S', 8], ATI2: ['BC5', 16], BC5U: ['BC5', 16], BC5S: ['BC5S', 16]};

  function parse(buf) {
    const dv = new DataView(buf), u8 = new Uint8Array(buf);
    if (dv.getUint32(0, true) !== 0x20534444) throw new Error('not a DDS file');
    const h = dv.getUint32(12, true), w = dv.getUint32(16, true), mips = Math.max(1, dv.getUint32(28, true));
    const pff = dv.getUint32(80, true), fourcc = String.fromCharCode(...u8.slice(84, 88));
    const bits = dv.getUint32(88, true), masks = [92, 96, 100, 104].map(o => dv.getUint32(o, true));
    const caps2 = dv.getUint32(112, true);
    let fmt, bpb, block = true, off = 128, dxgi = null;
    if ((pff & 4) && fourcc === 'DX10') {
      dxgi = dv.getUint32(128, true); off = 148;
      [fmt, bpb] = DXGI[dxgi] || ['DXGI ' + dxgi, 0];
      block = /^BC/.test(fmt);
    } else if (pff & 4) {
      [fmt, bpb] = FOURCC[fourcc] || ['FourCC ' + fourcc, 0];
    } else {
      fmt = 'MASK'; bpb = bits >> 3; block = false;
    }
    const levels = [];
    let o = off, mw = w, mh = h;
    for (let i = 0; i < mips; i++) {
      const size = block ? Math.max(1, (mw + 3) >> 2) * Math.max(1, (mh + 3) >> 2) * bpb : mw * mh * bpb;
      if (o + size > buf.byteLength) break;
      levels.push({width: mw, height: mh, offset: o, size});
      o += size; mw = Math.max(1, mw >> 1); mh = Math.max(1, mh >> 1);
    }
    return {width: w, height: h, mips, format: fmt, bpb, block, dxgi, masks, bits, pff, cube: !!(caps2 & 0x200), levels};
  }

  // ---------- BC1-BC5 ----------
  function c565(c, out, o) { const r = (c >> 11) & 31, g = (c >> 5) & 63, b = c & 31; out[o] = (r << 3) | (r >> 2); out[o + 1] = (g << 2) | (g >> 4); out[o + 2] = (b << 3) | (b >> 2); }
  function colorBlock(src, s, px, forceFour) {
    const c0 = src[s] | (src[s + 1] << 8), c1 = src[s + 2] | (src[s + 3] << 8);
    const p = new Uint8Array(16); c565(c0, p, 0); c565(c1, p, 4); p[3] = p[7] = 255;
    if (c0 > c1 || forceFour) {
      for (let k = 0; k < 3; k++) { p[8 + k] = (2 * p[k] + p[4 + k] + 1) / 3 | 0; p[12 + k] = (p[k] + 2 * p[4 + k] + 1) / 3 | 0; }
      p[11] = p[15] = 255;
    } else {
      for (let k = 0; k < 3; k++) p[8 + k] = (p[k] + p[4 + k]) >> 1;
      p[11] = 255; p[12] = p[13] = p[14] = p[15] = 0;
    }
    const idx = src[s + 4] | (src[s + 5] << 8) | (src[s + 6] << 16) | (src[s + 7] << 24);
    for (let i = 0; i < 16; i++) { const k = ((idx >>> (2 * i)) & 3) * 4; px[i * 4] = p[k]; px[i * 4 + 1] = p[k + 1]; px[i * 4 + 2] = p[k + 2]; px[i * 4 + 3] = p[k + 3]; }
  }
  function alphaBlock(src, s, out, ch, signed) {
    let a0 = src[s], a1 = src[s + 1];
    if (signed) { a0 = ((a0 << 24 >> 24) + 128); a1 = ((a1 << 24 >> 24) + 128); }
    const a = [a0, a1];
    if (a0 > a1) for (let i = 1; i < 7; i++) a.push(((7 - i) * a0 + i * a1 + 3) / 7 | 0);
    else { for (let i = 1; i < 5; i++) a.push(((5 - i) * a0 + i * a1 + 2) / 5 | 0); a.push(0, 255); }
    let lo = src[s + 2] | (src[s + 3] << 8) | (src[s + 4] << 16), hi = src[s + 5] | (src[s + 6] << 8) | (src[s + 7] << 16);
    for (let i = 0; i < 16; i++) { const v = i < 8 ? (lo >> (3 * i)) & 7 : (hi >> (3 * (i - 8))) & 7; out[i * 4 + ch] = a[v]; }
  }

  // ---------- BC7 ----------
  const P2 = '0011001100110011000100010001000101110111011101110001001100110111000000010001001100110111011111110001001101111111000000010011011100000000000100110011011111111111000000010111111100000000000101110001011111111111000000001111111100001111111111110000000000001111000010001110111101110001000000000000000010001110011100110001000000110001000000000000100011001110000000001000110001110011001100010011000100010000000010001000110001100110011001100011011001101100000101111110100000001111111100000111000110001110001110011001110001010101010101010000111100001111010110100101101000110011110011000011110000111100010101011010101001101001011010010101101010100101011100111100111000010011110010000011001001001100001110111101110001101001100101100011110011000011011001101001100100000110011000000100111001000000001001110010000000000010011100100000010011100100011011001001001100110110110010010110001110011100001110011100011001101100110010010110001100111001011111101000000100011000111001110000111100110011001100111111000000100010111011100100010001110111';
  const P3 = '0011001102212222000100112211222100002001221122110222002200110111000000001122112200110011002200220022002211111111001100112211221100000000111122220000111111112222000011112222222200120012001200120112011201120112012201220122012200110112112212220011200122002220000100110112112201110011200122000000112211221122002200220022111101110111022202220001000122212221000000110122012200001100221022100122012200110000001200121122222201101221122101100000011012211221002211021102002201100110200222220011012201220011000020002211222100000002112212220222002200120011001100120022022201200120012001200000111122220000012012012012012001202012120101200011220011220011001111222200001101010101222222220000000021212121002211220022112200220011002200110220122102201221010122222222010100002121212121210101010101012222022201110222011100021112000211120000211221122112022201110111022200021112111200020110011001102222000000002112211201100110222222220022001100110022002211221122002200000000000021120002000100020001022212220222122201012222222222220111201122012220';
  const A2 = [15,15,15,15,15,15,15,15,15,15,15,15,15,15,15,15,15,2,8,2,2,8,8,15,2,8,2,2,8,8,2,2,15,15,6,8,2,8,15,15,2,8,2,2,2,15,15,6,6,2,6,8,15,15,2,2,15,15,15,15,15,2,2,15];
  const A3a = [3,3,15,15,8,3,15,15,8,8,6,6,6,5,3,3,3,3,8,15,3,3,6,10,5,8,8,6,8,5,15,15,8,15,3,5,6,10,8,15,15,3,15,5,15,15,15,15,3,15,5,5,5,8,5,10,5,10,8,13,15,12,3,3];
  const A3b = [15,8,8,3,15,15,3,8,15,15,15,15,15,15,15,8,15,8,15,3,15,8,15,8,3,15,6,10,15,15,10,8,15,3,15,10,10,8,9,10,6,15,8,15,3,6,6,8,15,3,15,15,15,15,15,15,15,15,15,15,3,15,15,8];
  const W = {2: [0, 21, 43, 64], 3: [0, 9, 18, 27, 37, 46, 55, 64], 4: [0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64]};
  // NS, PB, RB, ISB, CB, AB, EPB, SPB, IB, IB2
  const MODES = [[3,4,0,0,4,0,1,0,3,0],[2,6,0,0,6,0,0,1,3,0],[3,6,0,0,5,0,0,0,2,0],[2,6,0,0,7,0,1,0,2,0],
                 [1,0,2,1,5,6,0,0,2,3],[1,0,2,0,7,8,0,0,2,2],[1,0,0,0,7,7,1,0,4,0],[2,6,0,0,5,5,1,0,2,0]];

  function bc7Block(src, s, px) {
    let pos = 0;
    const bit = n => { let v = 0; for (let i = 0; i < n; i++, pos++) v |= ((src[s + (pos >> 3)] >> (pos & 7)) & 1) << i; return v; };
    let mode = 0; while (mode < 8 && !bit(1)) mode++;
    if (mode >= 8) { px.fill(0); return; }
    const [NS, PB, RB, ISB, CB, AB, EPB, SPB, IB, IB2] = MODES[mode];
    const part = bit(PB), rot = bit(RB), isb = bit(ISB);
    const ep = []; // ep[subset*2+e] = [r,g,b,a]
    for (let i = 0; i < NS * 2; i++) ep.push([0, 0, 0, 255]);
    for (let c = 0; c < 3; c++) for (let i = 0; i < NS * 2; i++) ep[i][c] = bit(CB);
    if (AB) for (let i = 0; i < NS * 2; i++) ep[i][3] = bit(AB);
    let cb = CB, ab = AB;
    if (EPB) { for (let i = 0; i < NS * 2; i++) { const p = bit(1); for (let c = 0; c < 4; c++) ep[i][c] = (ep[i][c] << 1) | p; } cb++; if (ab) ab++; }
    if (SPB) { for (let j = 0; j < NS; j++) { const p = bit(1); for (const i of [2 * j, 2 * j + 1]) for (let c = 0; c < 4; c++) ep[i][c] = (ep[i][c] << 1) | p; } cb++; if (ab) ab++; }
    const expand = (v, b) => { v = v << (8 - b); return v | (v >> b); };
    for (const e of ep) { for (let c = 0; c < 3; c++) e[c] = expand(e[c], cb); e[3] = ab ? expand(e[3], ab) : 255; }
    const subsetOf = i => NS === 1 ? 0 : NS === 2 ? +P2[part * 16 + i] : +P3[part * 16 + i];
    const anchor = i => i === 0 || (NS === 2 && i === A2[part]) || (NS === 3 && (i === A3a[part] || i === A3b[part]));
    const idx1 = [], idx2 = [];
    for (let i = 0; i < 16; i++) idx1.push(bit(anchor(i) ? IB - 1 : IB));
    if (IB2) for (let i = 0; i < 16; i++) idx2.push(bit(i === 0 ? IB2 - 1 : IB2));
    for (let i = 0; i < 16; i++) {
      const sub = subsetOf(i), e0 = ep[sub * 2], e1 = ep[sub * 2 + 1];
      let ci = idx1[i], cbits = IB, ai = idx1[i], abits = IB;
      if (IB2) { if (isb) { ci = idx2[i]; cbits = IB2; } else { ai = idx2[i]; abits = IB2; } }
      const wc = W[cbits][ci], wa = W[abits][ai];
      const o = i * 4;
      for (let c = 0; c < 3; c++) px[o + c] = ((64 - wc) * e0[c] + wc * e1[c] + 32) >> 6;
      px[o + 3] = ((64 - wa) * e0[3] + wa * e1[3] + 32) >> 6;
      if (rot) { const k = rot - 1, t = px[o + 3]; px[o + 3] = px[o + k]; px[o + k] = t; }
    }
  }

  // ---------- decode one mip ----------
  function decode(buf, info, mip = 0) {
    const L = info.levels[mip]; if (!L) throw new Error('mip level not present');
    const {width: w, height: h} = L, src = new Uint8Array(buf, L.offset, L.size), out = new Uint8ClampedArray(w * h * 4);
    const f = info.format;
    if (info.block) {
      if (f === 'BC6H') throw new Error('BC6H (HDR) preview is not supported - export the .dds instead');
      const bw = Math.max(1, (w + 3) >> 2), bh = Math.max(1, (h + 3) >> 2), px = new Uint8Array(64);
      let s = 0;
      for (let by = 0; by < bh; by++) for (let bx = 0; bx < bw; bx++, s += info.bpb) {
        if (f === 'BC1') colorBlock(src, s, px, false);
        else if (f === 'BC2') { colorBlock(src, s + 8, px, true); for (let i = 0; i < 16; i++) { const v = (src[s + (i >> 1)] >> ((i & 1) * 4)) & 15; px[i * 4 + 3] = v * 17; } }
        else if (f === 'BC3') { colorBlock(src, s + 8, px, true); alphaBlock(src, s, px, 3, false); }
        else if (f === 'BC4' || f === 'BC4S') { alphaBlock(src, s, px, 0, f === 'BC4S'); for (let i = 0; i < 16; i++) { px[i * 4 + 1] = px[i * 4 + 2] = px[i * 4]; px[i * 4 + 3] = 255; } }
        else if (f === 'BC5' || f === 'BC5S') {
          alphaBlock(src, s, px, 0, f === 'BC5S'); alphaBlock(src, s + 8, px, 1, f === 'BC5S');
          for (let i = 0; i < 16; i++) { const x = px[i * 4] / 127.5 - 1, y = px[i * 4 + 1] / 127.5 - 1; px[i * 4 + 2] = Math.round((Math.sqrt(Math.max(0, 1 - x * x - y * y)) * 0.5 + 0.5) * 255); px[i * 4 + 3] = 255; }
        }
        else if (f === 'BC7') bc7Block(src, s, px);
        else throw new Error('no preview for ' + f);
        for (let y = 0; y < 4; y++) { const py = by * 4 + y; if (py >= h) break;
          for (let x = 0; x < 4; x++) { const pxx = bx * 4 + x; if (pxx >= w) break; const o = (py * w + pxx) * 4, k = (y * 4 + x) * 4;
            out[o] = px[k]; out[o + 1] = px[k + 1]; out[o + 2] = px[k + 2]; out[o + 3] = px[k + 3]; } }
      }
      return out;
    }
    const n = w * h, dv = new DataView(buf, L.offset, L.size);
    const half = v => { const s = v >> 15, e = (v >> 10) & 31, m = v & 1023; const x = e === 0 ? m / 1024 * 2 ** -14 : e === 31 ? 1 : (1 + m / 1024) * 2 ** (e - 15); return s ? -x : x; };
    const tone = x => Math.round(255 * Math.min(1, Math.max(0, x)) ** (1 / 2.2));
    for (let i = 0; i < n; i++) {
      const o = i * 4;
      if (f === 'RGBA8') { out[o] = src[o]; out[o + 1] = src[o + 1]; out[o + 2] = src[o + 2]; out[o + 3] = src[o + 3]; }
      else if (f === 'BGRA8' || f === 'BGRX8') { out[o] = src[o + 2]; out[o + 1] = src[o + 1]; out[o + 2] = src[o]; out[o + 3] = f === 'BGRX8' ? 255 : src[o + 3]; }
      else if (f === 'R8') { out[o] = out[o + 1] = out[o + 2] = src[i]; out[o + 3] = 255; }
      else if (f === 'A8') { out[o] = out[o + 1] = out[o + 2] = 255; out[o + 3] = src[i]; }
      else if (f === 'RG8') { out[o] = src[i * 2]; out[o + 1] = src[i * 2 + 1]; out[o + 2] = 0; out[o + 3] = 255; }
      else if (f === 'RGBA16F') { for (let c = 0; c < 3; c++) out[o + c] = tone(half(dv.getUint16(i * 8 + c * 2, true))); out[o + 3] = Math.round(255 * Math.min(1, Math.max(0, half(dv.getUint16(i * 8 + 6, true))))); }
      else if (f === 'RGBA32F') { for (let c = 0; c < 3; c++) out[o + c] = tone(dv.getFloat32(i * 16 + c * 4, true)); out[o + 3] = Math.round(255 * Math.min(1, Math.max(0, dv.getFloat32(i * 16 + 12, true)))); }
      else if (f === 'R32F') { out[o] = out[o + 1] = out[o + 2] = tone(dv.getFloat32(i * 4, true)); out[o + 3] = 255; }
      else if (f === 'R16F') { out[o] = out[o + 1] = out[o + 2] = tone(half(dv.getUint16(i * 2, true))); out[o + 3] = 255; }
      else if (f === 'MASK') {
        const bpp = info.bpb; let v = 0;
        for (let k = 0; k < bpp; k++) v |= src[i * bpp + k] << (8 * k);
        v >>>= 0;
        const ch = m => { if (!m) return null; let sh = 0; while (!((m >>> sh) & 1)) sh++; const max = m >>> sh; return Math.round(((v & m) >>> sh) / max * 255); };
        const [mr, mg, mb, ma] = info.masks;
        const r = ch(mr), g = ch(mg), b = ch(mb), a = ch(ma);
        if (r !== null && g === null && b === null) { out[o] = out[o + 1] = out[o + 2] = r; } else { out[o] = r ?? 0; out[o + 1] = g ?? 0; out[o + 2] = b ?? 0; }
        out[o + 3] = (info.pff & 1) && a !== null ? a : (info.pff & 2 && r === null ? a : 255);
        if (info.pff & 2 && r === null) { out[o] = out[o + 1] = out[o + 2] = 255; }
      }
      else throw new Error('no preview for ' + f);
    }
    return out;
  }

  root.DDS = {parse, decode};
  if (typeof module !== 'undefined') module.exports = root.DDS;
})(typeof window !== 'undefined' ? window : globalThis);
