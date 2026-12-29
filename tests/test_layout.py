import glob
import os
import unittest

from castlemap import Castle
from tests.util import ROOT, SAMPLE, make_castle

SAVES = glob.glob(os.path.join(ROOT, 'samples', 'CASTLE_files', '*.CASTLE'))
BACKUP = os.path.join(ROOT, 'samples', 'cw', 'BACKUP')


class Exits(unittest.TestCase):
    def test_exits_match_grid_rule(self):
        from live.layout import EXITS
        self.assertEqual(sorted(EXITS), list(range(1, 61)))
        for n, ex in EXITS.items():
            self.assertEqual(len(ex), 5)
            if ex[1] not in (0, 0x7F):
                self.assertEqual(ex[1], n + 1)
        self.assertEqual(EXITS[54][1], 0x7F)
        self.assertEqual({n for n, ex in EXITS.items() if ex[4]}, {1, 2, 9, 13, 34, 36, 49, 58})

    @unittest.skipUnless(SAVES and os.path.exists(BACKUP), 'sample saves are not in the repository')
    def test_exits_match_samples(self):
        from live.layout import valid_castle
        for path in SAVES + [BACKUP]:
            with open(path, 'rb') as f:
                self.assertTrue(valid_castle(f.read()), path)


class FindBases(unittest.TestCase):
    def test_find_bases(self):
        from live.layout import MARKER, MARKER_DS, find_bases
        buf = bytearray(0xA000)
        buf[0x9300:0x9300 + len(MARKER)] = MARKER
        self.assertEqual(find_bases(bytes(buf), 0x1000), [0x1000 + 0x9300 - MARKER_DS])

    def test_two_markers(self):
        from live.layout import MARKER, find_bases
        buf = bytearray(0xA000)
        for off in (0x9200, 0x9800):
            buf[off:off + len(MARKER)] = MARKER
        self.assertEqual(len(find_bases(bytes(buf))), 2)

    def test_marker_too_low_for_a_data_segment(self):
        from live.layout import MARKER, find_bases
        self.assertEqual(find_bases(bytes(5) + MARKER + bytes(100)), [])

    def test_no_marker(self):
        from live.layout import find_bases
        self.assertEqual(find_bases(bytes(1000)), [])


class Spans(unittest.TestCase):
    def test_valid_span(self):
        from live.layout import SPAN_LEN, span_from_save, valid_span
        span = span_from_save(make_castle())
        self.assertEqual(len(span), SPAN_LEN)
        self.assertTrue(valid_span(span))
        self.assertFalse(valid_span(bytes(SPAN_LEN)))
        self.assertFalse(valid_span(span[:-1]))

    def test_span_from_short_save_is_full_length_and_invalid(self):
        from live.layout import SPAN_LEN, span_from_save, valid_span
        span = span_from_save(bytes(300))
        self.assertEqual(len(span), SPAN_LEN)
        self.assertFalse(valid_span(span))

    def test_valid_castle_rejects_short_and_altered(self):
        from live.layout import valid_castle
        good = make_castle()
        self.assertTrue(valid_castle(good))
        self.assertFalse(valid_castle(good[:60 * 0x100]))
        good[17 * 0x100 + 0x4B] ^= 1
        self.assertFalse(valid_castle(good))

    def test_virtual_castle_uses_live_records(self):
        from live.layout import CASTLE_DS, HEADER_DS, RECORD, ROOM_DS, span_from_save, virtual_castle
        span = bytearray(span_from_save(make_castle(room=5, cell=0x21)))
        span[HEADER_DS + 0x43] = 0x22
        span[ROOM_DS + 0x80] = 0x10
        castle = virtual_castle(bytes(span))
        self.assertEqual(castle[0x43], 0x22)
        self.assertEqual(castle[5 * RECORD + 0x80], 0x10)
        self.assertEqual(span[CASTLE_DS + 5 * RECORD + 0x80], 0)
        self.assertEqual(castle[6 * RECORD + 0x80], 0)

    def test_virtual_castle_room_out_of_range(self):
        from live.layout import CASTLE_DS, CASTLE_LEN, HEADER_DS, RECORD, ROOM_DS, span_from_save, virtual_castle
        for room in (0, 61, 200):
            span = bytearray(span_from_save(make_castle(room=5)))
            span[HEADER_DS + 0x40] = room
            span[ROOM_DS:ROOM_DS + RECORD] = b'\xAA' * RECORD
            castle = virtual_castle(bytes(span))
            self.assertEqual(castle[RECORD:61 * RECORD],
                             bytes(span[CASTLE_DS + RECORD:CASTLE_DS + 61 * RECORD]))
            self.assertEqual(len(castle), CASTLE_LEN)
            self.assertEqual(Castle(castle).to_dict()['player']['room'], room)

    @unittest.skipUnless(os.path.exists(SAMPLE), 'sample saves are not in the repository')
    def test_round_trip(self):
        from live.layout import RECORD, span_from_save, virtual_castle
        with open(SAMPLE, 'rb') as f:
            save = f.read()
        self.assertEqual(virtual_castle(span_from_save(save))[:61 * RECORD], save[:61 * RECORD])


if __name__ == '__main__':
    unittest.main()
