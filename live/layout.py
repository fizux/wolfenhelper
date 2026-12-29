"""Where the game keeps its state in memory, and how to turn a memory read into a castle.

Shared by the desktop helper (which finds and reads the memory) and the server (which decodes
it).  Every address is an offset into the game's data segment; see docs/FORMAT.md.
"""

# Constant strings in the data segment, used to find it inside the DOSBox process.
MARKER = b'072684\x00castle\x00vocab\x00wolf.chr\x00'
MARKER_DS = 0x91C6

RECORD = 0x100
ROOM_DS = 0x82       # the room the player is in, live
HEADER_DS = 0x182    # the header record, live
CASTLE_DS = 0x2BD    # the whole castle file; its header and current room are stale copies
CASTLE_LEN = 0x3FF4
SPAN_LEN = 0x4C00    # what the helper reads and sends: DS:0x0000 up to here

# Bytes 0x49-0x4D of rooms 1-60 (west, east, north, south, stairs).  The game never changes
# them and they are the same in every castle, so they tell a real castle from stray bytes.
_EXITS = bytes.fromhex(
    '00000000020000050001000006000000000700000006080200050700030006000a04000009000500'
    '080a000022090000070000001000000000110000000e0000240d0013000000001400000000150b00'
    '0000160c0000001700000000180e000000190f0000161a1000151700110016180012001719001300'
    '1800001400001b1f15001a1c2000001b1d2100001c1e2200001d000000000020001a001f00001b00'
    '0000001c000023001d092200000000002528000d240000000000272a000026002b00000029002400'
    '282a000000290000260000002f2700002d3000002c2e0000002d2f0000002e00332b000031002c00'
    '303200003a31330000003200002f0000353700003400380000007f39000000003a340000003b3500'
    '00003c36000000003731003c0038003b00003900'
)
EXITS = {n: _EXITS[(n - 1) * 5:n * 5] for n in range(1, 61)}


def find_bases(buf, addr=0):
    """Data-segment addresses implied by each MARKER in `buf`, which starts at address `addr`."""
    bases, i = [], buf.find(MARKER)
    while i >= 0:
        if addr + i >= MARKER_DS:
            bases.append(addr + i - MARKER_DS)
        i = buf.find(MARKER, i + 1)
    return bases


def valid_castle(castle):
    """True if `castle` carries the fixed exit table in all 60 rooms."""
    if len(castle) < 61 * RECORD:
        return False
    return all(castle[n * RECORD + 0x49:n * RECORD + 0x4E] == ex for n, ex in EXITS.items())


def valid_span(span):
    return len(span) == SPAN_LEN and valid_castle(span[CASTLE_DS:CASTLE_DS + CASTLE_LEN])


def virtual_castle(span):
    """The castle as it is right now: the stored castle with the live header and room laid over it."""
    castle = bytearray(span[CASTLE_DS:CASTLE_DS + CASTLE_LEN])
    castle[:RECORD] = span[HEADER_DS:HEADER_DS + RECORD]
    room = castle[0x40]
    if 1 <= room <= 60:
        castle[room * RECORD:(room + 1) * RECORD] = span[ROOM_DS:ROOM_DS + RECORD]
    return bytes(castle)


def span_from_save(save):
    """A memory span that holds the saved game `save` (for tests, and to replay a save)."""
    span = bytearray(SPAN_LEN)
    save = bytes(save[:CASTLE_LEN]).ljust(CASTLE_LEN, b'\0')
    span[CASTLE_DS:CASTLE_DS + CASTLE_LEN] = save
    span[HEADER_DS:HEADER_DS + RECORD] = save[:RECORD]
    room = save[0x40]
    if 1 <= room <= 60:
        span[ROOM_DS:ROOM_DS + RECORD] = save[room * RECORD:(room + 1) * RECORD]
    return bytes(span)
