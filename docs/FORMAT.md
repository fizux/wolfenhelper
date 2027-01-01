# Castle Wolfenstein (DOS) — `CASTLE` file format

Worked out from saved games and from a disassembly of `CW.EXE` (83,840 bytes, built with
"MS-C V 1.04"). **Confirmed** = read out of the code. **Observed** = inferred from save files only.
Addresses like `0x10C4` are offsets into the load image (file offset − 0x200); the data segment
starts at image `0xA270`.

## Files

| File | What it is |
|---|---|
| `CASTLE` | The saved game: 0x3FF4 bytes = 64 records of 0x100 bytes, less 12. Record 0 is the header, records 1–60 are rooms, 61–63 are leftovers. |
| `SEKTOR` | 63 room templates in the same record layout. A new castle deals these out to the 60 rooms. |
| `BACKUP` | The castle as generated, written when a new castle is made. |

In memory the whole file sits at `DS:0x2BD`, the header is copied to `DS:0x182`, and the room the
player is in is copied to `DS:0x82` (routine `0xEC8`). So code that reads `[0xCB]` is reading
room byte 0x49, and `[0x1C9]` is header byte 0x47.

## Header (record 0)

Every byte the game reads or writes is listed; the rest are never touched by the code.

| Offset | Meaning | |
|---|---|---|
| 0x00–0x3F | leftover wall grid of template 0; never used | confirmed |
| 0x40 | room the player is in | confirmed |
| 0x41 | direction the player is moving (0 = standing) | confirmed |
| 0x42 | direction the gun is aimed (0 = holstered) | confirmed |
| 0x43 | player position, as a cell index (row×8 + col) | confirmed |
| 0x44, 0x45 | player screen x, y | confirmed |
| 0x46 | animation step counter | confirmed |
| 0x47 | bullets (max 10) | confirmed |
| 0x48 | grenades (max 3) | confirmed |
| 0x49 | wearing a uniform | confirmed |
| 0x4A | wearing a bulletproof vest | confirmed |
| 0x4B | **aim**: a shot hits when a random byte is ≤ this. Set to a random value ≥ 0x80 with each new castle; food adds 1, alcohol cuts it to ¾. | confirmed |
| 0x4C | short countdown after firing | confirmed |
| 0x4D | trail clock (see 0x80) | confirmed |
| 0x4F | count of room changes | confirmed |
| 0x51 | seconds left on the current action (search, unlock, take) | confirmed |
| 0x52 | object slot being acted on | confirmed |
| 0x53–0x57 | grenade in flight: cell, direction / fuse, screen x, y, and the room it is in (it can pass into the next room) | confirmed |
| 0x58 | room number, written on entry and never read | confirmed |
| 0x59 | **keys held, one bit per key (8 keys)** | confirmed |
| 0x5A | cell where the player entered the room; pursuers appear here | confirmed |
| 0x6C | number of times the war plans have been taken (non-zero = holding them) | confirmed |
| 0x6D | rank score; rank = score >> 5 (Private … Field Marshal) | confirmed |
| 0x6F | game state: 0 playing, 1 castle just generated, 0x40 caught, 0x50 shot dead, 0x60 blown up, 0xFF escaped | confirmed |
| 0x70–0x7F | **pursuit queue**: four 4-byte entries for SS men following the player between rooms — the room-change count they have reached, ticks until their next move, bullets, grenades (see *Pursuit*) | confirmed |
| 0x80–0xC7 | **the player's trail** in the current room, one byte per cell holding the trail clock when the player last stood there. Alerted guards walk toward the freshest stamp. Cleared on every room change. | confirmed |
| 0xC0 + room | order in which rooms were entered (overlaps the tail of the trail area for low room numbers) | confirmed |

## Room record

| Offset | Meaning | |
|---|---|---|
| 0x00–0x47 | 9 rows × 8 columns of cells, index = row×8 + col. Bits: 1 left wall, 2 right, 4 top, 8 bottom, 0x10 stairs. | confirmed |
| 0x49 | room to the **west** (0 = none) | confirmed |
| 0x4A | room to the **east**; 0x7F = the escape exit (room 54) | confirmed |
| 0x4B | room to the **north** | confirmed |
| 0x4C | room to the **south** | confirmed |
| 0x4D | room the **stairs** lead to | confirmed |
| 0x4E | visit counter | confirmed |
| 0x50 | `SEKTOR` template this room was built from | confirmed |
| 0x48, 0x4F, 0x51–0x7F | **junk the game never reads.** Templates 5–10 carry leftovers from the Apple II original here: 6502 machine code and, in template 9, the Apple DOS command table (`…INT BSAVE BLOAD BRUN VERIFY`). `SEKTOR` is literally a copy of Apple disk sectors. | confirmed |
| 0x80–0xFF | eight 16-byte object slots | |

**Sealing.** Rooms are stored with every opening and staircase their template has. On entry
(routine `0x10C4`) the game walls up each whole side that has no neighbour and removes the stairs
if 0x4D is 0. Apply the same rule to draw an unvisited room correctly.

**Layout.** Floors are plain grids, numbered left to right, bottom row first: room 1 | 2–10
(3 wide) | 11–35 (5 wide) | 36–51 (4 wide) | 52–60 (3 wide). East is always room+1 and north is
room+width where a link exists. The link table is the same in every castle.

## Object slots

Byte 0 is the type, byte 1 the position as a cell index (row = (b & 0x78) >> 3, col = b & 7 —
confirmed, routine `0x109E`).

| Type | Fields |
|---|---|
| 0x10 guard, 0x20 SS, 0x40 body | A standing guard is two cells tall: he fills his cell and the one below. A body fills one cell — when a guard dies his position moves down a row to the floor cell. · 1 current cell · 2 direction of travel · 4, 5 the two cells the guard patrols between (the game picks the longest straight run from where he stands, routine `0x2B9C`) · 6 has a vest · 7 bullets · 8 grenades · 9 keys carried (bit mask) · 3 direction he is aiming · 10 tick counter (he acts on every other tick) · 11 the door he is working: low nibble = the door's slot, high nibble = stage (open it, walk through, shut it) · 12 flags: 0x80 alerted (he hunts you along your trail; an SS man will also follow you out of the room — an ordinary guard never does), 0x10 held up at gunpoint, 0x08 SS man has been hit once · 13, 14 screen x, y (x = col×4 + 6, y = row×2 + 3). Searching swaps your bullets for his if he has more, takes one grenade, and ORs his keys into header 0x59. |
| 0x30 chest (one cell) | 2 contents (below; 0 = empty) · 3 quantity · 4 seconds to unlock (0 = unlocked) · 5 0xFF while being emptied |
| 0x50 door | 2 key bits still needed · 3 shut flag (0 = open) · 4 original key bits. Keys open it only if you hold **every** bit; each shot at the lock knocks out a random selection of bits. It spans two rows (the cell and the cell below). |
| 0x70 spare guard | A complete guard record (position, direction, patrol cells, screen position) with a type no code path handles — every switch on the type covers only 0x00–0x50. One sits in slot 4 of every template. It is never drawn, moved or converted, so it has no effect on play. |

**New castle (routines `0x4426`–`0x47A3`).** Rooms 1–60 are each swapped with a random other record
(1–62), every byte except the exit table 0x49–0x4D. Guards get random bullets (0–10), keys and
grenades (0, 1 or 2); every second guard may become SS with a chance that rises with rank. Chest
contents cycle through the item list so the war plans appear exactly once, with random quantity
and lock time. Guards in rooms 2–10 are then moved into free slots of rooms 52–60, which thins the
second floor and packs the top one. In room 1 any SS are demoted to ordinary guards.

Chest contents and the seconds needed to take them (tables at `DS:0x961E` and `DS:0x963E`):

| # | Item | s | # | Item | s |
|---|---|---|---|---|---|
| 1, 9 | bullets | 3 | 6 | schnapps | 18 |
| 2, 10 | grenades | 3 | 7 | bratwurst | 22 |
| 3, 11 | uniform | 10 | 8 | sauerkraut | 24 |
| 4, 12 | bulletproof vest | 7 | 13 | liebfraumilch | 15 |
| 5 | medals | 2 | 14 | cannonballs | 50 |
| 15 | **war plans** | 2 | | | |

Taking bullets from a chest (`0x3B9D`) adds them to yours: you are topped up to 10 and the chest
keeps the rest, or, if it holds less than you are missing, you get all of them and it is left
empty. (Searching a guard is different: his bullets *replace* yours, and only if he has more.)
Grenades (`0x3C33`) come out one at a time, and not at all once you hold 3.

## Movement, bodies and pursuit

All of this is read from the code (routines `0x274D`, `0x4931`, `0x4A1D`, `0x4AAE`, `0x4BD2`,
`0x4C57`, `0x4CB5`, `0x4FF4`, `0x2DF9`).

**Occupancy.** A table at `DS:0x4AF1`, one byte per cell, holds the slot number of whatever stands
there (not saved; rebuilt when a room is drawn). Guards, SS, chests, shut doors and **bodies** all
claim cells. A guard may step only into a cell where both the target and the cell below it are free,
so nothing in the room — guard or SS — can walk through a body, and a body lying in a corridor
seals it for as long as you stay.

**Ordinary guards never leave their room.** When you walk out, an alerted guard within five cells
only shouts.

**SS follow.** When you leave a room, every SS man who is alerted and still has bullets is lifted
out of the room and put in the pursuit queue (header 0x70, four places; a fifth stays behind).
Where he was standing and what was in his way do not matter — which is why a body that held him
back in the room does not stop him once you are gone. The queue entry records:

1. the room-change count at that moment (header 0x4F),
2. a delay of twice his distance from you, in game ticks,
3. his bullets and grenades.

So an SS man is not in the queue while you are still in his room: the ones who will follow are
the alerted SS in the room with bullets left, up to the number of free places.

He does not know which rooms you went through; he counts doorways. Each time his delay runs out
he advances one room change and, if he is still behind, restarts the delay at 25 for the next one.
The delay is tested before it is decremented, so a delay of *n* lasts *n* + 1 ticks: he arrives
`delay + 1 + 26 × (doorways behind − 1)` ticks from now, where doorways behind is header 0x4F
minus his count.
When his count catches up with yours he walks in **at the cell where you entered** (header 0x5A)
as a fresh SS man with his saved bullets and grenades, already alerted, with a new random set of
keys. So hopping back and forth through a doorway costs him 26 ticks per hop, however short the
hop was — that is the window in which he seems confused.

He cannot enter while you stand on the entry cell or directly above or below it, or while that
cell or the one below is occupied, or while all eight object slots are in use. The game retries
every tick.

**Guards are moved off the doorway.** When you enter a room, any guard standing on your entry cell
(or just above or below it) is moved to a random free cell.

**Patrols in empty rooms.** The game counts how many rooms in a row you have entered that held no
living guard (bodies do not count). Once that count passes four, every tick has a small and growing
chance of a new SS man — 10 bullets, 3 grenades — walking in at your entry cell. The count resets
when he appears or when you enter a room with a living guard.

Play-tested 2026-12-28 (screen recording plus a save): standing for about 100 s in the third
guard-free room in a row produced nothing; after one room with a living guard and then six
guard-free entries, an SS man walked in at the entry cell about 9 s into the sixth room. The save
shows him as type 0x20 with 10 bullets, 3 grenades and the alerted flag set. He said phrase W as
he came in.

**New castle, room 1.** Any SS in the first room are demoted to ordinary guards.

## Rules of play

Read from the code; routine addresses in brackets.

**Being seen (`0x213A`, `0x4DDE`).** Guards do nothing about you until you first move or draw
your gun after entering a room. Each tick a guard looks along the direction he faces and along one
other direction chosen at random. If the line reaches you he is alerted, and so is every other
guard and SS man in the room, with a shout. **In uniform, an ordinary guard who is not already
alerted does not look at all. SS always look.** An alerted guard needs one tick to turn his aim on
you and fires on the next.

**What else raises the alarm.** Firing your gun (`0x43CB`); a grenade going off (`0x43DF`);
trying to search a guard who is not held up (`0x4D91`); taking your gun off a guard you were
holding up (`0x43F3`). In every case the whole room is alerted at once.

**Holding up (`0x2415`, `0x2F40`).** A guard who walks into you while your gun points at him puts
his hands up and freezes. While he is held up you can search him — SS included. Holster the gun or
aim elsewhere and he drops his hands and the room is alerted.

**Searching (`0x34DB`, `0x3566`).** Six seconds. You swap bullet counts if he has more, take one
grenade if you have fewer than three, and gain his keys. If he is an SS man with a vest and you
have none you are told so; pressing U instead of the space bar spends ten seconds taking it. **Taking the
vest turns him into an ordinary guard.**

**Being caught (`0x2470`).** Any alerted guard, or any SS man alerted or not, who walks into you
when you are not holding him up catches you.

**Being shot (`0x4E59`).** You are two cells tall. A bullet that reaches your upper cell kills
1 time in 8 whether or not you wear a vest. A bullet that reaches your lower cell kills 1 time in
4 without a vest and 1 time in 256 with one.

**Your bullets (`0x7C03`, `0x4FF4`, `0x50F8`).** A shot lands when a random byte is at or below your
aim value (header 0x4B). An ordinary guard dies from one hit and leaves a body. An SS man dies from
a hit only about 1 time in 8; otherwise nothing happens to him.

**Grenades (`0x55FC`, `0x5713`, `0x58A7`).**
- A guard or SS man in the blast cell is erased outright: no body, nothing to search.
- The four walls of the blast cell are removed, along with the matching sides of the neighbouring
  cells. The room's outer walls are never removed. The change is saved with the room.
- If you are in the blast cell (or it is your lower cell) you are blown up. If you are next to it
  you survive but **lose your uniform and your vest**.

**Shooting chests (`0x3E09`).**
- Locked chest, bullet: the unlock time is ANDed with a random byte, so it can only fall; at zero
  the chest opens. A locked chest never explodes from a bullet.
- Unlocked chest, bullet: bullets explode 1 time in 2, cannonballs 3 in 4, grenades always. Anything
  else just loses one item per shot until the chest is empty.
- Any chest, grenade: bullets, grenades and cannonballs explode; anything else is destroyed.
- An explosion blows you up wherever you are standing.

**Chest items (`0x3B32`).** Bratwurst and sauerkraut add 1 to your aim whichever way they taste.
Schnapps and liebfraumilch cut your aim to three quarters. Cannonballs are too heavy to lift.
**Medals do nothing at all**: their handler is the empty one, and nothing counts them.

**How a game ends (`0xFE3`, `0x8F4`, `0xD34`).**

| Ending | Rank score | Next castle |
|---|---|---|
| Escaped without the plans | +16 | a new castle is generated |
| Escaped with the plans | +32 | a new castle is generated |
| Caught, or shot dead | −1 | Private: the same castle as you left it, from room 1. Corporal and up: the castle restored from `BACKUP`, as it was first generated. |
| Blown up | −1 | **a new castle is generated** |

Every restart, same castle or not, runs the player reset (`0x47A3`): room 1, 10 bullets, no
grenades, no uniform, no vest, no keys, a fresh random aim, the pursuit queue emptied, and any SS
in room 1 demoted to ordinary guards. A Private's castle is otherwise untouched: bodies stay
bodies and opened chests stay open.

The score is held between 16 and 240; every 32 points is a rank.

**Speed.** Nothing is paced by the clock. Every pause is a counted empty loop (`0x4910`), and the
"seconds" on chests and searches are passes of the main loop (one per turn of guard movement), so
everything scales with processor speed. The timer chip is programmed only to pitch the speaker.
The one thing the game reads from the clock is the low byte of the BIOS tick count, as a source
of randomness (`0x3A1`).

**Measured (2026-12-28).** In DOSBox 0.74-3 at 160 cycles, a chest set to 250 "seconds" took 98 s
by stopwatch (twice), and one set to 64 took 25 s: about **0.39 s per count** at that setting.
The display shows the stored value first, then counts down.

**Moving and acting (`0x7341` main loop, `0x66AC`).** You are two cells tall. You are stopped by
walls, shut doors, intact chests, guards and SS. **You walk straight over bodies**, and so do
bullets — bodies block only guards. The space bar acts on whatever is in your own cells, or
failing that on whatever your gun points at. Moving, re-aiming or firing cancels an action in
progress.

**Checked against the screen (2026-12-28).** A DOSBox screenshot of room 34 and a save taken
seconds later agree with this document on every wall segment, both exits, the stairs, the chest
cell, the door (a vertical bar in the middle of its cell, two rows tall) and the player (the
cell is the head; the body fills the row below). The two guards had each walked on a cell or so
along their patrol lines between the screenshot and the save.
The chest decodes as contents 0, and it was indeed empty when opened; an unopened empty chest
is drawn closed like any other.

**Matches the author's play memory (2026-12-28).** Three rules read from the code agree with how
the game was remembered from the 1980s: a Private who is caught restarts in room 1 of the same
castle with dead guards and opened chests as he left them; an SS man whose vest is taken behaves
as an ordinary guard; and surviving your own grenade at close range costs you uniform and vest.

## Reading a running game

The game writes `CASTLE` only when play is left — Esc ("Saving the game") or the end of a game —
and when a castle is generated (every caller of the save routine `0xDE8`). Nothing is written
on a room change, so the current state exists only in memory. The live map (`live/`) reads it
from the DOSBox process:

| Data segment offset | What is there |
|---|---|
| `0x82` | the record of the room the player is in — **live** |
| `0x182` | the header record — **live** |
| `0x2BD` | the whole castle file (0x3FF4 bytes). Its header and its copy of the current room are stale; they are written back when the player changes rooms. |
| `0x4AF1` | the occupancy table (72 bytes) |
| `0x91C6` | the constant strings `072684`, `castle`, `vocab`, `wolf.chr`, each NUL-terminated — a marker for finding the data segment |

So the castle "as of now" is the block at `0x2BD` with record 0 replaced by `0x182` and the
current room's record replaced by `0x82`. A real castle is recognised by bytes 0x49–0x4D of
rooms 1–60, which are the same in every castle.

While a chest is being unlocked its own field 4 counts down (`0x390C`), so the number on the
screen is the number in the room record.

## The other files

| File | Format |
|---|---|
| `TITLEPIX`, `ESCPIX1`, `ESCPIX2` | Raw CGA 320×200 four-colour screens, 16,384 bytes: even lines at offset 0, odd lines at 0x2000. `ESCPIX1` is shown when you escape **with** the plans (the briefcase is on his knee), `ESCPIX2` without (`0x41FE`). `re/cgapix.py` converts them to PNG. |
| `WOLF.CHR` | 128 tiles of 8×8 one-bit pixels: the guards, chests, walls and so on, installed as the upper half of the BIOS graphics character set and drawn as text. |
| `VOCAB` | The speech: 12 phrases as speaker flip intervals. `re/vocab.py` lists them and writes WAV files. |
| `DEMOFILE` | A castle file used by the demo. |
| `DEMODATA` | 5,000 bytes: 500 wait counts, 500 keystrokes (0xFF ends the demo), then 4,000 bytes that replace the clock as the randomness source, so the demo replays identically (`0x12DD`, `0x6157`). |
| `DEMOMESG`, `PRESSER` | Block-letter banners, 32 bytes per row, each nibble one block: "LOADING DEMO" and "PRESS ENTER TO BEGIN". |
| `CTRLS` | 48 bytes of keyboard / joystick settings. |

**Template numbers.** After `SEKTOR` is read, the game writes each record's own number into its
byte 0x50 (`0x11BA`); that stamp then travels with the record through the shuffle.

**Speech (`0x71E1`).** Each phrase is queued by a letter. Before it, the game queues which object
slot is speaking; that picks one of five playback delays (table at `DS:0x9E9A`), so different
guards have differently pitched voices. A record is: the file offset of the next record's id
(0 ends the chain), the id (the letter with its top bit set), then run lengths — wait about
(n+2)/2 delay loops and flip the speaker; 0xFE waits without flipping; 0xFF ends the phrase.

The voice is queued as a byte 0x81–0x84, so only entries 1–4 of the table are used: delays 11, 13,
15, 17 on a PC (entry 0, also 15, is never selected). On a PCjr (model byte 0xFD at `F000:FFFE`,
checked at `0x1504`) a second table at `DS:0x9E94` is used instead: 2, 3, 4, 5. Counting the
routine's instructions on an 8088 gives about `17 × delay + 45` clocks per delay loop and about
130 per run, which makes the phrases 0.4–0.8 s long. `re/vocab.py` also writes a `voice5` file:
not a voice of the game, just a slower rendering (delay 25) for listening.

The words are identified by ear from the WAV files, not from the code; blanks are not yet identified.

| Letter | Probably says | When it plays |
|---|---|---|
| H | "Halt!" | a guard sees you and raises the alarm |
| A | "Achtung!" | a guard you were holding up is released |
| K |  | a guard puts his hands up |
| F |  | a guard fires while other guards are in the room |
| C |  | an alerted guard within five cells as you leave the room; also in the caught ending |
| P |  | an SS man sets off after you as you leave |
| S |  | a pursuing SS man walks in |
| W | "Was ist los?" | a patrolling SS man walks in; you try to search a guard who is not held up; an SS man survives a hit |
| D |  | you are caught; you are shot dead |
| U | "Auf Wiedersehen" | the caught ending |
| E, Y | wordless cries | the two death cries of a guard |
