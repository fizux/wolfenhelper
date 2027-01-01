"""Decode the speech in VOCAB and write each phrase as a WAV file.

VOCAB is a chain of records: a 2-byte file offset of the next record's id (0 ends the
chain), a 1-byte phrase id (the letter the game queues, with the top bit set), then the sound as
run lengths: each byte n means "wait about (n+2)/2 delay loops, then flip the speaker". 0xFE waits
without flipping and 0xFF ends the phrase. Playback (routine 0x71E1) is a busy loop, so the pitch
depends on processor speed; the timing here models a 4.77 MHz 8088.

    vocab.py VOCAB            # list phrases
    vocab.py VOCAB outdir     # also write <id>-voice<n>.wav

voice0-4 use the five delays of the PC table with a simple timing estimate.  voice5 is not a
voice the game has: it is a slower rendering for listening (delay 25, about 1.4 times as long as
the slowest real voice), timed with a closer model of the 8088: see render_8088().
"""
import struct
import sys
import wave

VOICE_DELAY = [15, 11, 13, 15, 17]                # table at DS:0x9E9A: one delay per speaker, chosen by object slot
RATE = 22050
CLOCK = 4_772_727
SLOW_VOICE, SLOW_DELAY = 5, 25                    # the extra, slower file (not a delay the game uses)


def records(data):
    """Yield (phrase id, run bytes). A record's id sits at P, its sound at P+1, and the word at P-2
    is the file offset of the next record's id; the chain ends at a zero word."""
    p = 2
    while True:
        nxt = struct.unpack_from('<H', data, p - 2)[0]
        stop = (nxt - 2) if nxt else len(data)
        body = data[p + 1:stop]
        end = body.find(b'\xff')
        yield data[p], body[:end if end >= 0 else len(body)]
        if not nxt or nxt + 2 > len(data) or struct.unpack_from('<H', data, nxt)[0] == 0:
            break
        p = nxt


def render(runs, delay):
    """Return 8-bit unsigned samples for one phrase at one voice delay."""
    t_loop = 17 / 4_772_727                      # LOOP instruction taken: 17 clocks
    t_over = 70 / 4_772_727                      # rest of the per-step code, roughly
    out, level = bytearray(), 0
    for n in runs:
        dur = ((n + 2) >> 1) * (delay * t_loop + t_over)
        out += bytes([200 if level else 56]) * max(1, round(dur * RATE))
        if n != 0xFE:
            level ^= 1
    return bytes(out)


def render_8088(runs, delay):
    """Like render(), timed from the instructions of routine 0x71E1 on a real 8088.

    The published clock counts assume the next instruction is already fetched; the 8088 has an
    8-bit bus and needs 4 clocks for every code byte, so short instructions cost their length.
    Counted that way:
      each wait step   mov bx,cx (8) + mov cx,[9E90] (24) + delay x loop (17, last one 5)
                       + mov cx,bx (8) + loop (17)                     = 17 x delay + 45
      each run         fetching the byte, halving it, the two tests, reading and writing port
                       0x61 and the jump back                           = about 130
    and the memory refresh steals 4 clocks in every 72.  These are estimates, not measurements."""
    refresh = 72 / 68
    step = (17 * delay + 45) * refresh / CLOCK
    per_run = 130 * refresh / CLOCK
    out, level, t = bytearray(), 0, 0.0
    for n in runs:
        t += ((n + 2) >> 1) * step + per_run
        want = round(t * RATE) - len(out)            # carry the rounding so errors do not add up
        out += bytes([200 if level else 56]) * max(0, want)
        if n != 0xFE:
            level ^= 1
    return bytes(out)


def main():
    data = open(sys.argv[1], 'rb').read()
    outdir = sys.argv[2] if len(sys.argv) > 2 else None
    for pid, runs in records(data):
        secs = len(render(runs, VOICE_DELAY[2])) / RATE
        print('id %02X %r  %5d runs  ~%.2f s' % (pid, chr(pid & 0x7F), len(runs), secs))
        if outdir:
            for v, d in enumerate(VOICE_DELAY):
                with wave.open('%s/%s-voice%d.wav' % (outdir, chr(pid & 0x7F), v), 'wb') as w:
                    w.setnchannels(1); w.setsampwidth(1); w.setframerate(RATE)
                    w.writeframes(render(runs, d))
            with wave.open('%s/%s-voice%d.wav' % (outdir, chr(pid & 0x7F), SLOW_VOICE), 'wb') as w:
                w.setnchannels(1); w.setsampwidth(1); w.setframerate(RATE)
                w.writeframes(render_8088(runs, SLOW_DELAY))


if __name__ == '__main__':
    main()
