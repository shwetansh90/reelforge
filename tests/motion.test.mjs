import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fit, sceneAt, spring, wrap } from '../web/motion.js';

const measure = (text, size) => text.length * size * 0.5;

test('a spring starts at rest, overshoots, and settles', () => {
  assert.equal(spring(0), 0);
  assert.ok(Math.max(...Array.from({ length: 100 }, (_, i) => spring(i / 100))) > 1.02);
  assert.ok(Math.abs(spring(3) - 1) < 0.001);
});
test('fitted text never leaves its box, even with one huge word', () => {
  for (const text of ['Hi', 'a few ordinary words here', 'Donaudampfschifffahrtsgesellschaft']) {
    const { size, lines } = fit(text.split(' '), 900, 500, 200, measure);
    assert.ok(lines.every(l => measure(l.join(' '), size) <= 900) && lines.length * size * 1.04 <= 500, text);
  }
});
test('wrapping keeps every word in order', () => {
  const words = 'one two three four five six'.split(' ');
  assert.deepEqual(wrap(words, 60, s => s.length * 5).flat(), words);
});
test('the right scene is on at each moment', () => {
  const scenes = [{ start: 0 }, { start: 2 }, { start: 5 }];
  assert.deepEqual([0, 1.9, 2, 99].map(t => sceneAt(scenes, t)), [0, 0, 1, 2]);
});
