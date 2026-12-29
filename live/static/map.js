/* The live map page: listens to the server and draws the castle on two canvases. */
'use strict';

/* ---------------------------------------------------------------- reveal filter
 * What the page may show in the given mode.  "all" shows everything the game knows.
 * "visited" shows what a player could know: rooms entered, chests once unlocked, no loot. */
function filterState(state, mode) {
  if (mode !== 'visited' || !state.rooms) return state;
  const here = String(state.player && state.player.room);
  const rooms = {};
  for (const [num, room] of Object.entries(state.rooms)) {
    if (!room.visits && num !== here) {
      rooms[num] = Object.assign({}, room, { hidden: true, grid: null, objects: [] });
      continue;
    }
    rooms[num] = Object.assign({}, room, {
      objects: room.objects.map((o) => {
        if (o.kind === 'chest' && o.lock > 0) {
          return Object.assign({}, o, { secret: true, contents: null, item: null, label: null, quantity: null });
        }
        if (o.kind === 'guard' || o.kind === 'ss' || o.kind === 'body') {
          return Object.assign({}, o, { bullets: null, grenades: null, keys: null, vest: null });
        }
        return o;
      }),
    });
  }
  return Object.assign({}, state, {
    rooms,
    plans_room: state.player && state.player.plans ? state.plans_room : null,
  });
}

/* Where the gap in a room's outer wall is on one side: [first cell, one past the last cell],
 * counted down the west/east sides and across the north/south ones.  null if there is none or
 * the room's walls are not known. */
function opening(room, side) {
  if (!room || !room.grid) return null;
  const g = room.grid, cells = [];
  if (side === 'west') { for (let r = 0; r < 9; r++) if (!(g[r * 8] & 1)) cells.push(r); }
  else if (side === 'east') { for (let r = 0; r < 9; r++) if (!(g[r * 8 + 7] & 2)) cells.push(r); }
  else if (side === 'north') { for (let c = 0; c < 8; c++) if (!(g[c] & 4)) cells.push(c); }
  else { for (let c = 0; c < 8; c++) if (!(g[64 + c] & 8)) cells.push(c); }
  return cells.length ? [cells[0], cells[cells.length - 1] + 1] : null;
}

/* Rooms whose chests hold something the player is short of: no vest, no uniform, fewer than 2
 * grenades, fewer than 5 bullets.  Returns { room number: ['vest', 'uniform', 'grenades', 'bullets'] }
 * with only the kinds found there.  The game adds a chest's bullets to yours (up to 10), so any
 * chest with bullets left helps. */
function supplies(state) {
  const out = {}, p = state.player;
  if (!p || !state.rooms) return out;
  const short = { vest: !p.vest, uniform: !p.uniform, grenades: p.grenades < 2, bullets: p.bullets < 5 };
  const kind = { 1: 'bullets', 9: 'bullets', 2: 'grenades', 10: 'grenades', 3: 'uniform', 11: 'uniform',
                 4: 'vest', 12: 'vest' };
  for (const [num, room] of Object.entries(state.rooms)) {
    const found = new Set();
    for (const o of room.objects || []) {
      const k = o.kind === 'chest' && kind[o.contents];
      if (!k || !short[k]) continue;
      if ((k === 'bullets' || k === 'grenades') && !(o.quantity > 0)) continue;
      found.add(k);
    }
    if (found.size) out[num] = ['vest', 'uniform', 'grenades', 'bullets'].filter((k) => found.has(k));
  }
  return out;
}

if (typeof module !== 'undefined') module.exports = { filterState, opening, supplies };

/* ---------------------------------------------------------------- the page */
if (typeof document !== 'undefined') (function () {
  const W_LEFT = 1, W_RIGHT = 2, W_TOP = 4, W_BOTTOM = 8, STAIRS = 0x10, ESCAPE = 0x7F;
  const USEFUL = [1, 2, 3, 4, 9, 10, 11, 12, 15];
  const ENDINGS = { 1: 'a new castle has just been made', 0x40: 'caught', 0x50: 'shot dead', 0x60: 'blown up', 0xFF: 'escaped' };
  const C = {
    bg: '#0e0e12', visited: '#262632', unvisited: '#18181e', grid: '#30303c', wall: '#e14646',
    stairs: '#ebdc46', text: '#b9b9c6', dim: '#6a6a78', guard: '#5078ff', ss: '#f0f0f0',
    body: '#825f46', player: '#ffe63c', playerEdge: '#3cc85a', alert: '#ff3030', held: '#ffe63c',
    doorOpen: '#3cc85a', doorHave: '#ffbe28', doorMissing: '#ff7814', plans: '#ff50dc',
    useful: '#3caa50', other: '#465a46', secret: '#555564', current: '#ffffff', viewing: '#5ac8ff',
    entry: 'rgba(90, 200, 255, 0.16)', passage: '#3cdc6e', supply: '#35e0d0', barrier: '#7a4a1e',
  };

  const $ = (id) => document.getElementById(id);
  const roomCanvas = $('room'), castleCanvas = $('castle');
  let raw = null;          // the last state from the server
  let lastAt = null;       // performance.now() when it was current
  let viewing = null;      // a room number picked in the overview, or null to follow the player
  let hits = [];           // overview click targets: {x, y, w, h, num}
  let mode = localStorage.getItem('wolf.reveal') === 'visited' ? 'visited' : 'all';

  const keysText = (mask) => {
    let s = '';
    for (let i = 0; i < 8; i++) if (mask >> i & 1) s += i + 1;
    return s || '-';
  };
  const floorOf = (state, num) => state.floors.findIndex((f) => num >= f[0] && num <= f[1]) + 1;

  /* Size a canvas to its box at the screen's real resolution; returns [ctx, width, height]. */
  function fit(canvas) {
    const ratio = window.devicePixelRatio || 1;
    const box = canvas.getBoundingClientRect();
    const w = Math.max(50, Math.floor(box.width)), h = Math.max(50, Math.floor(box.height));
    if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) {
      canvas.width = Math.round(w * ratio);
      canvas.height = Math.round(h * ratio);
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return [ctx, w, h];
  }

  function line(ctx, x1, y1, x2, y2) {
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  }

  function oval(ctx, cx, top, rx, height, fill, edge, edgeWidth) {
    ctx.beginPath();
    ctx.ellipse(cx, top + height / 2, rx, height / 2, 0, 0, Math.PI * 2);
    ctx.fillStyle = fill; ctx.fill();
    if (edge) { ctx.strokeStyle = edge; ctx.lineWidth = edgeWidth; ctx.stroke(); }
  }

  function chestColour(o) {
    if (o.secret) return C.secret;
    if (o.contents === 15) return C.plans;
    return USEFUL.includes(o.contents) ? C.useful : C.other;
  }

  function doorColour(o, keys) {
    if (!o.shut) return C.doorOpen;
    return (o.keys & ~keys) ? C.doorMissing : C.doorHave;
  }

  /* One room at (x, y) with cells of cw by ch.  `big` adds labels and detail. */
  function drawRoom(ctx, state, room, x, y, cw, ch, big) {
    const rw = cw * 8, rh = ch * 9, player = state.player;
    const current = room.num === player.room;
    ctx.fillStyle = room.hidden || !(room.visits || current) ? C.unvisited : C.visited;
    ctx.fillRect(x, y, rw, rh);
    if (room.hidden) {
      ctx.strokeStyle = C.grid; ctx.lineWidth = 1; ctx.strokeRect(x + 0.5, y + 0.5, rw - 1, rh - 1);
      return;
    }
    const wallW = big ? Math.max(3, cw / 14) : 1.3;
    if (big) {
      ctx.strokeStyle = C.grid; ctx.lineWidth = 1;
      for (let c = 1; c < 8; c++) line(ctx, x + c * cw, y, x + c * cw, y + rh);
      for (let r = 1; r < 9; r++) line(ctx, x, y + r * ch, x + rw, y + r * ch);
      if (current) {
        const e = player.entry_cell;
        ctx.fillStyle = C.entry;
        ctx.fillRect(x + (e & 7) * cw, y + ((e & 0x78) >> 3) * ch, cw, ch);
      }
    }
    for (let i = 0; i < 72; i++) {
      const g = room.grid[i], cx = x + (i % 8) * cw, cy = y + Math.floor(i / 8) * ch;
      if (g & STAIRS) {
        ctx.strokeStyle = C.stairs; ctx.lineWidth = big ? 2 : 1;
        const steps = big ? 5 : 2;
        for (let k = 1; k <= steps; k++) {
          const sy = cy + ch * k / (steps + 1);
          line(ctx, cx + cw * 0.12, sy, cx + cw * 0.88, sy);
        }
      }
      ctx.strokeStyle = C.wall; ctx.lineWidth = wallW; ctx.lineCap = 'square';
      if (g & W_LEFT) line(ctx, cx, cy, cx, cy + ch);
      if (g & W_RIGHT) line(ctx, cx + cw, cy, cx + cw, cy + ch);
      if (g & W_TOP) line(ctx, cx, cy, cx + cw, cy);
      if (g & W_BOTTOM) line(ctx, cx, cy + ch, cx + cw, cy + ch);
    }
    const small = Math.max(9, Math.min(15, ch * 0.24));
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    for (const o of room.objects) {
      const ox = x + o.col * cw, oy = y + o.row * ch;
      if (o.kind === 'door') {
        const w = Math.max(2, cw * 0.16);
        ctx.fillStyle = doorColour(o, player.keys);
        ctx.fillRect(ox + cw / 2 - w / 2, oy + 1, w, 2 * ch - 2);
        if (big && o.shut) {
          ctx.fillStyle = C.text; ctx.font = small + 'px monospace'; ctx.textAlign = 'left';
          ctx.fillText('keys ' + keysText(o.keys), ox + cw / 2 + w, oy + ch);
          ctx.textAlign = 'center';
        }
      } else if (o.kind === 'chest') {
        const pad = big ? cw * 0.08 : 0.5;
        ctx.fillStyle = chestColour(o);
        ctx.fillRect(ox + pad, oy + pad, cw - 2 * pad, ch - 2 * pad);
        if (o.lock && big) {
          ctx.strokeStyle = '#fff'; ctx.lineWidth = 2;
          ctx.strokeRect(ox + pad, oy + pad, cw - 2 * pad, ch - 2 * pad);
        }
        if (big) {
          const what = o.secret ? '?' : o.label ? o.label + (o.contents === 1 || o.contents === 9 ? ' x' + o.quantity : '') : 'empty';
          ctx.fillStyle = '#000'; ctx.font = 'bold ' + Math.min(ch * 0.36, cw * 0.2) + 'px monospace';
          ctx.fillText(what, ox + cw / 2, oy + ch * (o.lock ? 0.34 : 0.5));
          if (o.lock) {
            ctx.font = Math.min(ch * 0.32, cw * 0.18) + 'px monospace';
            ctx.fillText('lock ' + o.lock, ox + cw / 2, oy + ch * 0.7);
          }
        }
      } else if (o.kind === 'guard' || o.kind === 'ss' || o.kind === 'body') {
        const tall = o.kind === 'body' ? 1 : 2;
        const edge = o.kind === 'body' ? null : o.held_up ? C.held : o.alerted ? C.alert : null;
        oval(ctx, ox + cw / 2, oy + (big ? ch * 0.06 : 0.5), cw * (big ? 0.2 : 0.3), tall * ch - (big ? ch * 0.12 : 1),
             C[o.kind], edge, big ? Math.max(3, cw / 16) : 1.2);
        if (big) {
          ctx.fillStyle = '#000'; ctx.font = 'bold ' + Math.min(ch * 0.34, cw * 0.2) + 'px monospace';
          ctx.fillText(o.kind === 'ss' ? 'SS' : o.kind === 'guard' ? 'G' : 'x', ox + cw / 2, oy + ch * 0.5);
          const loot = [];
          if (o.bullets) loot.push('b' + o.bullets);
          if (o.grenades) loot.push('g' + o.grenades);
          if (o.keys) loot.push('k' + keysText(o.keys));
          if (o.vest && o.kind !== 'guard') loot.push('vest');
          if (o.held_up && o.kind !== 'body') loot.unshift('HANDS UP');
          else if (o.alerted && o.kind !== 'body') loot.unshift('ALERT');
          if (loot.length) {
            ctx.fillStyle = C.text; ctx.font = small + 'px monospace'; ctx.textAlign = 'left';
            ctx.fillText(loot.join(' '), ox + cw * 0.74, oy + ch * (tall === 2 ? 0.9 : 0.5));
            ctx.textAlign = 'center';
          }
        }
      }
    }
    if (current) {
      const px = x + player.col * cw, py = y + player.row * ch;
      oval(ctx, px + cw / 2, py + (big ? ch * 0.06 : 0.5), cw * (big ? 0.2 : 0.3), 2 * ch - (big ? ch * 0.12 : 1),
           C.player, C.playerEdge, big ? Math.max(3, cw / 16) : 1.2);
      if (big) {
        ctx.fillStyle = '#000'; ctx.font = 'bold ' + Math.min(ch * 0.3, cw * 0.18) + 'px monospace';
        ctx.fillText('YOU', px + cw / 2, py + ch * 0.5);
      }
    }
  }

  function drawBig(state) {
    const [ctx, w, h] = fit(roomCanvas);
    const num = viewing || state.player.room;
    const room = state.rooms[String(num)];
    const title = $('room-title');
    if (!room) {
      title.textContent = '';
      ctx.fillStyle = C.dim; ctx.font = '16px monospace'; ctx.textAlign = 'center';
      ctx.fillText('The player is not in a room right now.', w / 2, h / 2);
      return;
    }
    const exits = [['W', room.west], ['E', room.east], ['N', room.north], ['S', room.south], ['stairs', room.stairs]]
      .filter((e) => e[1]).map((e) => e[0] + '\u2192' + (e[1] === ESCAPE ? 'ESCAPE' : e[1])).join('  ');
    title.innerHTML = '<b>Room ' + num + '</b> \u00b7 floor ' + floorOf(state, num) +
      (room.hidden ? ' \u00b7 not visited yet' : ' \u00b7 ' + exits) +
      (viewing ? ' \u00b7 <a id="follow">back to the room you are in (' + state.player.room + ')</a>' : '');
    if (viewing) $('follow').onclick = () => { viewing = null; draw(); };
    const ASPECT = 1.6;                                 // a cell is about 1.6 times as wide as tall
    const M = 34;                                       // room for the exit markers around the room
    const ch = Math.min((h - 2 * M) / 9, (w - 2 * M) / (8 * ASPECT)), cw = ch * ASPECT;
    const x = (w - cw * 8) / 2, y = (h - ch * 9) / 2, rw = cw * 8, rh = ch * 9;
    drawRoom(ctx, state, room, x, y, cw, ch, true);
    // the exits: a green bar across each doorway and the room it leads to, outside the wall
    const T = 7;
    ctx.fillStyle = C.passage; ctx.font = 'bold 15px monospace'; ctx.textBaseline = 'middle';
    for (const side of ['west', 'east', 'north', 'south']) {
      const to = room[side];
      if (!to) continue;
      const across = side === 'north' || side === 'south';
      const o = opening(room, side) || (across ? [3, 5] : [3.5, 5.5]);
      const name = to === ESCAPE ? 'OUT' : String(to);
      if (across) {
        const ox = x + o[0] * cw, ow = (o[1] - o[0]) * cw, oy = side === 'north' ? y - T - 2 : y + rh + 2;
        ctx.fillRect(ox, oy, ow, T);
        ctx.textAlign = 'center';
        ctx.fillText((side === 'north' ? '\u25b2 ' : '\u25bc ') + name, ox + ow / 2,
                     side === 'north' ? y - T - 14 : y + rh + T + 14);
      } else {
        const oy = y + o[0] * ch, oh = (o[1] - o[0]) * ch, ox = side === 'west' ? x - T - 2 : x + rw + 2;
        ctx.fillRect(ox, oy, T, oh);
        ctx.textAlign = side === 'west' ? 'right' : 'left';
        ctx.fillText(name, side === 'west' ? x - T - 5 : x + rw + T + 5, oy + oh / 2 + 9);
        ctx.fillText(side === 'west' ? '\u25c0' : '\u25b6', side === 'west' ? x - T - 5 : x + rw + T + 5, oy + oh / 2 - 9);
      }
    }
  }

  function drawCastle(state) {
    const [ctx, w, h] = fit(castleCanvas);
    const floors = state.floors.map((f, i) => ({ first: f[0], last: f[1], width: f[2], n: i + 1,
                                                 rows: Math.ceil((f[1] - f[0] + 1) / f[2]) }));
    const title = 15, label = 11, gap = 6;
    const rowsTotal = floors.reduce((s, f) => s + f.rows, 0);
    // room height from the space left after titles, labels and gaps; width from the widest floor
    const rhMax = (h - floors.length * (title + gap + 4) - rowsTotal * (label + gap)) / rowsTotal;
    const rwMax = (w - 6 * gap - 30) / 5;
    const ch = Math.max(2, Math.min(rhMax / 9, rwMax / (8 * 1.6))), cw = ch * 1.6;
    const rw = cw * 8, rh = ch * 9;
    hits = [];
    const need = supplies(state);
    const SHORT = { vest: 'Ve', uniform: 'Un', grenades: 'Gr', bullets: 'Bu' };
    let y = 0;
    ctx.textBaseline = 'middle';
    for (const f of floors.slice().reverse()) {
      ctx.fillStyle = C.dim; ctx.font = '11px monospace'; ctx.textAlign = 'left';
      ctx.fillText('FLOOR ' + f.n, 0, y + title / 2);
      y += title;
      const left = (w - (f.width * (rw + gap) - gap)) / 2;
      y += gap;
      for (let num = f.first; num <= f.last; num++) {
        const room = state.rooms[String(num)];
        const col = (num - f.first) % f.width, row = Math.floor((num - f.first) / f.width);
        const x = left + col * (rw + gap), ry = y + (f.rows - 1 - row) * (rh + label + gap);
        drawRoom(ctx, state, room, x, ry, cw, ch, false);
        // The castle plan, the same in every castle: a solid brown wall on every side of a room
        // that has no doorway, run through the corners so the walls join up.  A side with a
        // doorway gets no wall at all.
        const top = ry - gap, bottom = ry + rh + label;
        ctx.fillStyle = C.barrier;
        if (!room.east) ctx.fillRect(x + rw, top, gap, bottom + gap - top);
        if (!room.north) ctx.fillRect(x - gap, top, rw + 2 * gap, gap);
        if (col === 0 && !room.west) ctx.fillRect(x - gap, top, gap, bottom + gap - top);
        if (row === 0 && !room.south) ctx.fillRect(x - gap, bottom, rw + 2 * gap, gap);
        hits.push({ x: x, y: ry, w: rw, h: rh + label, num: num });
        let edge = null;
        if (need[num]) edge = C.supply;
        if (num === state.plans_room) edge = C.plans;
        if (num === viewing) edge = C.viewing;
        if (num === state.player.room) edge = C.current;
        if (edge) { ctx.strokeStyle = edge; ctx.lineWidth = 2; ctx.strokeRect(x - 2, ry - 2, rw + 4, rh + 4); }
        let text = String(num), colour = C.dim;
        if (!room.hidden && room.stairs) { text += ' stairs\u2192' + room.stairs; colour = C.stairs; }
        if (!room.hidden && room.east === ESCAPE) { text += ' ESCAPE\u2192'; colour = C.doorOpen; }
        if (num === state.plans_room) { text += ' PLANS'; colour = C.plans; }
        ctx.fillStyle = colour; ctx.font = '10px monospace'; ctx.textAlign = 'left';
        ctx.fillText(text, x, ry + rh + label / 2 + 2, rw);
        if (need[num]) {
          ctx.fillStyle = C.supply; ctx.font = 'bold 10px monospace'; ctx.textAlign = 'right';
          ctx.fillText(need[num].map((k) => SHORT[k]).join(' '), x + rw, ry + rh + label / 2 + 2, rw);
        }
      }
      y += f.rows * (rh + label + gap) + 4;
    }
  }

  function drawStatus(state) {
    const p = state.player, parts = [];
    const flag = (name, on) => '<span class="' + (on ? 'on' : 'off') + '">' + name + (on ? '' : ' no') + '</span>';
    parts.push('<span>Bullets <b>' + p.bullets + '</b></span>');
    parts.push('<span>Grenades <b>' + p.grenades + '</b></span>');
    parts.push(flag('Vest', p.vest), flag('Uniform', p.uniform));
    parts.push('<span>Keys <b>' + keysText(p.keys) + '</b></span>');
    parts.push('<span>Rank <b>' + p.rank + '</b></span>');
    parts.push('<span>Aim <b>' + Math.round(p.aim * 100 / 255) + '%</b></span>');
    if (state.pursuers.length) {
      parts.push('<span class="warn">SS pursuing: <b>' + state.pursuers.length + '</b> (' +
        state.pursuers.map((q) => q.behind
          ? q.behind + (q.behind === 1 ? ' room' : ' rooms') + ' behind, here in ' + q.eta + ' ticks'
          : 'at the door').join('; ') + ')</span>');
    } else {
      parts.push('<span class="off">SS pursuing: none</span>');
    }
    if (state.will_follow) {
      parts.push('<span class="warn">SS here who will follow you out: <b>' + state.will_follow + '</b></span>');
    }
    const need = supplies(state), wanted = [];
    for (const k of ['vest', 'uniform', 'grenades', 'bullets']) {
      const where = Object.keys(need).filter((n) => need[n].includes(k)).map(Number).sort((a, b) => a - b);
      if (where.length) wanted.push(k + ' in room' + (where.length > 1 ? 's ' : ' ') + '<b>' + where.join(', ') + '</b>');
    }
    if (wanted.length) parts.push('<span class="supply">Chests you could use: ' + wanted.join('; ') + '</span>');
    if (p.plans) parts.push('<span class="plans">You have the WAR PLANS</span>');
    else if (state.plans_room) parts.push('<span class="plans">Plans: room <b>' + state.plans_room + '</b></span>');
    else parts.push('<span class="off">Plans: not found yet</span>');
    if (ENDINGS[p.state]) parts.push('<span class="warn">' + ENDINGS[p.state] + '</span>');
    $('status').innerHTML = parts.join('');
  }

  function banner(text, kind) {
    const b = $('banner');
    b.hidden = !text;
    b.textContent = text || '';
    b.className = kind || '';
  }

  function draw() {
    if (!raw || !raw.rooms) {
      fit(roomCanvas); fit(castleCanvas);
      $('room-title').textContent = '';
      $('status').textContent = '';
      return;
    }
    const state = filterState(raw, mode);
    drawBig(state);
    drawCastle(state);
    drawStatus(state);
  }

  /* The banner and the dimming depend on time as well as on data, so this runs twice a second. */
  function health() {
    let stale = false;
    if (!raw || raw.source === 'none') {
      banner('waiting for the helper \u2014 start live/helper.py on the PC running DOSBox');
      stale = !!(raw && raw.rooms);
    } else if (raw.source === 'file') {
      banner('static save', 'info');
    } else {
      const quiet = (performance.now() - lastAt) / 1000;
      if (quiet > 10) { banner('no live data for ' + Math.round(quiet) + ' s', 'bad'); stale = true; }
      else banner('');
    }
    document.body.classList.toggle('stale', stale);
  }

  function accept(state) {
    if (state.source === 'none' && raw && raw.rooms) {
      raw = Object.assign({}, raw, { source: 'none' });     // server restarted: keep the old map, dimmed
    } else {
      raw = state;
      lastAt = performance.now() - (state.age || 0) * 1000;
    }
    health();
    draw();
  }

  /* Server-sent events, with plain polling whenever the stream is down. */
  let poll = null;
  const fetchState = () => fetch('/api/state', { cache: 'no-store' })
    .then((r) => r.json()).then(accept).catch(() => {});
  function connect() {
    const stream = new EventSource('/api/events');
    stream.onopen = () => { clearInterval(poll); poll = null; fetchState(); };
    stream.onmessage = (e) => accept(JSON.parse(e.data));
    stream.onerror = () => { if (!poll) poll = setInterval(fetchState, 1000); };
  }

  const reveal = $('reveal');
  reveal.checked = mode === 'all';
  reveal.onchange = () => {
    mode = reveal.checked ? 'all' : 'visited';
    localStorage.setItem('wolf.reveal', mode);
    draw();
  };
  castleCanvas.onclick = (e) => {
    const box = castleCanvas.getBoundingClientRect();
    const x = e.clientX - box.left, y = e.clientY - box.top;
    const hit = hits.find((r) => x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h);
    if (!hit || !raw || !raw.rooms) return;
    viewing = hit.num === raw.player.room || hit.num === viewing ? null : hit.num;
    draw();
  };
  window.addEventListener('resize', draw);
  setInterval(health, 500);
  health();
  fetchState();
  connect();
})();
