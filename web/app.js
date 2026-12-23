import { draw, PALETTES } from './stage.js';
import { sceneAt } from './motion.js';

const $ = id => document.getElementById(id);
const FPS = 30;
const ctx = $('canvas').getContext('2d');
let project = null, media = null, marks = new Set(), exporting = false;

const EXAMPLE = `On Venus, a day is longer than a *year*
One day there lasts 243 days
Days to circle the sun: Mercury 88, Venus 225, Earth 365
Hot vs hotter
464 degrees, day and night
Blame the air: thick, cloudy, heavy
So maybe *don't* move there @reelforge`;

const el = (tag, cls = '', text = '') => Object.assign(document.createElement(tag), { className: cls, textContent: text });
async function call(url, method = 'GET', body) {
  const form = body instanceof FormData;
  const res = await fetch(url, { method, body: form ? body : body && JSON.stringify(body), headers: body && !form ? { 'Content-Type': 'application/json' } : {} });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'That didn’t work. Try again.');
  return data;
}
const say = text => { $('said').textContent = text; };
const clock = s => `${s / 60 | 0}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

// ------------------------------------------------------------------ start screen
$('script').value = EXAMPLE;
async function home() {
  media?.pause();
  project = null;
  history.replaceState(null, '', location.pathname);
  $('editor').hidden = true;
  $('start').hidden = false;
  const { projects, ai } = await call('/api/projects');
  $('ai').hidden = !ai;
  $('recent').hidden = !projects.length;
  $('recents').replaceChildren(...projects.map(p => {
    const b = el('button', '', `${(p.title || 'Untitled').replace(/\*/g, '')}${p.duration ? `, ${clock(p.duration)}` : ''}`);
    b.onclick = () => open(p.id);
    return b;
  }));
}

$('make').onclick = async () => {
  $('make').disabled = true;
  $('make').textContent = $('useai').checked ? 'Writing it…' : 'Making it…';
  try { show(await call('/api/animate', 'POST', { text: $('script').value, use_ai: $('useai').checked })); }
  catch (e) { alert(e.message); }
  $('make').disabled = false;
  $('make').textContent = 'Make the reel';
};
async function upload(file) {
  if (!file) return;
  const form = new FormData();
  form.append('file', file);
  form.append('language', document.querySelector('[name=language]:checked').value);
  $('drop').querySelector('b').textContent = 'Copying…';
  try { show(await call('/api/edit', 'POST', form)); } catch (e) { alert(e.message); }
  $('drop').querySelector('b').textContent = 'Choose a clip';
}
$('file').onchange = e => { upload(e.target.files[0]); e.target.value = ''; };
$('drop').ondragover = e => { e.preventDefault(); $('drop').classList.add('over'); };
$('drop').ondragleave = () => $('drop').classList.remove('over');
$('drop').ondrop = e => { e.preventDefault(); $('drop').classList.remove('over'); upload(e.dataTransfer.files[0]); };

// ------------------------------------------------------------------ opening a project
async function open(id) { show(await call(`/api/projects/${id}`)); }

async function show(p) {
  project = p;
  location.hash = p.id;
  $('start').hidden = true;
  $('editor').hidden = false;
  $('chat').hidden = p.mode === 'edit';
  if (p.status === 'working') {
    media?.pause();
    $('wait').hidden = false;
    $('wait').textContent = p.mode === 'edit' ? (p.words ? 'Making the new cut…' : 'Listening to every word. Longer clips take a minute.') : 'Recording the voice and music…';
    $('export').disabled = $('play').disabled = true;
    await new Promise(r => setTimeout(r, 600));
    const next = await call(`/api/projects/${p.id}`);
    if (project?.id === p.id) return show({ ...next, said: p.said });
    return;
  }
  if (p.status === 'failed') { $('wait').hidden = false; $('wait').textContent = p.problem; panel(); return; }
  $('wait').hidden = true;
  $('export').disabled = $('play').disabled = false;
  media = p.mode === 'edit' ? $('video') : $('audio');
  $('video').hidden = p.mode !== 'edit';
  const src = `/api/projects/${p.id}/file/${p.mode === 'edit' ? 'cut.mp4' : 'sound.m4a'}?v=${p.version}`;
  if (!media.src.endsWith(src)) { media.src = src; media.currentTime = 0; }
  marks = new Set(p.dropped);
  say(p.said || (p.fixed?.length ? `The critic sent ${p.fixed.length} thing${p.fixed.length > 1 ? 's' : ''} back and the director fixed them.` : ''));
  panel();
}

// ------------------------------------------------------------------ preview
function paint() {
  if (project?.status === 'ready' && media && !exporting) {
    const t = Math.min(media.currentTime, project.duration - 0.001);
    draw(ctx, project, t);
    if (document.activeElement !== $('seek')) $('seek').value = t / project.duration;
    $('time').textContent = clock(t);
    $('play').textContent = media.paused ? 'Play' : 'Pause';
    follow(t);
  }
  requestAnimationFrame(paint);
}
let lit;
function follow(t) {
  let now;
  if (project.mode === 'animate') now = document.querySelectorAll('.scene')[sceneAt(project.scenes, t)];
  else {
    // Kept words appear in the captions in order, so the nth caption word is the nth kept word.
    let n = -1;
    for (const c of project.captions) for (const w of c.words) if (w.start <= t + 0.03) n++;
    now = $('words')?.children[kept[n]];
  }
  if (now === lit) return;
  lit?.classList.remove('live', 'now');
  now?.classList.add(project.mode === 'animate' ? 'live' : 'now');
  lit = now;
}
$('play').onclick = () => media.paused ? media.play() : media.pause();
$('seek').oninput = e => { media.currentTime = e.target.value * project.duration; };
$('seek').onchange = e => e.target.blur();
$('back').onclick = home;

// ------------------------------------------------------------------ the panel on the right
let kept = [];
function panel() {
  $('swatches').replaceChildren(...Object.entries(PALETTES).map(([name, [a, b]]) => {
    const s = el('button');
    s.style.background = `linear-gradient(120deg, ${a[0]} 50%, ${b[0]} 50%)`;
    s.setAttribute('aria-label', name);
    s.setAttribute('aria-pressed', project.palette === name);
    s.onclick = () => project.mode === 'edit' ? sendCuts(name, project.dropped) : sendScenes(project.scenes, { palette: name });
    return s;
  }));
  $('body').replaceChildren(...(project.mode === 'edit' ? transcript() : storyboard()));
}

// Edit mode: the transcript is the timeline.
function transcript() {
  if (!project.words) return [];
  kept = project.words.map((_, i) => i).filter(i => !project.dropped.includes(i));
  const gone = project.original - project.duration;
  const count = (n, one, many) => n ? `, ${n} ${n === 1 ? one : many}` : '';
  const facts = el('p', 'facts', `${project.original.toFixed(1)} seconds became ${project.duration.toFixed(1)}. Gone: ${gone.toFixed(1)} seconds in all${count(project.retakes.length, 'word', 'words')}${project.retakes.length ? ' from false starts' : ''}${count(project.fillers.length, 'um', 'ums')} and the long pauses. Click a word to cross it out or bring it back, or drag across several.`);
  const box = el('div');
  box.id = 'words';
  let painting = null;
  project.words.forEach((w, i) => {
    const s = el('span', marks.has(i) ? 'off' : '', w.text);
    s.dataset.i = i;
    box.append(s, ' ');
  });
  const flip = target => {
    const i = Number(target?.dataset?.i);
    if (Number.isNaN(i) || painting === null) return;
    painting ? marks.add(i) : marks.delete(i);
    target.classList.toggle('off', painting);
    apply.disabled = [...marks].sort().join() === [...project.dropped].sort().join();
  };
  box.onpointerdown = e => { if (e.target.dataset.i) { painting = !marks.has(Number(e.target.dataset.i)); flip(e.target); } };
  box.onpointerover = e => flip(e.target);
  window.onpointerup = () => { painting = null; };
  const apply = el('button', 'main', 'Make this cut');
  apply.disabled = true;
  apply.onclick = () => sendCuts(project.palette, [...marks]);
  const row = el('div', 'line');
  row.append(apply);
  return [facts, box, row];
}
async function sendCuts(palette, dropped) {
  try { show(await call(`/api/projects/${project.id}/cuts`, 'PUT', { palette, dropped })); } catch (e) { say(e.message); }
}

// Animate mode: one card per scene.
const FIELDS = {
  title: ['text'], number: ['prefix', 'value', 'suffix', 'label'], bars: ['heading', 'items'], list: ['heading', 'items'],
  versus: ['left', 'right'], quote: ['text', 'by'], end: ['text', 'handle'],
};
const NAMES = { title: 'Big words', number: 'Number', bars: 'Bar chart', list: 'List', versus: 'This vs that', quote: 'Quote', end: 'Ending', say: 'Voice says', text: 'On screen', by: 'Who said it', handle: 'Handle', heading: 'Heading', items: 'Items', left: 'Top', right: 'Bottom', prefix: 'Before', value: 'Number', suffix: 'After', label: 'Meaning' };
const asText = v => Array.isArray(v) ? v.map(i => typeof i === 'object' ? `${i.label} ${i.value}` : i).join(', ') : String(v ?? '');
function fromText(kind, field, text) {
  if (field === 'value') return Number(text.replace(/,/g, ''));
  if (field !== 'items') return text;
  const parts = text.split(',').map(s => s.trim()).filter(Boolean);
  return kind === 'bars' ? parts.map(p => { const m = p.match(/^(.*?)\s*([\d.]+)$/); return { label: m?.[1] || p, value: Number(m?.[2] || 0) }; }) : parts;
}
// Switching kind keeps whatever words there are, so nothing has to be typed twice.
function recast(s, kind) {
  const text = s.text || s.label || s.heading || s.say, items = asText(s.items) || text;
  const parts = items.split(/,| and | vs /).map(x => x.trim()).filter(Boolean);
  while (parts.length < 2) parts.push('Second thing');
  return { kind, say: s.say, text, heading: s.heading || text, by: '', handle: '', left: parts[0], right: parts[1], label: text, value: parseFloat(s.say.match(/[\d.]+/)?.[0]) || 10,
    items: kind === 'bars' ? fromText('bars', 'items', parts.join(',')) : parts };
}

function storyboard() {
  return project.scenes.map((s, i) => {
    const card = el('div', 'scene'), head = el('div', 'head'), kind = el('select');
    kind.setAttribute('aria-label', `Kind of scene ${i + 1}`);
    for (const k of Object.keys(FIELDS)) kind.append(Object.assign(el('option', '', NAMES[k]), { value: k, selected: k === s.kind }));
    kind.onchange = () => replace(i, recast(s, kind.value));
    const go = el('button', '', 'View'), up = el('button', '', 'Move up'), bin = el('button', '', 'Remove');
    go.onclick = () => { media.currentTime = s.start + Math.min(s.length * 0.8, 1.6); media.pause(); };
    up.disabled = i === 0;
    up.onclick = () => { const all = [...project.scenes]; [all[i - 1], all[i]] = [all[i], all[i - 1]]; sendScenes(all); };
    bin.disabled = project.scenes.length === 1;
    bin.onclick = () => sendScenes(project.scenes.filter((_, k) => k !== i));
    head.append(el('span', '', `Scene ${i + 1}`), kind, go, up, bin);
    card.append(head);
    for (const field of ['say', ...FIELDS[s.kind]]) {
      const row = el('label', '', NAMES[field]), input = el('input');
      input.value = asText(s[field]);
      input.onchange = () => replace(i, { ...s, [field]: fromText(s.kind, field, input.value) });
      row.append(input);
      card.append(row);
    }
    for (const n of (project.notes || []).filter(n => n.scene === i)) card.append(el('div', 'note', n.why));
    return card;
  });
}
const replace = (i, scene) => sendScenes(project.scenes.map((s, k) => k === i ? scene : s));
async function sendScenes(scenes, change = {}) {
  const { palette, pace, music } = project;
  try { show(await call(`/api/projects/${project.id}/scenes`, 'PUT', { scenes, palette, pace, music, ...change })); }
  catch (e) { say(e.message); }
}
$('chat').onsubmit = async e => {
  e.preventDefault();
  const text = $('ask').value.trim();
  if (!text) return;
  say('Working on it…');
  try { const p = await call(`/api/projects/${project.id}/chat`, 'POST', { text }); $('ask').value = ''; show(p); }
  catch (err) { say(err.message); }
};

// ------------------------------------------------------------------ export
// Draw every frame exactly, one at a time, and wait for the server to take it before the next.
async function exportVideo() {
  const p = project, socket = new WebSocket(`${location.origin.replace('http', 'ws')}/api/projects/${p.id}/export`);
  const inbox = [], waiting = [];
  socket.onmessage = e => { const m = JSON.parse(e.data); waiting.length ? waiting.shift()(m) : inbox.push(m); };
  socket.onclose = () => { while (waiting.length) waiting.shift()({ error: 'The connection closed.' }); };
  const reply = () => inbox.length ? Promise.resolve(inbox.shift()) : new Promise(r => waiting.push(r));
  await new Promise((r, no) => { socket.onopen = r; socket.onerror = () => no(new Error('Could not reach ReelForge.')); });
  const canvas = new OffscreenCanvas(1080, 1920), c = canvas.getContext('2d'), frames = Math.round(p.duration * FPS);
  const type = p.mode === 'edit' ? { type: 'image/png' } : { type: 'image/jpeg', quality: 0.95 };
  for (let f = 0; f < frames; f++) {
    draw(c, p, f / FPS);
    socket.send(await canvas.convertToBlob(type));
    const m = await reply();
    if (m.error) throw new Error(m.error);
    if (f % 10 === 0) { $('wait').textContent = `Drawing frame ${f} of ${frames}`; await new Promise(r => setTimeout(r)); }
  }
  socket.send('done');
  $('wait').textContent = 'Finishing the file…';
  const m = await reply();
  if (m.error) throw new Error(m.error);
  return m.file;
}
$('export').onclick = async () => {
  media.pause();
  exporting = true;
  $('wait').hidden = false;
  $('export').disabled = true;
  try {
    const link = Object.assign(el('a'), { href: await exportVideo(), download: 'reel.mp4' });
    link.click();
    say('Exported. Check your downloads.');
  } catch (e) { say(e.message); }
  exporting = false;
  $('wait').hidden = true;
  $('export').disabled = false;
};

Object.assign(window, { reel: { exportVideo, get project() { return project; }, get media() { return media; } } });   // handy in the console
requestAnimationFrame(paint);
location.hash.length === 13 ? open(location.hash.slice(1)).catch(home) : home();
