// Draws one frame of a reel. draw(ctx, project, t) is the whole renderer: the preview calls it
// sixty times a second and the exporter calls it once per frame.
//
// One dot travels through the entire video. It ends a sentence, becomes a bullet, rides the
// tallest bar, and each new scene's colour grows out of it. That thread is what joins the scenes.

import { clamp, ease, fit, mix, sceneAt, spring } from './motion.js';

export const W = 1080, H = 1920;
const FACE = '"Avenir Next", "Helvetica Neue", "Segoe UI", Arial, sans-serif';
const LEFT = 90, WIDE = W - 2 * LEFT;

// Each palette has three grounds, and scenes take turns: [background, text, accent].
export const PALETTES = {
  marigold: [['#ffc22e', '#2a1433', '#d3164f'], ['#2a1433', '#fff3d6', '#ffc22e'], ['#d3164f', '#fff3d6', '#ffc22e']],
  monsoon: [['#0d5563', '#fff6e4', '#ffb52b'], ['#ffb52b', '#0a2f38', '#0d5563'], ['#e9f3ef', '#0a2f38', '#e2572b']],
  brick: [['#c63d22', '#fff1df', '#ffcf6b'], ['#fff1df', '#33160f', '#c63d22'], ['#33160f', '#fff1df', '#ff8a5c']],
  chalk: [['#ffffff', '#141414', '#2447ff'], ['#2447ff', '#ffffff', '#ffe14d'], ['#141414', '#ffffff', '#ffe14d']],
};
const ground = (project, i) => PALETTES[project.palette][i % 3];

// ------------------------------------------------------------------ text helpers
const font = (ctx, size, weight = 800) => { ctx.font = `${weight} ${size}px ${FACE}`; };
const measureWith = (ctx, weight = 800) => (text, size) => { font(ctx, size, weight); return ctx.measureText(text).width; };
const cache = new Map();

function layout(ctx, text, width, height, most, weight = 800) {
  const key = [text, width, height, most, weight].join('|');
  if (!cache.has(key)) {
    if (cache.size > 400) cache.clear();
    cache.set(key, fit(text.split(/ +/).filter(Boolean), width, height, most, measureWith(ctx, weight)));
  }
  return cache.get(key);
}

// Text whose words spring up one after another. *Starred* words use the accent colour.
function words(ctx, text, box, t, colours, { most = 190, gap = 0.07, middle = false, weight = 800 } = {}) {
  const starred = text.split(/ +/).filter(Boolean).map(w => /\*/.test(w));
  const clean = text.replace(/\*/g, ''), { size, lines } = layout(ctx, clean, box.w, box.h, most, weight);
  const step = size * 1.04, top = middle ? box.y + (box.h - lines.length * step) / 2 : box.y;
  let n = 0, end = { x: box.x, y: top };
  ctx.textBaseline = 'alphabetic';
  lines.forEach((line, row) => {
    let x = box.x;
    const base = top + row * step + size * 0.82;
    for (const w of line) {
      font(ctx, size, weight);
      const p = spring(t - n * gap), wide = ctx.measureText(w).width;
      if (p > 0.001) {
        ctx.save();
        ctx.globalAlpha *= clamp(p * 2.5);
        ctx.translate(x, base + (1 - p) * size * 0.7);
        ctx.fillStyle = starred[n] ? colours[2] : colours[1];
        ctx.fillText(w, 0, 0);
        ctx.restore();
      }
      x += wide;
      end = { x, y: base };
      x += ctx.measureText(' ').width;
      n++;
    }
  });
  return { ...end, size, bottom: top + lines.length * step };
}

const round = (ctx, x, y, w, h, r) => { ctx.beginPath(); ctx.roundRect(x, y, w, h, Math.max(0, Math.min(r, w / 2, h / 2))); ctx.fill(); };
export function show(value, whole) {                    // 1234567.5 -> 12,34,567.5
  const places = Number.isInteger(whole) ? 0 : Math.min(2, String(whole).split('.')[1]?.length || 0);
  return value.toLocaleString('en-IN', { minimumFractionDigits: places, maximumFractionDigits: places });
}

// ------------------------------------------------------------------ scenes
// Each scene draws itself at time t (seconds since it began) and returns where the dot belongs.
const SCENES = {
  title(ctx, s, t, c) {
    const text = s.text.replace(/[.\s]+$/, '');
    const end = words(ctx, text, { x: LEFT, y: 420, w: WIDE - 40, h: 900 }, t, c, { most: 210, middle: true });
    const r = end.size * 0.11, tail = /[?!]\*?$/.test(text);
    return tail ? { x: LEFT + 40, y: end.bottom + 110, r: 40 } : { x: end.x + r + 10, y: end.y - r, r };
  },

  number(ctx, s, t, c) {
    const whole = s.value, part = ease(t / 0.9);
    const unit = /^[a-z]{2,}/i.test(s.suffix) ? s.suffix : '';         // "seconds" gets its own line, "%" doesn't
    const figure = v => s.prefix + show(v, whole) + (unit ? '' : s.suffix);
    const { size } = layout(ctx, figure(whole), WIDE, 420, 400);
    font(ctx, size);
    ctx.fillStyle = c[1];
    ctx.textBaseline = 'alphabetic';
    ctx.fillText(figure(whole * part), LEFT, unit ? 780 : 900);
    if (unit) words(ctx, unit, { x: LEFT, y: 815, w: WIDE, h: 140 }, t - 0.1, c, { most: 130 });
    // The dot runs along a line as the number counts, and leaves it filled behind.
    const x = LEFT + 26 + (WIDE - 52) * part;
    ctx.globalAlpha = 0.22; round(ctx, LEFT, 976, WIDE, 16, 8);
    ctx.globalAlpha = 1; ctx.fillStyle = c[2]; round(ctx, LEFT, 976, x - LEFT, 16, 8);
    words(ctx, s.label, { x: LEFT, y: 1060, w: WIDE, h: 330 }, t - 0.25, c, { most: 92, weight: 700, gap: 0.05 });
    return { x, y: 984, r: 38 };
  },

  bars(ctx, s, t, c) {
    words(ctx, s.heading, { x: LEFT, y: 330, w: WIDE, h: 260 }, t, c, { most: 120 });
    const top = Math.max(...s.items.map(i => i.value), 1), best = s.items.findIndex(i => i.value === top);
    const row = Math.min(190, 800 / s.items.length);
    let dot = { x: LEFT, y: 700, r: 30 };
    s.items.forEach((item, i) => {
      const y = 680 + i * row, grow = spring(t - 0.25 - i * 0.1, 9, 0.8), full = (WIDE - 190) * item.value / top;
      const appear = clamp((t - 0.15 - i * 0.1) * 5);
      ctx.globalAlpha = appear;
      font(ctx, 50, 700);
      ctx.fillStyle = c[1];
      ctx.fillText(item.label, LEFT, y + 34);
      ctx.fillStyle = i === best ? c[2] : c[1];
      ctx.globalAlpha = appear * (i === best ? 1 : 0.45);
      const h = row * 0.36, x = Math.max(h, full * grow);
      round(ctx, LEFT, y + 54, x, h, 10);
      ctx.globalAlpha = appear;
      ctx.fillStyle = c[1];
      font(ctx, 56);
      ctx.fillText(show(item.value * clamp(grow), item.value), LEFT + x + (i === best ? 76 : 24), y + 54 + h * 0.5 + 20);
      if (i === best) dot = { x: LEFT + x + 36, y: y + 54 + h / 2, r: 24 };
    });
    ctx.globalAlpha = 1;
    return dot;
  },

  list(ctx, s, t, c) {
    words(ctx, s.heading, { x: LEFT, y: 330, w: WIDE, h: 270 }, t, c, { most: 125 });
    const each = clamp((s.length - 0.9) / s.items.length, 0.25, 0.8), row = Math.min(200, 820 / s.items.length);
    const live = clamp(Math.floor((t - 0.35) / each), 0, s.items.length - 1);
    s.items.forEach((item, i) => {
      const p = spring(t - 0.35 - i * each), y = 740 + i * row;
      if (p <= 0) return;
      ctx.globalAlpha = clamp(p * 2) * (i === live ? 1 : 0.62);
      ctx.fillStyle = c[1];
      if (i !== live) { ctx.beginPath(); ctx.arc(LEFT + 24, y, 11, 0, 7); ctx.fill(); }
      const { size } = layout(ctx, item.replace(/ /g, '\u00a0'), WIDE - 100, 110, 88);
      font(ctx, size);
      ctx.fillText(item, LEFT + 90 + (1 - p) * 80, y + size * 0.34);
    });
    ctx.globalAlpha = 1;
    const from = Math.max(0, live - 1), move = spring(t - 0.35 - live * each, 16, 0.7);
    return { x: LEFT + 24, y: 740 + mix(from, live, live ? move : 1) * row, r: 30 };
  },

  versus(ctx, s, t, c) {
    const open = spring(t, 10, 0.75), half = H / 2;
    ctx.fillStyle = c[2];
    ctx.beginPath();                                   // the lower half slides in at a slant
    ctx.moveTo(0, mix(H + 200, half + 90, open)); ctx.lineTo(W, mix(H + 200, half - 90, open)); ctx.lineTo(W, H + 10); ctx.lineTo(0, H + 10);
    ctx.fill();
    words(ctx, s.left, { x: LEFT, y: 400, w: WIDE, h: 380 }, t, c, { most: 170, middle: true });
    words(ctx, s.right, { x: LEFT, y: 1090, w: WIDE, h: 300 }, t - 0.45, [0, c[0], c[0]], { most: 170, middle: true });
    return { x: W / 2, y: half, r: 74, label: 'vs' };
  },

  quote(ctx, s, t, c) {
    const end = words(ctx, s.text, { x: LEFT, y: 560, w: WIDE, h: 640 }, t, c, { most: 128, gap: 0.05, middle: true });
    ctx.globalAlpha = clamp((t - 0.5) * 4);
    font(ctx, 58, 600);
    ctx.fillStyle = c[1];
    ctx.fillText(s.by, LEFT + 66, end.bottom + 118);
    ctx.globalAlpha = 1;
    return { x: LEFT + 22, y: end.bottom + 98, r: 22 };
  },

  end(ctx, s, t, c) {
    words(ctx, s.text, { x: LEFT, y: 470, w: WIDE, h: 560 }, t, c, { most: 160, middle: true });
    if (!s.handle) return { x: W / 2, y: 1240, r: 60 };
    const { size } = layout(ctx, s.handle, WIDE - 110, 120, 92), grow = spring(t - 0.35, 11, 0.7);
    font(ctx, size);
    const wide = ctx.measureText(s.handle).width + 100;
    ctx.fillStyle = c[2];
    round(ctx, LEFT, 1160, Math.max(130, wide * grow), 130, 65);
    ctx.save();
    ctx.beginPath(); ctx.rect(LEFT, 1160, Math.max(130, wide * grow), 130); ctx.clip();
    ctx.fillStyle = c[0];
    ctx.fillText(s.handle, LEFT + 50, 1225 + size * 0.34);
    ctx.restore();
    return { x: LEFT + 65, y: 1225, r: 65 * (1 - clamp(t * 3 - 0.8)) };
  },
};

// ------------------------------------------------------------------ the travelling dot
// A scratch canvas lets us ask "where does the dot rest at the end of that scene?" without drawing it.
let scratch;
function restingPlace(project, i) {
  const s = project.scenes[i];
  scratch ??= new OffscreenCanvas(W, H).getContext('2d');
  return SCENES[s.kind](scratch, s, s.length, ground(project, i));
}

function paintDot(ctx, dot, colour, inside) {
  if (dot.r < 0.5) return;
  ctx.fillStyle = colour;
  ctx.beginPath();
  ctx.ellipse(dot.x, dot.y, dot.r * (dot.sx || 1), dot.r * (dot.sy || 1), dot.turn || 0, 0, 7);
  ctx.fill();
  if (dot.label) {
    font(ctx, dot.r * 0.9);
    ctx.fillStyle = inside;
    ctx.textAlign = 'center';
    ctx.fillText(dot.label, dot.x, dot.y + dot.r * 0.27);
    ctx.textAlign = 'left';
  }
}

function drawScene(ctx, project, i, t) {
  const s = project.scenes[i], c = ground(project, i);
  const before = i ? restingPlace(project, i - 1) : { x: W / 2, y: -120, r: 60 };
  const open = clamp(t / 0.38);
  if (i && open < 1) {                                 // the new colour grows out of the old dot
    const old = ground(project, i - 1);
    ctx.fillStyle = old[0]; ctx.fillRect(0, 0, W, H);
    SCENES[project.scenes[i - 1].kind](ctx, project.scenes[i - 1], project.scenes[i - 1].length, old);
    ctx.save();
    ctx.beginPath(); ctx.arc(before.x, before.y, before.r + ease(open) ** 1.4 * 2300, 0, 7); ctx.clip();
  }
  ctx.fillStyle = c[0]; ctx.fillRect(0, 0, W, H);
  // The very first frame is also the thumbnail, so the opening scene starts with its words in place.
  const home = SCENES[s.kind](ctx, s, i ? t - 0.1 : t + 0.9, c);
  if (i && open < 1) ctx.restore();

  const go = spring(t - 0.05, 12, 0.72), left = 1 - clamp(t / 0.35);
  const dx = home.x - before.x, dy = home.y - before.y;
  const stretch = left * clamp(t * 12) * clamp(Math.hypot(dx, dy) / 900) * 0.9;   // squash and stretch along its path
  paintDot(ctx, { x: before.x + dx * go, y: before.y + dy * go, r: Math.max(0, mix(before.r, home.r, clamp(go))), sx: 1 + stretch, sy: 1 - stretch * 0.45,
    turn: Math.atan2(dy, dx), label: t > 0.3 ? home.label : '' }, home.label ? c[1] : c[2], c[0]);
}

// ------------------------------------------------------------------ captions
// A caption earns its place only when it says something the picture doesn't.
const letters = s => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
const repeats = s => ['title', 'end', 'versus'].includes(s.kind) && letters(s.say) === letters(s.kind === 'versus' ? `${s.left}vs${s.right}` : s.text + (s.handle || ''));

function drawCaption(ctx, project, t) {
  const cap = project.captions.find((c, i, all) => t >= c.start - 0.04 && t < Math.min(c.end + 0.25, all[i + 1]?.start ?? Infinity));
  if (!cap) return;
  const video = project.mode === 'edit', scene = video ? null : project.scenes[sceneAt(project.scenes, t)];
  if (scene && repeats(scene)) return;
  const [bg, ink, pop] = video ? ['#000', '#fff', PALETTES[project.palette][0][0]] : ground(project, project.scenes.indexOf(scene));
  let size = video ? 86 : 54;
  const text = cap.words.map(w => w.text).join(' ');
  while (size > 36 && (font(ctx, size, 750), ctx.measureText(text).width > W - 160)) size -= 2;
  const wide = ctx.measureText(text).width, y = 1560;
  let x = (W - wide) / 2;
  ctx.textBaseline = 'alphabetic';
  if (video) { ctx.shadowColor = 'rgba(0,0,0,.75)'; ctx.shadowBlur = 22; ctx.shadowOffsetY = 4; }
  else { ctx.fillStyle = ink; round(ctx, x - 34, y - size * 1.12, wide + 68, size * 1.62, 18); }
  for (const w of cap.words) {
    const said = t >= w.start - 0.04;
    ctx.fillStyle = video ? (said && t < w.end + 0.06 ? (pop === '#ffffff' ? '#ffe14d' : pop) : ink) : bg;
    ctx.globalAlpha = said || video ? 1 : 0.5;
    ctx.fillText(w.text, x, y);
    x += ctx.measureText(w.text + ' ').width;
  }
  ctx.globalAlpha = 1;
  ctx.shadowColor = 'transparent'; ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;
}

export function draw(ctx, project, t, { captions = true } = {}) {
  ctx.clearRect(0, 0, W, H);
  if (project.mode === 'animate') {
    const i = sceneAt(project.scenes, t);
    drawScene(ctx, project, i, t - project.scenes[i].start);
  }
  if (captions) drawCaption(ctx, project, t);
}
