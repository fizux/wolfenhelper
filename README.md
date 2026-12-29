# wolfenhelper
https://github.com/fizux/wolfenhelper <br>
Assistant for classic Castle Wolfenstein (1981-1984).

## tl;dr:

python3 + tkinter based assistant with some optional light "adjustments" to the save game file.

Version 0.1<br>
Initial commit, we got a long way to go.  Please feel free to help.

run with:<br>
`python3 wolfenhelper.py`

The first run asks for your `CASTLE` save file and remembers it in `~/.wolfenhelper.json`.
Change it later with File > Set Save Game Location, or pass a path:
`python3 wolfenhelper.py /path/to/CASTLE`

## castlemap.py (2026)

Headless reader for the `CASTLE` save: prints every room's exits, chests (contents and lock time),
doors (which keys they need), guards and what they carry, and can draw all five floors.

`python3 castlemap.py /path/to/CASTLE --png map.png` (drawing needs Pillow)

The file format, as recovered from the game executable, is written up in `docs/FORMAT.md`.
`re/exe.py` is the small disassembly helper used for that (needs capstone).
`re/cgapix.py` turns the title and escape pictures into PNGs, and `re/vocab.py` writes the
game's speech out as WAV files.

## Live map (2026)

A map that follows the game while you play: open it in a browser tab beside DOSBox, or on any
other machine on your network. It shows the room you are in with the guards moving, chest
timers counting down, all five floors, what you carry, and any SS men on your trail. A switch
on the page chooses between showing everything the game knows and showing only what you have
seen (visited rooms, unlocked chests, no guard loot).

It has two parts, both plain Python with no packages to install:

1. **The server** draws the page. Run it anywhere on your network:
   - with Docker: `docker compose up -d --build`
   - or directly: `python live/server.py`

   Then open `http://<that machine>:8765/`.

   The server also writes a line to its output each time something in the live game changes —
   a room change, bullets, a guard shot, a chest opened, an SS man joining the pursuit — so a
   session can be read back afterwards (`docker compose logs live`).
2. **The helper** runs on the Windows PC where DOSBox is playing the game:

   `python live\helper.py --server http://<server address>:8765`

   Start it before or after the game. It finds the game inside the DOSBox process and sends a
   copy of its memory to the server a few times a second. It only ever **reads** memory — it
   cannot change your game, and it needs no administrator rights.

If the server is reachable by other people, set `WOLF_TOKEN` for the server (in a `.env` file
beside `docker-compose.yml`, or in the environment) and give the helper the same value with
`--token`.

Other options:
- `python live/server.py --file /path/to/CASTLE` shows a saved game instead, with no helper.
- `python live/helper.py --server ... --from-save /path/to/CASTLE` sends a saved game through
  the helper, to try everything out without DOSBox.
- `--dump FILE` makes the helper write its first memory snapshot to a file, for troubleshooting.
- `--process NAME` if your DOSBox program is not called `dosbox.exe`.

Tests: `python3 -m unittest discover -s tests` (and `node tests/test_filter.js` for the page's
reveal filter).

## dosbox / dosbox-x sample config
in dosbox_settings/ :<br>
- dosbox.conf goes in my home directory and mounts the dosbox directory as c: in DOS
- CW.BAT goes in the dosbox directory and sets CPU cycles to 160 before running cw.exe
(otherwise the game is essentially unplayable)


## Basic game controls:
<br>
<b>Movement</b>: use these keys for directional movement.<br>
Q W E<br>
A S D<br>
Z X C<br>

S = stop.

<b>Aiming</b>: use these keys to aim your weapon.<br>
I O P<br>
K L ;<br>
, . /

L = fire bullet.<br>
T = toss grenade (in direction of pistol).<br>
H = holster pistol.<br>

\<space> = all purpose action button.<br>
   (open chest, try to open door with keys, search body or held-up guard)<br>
\<enter> = show inventory.<br>
ESC = return to menu screen; also saves current state in CASTLE file.<br>
U = Use (grab stuff from chests).<br>

Movement and Aiming keys can be reversed with Ctrl-R in the menu.

