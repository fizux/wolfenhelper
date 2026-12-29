import unittest

from castlemap import Castle
from live.journal import changes
from tests.util import make_castle, put_obj


def decoded(edit=None):
    raw = make_castle(room=1)
    raw[0x47] = 10
    if edit:
        edit(raw)
    return Castle(raw).to_dict()


class Changes(unittest.TestCase):
    def test_first_state_is_a_summary(self):
        lines = changes({}, decoded())
        self.assertEqual(len(lines), 1)
        self.assertIn('room 1', lines[0])
        self.assertIn('10 bullets', lines[0])

    def test_nothing_changed(self):
        self.assertEqual(changes(decoded(), decoded()), [])

    def test_bullets_and_grenades(self):
        def edit(raw):
            raw[0x47], raw[0x48] = 6, 2
        self.assertEqual(changes(decoded(), decoded(edit)), ['bullets 10 -> 6', 'grenades 0 -> 2'])

    def test_vest_uniform_keys(self):
        def edit(raw):
            raw[0x49], raw[0x4A], raw[0x59] = 1, 1, 0x05
        self.assertEqual(changes(decoded(), decoded(edit)),
                         ['uniform no -> yes', 'vest no -> yes', 'keys - -> 13'])

    def test_room_change(self):
        def edit(raw):
            raw[0x40], raw[0x4F] = 2, 7
        self.assertEqual(changes(decoded(), decoded(edit)), ['room 1 -> 2 (room change 7)'])

    def test_ending(self):
        def edit(raw):
            raw[0x6F] = 0x50
        self.assertEqual(changes(decoded(), decoded(edit)), ['game state 0x00 -> 0x50 (shot dead)'])

    def test_pursuit_queue_ignores_the_countdown(self):
        def a(raw):
            raw[0x4F] = 5
            raw[0x70:0x74] = bytes([4, 20, 7, 3])

        def b(raw):
            raw[0x4F] = 5
            raw[0x70:0x74] = bytes([4, 19, 7, 3])
        self.assertEqual(changes(decoded(), decoded(a)),
                         ['pursuing SS: none -> 1 behind (7 bullets, 3 grenades)'])
        self.assertEqual(changes(decoded(a), decoded(b)), [])

    def test_will_follow(self):
        def edit(raw):
            put_obj(raw, 1, 0, [0x20, 9, 0, 0, 0, 0, 0, 5, 0, 0, 0, 0, 0x80])
        lines = changes(decoded(), decoded(edit))
        self.assertIn('SS here who will follow: 0 -> 1', lines)
        self.assertIn('slot 0: nothing -> ss at row 1 col 1 (5 bullets, 0 grenades, alerted)', lines)

    def test_objects_in_the_room(self):
        def a(raw):
            put_obj(raw, 1, 0, [0x10, 9, 0, 0, 0, 0, 0, 5, 1])
            put_obj(raw, 1, 1, [0x30, 20, 9, 40, 30])

        def b(raw):
            put_obj(raw, 1, 0, [0x40, 17, 0, 0, 0, 0, 0, 5, 1])
            put_obj(raw, 1, 1, [0x30, 20, 9, 34, 0])
        self.assertEqual(changes(decoded(a), decoded(b)), [
            'slot 0: guard -> body at row 2 col 1 (5 bullets, 1 grenades)',
            'slot 1: chest unlocked (bullets x34)',
        ])

    def test_chest_countdown_is_not_logged(self):
        def a(raw):
            put_obj(raw, 1, 1, [0x30, 20, 9, 40, 30])

        def b(raw):
            put_obj(raw, 1, 1, [0x30, 20, 9, 40, 29])
        self.assertEqual(changes(decoded(a), decoded(b)), [])

    def test_objects_are_not_compared_across_rooms(self):
        def edit(raw):
            raw[0x40] = 2
            put_obj(raw, 2, 0, [0x10, 9, 0, 0, 0, 0, 0, 5, 1])
        lines = changes(decoded(), decoded(edit))
        self.assertFalse([x for x in lines if x.startswith('slot')])


if __name__ == '__main__':
    unittest.main()
