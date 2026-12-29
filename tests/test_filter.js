// Checks the reveal filter of the page.  Run: node tests/test_filter.js
const assert = require('assert');
const { filterState, opening, supplies } = require('../live/static/map.js');

const state = () => ({
  seq: 3, source: 'live',
  player: { room: 2, plans: false, keys: 0 },
  plans_room: 4,
  rooms: {
    '2': { num: 2, visits: 1, grid: [1, 2], objects: [
      { kind: 'chest', contents: 1, item: 'bullets', label: 'Bu', quantity: 9, lock: 30 },
      { kind: 'chest', contents: 6, item: 'schnapps', label: 'Sc', quantity: 1, lock: 0 },
      { kind: 'ss', bullets: 9, grenades: 2, keys: 5, vest: true, alerted: true },
      { kind: 'door', keys: 3, shut: true } ] },
    '3': { num: 3, visits: 0, grid: [3], objects: [{ kind: 'guard', bullets: 1, grenades: 0, keys: 0, vest: false }] },
    '4': { num: 4, visits: 0, grid: [4], objects: [{ kind: 'chest', contents: 15, item: 'WAR PLANS', label: 'WP', quantity: 1, lock: 9 }] },
  },
});

// "all" changes nothing
assert.deepStrictEqual(filterState(state(), 'all'), state());

const original = state();
const v = filterState(original, 'visited');
assert.deepStrictEqual(original, state(), 'the input must not be modified');

// unvisited rooms are emptied and flagged
assert.strictEqual(v.rooms['3'].hidden, true);
assert.deepStrictEqual(v.rooms['3'].objects, []);
assert.strictEqual(v.rooms['3'].grid, null);
assert.strictEqual(v.rooms['4'].hidden, true);
assert.ok(!v.rooms['2'].hidden);
assert.deepStrictEqual(v.rooms['2'].grid, [1, 2]);

// a locked chest keeps its lock but loses its contents; an unlocked one shows them
const [locked, open, ss, door] = v.rooms['2'].objects;
assert.strictEqual(locked.secret, true);
assert.strictEqual(locked.item, null);
assert.strictEqual(locked.label, null);
assert.strictEqual(locked.contents, null);
assert.strictEqual(locked.quantity, null);
assert.strictEqual(locked.lock, 30);
assert.strictEqual(open.label, 'Sc');
assert.ok(!open.secret);

// guards stay, their loot goes; what you can see on screen stays
assert.strictEqual(ss.kind, 'ss');
assert.strictEqual(ss.alerted, true);
assert.strictEqual(ss.bullets, null);
assert.strictEqual(ss.grenades, null);
assert.strictEqual(ss.keys, null);
assert.strictEqual(ss.vest, null);
assert.deepStrictEqual(door, { kind: 'door', keys: 3, shut: true });

// the plans room is hidden until the plans are held
assert.strictEqual(v.plans_room, null);
const held = state();
held.player.plans = true;
assert.strictEqual(filterState(held, 'visited').plans_room, 4);

// the room the player stands in is never hidden, whatever its counter says
const odd = state();
odd.rooms['2'].visits = 0;
assert.ok(!filterState(odd, 'visited').rooms['2'].hidden);

// a state with no castle in it passes through
assert.deepStrictEqual(filterState({ seq: 0, source: 'none', age: null }, 'visited'), { seq: 0, source: 'none', age: null });

// opening(): where the gap in a room's outer wall is, in cells, on each side
{
  const grid = new Array(72).fill(0);
  for (let r = 0; r < 9; r++) { grid[r * 8] |= 1; grid[r * 8 + 7] |= 2; }
  for (let c = 0; c < 8; c++) { grid[c] |= 4; grid[64 + c] |= 8; }
  grid[3 * 8 + 7] &= ~2; grid[4 * 8 + 7] &= ~2;        // east opening, rows 3-4
  grid[5] &= ~4; grid[6] &= ~4;                        // north opening, columns 5-6
  const room = { grid };
  assert.deepStrictEqual(opening(room, 'east'), [3, 5]);
  assert.deepStrictEqual(opening(room, 'north'), [5, 7]);
  assert.strictEqual(opening(room, 'west'), null);
  assert.strictEqual(opening(room, 'south'), null);
  assert.strictEqual(opening({ hidden: true, grid: null }, 'east'), null);
  assert.strictEqual(opening(undefined, 'east'), null);
}

// supplies(): rooms whose chests hold something the player is short of
{
  const chest = (contents, quantity, extra) => Object.assign({ kind: 'chest', contents, quantity, lock: 0 }, extra);
  const world = (player, objects) => ({
    player: Object.assign({ room: 1, bullets: 10, grenades: 3, vest: true, uniform: true }, player),
    rooms: { 1: { objects: [] }, 2: { objects }, 3: { hidden: true, objects: [] } },
  });
  const all = [chest(1, 6), chest(10, 2), chest(3, 1), chest(12, 1), chest(7, 1)];
  assert.deepStrictEqual(supplies(world({}, all)), {});                      // short of nothing
  assert.deepStrictEqual(supplies(world({ vest: false }, all)), { 2: ['vest'] });
  assert.deepStrictEqual(supplies(world({ uniform: false }, all)), { 2: ['uniform'] });
  assert.deepStrictEqual(supplies(world({ grenades: 1 }, all)), { 2: ['grenades'] });
  assert.deepStrictEqual(supplies(world({ grenades: 2 }, all)), {});         // 2 grenades is enough
  assert.deepStrictEqual(supplies(world({ bullets: 4 }, all)), { 2: ['bullets'] });
  assert.deepStrictEqual(supplies(world({ bullets: 5 }, all)), {});          // 5 bullets is enough
  // a chest's bullets are added to yours, so any bullets at all help; an empty one does not
  assert.deepStrictEqual(supplies(world({ bullets: 4 }, [chest(9, 2)])), { 2: ['bullets'] });
  assert.deepStrictEqual(supplies(world({ bullets: 4 }, [chest(9, 0)])), {});
  assert.deepStrictEqual(supplies(world({ grenades: 0 }, [chest(2, 0)])), {});
  // a chest whose contents are hidden (visited-only mode) is never counted
  assert.deepStrictEqual(supplies(world({ vest: false }, [chest(null, null, { secret: true })])), {});
  assert.deepStrictEqual(supplies(world({ bullets: 0, vest: false }, [chest(1, 5), chest(4, 1)])), { 2: ['vest', 'bullets'] });
  assert.deepStrictEqual(supplies({ seq: 0 }), {});
}

console.log('filter tests passed');
