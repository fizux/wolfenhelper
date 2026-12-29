# Live map beside DOSBox — design

**Written 2026-12-29.** Status: draft for Chris's approval. Nothing is built yet.

## Intent

Chris plays Castle Wolfenstein (DOS, 1984) in DOSBox 0.74-3 on a Windows desktop. He wants a map
he can keep open in a Chrome tab while playing that follows the game as it happens: where he is,
where the guards are, chest timers, pursuing SS. The same page should open from any machine on the
LAN. This replaces the "print a PNG from a save" workflow of `castlemap.py` for play; the PNG tool
stays.

## Why it cannot simply watch the save file

`CW.EXE` writes `CASTLE` only when play is left (Esc, the game ending) or a castle is generated —
every caller of the save routine `0xDE8` was traced. Nothing is written on a room change. The live
state exists only in the game's memory inside the DOSBox process. See `docs/FORMAT.md` for the
memory layout this design relies on:

- the data segment starts at load-image offset `0xA270`;
- `DS:0x82` — the **live** record of the room the player is in (0x100 bytes);
- `DS:0x182` — the **live** header record (0x100 bytes);
- `DS:0x2BD` — the whole castle (0x3FF4 bytes). Its record 0 and its copy of the current room are
  stale until the player changes rooms; the two live records above are authoritative;
- `DS:0x4AF1` — occupancy table, 72 bytes (not needed for drawing, included in the read anyway);
- `DS:0x91C6` — the constant strings `072684\0castle\0vocab\0wolf.chr\0`, used as the marker.

## Goals

1. A page that redraws within about half a second of the game changing, with no action from the
   player.
2. Works from any browser on the LAN; several tabs at once are fine.
3. The game, its files and DOSBox are untouched: the helper only **reads** memory.
4. Other people who clone the public repo can use it on a single Windows PC with only Python
   installed — no Docker, no pip packages, no compiled binary.

## Non-goals

- Writing to game memory (no trainer / cheat functions).
- Linux or macOS helpers, DOSBox-X / Staging support beyond a `--process` name override. The
  helper is split so another platform's memory reader could be added later.
- More than one game at a time.
- A public hostname, TLS or user accounts. LAN only.
- Replacing `castlemap.py`'s PNG output or the tkinter viewer.

## Anti-goals

- Anything that needs a compiled helper or third-party Windows packages (Chris: plain Python draws
  less security scrutiny for people using the repo).
- Committing the game binary, saves, screenshots or video (standing directive). Tests that need
  real data read from the gitignored `samples/` and skip when it is absent.
- Modifying or overwriting Chris's saves.

## Approaches considered

| | How state reaches the page | Verdict |
|---|---|---|
| **A. Helper POSTs to a server over HTTP** | Desktop helper reads DOSBox memory and POSTs the raw bytes; server decodes and pushes to browsers | **Chosen by Chris 2026-12-29.** Gives the container he asked for, and the same server file runs on a desktop without Docker for other users. |
| B. Helper writes a snapshot file to the SMB share; container watches it | No network code in the helper | Rejected: only works with Chris's exact share; SMB writes several times a second are a poor transport. |
| C. Helper serves the page itself, no container | One script | Rejected: drops the container; LAN access depends on the Windows firewall. A covers this case anyway. |

Earlier decisions, also Chris's: **continuous** updates (not "on save" and not a patched `CW.EXE`
that saves on room change); the helper is **Python, not an exe**.

## Parts

### 1. `live/helper.py` — runs on the Windows desktop

Standard library only (`ctypes`, `urllib`). Python 3.9+.

- Find the DOSBox process by executable name (default `dosbox.exe`, `--process` to override) with
  the ToolHelp snapshot API; open it with `PROCESS_QUERY_INFORMATION | PROCESS_VM_READ`. Same-user
  process, so no administrator rights.
- Walk committed, readable regions with `VirtualQueryEx`, search each for the marker string. For
  each hit, `DS base = hit − 0x91C6`; accept the candidate only if the castle at `DS+0x2BD` passes
  a sanity check (the exit table `room+0x49..0x4D` of all 60 rooms matches the fixed grid described
  in FORMAT.md "Layout"). Cache the base; re-scan if a later read fails the check (game exited,
  DOSBox restarted).
- Every 250 ms (`--interval`) read one span `DS:0x0000 … DS:0x4C00` and, **only if it differs
  from the last one sent**, POST it to `<server>/api/snapshot` as `application/octet-stream` with
  header `X-Wolf-Token`. Also send an unchanged snapshot every 5 s as a heartbeat.
- Before the game is found, and when the server is unreachable, print one status line and keep
  retrying; never crash on a transient error. Ctrl-C exits.
- The pure logic (marker search in a buffer, candidate validation) is separate from the `ctypes`
  layer so it can be unit-tested on Linux.

Usage: `python live\helper.py --server http://<host>:8765 [--token T]`.

### 2. `live/server.py` — runs in the container, or on any PC

Standard library only (`http.server` with threading). One process, state in memory.

- `POST /api/snapshot` — checks the token (env `WOLF_TOKEN`; if unset, no check), rejects bodies
  that are not exactly the span length, builds a **virtual castle**: the castle block with record 0
  replaced by the live header and record *N* (N = header 0x40) replaced by the live room. Decodes
  it with the existing classes and stores the result.
- `GET /api/state` — the current decoded state as JSON.
- `GET /api/events` — Server-Sent Events; one message per new state. The page falls back to
  polling `/api/state` if the stream drops.
- `GET /` and static files — the page.
- `--file <CASTLE>` option: serve a static save instead of waiting for a helper. This is how the
  page is developed and tested on a machine with no DOSBox, and a way to browse a save.

`castlemap.py` gets one refactor: `Castle` accepts bytes as well as a path, and gains a
`to_dict()` used by the server. Its report and PNG output must not change (compare before/after on
the sample saves).

JSON state, in outline: `player` (room, cell, moving/aim direction, bullets, grenades, uniform,
vest, keys, plans, rank, aim, game state), `pursuers` (queue entries), `rooms[1..60]` (sealed wall
grid, exits, stairs destination, visits, objects with their decoded fields), `floors`, `seq`,
`received_at`.

### 3. `live/static/` — the page

Plain HTML, CSS and JavaScript, no build step, no external resources. Drawn on `<canvas>`.

```
+---------------------------+-----------------------------------+
| CURRENT ROOM (large)      |  CASTLE: 5 floors, small          |
|  walls, doors, chests     |   [52-60]                         |
|  you, guards moving       |   [36-51]      current room       |
|  chest timer counting     |   [11-35]      highlighted,       |
|                           |   [2-10]       stairs links,      |
|                           |   [1]          plans marked       |
+---------------------------+-----------------------------------+
| Bullets 7  Grenades 2  Vest  Uniform  Keys 1 3 4  Rank Sgt    |
| Aim 61%   SS pursuing: 1   Plans: room 45                     |
+---------------------------------------------------------------+
```

Layout approved by Chris 2026-12-29. Drawing conventions follow `castlemap.py` and FORMAT.md
(guards and the player two cells tall, doors span two rows, bodies one cell).

**Reveal switch** (Chris: both modes, with a switch). Remembered in the browser.

- *Show everything* (default): all rooms, chest contents and lock times, guards' loot, SS marked,
  war plans location.
- *Visited only*: rooms with visit counter 0 are drawn as empty outlines in the overview; in
  visited rooms guards, SS, bodies, doors and chests are drawn, but chest contents are shown only
  for unlocked chests and guards' loot is hidden; the plans location is hidden until the plans are
  held. Filtering happens in the page — the server always sends everything (LAN tool, no secrecy
  requirement).

**Staleness.** If no snapshot has arrived for 10 s the page shows "no live data for N s" and
dims the map; with `--file` it shows "static save".

### 4. Container

`live/Dockerfile` (`python:3-alpine`, copies `castlemap.py` and `live/`) and a
`docker-compose.yml` at the repo root, compose project `wolfenhelper`, one service, port
`${WOLF_BIND:-0.0.0.0}:8765:8765`, `WOLF_TOKEN` from a gitignored `.env`. On Chris's host it is
built and run from the working copy `/pool/homedir/wolfenhelper`, bound to the LAN address, and is
independent of the `fizux-plexstack` stack and its proxy.

## Calls made by Claude (not decided by Chris — correct any of these)

- Port 8765, plain HTTP, no proxy vhost; shared token rather than open writes.
- Raw bytes on the wire and decoding on the server, so the helper stays small and rarely changes.
- 250 ms polling, send on change. About 17 KB per changed snapshot.
- Pursuit delays shown in game ticks, not seconds — seconds depend on DOSBox cycles (0.39 s per
  count was measured only at 160).
- In *visited only*, an unlocked chest shows its contents even if never opened (the save has no
  "opened" flag distinct from "unlocked").
- Rooms other than the current one show guards where the game last left them; the game does not
  simulate rooms the player is not in (pursuers are the queue, not positions).
- The helper's sanity check compares against the full 60×5 exit table embedded as constants (it
  is identical in every save, `BACKUP`, `DEMOFILE` and `SEKTOR`); an all-zero block must fail.
- Which byte carries the visible chest countdown (chest field 4 or header 0x51/0x52) is settled
  from the disassembly during planning; both go in the JSON.
- Staleness is measured by the server and sent as an age, so a viewer's clock skew cannot matter.
- The helper has a `--dump <file>` option that writes the raw span, so a failed first run on the
  desktop can be analysed on the Linux host.
- While the title-screen demo plays, the map shows the demo castle. Accepted.
- No commit without Chris saying "commit", no push without asking; `.env` is added to
  `.gitignore`.
- Files live under `live/`; README gains a short "Live map" section; FORMAT.md gains the memory
  facts above if not already there.

## Testing

- **On this host (no Windows, no DOSBox):** unit tests for marker search / validation and for the
  virtual-castle merge using a synthetic span built from a sample save; server tested end to end
  with `--file` and with a small feeder script that POSTs synthetic spans made from the sample
  saves (also exercising room changes by switching saves); the page checked in a headless browser
  or by Chris in Chrome. `castlemap.py` output compared before and after the refactor.
- **Only Chris can test:** the `ctypes` memory reading against real DOSBox. First run on the
  desktop is a checkpoint in the plan: the helper prints the base it found and the player's room;
  Chris compares the page with the game screen.

## Risks

- **Finding the game in DOSBox memory.** Expected to work: DOSBox keeps guest RAM as one block, so
  the data segment is contiguous. If the marker is not found or appears more than once, the sanity
  check picks the right one; if none pass, the helper says so and the fallback is to locate the
  castle directly by its fixed exit table. This is the one part that cannot be proven before
  Chris runs it.
- **Torn reads** (memory read mid-update). Harmless: the next snapshot 250 ms later corrects it.
- **Antivirus heuristics** on a script calling `ReadProcessMemory`. Accepted; it is plain readable
  source, which is why Python was chosen over an exe.

## Left to the builder

Module layout inside `live/`, canvas drawing details and colours, exact JSON field names, test
framework (plain `unittest` unless there is a reason otherwise), README wording.
