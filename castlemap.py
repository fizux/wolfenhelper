#!/usr/bin/env python3
"""Read a Castle Wolfenstein (DOS, Muse 1984) CASTLE save and draw / describe the castle.

    castlemap.py CASTLE                 # text report on stdout
    castlemap.py CASTLE --png map.png   # also draw all five floors

File format notes are in docs/FORMAT.md; everything marked "confirmed" there was read out of
the CW.EXE disassembly, not guessed.
"""
import argparse
import sys

RECORD = 0x100
FLOORS = [(1, 1, 1), (2, 10, 3), (11, 35, 5), (36, 51, 4), (52, 60, 3)]  # first room, last room, width
ESCAPE = 0x7F
W_LEFT, W_RIGHT, W_TOP, W_BOTTOM, STAIRS = 1, 2, 4, 8, 0x10
GUARD, SS, CHEST, BODY, DOOR = 0x10, 0x20, 0x30, 0x40, 0x50
SPARE = 0x70   # a guard-shaped record the game never acts on; left in every SEKTOR template

# Chest contents: index -> (name, short label, seconds to take).  From the tables at DS:0x961E / 0x963E.
ITEMS = {
    1: ('bullets', 'Bu', 3), 2: ('grenades', 'Gr', 3), 3: ('uniform', 'Un', 10),
    4: ('bulletproof vest', 'Ve', 7), 5: ('medals', 'Me', 2), 6: ('schnapps', 'Sc', 18),
    7: ('bratwurst', 'Br', 22), 8: ('sauerkraut', 'Sa', 24), 9: ('bullets', 'Bu', 3),
    10: ('grenades', 'Gr', 3), 11: ('uniform', 'Un', 10), 12: ('bulletproof vest', 'Ve', 7),
    13: ('liebfraumilch', 'Li', 15), 14: ('cannonballs', 'Ca', 50), 15: ('WAR PLANS', 'WP', 2),
}
USEFUL = {1, 2, 3, 4, 9, 10, 11, 12, 15}
RANKS = ['Private', 'Corporal', 'Sergeant', 'Lieutenant', 'Captain', 'Colonel', 'General', 'Field Marshal']


def keys_str(mask):
    return ''.join(str(i + 1) for i in range(8) if mask >> i & 1) or '-'


class Obj:
    def __init__(self, slot, raw):
        self.slot, self.raw = slot, bytes(raw)
        self.kind, self.pos = raw[0], raw[1]
        self.row, self.col = (raw[1] & 0x78) >> 3, raw[1] & 7   # confirmed: routine at 0x109E

    # chests
    contents = property(lambda s: s.raw[2])
    quantity = property(lambda s: s.raw[3])
    lock_seconds = property(lambda s: s.raw[4])
    # doors
    door_keys = property(lambda s: s.raw[2])        # key bits still needed
    door_shut = property(lambda s: bool(s.raw[3]))  # cleared when the door opens
    # guards / bodies
    patrol = property(lambda s: (s.raw[4], s.raw[5]))   # the two cells a guard walks between
    alerted = property(lambda s: bool(s.raw[12] & 0x80))
    has_vest = property(lambda s: bool(s.raw[6]))
    bullets = property(lambda s: s.raw[7])
    grenades = property(lambda s: s.raw[8])
    keys = property(lambda s: s.raw[9])
    held_up = property(lambda s: bool(s.raw[12] & 0x10))

    def to_dict(self):
        kind = {GUARD: 'guard', SS: 'ss', CHEST: 'chest', BODY: 'body', DOOR: 'door',
                SPARE: 'spare'}.get(self.kind, 'unknown')
        d = {'slot': self.slot, 'kind': kind, 'cell': self.pos, 'row': self.row, 'col': self.col}
        if kind == 'chest':
            item = ITEMS.get(self.contents)
            d.update(contents=self.contents, item=item[0] if item else None,
                     label=item[1] if item else None, quantity=self.quantity, lock=self.lock_seconds)
        elif kind == 'door':
            d.update(keys=self.door_keys, shut=self.door_shut)
        elif kind in ('guard', 'ss', 'body'):
            d.update(dir=self.raw[2], aim=self.raw[3], bullets=self.bullets, grenades=self.grenades,
                     keys=self.keys, vest=self.has_vest, alerted=self.alerted, held_up=self.held_up)
        return d


class Room:
    def __init__(self, num, raw):
        self.num, self.raw = num, bytes(raw)
        self.west, self.east, self.north, self.south, self.stairs = raw[0x49:0x4E]
        self.visits, self.template = raw[0x4E], raw[0x50]
        self.objects = [Obj(i, raw[0x80 + 16 * i:0x90 + 16 * i]) for i in range(8)]
        self.objects = [o for o in self.objects if o.kind]

    def grid(self):
        """The 8x9 wall grid as the game shows it: missing exits walled up, phantom stairs removed.

        The game does exactly this (routine at 0x10C4) the first time a room is entered, so applying
        it here makes unvisited rooms look the way they will when you get there.
        """
        g = bytearray(self.raw[:0x48])
        if not self.north:
            for i in range(8): g[i] |= W_TOP
        if not self.south:
            for i in range(0x40, 0x48): g[i] |= W_BOTTOM
        if not self.west:
            for i in range(0, 0x48, 8): g[i] |= W_LEFT
        if not self.east:
            for i in range(7, 0x48, 8): g[i] |= W_RIGHT
        if not self.stairs:
            for i in range(0x48): g[i] &= ~STAIRS & 0xFF
        return g

    def to_dict(self):
        return {'num': self.num, 'grid': list(self.grid()), 'west': self.west, 'east': self.east,
                'north': self.north, 'south': self.south, 'stairs': self.stairs,
                'visits': self.visits, 'template': self.template,
                'objects': [o.to_dict() for o in self.objects]}


class Castle:
    def __init__(self, source):
        """`source` is the path of a CASTLE file, or its contents as bytes."""
        if isinstance(source, (bytes, bytearray)):
            self.data, name = bytes(source), 'this data'
        else:
            with open(source, 'rb') as f:
                self.data, name = f.read(), source
        if len(self.data) < 61 * RECORD:
            raise ValueError('%s is too short to be a CASTLE file' % name)
        h = self.data
        self.room, self.cell = h[0x40], h[0x43]
        self.bullets, self.grenades = h[0x47], h[0x48]
        self.uniform, self.vest = bool(h[0x49]), bool(h[0x4A])
        self.keys, self.plans, self.rank_score = h[0x59], h[0x6C], h[0x6D]
        self.accuracy, self.state = h[0x4B], h[0x6F]
        # up to four SS men following the player from room to room: (room-change count, delay, bullets, grenades)
        self.pursuers = [tuple(h[0x70 + 4 * i:0x74 + 4 * i]) for i in range(4) if h[0x70 + 4 * i]]
        self.rooms = {n: Room(n, h[n * RECORD:(n + 1) * RECORD]) for n in range(1, 61)}

    @property
    def rank(self):
        return RANKS[self.rank_score >> 5]

    def _pursuer(self, at_change, delay, bullets, grenades):
        # He counts doorways: `behind` is how many room changes he still has to make. The delay runs
        # from its value down through 0 (delay + 1 ticks), then restarts at 25 for each further one.
        behind = (self.data[0x4F] - at_change) & 0xFF
        eta = delay + 1 + 26 * (behind - 1) if behind else 0
        return {'at_change': at_change, 'delay': delay, 'bullets': bullets, 'grenades': grenades,
                'behind': behind, 'eta': eta}

    def to_dict(self):
        """Everything decoded, as plain JSON-ready data (used by the live map)."""
        h = self.data
        plans = [n for n, r in self.rooms.items()
                 if any(o.kind == CHEST and o.contents == 15 for o in r.objects)]
        return {
            'player': {
                'room': self.room, 'cell': self.cell, 'row': (self.cell & 0x78) >> 3,
                'col': self.cell & 7, 'move_dir': h[0x41], 'aim_dir': h[0x42],
                'bullets': self.bullets, 'grenades': self.grenades, 'uniform': self.uniform,
                'vest': self.vest, 'keys': self.keys, 'plans': bool(self.plans), 'rank': self.rank,
                'rank_score': self.rank_score, 'aim': self.accuracy, 'state': self.state,
                'action_timer': h[0x51], 'action_slot': h[0x52], 'entry_cell': h[0x5A],
                'room_changes': h[0x4F],
            },
            'pursuers': [self._pursuer(*q) for q in self.pursuers],
            # SS men in this room who will be queued to follow when the player walks out
            # (routine 0x4CB5: alerted, bullets left, and a free place in the queue of four)
            'will_follow': min(4 - len(self.pursuers),
                               sum(1 for o in self.rooms[self.room].objects
                                   if o.kind == SS and o.alerted and o.bullets)) if self.room in self.rooms else 0,
            'plans_room': plans[0] if plans else None,
            'floors': [list(f) for f in FLOORS],
            'rooms': {str(n): r.to_dict() for n, r in self.rooms.items()},
        }

    @staticmethod
    def floor_of(n):
        for i, (a, b, _) in enumerate(FLOORS):
            if a <= n <= b:
                return i + 1

    def report(self, out=sys.stdout):
        p = lambda *a: print(*a, file=out)
        p('Player: room %d (floor %d)   rank %s (%d)' % (self.room, self.floor_of(self.room), self.rank, self.rank_score))
        p('  bullets %d, grenades %d, uniform %s, vest %s, keys %s%s' % (
            self.bullets, self.grenades, 'yes' if self.uniform else 'no', 'yes' if self.vest else 'no',
            keys_str(self.keys), ', HAS THE WAR PLANS' if self.plans else ''))
        p('  aim %d/255%s' % (self.accuracy, ', %d SS in pursuit' % len(self.pursuers) if self.pursuers else ''))
        for fi, (a, b, _) in enumerate(FLOORS):
            p('\nFloor %d' % (fi + 1))
            for n in range(a, b + 1):
                r = self.rooms[n]
                ex = [('W', r.west), ('E', r.east), ('N', r.north), ('S', r.south), ('stairs', r.stairs)]
                exits = ', '.join('%s>%s' % (d, 'ESCAPE' if t == ESCAPE else t) for d, t in ex if t)
                p('  Room %2d%s  exits: %s%s' % (n, '*' if n == self.room else ' ', exits,
                                                '' if r.visits else '   (not visited)'))
                for o in r.objects:
                    where = 'r%d c%d' % (o.row, o.col)
                    if o.kind == CHEST:
                        name = ITEMS.get(o.contents, ('empty',))[0] if o.contents else 'empty'
                        qty = ' x%d' % o.quantity if o.contents in (1, 9) else ''
                        lock = 'locked, %d s to open' % o.lock_seconds if o.lock_seconds else 'unlocked'
                        p('      chest  %-6s %s%s  (%s)' % (where, name, qty, lock))
                    elif o.kind == DOOR:
                        if not o.door_shut:
                            p('      door   %-6s open' % where)
                        else:
                            need = o.door_keys & ~self.keys
                            p('      door   %-6s needs keys %s%s' % (where, keys_str(o.door_keys),
                              '  (you have them all)' if not need else '  (missing %s)' % keys_str(need)))
                    elif o.kind in (GUARD, SS, BODY):
                        what = {GUARD: 'guard', SS: 'SS', BODY: 'body'}[o.kind]
                        loot = ['%d bullets' % o.bullets] if o.bullets else []
                        if o.grenades: loot.append('%d grenades' % o.grenades)
                        if o.keys: loot.append('keys ' + keys_str(o.keys))
                        if o.has_vest and o.kind != GUARD: loot.append('vest')
                        if o.alerted: loot.append('ALERTED')
                        p('      %-6s %-6s %s' % (what, where, ', '.join(loot) or 'nothing'))

    # ---------------------------------------------------------------- drawing
    def draw(self, path, cw=26, ch=18):
        from PIL import Image, ImageDraw
        rw, rh, gap, pad, title = 8 * cw, 9 * ch, 34, 30, 30
        height = pad + sum(title + ((b - a) // w + 1) * (rh + gap) for a, b, w in FLOORS)
        im = Image.new('RGB', (pad * 2 + 5 * (rw + gap) + 70, height), (14, 14, 18))
        dr = ImageDraw.Draw(im)
        wall, link = (225, 70, 70), (90, 200, 255)

        def edge_mid(g, cells, bit, horizontal):
            """Centre (in cells) of the opening along one edge; falls back to the edge centre."""
            open_ = [k for k, i in enumerate(cells) if not g[i] & bit]
            return (sum(open_) / len(open_) + 0.5) if open_ else len(cells) / 2

        y0 = pad // 2
        for fi, (a, b, w) in enumerate(FLOORS):
            rows = (b - a) // w + 1
            dr.text((pad, y0 + 6), 'FLOOR %d' % (fi + 1), fill=(230, 230, 230))
            y0 += title
            origin = {n: (pad + ((n - a) % w) * (rw + gap), y0 + (rows - 1 - (n - a) // w) * (rh + gap))
                      for n in range(a, b + 1)}
            grids = {n: self.rooms[n].grid() for n in range(a, b + 1)}
            for n in range(a, b + 1):
                r, g, (x, y) = self.rooms[n], grids[n], origin[n]
                dr.rectangle([x, y, x + rw, y + rh], fill=(38, 38, 50) if r.visits else (24, 24, 30))
                if n == self.room:
                    dr.rectangle([x - 5, y - 5, x + rw + 5, y + rh + 5], outline=(255, 255, 255), width=2)
                for i in range(0x48):
                    cx, cy, c = x + (i % 8) * cw, y + (i // 8) * ch, g[i]
                    if c & STAIRS:
                        for k in range(3, ch, 4):
                            dr.line([cx + 3, cy + k, cx + cw - 3, cy + k], fill=(235, 220, 70))
                    if c & W_LEFT: dr.line([cx, cy, cx, cy + ch], fill=wall, width=2)
                    if c & W_RIGHT: dr.line([cx + cw, cy, cx + cw, cy + ch], fill=wall, width=2)
                    if c & W_TOP: dr.line([cx, cy, cx + cw, cy], fill=wall, width=2)
                    if c & W_BOTTOM: dr.line([cx, cy + ch, cx + cw, cy + ch], fill=wall, width=2)
                for o in r.objects:
                    ox, oy = x + o.col * cw, y + o.row * ch
                    if o.kind == DOOR:      # a door closes a two-row-high corridor (drawn at pos and pos+8)
                        colr = (60, 200, 90) if not o.door_shut else (
                            (255, 190, 40) if not o.door_keys & ~self.keys else (255, 120, 20))
                        dr.rectangle([ox + cw // 2 - 3, oy + 1, ox + cw // 2 + 3, oy + 2 * ch - 1], fill=colr)
                    elif o.kind == CHEST:
                        useful = o.contents in USEFUL
                        fill = (255, 80, 220) if o.contents == 15 else (60, 170, 80) if useful else (70, 90, 70)
                        dr.rectangle([ox + 2, oy + 2, ox + cw - 2, oy + ch - 2], fill=fill,
                                     outline=(255, 255, 255) if o.lock_seconds else None)
                        dr.text((ox + 6, oy + 3), ITEMS[o.contents][1] if o.contents in ITEMS else '--',
                                fill=(0, 0, 0))
                    elif o.kind in (GUARD, SS, BODY):
                        fill = {GUARD: (80, 120, 255), SS: (240, 240, 240), BODY: (130, 95, 70)}[o.kind]
                        tall = 1 if o.kind == BODY else 2     # a standing guard fills two cells
                        dr.ellipse([ox + cw // 2 - 6, oy + 2, ox + cw // 2 + 6, oy + tall * ch - 2], fill=fill)
                        if o.keys:
                            dr.text((ox + cw // 2 - 3, oy + 3), 'k', fill=(0, 0, 0))
                if n == self.room:      # the player: two cells tall, like a guard (cell = head)
                    px, py = x + (self.cell & 7) * cw, y + ((self.cell & 0x78) >> 3) * ch
                    dr.ellipse([px + cw // 2 - 6, py + 2, px + cw // 2 + 6, py + 2 * ch - 2],
                               fill=(255, 230, 60), outline=(60, 200, 90), width=2)
                label = '%d' % n + ('' if not r.stairs else '   stairs to %d' % r.stairs)
                dr.text((x + 2, y + rh + 3), label, fill=(235, 220, 70) if r.stairs else (170, 170, 180))
                # connectors, drawn from the real opening in one room to the real opening in the next
                if r.east == ESCAPE:
                    dr.text((x + rw + 6, y + rh // 2 - 5), '=> ESCAPE', fill=(90, 255, 120))
                elif r.east:
                    ya = y + edge_mid(g, range(7, 0x48, 8), W_RIGHT, False) * ch
                    x2, y2 = origin[r.east]
                    yb = y2 + edge_mid(grids[r.east], range(0, 0x48, 8), W_LEFT, False) * ch
                    dr.line([x + rw, ya, x2, yb], fill=link, width=3)
                if r.north:
                    xa = x + edge_mid(g, range(8), W_TOP, True) * cw
                    x2, y2 = origin[r.north]
                    xb = x2 + edge_mid(grids[r.north], range(0x40, 0x48), W_BOTTOM, True) * cw
                    dr.line([xa, y, xb, y2 + rh], fill=link, width=3)
            y0 += rows * (rh + gap)
        im.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('castle', help='path to a CASTLE save file')
    ap.add_argument('--png', help='write a map of all five floors to this file')
    ap.add_argument('--quiet', action='store_true', help='no text report')
    a = ap.parse_args()
    c = Castle(a.castle)
    if not a.quiet:
        c.report()
    if a.png:
        c.draw(a.png)
        print('wrote', a.png, file=sys.stderr)


if __name__ == '__main__':
    main()
