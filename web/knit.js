// Draws the sweater. Every pixel of the picture is one knitted stitch.
const Knit = (() => {
  const C = { pine: "#0b5a3c", deep: "#063a27", berry: "#e8112d", pink: "#ff5fa2", gold: "#ffc21f",
    wool: "#fff3d6", sky: "#38b6ff", ink: "#1a1426", shell: "#7a3cff", shell2: "#5a1fd6",
    face: "#ffa62b", mint: "#1fe08a", dull: "#7d3340", loose: "#084a31" };
  const FONT = { R: ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    E: ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    D: ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    N: ["10001", "11001", "11001", "10101", "10011", "10011", "10001"],
    O: ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    S: ["01111", "10000", "10000", "01110", "00001", "00001", "11110"] };
  const canvas = document.getElementById("sweater"), ctx = canvas.getContext("2d");
  const button = document.getElementById("nose");
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const RADIUS = 5.2, BUG_H = 57;
  let cell, cols, rows, dpr, bug, words, stitches = {}, drawn = [];
  let blink = false;
  let look = { nose: "red", knitted: 1 }, target = 1;

  function shade(hex, by) {
    const n = parseInt(hex.slice(1), 16);
    return "rgb(" + [n >> 16, n >> 8 & 255, n & 255].map(v => Math.max(0, Math.min(255, v + by))).join() + ")";
  }
  // One stitch is a V: two fat strands leaning together.
  function stitch(color) {
    if (stitches[color]) return stitches[color];
    const s = document.createElement("canvas"), w = s.width = Math.ceil(cell.w * dpr), h = Math.ceil(cell.h * dpr);
    s.height = Math.ceil(h * 1.55);
    const g = s.getContext("2d");
    for (const side of [-1, 1]) {
      g.save(); g.translate(w / 2 + side * w * .25, s.height / 2); g.rotate(side * .46);
      g.beginPath(); g.ellipse(0, 0, w * .245, h * .68, 0, 0, 7);
      const f = g.createLinearGradient(-w * .25, 0, w * .25, 0);
      f.addColorStop(0, shade(color, -22)); f.addColorStop(.45, shade(color, 16)); f.addColorStop(1, shade(color, -34));
      g.fillStyle = f; g.fill(); g.restore();
    }
    return stitches[color] = s;
  }
  // The band patterns, as (column, row in band) to colour
  const BANDS = [
    { h: 3, at: (x, y) => (x + y) % 4 < 2 ? C.berry : C.wool },
    { h: 9, at: (x, y) => { const a = Math.abs(x % 12 - 6), b = Math.abs(y - 4);
        return a + b === 4 || a === b && a < 3 || a + b === 0 ? C.wool : C.pink; } },
    { h: 3, at: (x, y) => y === 1 ? C.gold : x % 2 ? C.gold : C.shell }];
  const BAND_H = BANDS.reduce((n, b) => n + b.h, 0);
  function band(x, y) { for (const b of BANDS) { if (y < b.h) return b.at(x, y); y -= b.h; } }

  function letters(x, y) {
    for (const [i, word] of ["RED", "NOSE"].entries()) {
      const s = words.scale, top = words.y + i * 9 * s, gx = Math.floor((x - words.x) / s), gy = Math.floor((y - top) / s);
      if (gy < 0 || gy > 6 || gx < 0 || gx >= word.length * 6 || gx % 6 > 4) continue;
      if (FONT[word[gx / 6 | 0]][gy][gx % 6] === "1") return true;
    }
    return false;
  }
  const inside = (x, y, cx, cy, rx, ry) => ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1;
  // A beetle in a bobble hat. x and y are measured from the top middle.
  function beetle(x, y) {
    const a = Math.abs(x);
    if (inside(x, y, 0, 25.5, RADIUS, RADIUS)) return "nose";
    if (inside(x, y, 0, 3, 3.6, 3.4)) return C.wool;
    if (y >= 11 && y <= 14 && a <= 12.5) return (x + 40) % 3 ? C.wool : "#ffd98a";
    if (y > 4 && y < 11 && a < 2.5 + (y - 4) * 1.55) return (y % 4 < 2) ? C.pink : C.sky;
    if (inside(a, y, 7, 19.5, 3.6, 4)) return inside(a, y, 6, 20.5, 1.7, 2) ? C.ink : "#ffffff";
    if (y > 31 && inside(x, y, 0, 30, 9, 4.8) && !inside(x, y, 0, 28.8, 9, 4.6)) return C.ink;
    if (inside(x, y, 0, 23, 14.5, 12.5)) return inside(a, y, 11, 27, 2.6, 2) ? C.pink : C.face;
    if (a > 12 && a < 19 && Math.abs(y - (16 - (a - 13) * 1.5)) < 1.3) return C.ink;
    if (inside(a, y, 19.5, 6.5, 2, 2)) return C.gold;
    if (inside(x, y, 0, 43, 16.5, 13.5)) {
      if (a < 1) return C.ink;
      if (inside(a, y, 8, 40, 2.7, 2.7) || inside(a, y, 5, 49, 2.2, 2.2) || inside(a, y, 13, 46.5, 1.7, 1.9)) return C.gold;
      return y > 51 ? C.shell2 : C.shell;
    }
    for (const leg of [37, 43.5, 50]) if (a > 14 && a < 23 && Math.abs(y - leg - (a - 15) * .55) < 1.25) return C.ink;
    return null;
  }
  function color(x, y) {
    if (y < BAND_H) return band(x, y);
    if (y >= rows - 3) return BANDS[0].at(x, y);
    const by = y - bug.y, b = by >= 0 && by <= BUG_H ? beetle(x - bug.x, by) : null;
    if (b) {
      if (by > look.knitted * BUG_H) return C.loose;
      return b === "nose" ? { off: C.dull, red: C.berry, green: C.mint, scared: blink ? C.berry : C.mint }[look.nose] : b;
    }
    if (letters(x, y)) return C.wool;
    if (letters(x - 1, y - 1)) return C.deep;
    return x % 8 === 0 && y % 8 === 4 || x % 8 === 4 && y % 8 === 0 ? "#2f8f69" : C.pine;
  }
  function paint(all) {
    const top = all ? 0 : bug.y - 1, bottom = all ? rows : Math.min(rows, bug.y + BUG_H + 2);
    for (let y = top; y < bottom; y++) for (let x = 0; x < cols; x++) {
      const i = y * cols + x, want = color(x, y);
      if (!all && drawn[i] === want) continue;
      drawn[i] = want;
      ctx.drawImage(stitch(want), Math.round(x * cell.w * dpr), Math.round((y - .27) * cell.h * dpr));
    }
  }
  function layout() {
    const width = canvas.parentElement.clientWidth, wide = width > 860;
    dpr = Math.min(devicePixelRatio || 1, 2);
    const w = width / (wide ? 150 : 64);
    cell = { w, h: w * .84 }; cols = Math.ceil(width / w); stitches = {};
    if (wide) {
      rows = BAND_H + 70;
      words = { scale: 3, x: Math.round(cols * .085), y: BAND_H + 11 };
      bug = { x: Math.round(cols * .75), y: BAND_H + 6 };
    } else {
      rows = BAND_H + 107;
      words = { scale: 2, x: Math.round((cols - 46) / 2), y: BAND_H + 5 };
      bug = { x: Math.round(cols / 2), y: BAND_H + 43 };
    }
    canvas.width = width * dpr; canvas.height = rows * cell.h * dpr; canvas.style.height = rows * cell.h + "px";
    ctx.fillStyle = C.deep; ctx.fillRect(0, 0, canvas.width, canvas.height);
    Object.assign(button.style, { left: (bug.x + .5 - RADIUS) * cell.w + "px", top: (bug.y + 26 - RADIUS) * cell.h + "px",
      width: RADIUS * 2 * cell.w + "px", height: RADIUS * 2 * cell.h + "px" });
    paint(true);
  }
  let frame;
  function step() {
    const gap = target - look.knitted;
    if (still || Math.abs(gap) < .004) { look.knitted = target; paint(); frame = 0; return; }
    look.knitted += gap > 0 ? Math.min(gap, .009) : gap; // it unravels at once, then knits
    paint(); frame = requestAnimationFrame(step);
  }
  // While its fix is being sabotaged, the nose can't settle on a colour.
  if (!still) setInterval(() => { if (look.nose === "scared") { blink = !blink; paint(); } }, 450);
  let timer;
  addEventListener("resize", () => { clearTimeout(timer); timer = setTimeout(layout, 120); });
  layout();
  return {
    show(nose, knitted) {
      if (nose === look.nose && knitted === target) return;
      look.nose = nose; target = knitted;
      if (!frame) frame = requestAnimationFrame(step);
    }
  };
})();
