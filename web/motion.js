// Small maths for movement. No state: the same time always gives the same answer,
// which is why the preview and the exported video match frame for frame.

export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const mix = (a, b, t) => a + (b - a) * t;
export const ease = t => 1 - (1 - clamp(t)) ** 3;

// A spring that starts at 0, overshoots a little and settles at 1.
export function spring(t, speed = 13, damping = 0.62) {
  if (t <= 0) return 0;
  const wobble = speed * Math.sqrt(1 - damping ** 2);
  return 1 - Math.exp(-damping * speed * t) * (Math.cos(wobble * t) + (damping * speed / wobble) * Math.sin(wobble * t));
}

// Break words into lines no wider than `width`, using any function that can measure text.
export function wrap(words, width, measure) {
  const lines = [[]];
  for (const w of words) {
    const line = lines[lines.length - 1];
    if (line.length && measure([...line, w].join(' ')) > width) lines.push([w]);
    else line.push(w);
  }
  return lines;
}

// Largest font size where the words fit the box. Long words shrink the text instead of spilling out.
export function fit(words, width, height, most, measureAt, leading = 1.04) {
  let low = 24, high = most;
  while (high - low > 1) {
    const size = (low + high) / 2, lines = wrap(words, width, s => measureAt(s, size));
    const wide = Math.max(...lines.map(l => measureAt(l.join(' '), size)));
    if (wide <= width && lines.length * size * leading <= height) low = size;
    else high = size;
  }
  return { size: Math.floor(low), lines: wrap(words, width, s => measureAt(s, Math.floor(low))) };
}

export const sceneAt = (scenes, t) => {
  let i = 0;
  while (i + 1 < scenes.length && scenes[i + 1].start <= t) i++;
  return i;
};
