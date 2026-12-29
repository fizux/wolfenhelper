"""Test helpers: synthetic castles, so the tests need none of the game's files."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, 'samples', 'CASTLE_files', 'Save Right After Screenshot.CASTLE')


def make_castle(room=5, cell=0x21):
    """An empty castle: no walls or objects, the real exit table, the player in `room`."""
    c = bytearray(0x3FF4)
    try:
        from live.layout import EXITS
    except ImportError:
        EXITS = {}
    for n, ex in EXITS.items():
        c[n * 0x100 + 0x49:n * 0x100 + 0x4E] = ex
    c[0x40], c[0x43] = room, cell
    return c


def put_obj(castle, room, slot, raw):
    raw = bytes(raw) + bytes(16 - len(raw))
    off = room * 0x100 + 0x80 + 16 * slot
    castle[off:off + 16] = raw
