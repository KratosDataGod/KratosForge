// A small QR code encoder for the Mobile companion page (MC-006): byte mode, error correction
// level M, versions 1 to 20. Written for this app, not vendored: the pairing code is drawn from
// it straight into the page as SVG and is never written to disk or sent anywhere.
// app/tests/ui.test.cjs checks it against matrices made by the python-qrcode library
// (app/tests/qr-golden.json).

// Level M blocks per version: [error correction codewords per block, [blocks, data codewords]...].
const QR_BLOCKS_M = [null,
  [10, [1, 16]], [16, [1, 28]], [26, [1, 44]], [18, [2, 32]], [24, [2, 43]],
  [16, [4, 27]], [18, [4, 31]], [22, [2, 38], [2, 39]], [22, [3, 36], [2, 37]], [26, [4, 43], [1, 44]],
  [30, [1, 50], [4, 51]], [22, [6, 36], [2, 37]], [22, [8, 37], [1, 38]], [24, [4, 40], [5, 41]], [24, [5, 41], [5, 42]],
  [28, [7, 45], [3, 46]], [28, [10, 46], [1, 47]], [26, [9, 43], [4, 44]], [26, [3, 44], [11, 45]], [26, [3, 41], [13, 42]]];
const QR_ALIGN = [null, [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50],
  [6, 30, 54], [6, 32, 58], [6, 34, 62], [6, 26, 46, 66], [6, 26, 48, 70], [6, 26, 50, 74], [6, 30, 54, 78], [6, 30, 56, 82],
  [6, 30, 58, 86], [6, 34, 62, 90]];

// GF(256) with the QR polynomial 0x11d.
const QR_EXP = new Array(512);
const QR_LOG = new Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    QR_EXP[i] = x;
    QR_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) QR_EXP[i] = QR_EXP[i - 255];
})();

function qrEcc(data, n) {
  // Generator polynomial of degree n, highest coefficient first.
  let gen = [1];
  for (let i = 0; i < n; i++) {
    const next = new Array(gen.length + 1).fill(0);
    for (let j = 0; j < gen.length; j++) {
      next[j] ^= gen[j];
      next[j + 1] ^= gen[j] === 0 ? 0 : QR_EXP[QR_LOG[gen[j]] + i];
    }
    gen = next;
  }
  const rest = data.concat(new Array(n).fill(0));
  for (let i = 0; i < data.length; i++) {
    const c = rest[i];
    if (c === 0) continue;
    for (let j = 0; j < gen.length; j++) rest[i + j] ^= gen[j] === 0 ? 0 : QR_EXP[QR_LOG[gen[j]] + QR_LOG[c]];
  }
  return rest.slice(data.length);
}

function qrDataCapacity(version) {
  const [, ...groups] = QR_BLOCKS_M[version];
  return groups.reduce((sum, [blocks, size]) => sum + blocks * size, 0);
}

// The codewords to place: data in byte mode, padded, split into blocks, with error correction, interleaved.
function qrCodewords(bytes, version) {
  const bits = [];
  const put = (value, length) => { for (let i = length - 1; i >= 0; i--) bits.push((value >>> i) & 1); };
  put(0b0100, 4);
  put(bytes.length, version < 10 ? 8 : 16);
  for (const b of bytes) put(b, 8);
  const capacity = qrDataCapacity(version) * 8;
  put(0, Math.min(4, capacity - bits.length));
  while (bits.length % 8) bits.push(0);
  const data = [];
  for (let i = 0; i < bits.length; i += 8) data.push(bits.slice(i, i + 8).reduce((a, b) => (a << 1) | b, 0));
  for (let pad = 0; data.length < capacity / 8; pad++) data.push(pad % 2 ? 0x11 : 0xec);
  const [eccLength, ...groups] = QR_BLOCKS_M[version];
  const blocks = [];
  let at = 0;
  for (const [count, size] of groups) {
    for (let i = 0; i < count; i++) {
      const block = data.slice(at, at + size);
      at += size;
      blocks.push({ data: block, ecc: qrEcc(block, eccLength) });
    }
  }
  const out = [];
  const longest = Math.max(...blocks.map((b) => b.data.length));
  for (let i = 0; i < longest; i++) for (const b of blocks) if (i < b.data.length) out.push(b.data[i]);
  for (let i = 0; i < eccLength; i++) for (const b of blocks) out.push(b.ecc[i]);
  return out;
}

function qrBch(value, poly, polyBits) {
  let v = value << (polyBits - 1);
  for (let i = 31; i >= polyBits - 1; i--) if ((v >>> i) & 1) v ^= poly << (i - (polyBits - 1));
  return v;
}

const QR_MASKS = [
  (r, c) => (r + c) % 2 === 0, (r) => r % 2 === 0, (r, c) => c % 3 === 0, (r, c) => (r + c) % 3 === 0,
  (r, c) => (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0, (r, c) => ((r * c) % 2) + ((r * c) % 3) === 0,
  (r, c) => (((r * c) % 2) + ((r * c) % 3)) % 2 === 0, (r, c) => (((r + c) % 2) + ((r * c) % 3)) % 2 === 0];

// The function patterns (finders, timing, alignment, format and version areas), drawn once per version.
function qrBase(version) {
  const n = version * 4 + 17;
  const m = Array.from({ length: n }, () => new Array(n).fill(null));
  const finder = (row, col) => {
    for (let r = -1; r <= 7; r++) for (let c = -1; c <= 7; c++) {
      const y = row + r;
      const x = col + c;
      if (y < 0 || y >= n || x < 0 || x >= n) continue;
      const inside = r >= 0 && r <= 6 && c >= 0 && c <= 6;
      m[y][x] = inside && (r === 0 || r === 6 || c === 0 || c === 6 || (r >= 2 && r <= 4 && c >= 2 && c <= 4));
    }
  };
  finder(0, 0);
  finder(0, n - 7);
  finder(n - 7, 0);
  const at = QR_ALIGN[version];
  for (const r of at) for (const c of at) {
    if (m[r][c] !== null) continue; // only the finders' corners; drawn before the timing lines
    for (let dr = -2; dr <= 2; dr++) for (let dc = -2; dc <= 2; dc++)
      m[r + dr][c + dc] = Math.max(Math.abs(dr), Math.abs(dc)) !== 1;
  }
  for (let i = 8; i < n - 8; i++) {
    m[6][i] = i % 2 === 0;
    m[i][6] = i % 2 === 0;
  }
  // Reserve the format areas (written later) and the dark module.
  for (let i = 0; i < 9; i++) {
    if (m[8][i] === null) m[8][i] = false;
    if (m[i][8] === null) m[i][8] = false;
  }
  for (let i = 0; i < 8; i++) {
    m[8][n - 1 - i] = false;
    m[n - 1 - i][8] = false;
  }
  m[n - 8][8] = true;
  if (version >= 7) {
    const info = (version << 12) | qrBch(version, 0x1f25, 13);
    for (let i = 0; i < 18; i++) {
      const bit = ((info >>> i) & 1) === 1;
      m[Math.floor(i / 3)][n - 11 + (i % 3)] = bit;
      m[n - 11 + (i % 3)][Math.floor(i / 3)] = bit;
    }
  }
  return m;
}

function qrFormat(m, mask) {
  const n = m.length;
  const data = (0b00 << 3) | mask; // level M is 00
  const info = ((data << 10) | qrBch(data, 0x537, 11)) ^ 0x5412;
  const bit = (i) => ((info >>> i) & 1) === 1;
  for (let i = 0; i < 15; i++) {
    // Around the top-left finder.
    if (i < 6) m[i][8] = bit(i);
    else if (i < 8) m[i + 1][8] = bit(i);
    else m[n - 15 + i][8] = bit(i);
    // The copy split between the other two finders.
    if (i < 8) m[8][n - 1 - i] = bit(i);
    else if (i < 9) m[8][15 - i - 1 + 1] = bit(i);
    else m[8][15 - i - 1] = bit(i);
  }
  m[n - 8][8] = true;
}

function qrPlace(base, codewords, mask) {
  const n = base.length;
  const m = base.map((row) => row.slice());
  const reserved = base.map((row) => row.map((v) => v !== null));
  let bitIndex = 0;
  const total = codewords.length * 8;
  let upward = true;
  for (let right = n - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let k = 0; k < n; k++) {
      const row = upward ? n - 1 - k : k;
      for (let dc = 0; dc < 2; dc++) {
        const col = right - dc;
        if (reserved[row][col]) continue;
        let dark = false;
        if (bitIndex < total) dark = ((codewords[bitIndex >>> 3] >>> (7 - (bitIndex & 7))) & 1) === 1;
        bitIndex++;
        if (QR_MASKS[mask](row, col)) dark = !dark;
        m[row][col] = dark;
      }
    }
    upward = !upward;
  }
  qrFormat(m, mask);
  return m;
}

// The standard penalty score; the mask with the lowest wins.
function qrPenalty(m) {
  const n = m.length;
  let score = 0;
  const lines = (get) => {
    for (let i = 0; i < n; i++) {
      let run = 1;
      for (let j = 1; j < n; j++) {
        if (get(i, j) === get(i, j - 1)) {
          run++;
          if (run === 5) score += 3;
          else if (run > 5) score += 1;
        } else run = 1;
      }
      for (let j = 0; j + 6 < n; j++) {
        const pattern = [1, 0, 1, 1, 1, 0, 1].every((v, k) => get(i, j + k) === (v === 1));
        if (!pattern) continue;
        const lightBefore = [1, 2, 3, 4].every((k) => j - k < 0 || !get(i, j - k));
        const lightAfter = [7, 8, 9, 10].every((k) => j + k >= n || !get(i, j + k));
        if (lightBefore || lightAfter) score += 40;
      }
    }
  };
  lines((i, j) => m[i][j]);
  lines((i, j) => m[j][i]);
  for (let r = 0; r < n - 1; r++) for (let c = 0; c < n - 1; c++) {
    const v = m[r][c];
    if (m[r][c + 1] === v && m[r + 1][c] === v && m[r + 1][c + 1] === v) score += 3;
  }
  const dark = m.reduce((sum, row) => sum + row.filter(Boolean).length, 0);
  score += Math.floor(Math.abs(dark * 20 - n * n * 10) / (n * n)) * 10;
  return score;
}

// The QR matrix (rows of booleans, true = dark) for `text`. `mask` forces one (tests).
function qrMatrix(text, mask) {
  const bytes = Array.from(new TextEncoder().encode(text));
  let version = 1;
  while (version <= 20 && qrDataCapacity(version) * 8 < 4 + (version < 10 ? 8 : 16) + bytes.length * 8) version++;
  if (version > 20) throw new Error("Too much text for a QR code here.");
  const base = qrBase(version);
  const codewords = qrCodewords(bytes, version);
  if (mask !== undefined) return qrPlace(base, codewords, mask);
  let best = null;
  let bestScore = Infinity;
  for (let k = 0; k < 8; k++) {
    const m = qrPlace(base, codewords, k);
    const s = qrPenalty(m);
    if (s < bestScore) {
      best = m;
      bestScore = s;
    }
  }
  return best;
}

// An SVG element of the code, with a 4-module quiet zone. Built with DOM calls: nothing is parsed.
function qrSvg(text, size, label) {
  const m = qrMatrix(text);
  const n = m.length;
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `-4 -4 ${n + 8} ${n + 8}`);
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", label);
  svg.setAttribute("shape-rendering", "crispEdges");
  const bg = document.createElementNS(ns, "rect");
  for (const [k, v] of [["x", "-4"], ["y", "-4"], ["width", String(n + 8)], ["height", String(n + 8)], ["fill", "#fff"]]) bg.setAttribute(k, v);
  svg.append(bg);
  let d = "";
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) if (m[r][c]) d += `M${c} ${r}h1v1h-1z`;
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", d);
  path.setAttribute("fill", "#000");
  svg.append(path);
  return svg;
}
