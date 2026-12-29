import json
import os
import unittest

from castlemap import Castle
from tests.util import SAMPLE, make_castle, put_obj


class CastleFromBytes(unittest.TestCase):
    def test_accepts_bytes(self):
        c = Castle(bytes(make_castle(room=7, cell=0x21)))
        self.assertEqual((c.room, c.cell), (7, 0x21))

    def test_accepts_bytearray(self):
        self.assertEqual(Castle(make_castle(room=8)).room, 8)

    def test_rejects_short_bytes(self):
        with self.assertRaises(ValueError):
            Castle(b'\0' * 100)


class ToDict(unittest.TestCase):
    def test_to_dict_player(self):
        raw = make_castle(room=7, cell=0x21)
        raw[0x47], raw[0x48], raw[0x4A], raw[0x59], raw[0x6D] = 7, 2, 1, 0b1101, 0x45
        raw[0x41], raw[0x42], raw[0x51], raw[0x52], raw[0x5A], raw[0x4F] = 1, 2, 3, 4, 0x3C, 9
        p = Castle(raw).to_dict()['player']
        self.assertEqual(p['bullets'], 7)
        self.assertEqual(p['grenades'], 2)
        self.assertIs(p['vest'], True)
        self.assertIs(p['uniform'], False)
        self.assertEqual(p['keys'], 13)
        self.assertEqual(p['rank'], 'Sergeant')
        self.assertEqual((p['row'], p['col']), (4, 1))
        self.assertEqual((p['move_dir'], p['aim_dir'], p['action_timer'], p['action_slot'],
                          p['entry_cell'], p['room_changes']), (1, 2, 3, 4, 0x3C, 9))
        self.assertIs(p['plans'], False)

    def test_to_dict_objects(self):
        raw = make_castle()
        put_obj(raw, 45, 0, [0x30, 0x0F, 0x0F, 0x01, 0x96])
        guard = bytearray(16)
        guard[0], guard[1], guard[2], guard[3], guard[7], guard[12] = 0x10, 0x12, 3, 4, 5, 0x90
        put_obj(raw, 5, 2, guard)
        put_obj(raw, 5, 3, [0x50, 0x0A, 0x05, 0x01])
        put_obj(raw, 5, 4, [0x70, 0x0B])
        d = Castle(raw).to_dict()
        chest = d['rooms']['45']['objects'][0]
        for k, v in {'kind': 'chest', 'slot': 0, 'cell': 0x0F, 'row': 1, 'col': 7, 'contents': 15,
                     'item': 'WAR PLANS', 'label': 'WP', 'quantity': 1, 'lock': 150}.items():
            self.assertEqual(chest[k], v, k)
        self.assertEqual(d['plans_room'], 45)
        g, door, spare = d['rooms']['5']['objects']
        self.assertEqual((g['kind'], g['slot'], g['dir'], g['aim'], g['bullets']), ('guard', 2, 3, 4, 5))
        self.assertIs(g['alerted'], True)
        self.assertIs(g['held_up'], True)
        self.assertEqual((door['kind'], door['keys'], door['shut']), ('door', 5, True))
        self.assertEqual(spare['kind'], 'spare')

    def test_empty_chest_and_no_plans(self):
        raw = make_castle()
        put_obj(raw, 3, 0, [0x30, 0x08, 0, 0, 0])
        d = Castle(raw).to_dict()
        chest = d['rooms']['3']['objects'][0]
        self.assertIsNone(chest['item'])
        self.assertIsNone(chest['label'])
        self.assertIsNone(d['plans_room'])

    def test_pursuers(self):
        raw = make_castle()
        raw[0x4F] = 6                               # the player has changed rooms 6 times
        raw[0x70:0x74] = bytes([4, 12, 10, 3])      # two doorways behind
        raw[0x74:0x78] = bytes([5, 7, 9, 0])        # one doorway behind
        raw[0x78:0x7C] = bytes([6, 25, 8, 0])       # caught up, waiting to walk in
        self.assertEqual(Castle(raw).to_dict()['pursuers'], [
            {'at_change': 4, 'delay': 12, 'bullets': 10, 'grenades': 3, 'behind': 2, 'eta': 39},
            {'at_change': 5, 'delay': 7, 'bullets': 9, 'grenades': 0, 'behind': 1, 'eta': 8},
            {'at_change': 6, 'delay': 25, 'bullets': 8, 'grenades': 0, 'behind': 0, 'eta': 0}])

    def test_will_follow_counts_alerted_armed_ss_in_the_room(self):
        raw = make_castle(room=1)
        ss = [0x20, 9, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0, 0x80]
        put_obj(raw, 1, 0, ss)                                      # alerted, armed: follows
        put_obj(raw, 1, 1, ss[:12] + [0])                           # not alerted
        put_obj(raw, 1, 2, ss[:7] + [0] + ss[8:])                   # no bullets
        put_obj(raw, 1, 3, [0x10] + ss[1:])                         # ordinary guard
        put_obj(raw, 2, 0, ss)                                      # another room
        self.assertEqual(Castle(raw).to_dict()['will_follow'], 1)

    def test_will_follow_is_limited_by_free_queue_places(self):
        raw = make_castle(room=1)
        ss = [0x20, 9, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0, 0x80]
        put_obj(raw, 1, 0, ss)
        put_obj(raw, 1, 1, ss)
        raw[0x4F] = 9
        for i in range(3):
            raw[0x70 + 4 * i:0x74 + 4 * i] = bytes([8, 5, 1, 0])
        self.assertEqual(Castle(raw).to_dict()['will_follow'], 1)

    def test_pursuer_count_wraps(self):
        raw = make_castle()
        raw[0x4F] = 1
        raw[0x70:0x74] = bytes([255, 0, 10, 0])
        self.assertEqual(Castle(raw).to_dict()['pursuers'][0]['behind'], 2)

    def test_to_dict_is_json(self):
        d = Castle(make_castle()).to_dict()
        json.dumps(d)
        self.assertEqual(len(d['rooms']), 60)
        for r in d['rooms'].values():
            self.assertEqual(len(r['grid']), 72)
            self.assertTrue(all(isinstance(v, int) for v in r['grid']))
        self.assertEqual(d['floors'][1], [2, 10, 3])

    @unittest.skipUnless(os.path.exists(SAMPLE), 'sample saves are not in the repository')
    def test_real_save(self):
        c = Castle(SAMPLE)
        self.assertEqual((c.room, c.cell), (34, 0x3F))
        self.assertEqual(c.to_dict()['player']['room'], 34)


if __name__ == '__main__':
    unittest.main()
